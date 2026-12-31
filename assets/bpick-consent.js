/* =====================================================================
   B픽 PLATFORM 공통 운영 표준 V1.2 — 개인정보·고객 동의 UI 및 검증 모듈
   · 비회원 상담 유지 · 필수 상담 동의 1종 + 선택 동의 3종 독립 표시 · 초기값 전부 미체크
   · 필수 상담 동의만으로 정상 접수 / 선택 동의 거부 시에도 정상 접수
   · 광고 수신 채널(문자/카카오톡) 각각 선택 구조 — 실제 광고 발송은 차단 플래그(false)
   · 통합(INTEGRATED) 상담: 담당 사업자(코웨이 렌탈 / 인터넷·IPTV) 선택 전 입력·제출 차단
   · V1.2 보관기간: 일반 상담 종료 후 90일 · 무응답 30일 종결 · 마케팅 최대 2년
   · 이력: CONSENT_EVENTS 형식의 append-only 이벤트를 만들어 payload 에 함께 실어 보냄
     (서버 타임스탬프·원장 저장은 서버 승인·구현 전이므로 serverTimestamp=null 로 둔다)
   ===================================================================== */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./bpick-config.js'));
  else root.BPickConsent = factory(root.BPickConfig);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (C) {
  'use strict';

  var KST_OFFSET_MS = 9 * 3600 * 1000;

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fnv1a(str) {
    var h = 0x811c9dc5, s = String(str || '');
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0; }
    return ('00000000' + h.toString(16)).slice(-8);
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function kstParts(date) {
    var d = new Date(date.getTime() + KST_OFFSET_MS);
    return { y: d.getUTCFullYear(), mo: d.getUTCMonth(), d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes(), s: d.getUTCSeconds() };
  }
  function kstIso(date) {
    var p = kstParts(date);
    return p.y + '-' + pad(p.mo + 1) + '-' + pad(p.d) + 'T' + pad(p.h) + ':' + pad(p.mi) + ':' + pad(p.s) + '+09:00';
  }
  function addDays(date, days) { return new Date(date.getTime() + days * 86400000); }
  /* Asia/Seoul 기준 달력 연도 가산 (달력 3개월 대체 금지) */
  function addYearsKST(date, years) {
    var p = kstParts(date);
    var utc = Date.UTC(p.y + years, p.mo, p.d, p.h, p.mi, p.s) - KST_OFFSET_MS;
    return new Date(utc);
  }
  function nowMs(now) {
    if (!now) return Date.now();
    if (now instanceof Date) return now.getTime();
    if (typeof now === 'number') return now;
    return Date.parse(now);
  }
  function kstHour(ms) { return kstParts(new Date(ms)).h; }

  /* ---------------------------------------------------------------
     정적 HTML 렌더 (build_platform.py 가 페이지에 삽입)
     --------------------------------------------------------------- */
  function businessPickerHTML(opts) {
    opts = opts || {};
    if (opts.context !== 'INTEGRATED') return '';
    return ''
      + '<div class="field full bp-intake-business" data-field="business">'
      + '  <fieldset class="bp-biz-picker" data-bp-business-picker>'
      + '    <legend class="bp-biz-picker-legend">상담 분야 <span class="req" aria-hidden="true">*</span> <span class="bp-biz-picker-note">담당 사업자를 먼저 선택해 주세요 · 미선택 시 접수되지 않습니다</span></legend>'
      + '    <label class="bp-biz-option"><input type="radio" name="bp_business" value="RENTAL" data-bp-business-radio> <span class="bp-biz-opt-name">코웨이 렌탈</span><span class="bp-biz-opt-sub">코웨이 B픽 대리점</span></label>'
      + '    <label class="bp-biz-option"><input type="radio" name="bp_business" value="TELECOM" data-bp-business-radio> <span class="bp-biz-opt-name">인터넷·IPTV</span><span class="bp-biz-opt-sub">다쏜다 B픽통신점</span></label>'
      + '  </fieldset>'
      + '  <p class="bp-business-assigned" data-bp-business-assigned aria-live="polite">담당 사업자: <strong data-bp-business-name>미선택</strong></p>'
      + '  <span class="err" id="errBusiness" role="alert">상담 분야(담당 사업자)를 선택해 주세요.</span>'
      + '</div>';
  }

  function adChannelHTML(channelCode, label) {
    var ch = C.MARKETING.channels[channelCode];
    return '<label class="bp-ad-ch"><input type="checkbox" name="bp_ad_channel_' + channelCode.toLowerCase() + '" value="' + esc(channelCode) + '" data-bp-ad-channel="' + esc(channelCode) + '" disabled aria-describedby="bpAdNote" data-channel-enabled="false"> <span>' + esc(label) + '</span><span class="bp-ad-ch-state">발송 요건 확인 전 비활성</span></label>';
  }

  function renderConsentHTML(opts) {
    opts = opts || {};
    var context = opts.context || 'RENTAL';
    var base = opts.base || '';
    var pageId = opts.pageId || '';
    var bizList = context === 'INTEGRATED' ? [C.BUSINESSES.RENTAL, C.BUSINESSES.TELECOM] : [C.BUSINESSES[context]];
    var initialName = context === 'INTEGRATED' ? '미선택' : bizList[0].legalName;
    var initialHint = context === 'INTEGRATED' ? '상담 분야를 선택하면 담당 사업자가 정해집니다.' : (bizList[0].phoneNote || '');
    var q = context === 'INTEGRATED' ? '' : ('?b=' + context);
    var products = C.MARKETING.allowedProducts.filter(function (code) {
      var s = C.getService(code);
      return s && (context === 'INTEGRATED' || s.businessId === context);
    });
    var productChecks = products.map(function (code) {
      var s = C.getService(code);
      return '<label class="bp-ad-prod"><input type="checkbox" name="bp_ad_product" value="' + esc(code) + '" data-bp-ad-product disabled> <span>' + esc(s.label) + '</span></label>';
    }).join('');

    var crossShareHTML = '';
    if (context === 'INTEGRATED') {
      var cs = C.CONSENT.optional.crossShare;
      crossShareHTML = ''
        + '  <div class="bp-consent-item bp-consent-item-optional" data-bp-consent-item="OPT_CROSS_SHARE">'
        + '    <div class="bp-consent-check"><input type="checkbox" id="fOptCrossShare" name="opt_cross_share" data-bp-consent="OPT_CROSS_SHARE"></div>'
        + '    <div class="bp-consent-body">'
        + '      <label for="fOptCrossShare" class="bp-consent-title">' + esc(cs.title) + '</label>'
        + '      <p class="bp-consent-desc">' + esc(cs.text) + '</p>'
        + '      <p class="bp-consent-desc bp-consent-state">현재 교차 사업자 공유(제3자 제공 수준)는 실제 처리관계·계약 확인 전까지 실행되지 않습니다(차단).</p>'
        + '    </div>'
        + '  </div>';
    }

    return ''
      + '<div class="field full bp-consent-field" data-field="consent">'
      + ' <fieldset class="bp-consent" data-bpick-consent data-context="' + esc(context) + '" data-base="' + esc(base) + '" data-page-id="' + esc(pageId) + '" data-business-id="' + (context === 'INTEGRATED' ? '' : esc(context)) + '">'
      + '  <legend class="bp-consent-legend">개인정보 수집·이용 동의 <span class="bp-consent-legend-sub">필수 상담 동의 1종 · 선택 동의 3종 분리 (초기값 전부 미체크)</span></legend>'
      + '  <p class="bp-consent-recipient">수집·이용자(담당 사업자): <strong data-bp-business-name>' + esc(initialName) + '</strong> <span class="bp-consent-hint" data-bp-business-hint>' + esc(initialHint) + '</span></p>'
      + '  <label class="bp-consent-all"><input type="checkbox" data-bp-consent-all id="fConsentAll' + (pageId ? '-' + esc(pageId) : '') + '"> <span><strong>전체 동의</strong> — 필수·선택 항목을 모두 확인하고 동의합니다. (선택 포함)</span></label>'
      + '  <div class="bp-consent-item bp-consent-item-required" data-bp-consent-item="REQUIRED_PRIVACY">'
      + '    <div class="bp-consent-check"><input type="checkbox" id="fConsent" name="consent" data-bp-consent="REQUIRED_PRIVACY" required></div>'
      + '    <div class="bp-consent-body">'
      + '      <label for="fConsent" class="bp-consent-title">[필수] 개인정보 수집·이용 동의 (상담 단계)</label>'
      + '      <p class="bp-consent-desc">· 수집·이용자: <span data-bp-business-name>' + esc(initialName) + '</span> · 목적: 신청한 상품 상담, 견적 작성 및 문의 회신 · 항목: 연락처, 상담 희망 상품, 성함(필요한 경우) · 보유·이용기간: 상담 종료 후 90일 (법정 보존분 별도, 목적 소멸 시 지체 없이 파기)</p>'
      + '      <p class="bp-consent-desc">동의를 거부할 수 있으며, 필수 정보를 제공하지 않으면 해당 온라인 상담의 진행이 어려울 수 있습니다. 선택 정보에는 동의하지 않아도 기본 상담을 이용할 수 있습니다.</p>'
      + '      <p class="bp-consent-links"><a href="' + esc(base) + 'policy/privacy.html' + esc(q) + '#rental" data-bp-policy-link="privacy">개인정보처리방침 전문 보기</a></p>'
      + '    </div>'
      + '  </div>'
      + '  <div class="bp-consent-optional">'
      + '    <p class="bp-consent-opt-head">[선택] 아래 항목은 동의하지 않아도 상담·가입에 불이익이 없습니다. 각각 독립 선택이며 초기값은 모두 미체크입니다.</p>'
      + '    <div class="bp-consent-item bp-consent-item-optional" data-bp-consent-item="OPT_MARKETING_PRIVACY">'
      + '      <div class="bp-consent-check"><input type="checkbox" id="fOptMarketing" name="opt_marketing_privacy" data-bp-consent="OPT_MARKETING_PRIVACY"></div>'
      + '      <div class="bp-consent-body">'
      + '        <label for="fOptMarketing" class="bp-consent-title">' + esc(C.CONSENT.optional.marketingPrivacy.title) + '</label>'
      + '        <p class="bp-consent-desc">' + esc(C.CONSENT.optional.marketingPrivacy.text) + '</p>'
      + '      </div>'
      + '    </div>'
      + '    <div class="bp-consent-item bp-consent-item-optional bp-consent-item-blocked" data-bp-consent-item="OPT_AD_RECEIPT">'
      + '      <div class="bp-consent-check"><input type="checkbox" id="fOptAdReceipt" data-bp-consent="OPT_AD_RECEIPT" disabled aria-describedby="bpAdNote-' + esc(pageId || 'x') + '"></div>'
      + '      <div class="bp-consent-body">'
      + '        <label for="fOptAdReceipt" class="bp-consent-title">' + esc(C.CONSENT.optional.adReceipt.title) + ' <span class="bp-state-tag">발송 비활성</span></label>'
      + '        <p class="bp-consent-desc">' + esc(C.CONSENT.optional.adReceipt.text) + '</p>'
      + '        <fieldset class="bp-ad-choices" disabled aria-label="광고성 정보 수신 상품과 채널 선택">'
      + '          <div class="bp-ad-row"><span class="bp-ad-row-k">상품</span><div class="bp-ad-row-v">' + productChecks + '</div></div>'
      + '          <div class="bp-ad-row"><span class="bp-ad-row-k">채널</span><div class="bp-ad-row-v">' + adChannelHTML('SMS', '문자') + adChannelHTML('KAKAO', '카카오톡') + '</div></div>'
      + '        </fieldset>'
      + '        <p class="bp-consent-desc bp-ad-note" id="bpAdNote-' + esc(pageId || 'x') + '">현재 광고성 정보 발송은 발송 요건(무료 수신거부 수단·발신자 표시·채널 정책) 확정 및 대표 별도 승인 전까지 <strong>비활성(차단)</strong>입니다. 문자·카카오톡 채널은 구조만 제공되며 지금은 선택·발송할 수 없습니다.</p>'
      + '      </div>'
      + '    </div>'
      + crossShareHTML
      + '  </div>'
      + '  <p class="bp-consent-meta">문서 버전 V1.2 (개발 검증용 초안 · 시행일 승인 후 확정) · 상담 종료 후 90일 보관 · 마지막 회신 요청 후 30일 무응답 종결 · 마케팅 최대 2년</p>'
      + ' </fieldset>'
      + ' <span class="err" id="errConsent" role="alert">[필수] 개인정보 수집·이용에 동의해 주세요.</span>'
      + '</div>';
  }

  /* ---------------------------------------------------------------
     브라우저 바인딩
     --------------------------------------------------------------- */
  function qs(sel, el) { return el ? el.querySelector(sel) : null; }
  function qsa(sel, el) { return el ? Array.prototype.slice.call(el.querySelectorAll(sel)) : []; }

  function applyBusiness(form, root, businessId) {
    var biz = C.getBusiness(businessId);
    if (!biz) return;
    root.setAttribute('data-business-id', businessId);
    qsa('[data-bp-business-name]', form).forEach(function (n) { n.textContent = biz.legalName; });
    qsa('[data-bp-business-hint]', form).forEach(function (n) { n.textContent = biz.phoneNote || ''; });
    var base = root.getAttribute('data-base') || '';
    qsa('[data-bp-policy-link]', form).forEach(function (a) {
      var key = a.getAttribute('data-bp-policy-link');
      if (key === 'privacy') a.setAttribute('href', base + 'policy/privacy.html?b=' + businessId + '#collect');
      if (key === 'terms') a.setAttribute('href', base + 'policy/terms.html?b=' + businessId);
    });
    var interest = form.querySelector('#fInterest');
    if (interest) {
      var opts = biz.intakeOptions || [];
      var cur = interest.value;
      var html = '<option value="">관심 항목을 선택해 주세요</option>';
      for (var i = 0; i < opts.length; i++) {
        html += '<option value="' + esc(opts[i]) + '">' + esc(opts[i]) + '</option>';
      }
      interest.innerHTML = html;
      if (cur && opts.indexOf(cur) >= 0) interest.value = cur;
      interest.disabled = false;
    }
    ['fName', 'fPhone'].forEach(function (id) { var el = form.querySelector('#' + id); if (el) el.disabled = false; });
    var f = form.querySelector('[data-field="business"]');
    if (f) f.classList.remove('has-error');
  }

  function syncAll(form, root) {
    var all = form.querySelector('[data-bp-consent-all]');
    if (!all) return;
    var boxes = qsa('[data-bp-consent]', root).filter(function (b) { return !b.disabled; });
    var every = boxes.length > 0 && boxes.every(function (b) { return b.checked; });
    all.checked = every;
  }

  function init(form) {
    if (!form) return false;
    var root = form.querySelector('[data-bpick-consent]');
    if (!root || root.getAttribute('data-bp-bound') === '1') return false;
    root.setAttribute('data-bp-bound', '1');
    var context = root.getAttribute('data-context');

    if (context === 'INTEGRATED') {
      /* 담당 사업자 미선택: 연락처·관심 항목 입력과 제출을 차단 */
      ['fName', 'fPhone'].forEach(function (id) { var el = form.querySelector('#' + id); if (el) el.disabled = true; });
      var interest = form.querySelector('#fInterest');
      if (interest) {
        interest.innerHTML = '<option value="">상담 분야를 먼저 선택해 주세요</option>';
        interest.disabled = true;
      }
      qsa('input[name="bp_business"]', form).forEach(function (r) {
        r.addEventListener('change', function () {
          if (r.checked) applyBusiness(form, root, r.value);
        });
      });
    } else {
      root.setAttribute('data-business-id', context);
    }

    var all = form.querySelector('[data-bp-consent-all]');
    if (all) {
      all.addEventListener('change', function () {
        qsa('[data-bp-consent]', root).forEach(function (b) { if (!b.disabled) b.checked = all.checked; });
        var cf = form.querySelector('[data-field="consent"]');
        if (cf) cf.classList.remove('has-error');
      });
    }
    qsa('[data-bp-consent]', root).forEach(function (b) {
      b.addEventListener('change', function () {
        var cf = form.querySelector('[data-field="consent"]');
        if (cf) cf.classList.remove('has-error');
        syncAll(form, root);
      });
    });
    return true;
  }

  function guessBusiness(interest, detail) {
    var s = String(interest || '') + ' ' + String(detail || '');
    if (/코웨이|정수기|공기청정기|비데|매트리스|안마|의료기기/.test(s)) return 'RENTAL';
    if (/인터넷|TV|IPTV|소호|와이파이/.test(s)) return 'TELECOM';
    return '';
  }
  /* 상품 카드의 '상담 신청'을 눌렀을 때: 통합 페이지면 담당 사업자를 자동 선택하고
     그 사업자의 관심 항목 선택지 안에서만 상품을 고른다 (임의 기본 귀속 금지). */
  function pickBusinessForInterest(form, interest, detail) {
    if (!form) return '';
    var root = form.querySelector('[data-bpick-consent]');
    if (!root) return '';
    var context = root.getAttribute('data-context');
    if (context !== 'INTEGRATED') return context;
    var bid = guessBusiness(interest, detail);
    if (!bid) return '';
    var radio = form.querySelector('input[name="bp_business"][value="' + bid + '"]');
    if (radio) { radio.checked = true; applyBusiness(form, root, bid); }
    var biz = C.getBusiness(bid);
    var interestEl = form.querySelector('#fInterest');
    if (interestEl && biz) {
      var opts = biz.intakeOptions || [];
      if (interest && opts.indexOf(interest) >= 0) { interestEl.value = interest; }
      else {
        var d = String(detail || '');
        var pick = '';
        for (var i = 0; i < opts.length; i++) { var o = opts[i]; if (o.length > 2 && d.indexOf(o) >= 0 && o.length > pick.length) pick = o; }
        if (!pick) {
          if (/어음정수기/.test(d)) pick = '어음정수기';
          else if (/매트리스|프레임|침대/.test(d)) pick = '매트리스';
          else if (/공기청정기/.test(d)) pick = '공기청정기';
          else if (/비데/.test(d)) pick = '비데';
          else if (/정수기/.test(d)) pick = '정수기';
          else pick = opts[opts.length - 1] || '';
        }
        if (pick && opts.indexOf(pick) >= 0) interestEl.value = pick;
      }
      var inf = form.querySelector('[data-field="interest"]');
      if (inf) inf.classList.remove('has-error');
    }
    return bid;
  }

  function reset(form) {
    if (!form) return;
    var root = form.querySelector('[data-bpick-consent]');
    if (!root) return;
    qsa('[data-bp-consent], [data-bp-consent-all]', root).forEach(function (b) { if (!b.disabled) b.checked = false; });
    var context = root.getAttribute('data-context');
    if (context === 'INTEGRATED') {
      qsa('input[name="bp_business"]', form).forEach(function (r) { r.checked = false; });
      root.setAttribute('data-business-id', '');
      qsa('[data-bp-business-name]', form).forEach(function (n) { n.textContent = '미선택'; });
      qsa('[data-bp-business-hint]', form).forEach(function (n) { n.textContent = '상담 분야를 선택하면 담당 사업자가 정해집니다.'; });
      ['fName', 'fPhone'].forEach(function (id) { var el = form.querySelector('#' + id); if (el) el.disabled = true; });
      var interest = form.querySelector('#fInterest');
      if (interest) {
        interest.innerHTML = '<option value="">상담 분야를 먼저 선택해 주세요</option>';
        interest.disabled = true;
      }
      ['business', 'consent'].forEach(function (n) { var f = form.querySelector('[data-field="' + n + '"]'); if (f) f.classList.remove('has-error'); });
    }
  }

  function initAll(doc) {
    if (typeof document === 'undefined') return 0;
    var forms = (doc || document).querySelectorAll('form');
    var n = 0;
    for (var i = 0; i < forms.length; i++) { if (init(forms[i])) n++; }
    return n;
  }

  /* ---------------------------------------------------------------
     상태·검증·payload·이력
     --------------------------------------------------------------- */
  function getState(form) {
    var root = form.querySelector('[data-bpick-consent]');
    if (!root) return { context: null, businessId: '', requiredPrivacy: false, marketingPrivacy: false, adReceipt: { granted: false, sms: false, kakao: false, channelsEnabled: false }, crossShare: false };
    var context = root.getAttribute('data-context');
    var businessId = root.getAttribute('data-business-id') || '';
    var req = qs('[data-bp-consent="REQUIRED_PRIVACY"]', root);
    var mk = qs('[data-bp-consent="OPT_MARKETING_PRIVACY"]', root);
    var ad = qs('[data-bp-consent="OPT_AD_RECEIPT"]', root);
    var cs = qs('[data-bp-consent="OPT_CROSS_SHARE"]', root);
    var sms = qs('[data-bp-ad-channel="SMS"]', root);
    var kakao = qs('[data-bp-ad-channel="KAKAO"]', root);
    var adChannelsEnabled = C.MARKETING.channels.SMS.enabled || C.MARKETING.channels.KAKAO.enabled;
    return {
      context: context,
      businessId: businessId,
      requiredPrivacy: !!(req && req.checked),
      marketingPrivacy: !!(mk && mk.checked),
      adReceipt: {
        granted: !!(ad && ad.checked),
        products: qsa('[data-bp-ad-product]', root).filter(function (x) { return x.checked; }).map(function (x) { return x.value; }),
        sms: !!(sms && sms.checked),
        kakao: !!(kakao && kakao.checked),
        channelsEnabled: !!adChannelsEnabled
      },
      crossShare: !!(cs && cs.checked)
    };
  }

  function validate(form) {
    var st = getState(form);
    var errors = [];
    if (st.context === 'INTEGRATED' && !st.businessId) {
      errors.push({ field: 'business', code: 'BUSINESS_NOT_SELECTED', message: '상담 분야(담당 사업자)를 선택해 주세요.' });
    }
    if (!st.requiredPrivacy) {
      errors.push({ field: 'consent', code: 'REQUIRED_CONSENT_MISSING', message: '개인정보 수집·이용에 동의해 주세요.' });
    }
    return { ok: errors.length === 0, errors: errors, state: st };
  }

  function itemText(form, code) {
    var item = form.querySelector('[data-bp-consent-item="' + code + '"]');
    return item ? (item.textContent || '').replace(/\s+/g, ' ').trim() : '';
  }

  function makeEvent(form, code, documentType, purposeCode, decision, recipientId, state, pageId) {
    var now = new Date();
    var textHash = fnv1a(itemText(form, code));
    var ev = {
      eventId: 'evt_' + now.getTime().toString(36) + '_' + fnv1a(code + decision + now.getTime()).slice(0, 6),
      intakeId: null,
      businessId: state.businessId || null,
      pageId: pageId || null,
      purposeCode: purposeCode,
      legalBasisCode: 'CONSENT',
      documentType: documentType,
      documentVersion: C.CONSENT.version,
      displayedTextHash: textHash,
      recipientId: recipientId || null,
      decision: decision,
      clientTimestamp: { utc: now.toISOString(), kst: kstIso(now) },
      serverTimestamp: null,
      method: 'WEB',
      evidenceRef: pageId || '',
      actorRole: 'DATA_SUBJECT',
      priorEventId: null,
      retentionClass: code === 'OPT_MARKETING_PRIVACY' || code === 'OPT_AD_RECEIPT' || code === 'OPT_CROSS_SHARE' ? 'MARKETING_MAX_2Y' : 'CONSULT_END_PLUS_90D',
      deletionDue: null,
      deletionNote: code === 'REQUIRED_PRIVACY' ? '상담 종결 시점 + 90일 (미응답 30일 종결 규칙)' : '동의일 + 2년 또는 철회·목적 소멸 중 먼저 도래',
      approvalStatus: C.CONSENT.approvalStatus
    };
    return ev;
  }

  function buildPayloadExtra(form) {
    var root = form.querySelector('[data-bpick-consent]');
    var st = getState(form);
    var pageId = root ? (root.getAttribute('data-page-id') || '') : '';
    var biz = C.getBusiness(st.businessId);
    var events = [];
    if (st.requiredPrivacy) events.push(makeEvent(form, 'REQUIRED_PRIVACY', C.CONSENT.required.documentType, C.CONSENT.required.purposeCode, 'GRANTED', null, st, pageId));
    events.push(makeEvent(form, 'OPT_MARKETING_PRIVACY', C.CONSENT.optional.marketingPrivacy.documentType, C.CONSENT.optional.marketingPrivacy.purposeCode, st.marketingPrivacy ? 'GRANTED' : 'DENIED', null, st, pageId));
    events.push(makeEvent(form, 'OPT_AD_RECEIPT', C.CONSENT.optional.adReceipt.documentType, C.CONSENT.optional.adReceipt.purposeCode, st.adReceipt.granted ? 'GRANTED' : 'DENIED', null, st, pageId));
    if (st.context === 'INTEGRATED') {
      var other = st.businessId === 'RENTAL' ? 'TELECOM' : 'RENTAL';
      events.push(makeEvent(form, 'OPT_CROSS_SHARE', C.CONSENT.optional.crossShare.documentType, C.CONSENT.optional.crossShare.purposeCode, st.crossShare ? 'GRANTED' : 'DENIED', st.crossShare ? other : null, st, pageId));
    }
    var extra = {
      businessId: st.businessId || null,
      businessName: biz ? biz.legalName : null,
      pageId: pageId,
      formVersion: 'V1.2',
      consentVersion: C.CONSENT.version,
      consents: {
        requiredPrivacy: { granted: st.requiredPrivacy, documentType: C.CONSENT.required.documentType, version: C.CONSENT.version },
        marketingPrivacy: { granted: st.marketingPrivacy, documentType: C.CONSENT.optional.marketingPrivacy.documentType, version: C.CONSENT.version },
        adReceipt: { granted: false, sms: false, kakao: false, channelsEnabled: false, note: '광고 발송 차단 플래그(false) — 발송 요건 확정·대표 승인 전 수집·발송하지 않음' },
        crossShare: { granted: !!st.crossShare, documentType: C.CONSENT.optional.crossShare.documentType, version: C.CONSENT.version, transferAllowed: false }
      },
      marketingOptIn: !!(st.marketingPrivacy && st.businessId),
      adReceipt: { products: [], channels: { SMS: false, KAKAO: false }, enabled: false },
      crossShare: !!st.crossShare && st.context === 'INTEGRATED',
      consentEvents: events
    };
    return extra;
  }

  function appendEventsLocal(events) {
    try {
      if (typeof localStorage === 'undefined') return;
      var key = 'bpick_consent_events_v1';
      var arr = JSON.parse(localStorage.getItem(key) || '[]');
      if (!Array.isArray(arr)) arr = [];
      for (var i = 0; i < events.length; i++) arr.push(events[i]);
      localStorage.setItem(key, JSON.stringify(arr.slice(-200)));
    } catch (e) { /* 저장 불가 환경은 무시 (테스트 전용) */ }
  }

  /* ---------------------------------------------------------------
     서버측 검증을 대신하는 순수 함수 (단위 테스트·향후 서버 이식용)
     --------------------------------------------------------------- */
  function gate(code, reason) { return { allowed: false, code: code, reason: reason }; }

  function canSendAds(record, now, cfg) {
    var M = (cfg && cfg.MARKETING) || C.MARKETING;
    var Consent = (cfg && cfg.CONSENT) || C.CONSENT;
    var r = record || {};
    if (M.adSendEnabled !== true) return gate('ADS_DISABLED', '실제 광고 발송 비활성(대표 별도 승인 전)');
    var svc = C.getService(r.product);
    if (!svc || svc.public !== true || svc.marketing !== true) return gate('PRODUCT_NOT_ALLOWED', '공개·마케팅 허용 상품 아님');
    if (svc.businessId !== r.businessId) return gate('BUSINESS_PRODUCT_MISMATCH', '상품과 사업자 불일치');
    if (r.senderBusinessId !== r.businessId) return gate('SENDER_MISMATCH', '발신 사업자 불일치');
    var ch = M.channels && M.channels[r.channel];
    if (!ch || ch.enabled !== true) return gate('CHANNEL_DISABLED', '채널 발송 요건 미확정·비활성');
    if (r.channel === 'SMS' && !ch.freeOptOut) return gate('FREE_OPT_OUT_NOT_READY', '무료 수신거부 수단(080 등) 미확정');
    if (ch.senderApproved !== true) return gate('SENDER_NOT_APPROVED', '발신자 승인 전');
    if (r.documentType !== 'PRIVACY_CONSENT_AD_RECEIPT' || r.decision !== 'GRANTED') return gate('NO_CONSENT', '광고 수신 동의 없음');
    if (r.withdrawnAt) return gate('WITHDRAWN', '수신 철회');
    if (Consent.approvalStatus !== 'APPROVED' || (cfg && cfg.META && cfg.META.approvalStatus !== 'APPROVED')) return gate('VERSION_NOT_APPROVED', '동의 문구 버전 미승인(초안)');
    if (r.consentVersion !== Consent.version) return gate('STALE_VERSION', '동의 문구 버전 불일치');
    if (r.isSubcontractedData === true) return gate('SUBCONTRACTED_DATA', '수탁 목적 데이터는 자체 광고에 사용 불가');
    if (r.existingCustomer === true && r.proofVerified !== true) return gate('EXISTING_CUSTOMER_UNVERIFIED', '기존 고객 동의 이력 미입증');
    var granted = Date.parse(r.grantedAt || '');
    if (!isFinite(granted)) return gate('NO_GRANT_TIME', '유효한 동의 시각 없음');
    var t = nowMs(now);
    if (t < granted) return gate('INVALID_TIME', '동의 시각 이전');
    var expiry = addYearsKST(new Date(granted), M.marketingMaxYears || 2).getTime();
    if (t >= expiry) return gate('CONSENT_EXPIRED', '마케팅 동의 최대 2년 만료');
    if (r.reconfirmDueAt) { var rc = Date.parse(r.reconfirmDueAt); if (isFinite(rc) && t >= rc) return gate('RECONFIRM_DUE', '2년 수신동의 확인 기한 도과'); }
    var hr = kstHour(t);
    if (hr >= M.quietHours.startHour || hr < M.quietHours.endHour) return gate('QUIET_HOURS', '21시~08시 발송 차단(내부 기준)');
    if (r.products && r.products.length && r.products.indexOf(r.product) < 0) return gate('PRODUCT_NOT_CONSENTED', '동의한 상품 아님');
    if (r.channels && r.channels.length && r.channels.indexOf(r.channel) < 0) return gate('CHANNEL_NOT_CONSENTED', '동의한 채널 아님');
    return { allowed: true, code: 'OK', reason: '' };
  }

  function canTransfer(fromBusinessId, toBusinessId, record, now, cfg) {
    var M = (cfg && cfg.MARKETING) || C.MARKETING;
    var r = record || {};
    if (M.crossShareEnabled !== true) return gate('CROSS_SHARE_DISABLED', '교차 사업자 공유 비활성(실제 처리관계 확인 전 차단)');
    if (!C.getBusiness(fromBusinessId) || !C.getBusiness(toBusinessId)) return gate('INVALID_PARTIES', '사업자 식별 불가');
    if (fromBusinessId === toBusinessId) return gate('NOT_A_TRANSFER', '동일 사업자 내부 처리(제3자 제공 아님)');
    var svc = C.getService(r.product);
    if (!svc || svc.public !== true) return gate('PRODUCT_NOT_ALLOWED', '공개 상품 아님');
    if (svc.businessId !== fromBusinessId) return gate('WRONG_SOURCE_BUSINESS', '송신 사업자와 상품 불일치');
    if (r.businessId !== fromBusinessId) return gate('WRONG_SOURCE_BUSINESS', '송신 사업자 불일치');
    if (r.recipientId !== toBusinessId) return gate('RECIPIENT_MISMATCH', '수령 사업자 불일치');
    if (r.documentType !== 'PRIVACY_CONSENT_CROSS_SHARE' || r.decision !== 'GRANTED') return gate('NO_CROSS_SHARE_CONSENT', '교차 공유 별도 동의 없음');
    if (r.withdrawnAt) return gate('WITHDRAWN', '동의 철회');
    var approved = (M.approvedRecipients || []).indexOf(fromBusinessId + '>' + toBusinessId) >= 0;
    if (!approved) return gate('RECIPIENT_NOT_APPROVED', '수령 사업자·처리관계 미승인');
    var granted = Date.parse(r.grantedAt || '');
    if (!isFinite(granted)) return gate('NO_GRANT_TIME', '유효한 동의 시각 없음');
    var t = nowMs(now);
    if (t >= addYearsKST(new Date(granted), M.marketingMaxYears || 2).getTime()) return gate('CONSENT_EXPIRED', '공유 동의 최대 2년 만료');
    return { allowed: true, code: 'OK', reason: '' };
  }

  function validatePayload(payload, now, cfg) {
    var p = payload || {};
    var page = C.getPage(p.pageId || '');
    if (!page) return { ok: false, code: 'UNKNOWN_PAGE', message: '알 수 없는 페이지' };
    if (!page.canIntake) return { ok: false, code: 'PAGE_NO_INTAKE', message: '접수 불가 페이지' };
    if (!p.businessId) return { ok: false, code: 'BUSINESS_NOT_SELECTED', message: '담당 사업자를 선택해 주세요' };
    var biz = C.getBusiness(p.businessId);
    if (!biz) return { ok: false, code: 'INVALID_BUSINESS', message: '허용되지 않은 사업자' };
    if (page.businessIds.indexOf(p.businessId) < 0) return { ok: false, code: 'WRONG_BUSINESS_FOR_PAGE', message: '페이지 담당 사업자와 불일치' };
    if (!C.canIntakeBusiness(p.businessId)) return { ok: false, code: 'SERVICE_BLOCKED', message: '해당 사업·상품은 접수 차단 상태' };
    /* 관심 항목은 해당 사업자 선택지 안에서만 허용 (휴대폰·여러 상품 등 차단 값 거절) */
    if (!p.interest || biz.intakeOptions.indexOf(p.interest) < 0) return { ok: false, code: 'INTEREST_NOT_ALLOWED', message: '해당 사업자 상담 항목이 아님' };
    if (p.consentVersion !== C.CONSENT.version) return { ok: false, code: 'STALE_VERSION', message: '최신 동의 문구 재표시 필요' };
    var req = p.consents && p.consents.requiredPrivacy;
    if (!req || req.granted !== true) return { ok: false, code: 'REQUIRED_CONSENT_MISSING', message: '필수 상담 동의 필요' };
    var ad = p.consents && p.consents.adReceipt;
    var normalized = JSON.parse(JSON.stringify(p));
    if (ad && (ad.granted === true || ad.sms === true || ad.kakao === true)) {
      /* 채널 비활성 상태에서는 광고 수신 동의를 접수하지 않음 (정상 상담은 계속) */
      normalized.consents.adReceipt = { granted: false, sms: false, kakao: false, channelsEnabled: false, sanitized: true };
    }
    var cross = p.consents && p.consents.crossShare;
    if (cross && cross.granted === true) normalized.consents.crossShare.transferAllowed = false;
    normalized._gate = { transferAllowed: false, adSendAllowed: false };
    return { ok: true, code: 'OK', normalized: normalized };
  }

  return {
    version: 'V1.2',
    businessPickerHTML: businessPickerHTML,
    renderConsentHTML: renderConsentHTML,
    init: init,
    initAll: initAll,
    reset: reset,
    pickBusinessForInterest: pickBusinessForInterest,
    getState: getState,
    validate: validate,
    buildPayloadExtra: buildPayloadExtra,
    appendEventsLocal: appendEventsLocal,
    canSendAds: canSendAds,
    canTransfer: canTransfer,
    validatePayload: validatePayload,
    /* 시간 도우미 (테스트·설명용) */
    _util: { fnv1a: fnv1a, kstIso: kstIso, addDays: addDays, addYearsKST: addYearsKST, kstHour: kstHour, itemText: itemText }
  };
});
