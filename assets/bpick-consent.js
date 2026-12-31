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
    var cs = C.CONSENT.optional.crossShare;
    var crossCombos = C.getCrossCombinationsForContext(context);
    var crossRows = crossCombos.map(function (c) {
      var typeLabel = c.transferType === 'THIRD_PARTY_PROVISION' ? '제3자 제공 (다른 사업자)' : '동일 사업자 내 상품 간 이용';
      return ''
        + '<li class="bp-cross-combo" data-bp-cross-combo="' + esc(c.id) + '" data-transfer-type="' + esc(c.transferType) + '">'
        + '  <div class="bp-cross-head"><strong>' + esc(c.fromBusinessName) + ' → ' + esc(c.toBusinessName) + '</strong>'
        + '    <span class="bp-state-tag">확인 전 차단</span></div>'
        + '  <div class="bp-cross-line"><span class="bp-cross-k">조합</span><span class="bp-cross-v">' + esc(c.fromProductLabel) + ' → ' + esc(c.toProductLabel) + ' · ' + esc(typeLabel) + '</span></div>'
        + '  <div class="bp-cross-line"><span class="bp-cross-k">이용·제공 목적</span><span class="bp-cross-v">' + esc(c.purpose) + '</span></div>'
        + '  <div class="bp-cross-line"><span class="bp-cross-k">대상 사업자</span><span class="bp-cross-v">' + esc(c.toBusinessName) + '</span></div>'
        + '  <div class="bp-cross-line"><span class="bp-cross-k">제공 항목</span><span class="bp-cross-v">' + esc((c.items || []).join(', ')) + '</span></div>'
        + '  <div class="bp-cross-line"><span class="bp-cross-k">보유기간</span><span class="bp-cross-v">' + esc(c.retention) + '</span></div>'
        + '</li>';
    }).join('');
    var moreSum = '<summary class="bp-consent-more-sum"><span class="bp-consent-more-open">자세히 보기</span><span class="bp-consent-more-close">접기</span><span class="bp-consent-more-caret" aria-hidden="true"></span></summary>';
    crossShareHTML = ''
      + '  <div class="bp-consent-item bp-consent-item-optional" data-bp-consent-item="OPT_CROSS_SHARE">'
      + '    <div class="bp-consent-check"><input type="checkbox" id="fOptCrossShare" name="opt_cross_share" data-bp-consent="OPT_CROSS_SHARE"></div>'
      + '    <div class="bp-consent-body">'
      + '      <label for="fOptCrossShare" class="bp-consent-title">' + esc(cs.title) + ' <span class="bp-state-tag">선택 항목</span></label>'
      + '      <details class="bp-consent-more" data-bp-consent-more>'
      + '        ' + moreSum
      + '        <div class="bp-consent-more-body">'
      + '          <p class="bp-consent-desc">' + esc(cs.text) + '</p>'
      + '          <ul class="bp-cross-combos" data-bp-cross-combos>' + crossRows + '</ul>'
      + '          <p class="bp-consent-desc bp-cross-withdraw" data-bp-cross-withdraw><strong>언제든 철회 가능</strong> — ' + esc(cs.withdraw.method) + ' ' + esc(cs.withdraw.effect) + '</p>'
      + '          <p class="bp-consent-desc bp-consent-state">현재 교차마케팅(제3자 제공·상품 간 이용)은 조합별 처리관계·계약 확인 전까지 실행되지 않습니다(차단). 선택 동의를 하지 않아도 상담·가입에 불이익이 없습니다.</p>'
      + '        </div>'
      + '      </details>'
      + '    </div>'
      + '  </div>';

    return ''
      + '<div class="field full bp-consent-field" data-field="consent">'
      + ' <fieldset class="bp-consent" data-bpick-consent data-context="' + esc(context) + '" data-base="' + esc(base) + '" data-page-id="' + esc(pageId) + '" data-business-id="' + (context === 'INTEGRATED' ? '' : esc(context)) + '">'
      + '  <legend class="bp-consent-legend">개인정보 수집·이용 동의 <span class="bp-consent-legend-sub">상담 신청에 필요한 항목만 확인해 주세요.</span></legend>'
      + '  <p class="bp-consent-recipient">수집·이용자(담당 사업자): <strong data-bp-business-name>' + esc(initialName) + '</strong> <span class="bp-consent-hint" data-bp-business-hint>' + esc(initialHint) + '</span></p>'
      + '  <label class="bp-consent-all"><input type="checkbox" data-bp-consent-all id="fConsentAll' + (pageId ? '-' + esc(pageId) : '') + '"> <span><strong>전체 동의</strong> — 필수·선택 항목을 모두 확인하고 동의합니다. (선택 포함)</span></label>'
      + '  <div class="bp-consent-item bp-consent-item-required" data-bp-consent-item="REQUIRED_PRIVACY">'
      + '    <div class="bp-consent-check"><input type="checkbox" id="fConsent" name="consent" data-bp-consent="REQUIRED_PRIVACY" required></div>'
      + '    <div class="bp-consent-body">'
      + '      <label for="fConsent" class="bp-consent-title">[필수] 개인정보 수집·이용 동의 (상담 단계)</label>'
      + '      <details class="bp-consent-more" data-bp-consent-more>'
      + '        ' + moreSum
      + '        <div class="bp-consent-more-body">'
      + '          <p class="bp-consent-desc">· 수집·이용자: <span data-bp-business-name>' + esc(initialName) + '</span> · 목적: 신청한 상품 상담, 견적 작성 및 문의 회신 · 항목: 연락처, 상담 희망 상품, 성함(필요한 경우) · 보유·이용기간: 상담 종료 후 90일 (법정 보존분 별도, 목적 소멸 시 지체 없이 파기)</p>'
      + '          <p class="bp-consent-desc">동의를 거부할 수 있으며, 필수 정보를 제공하지 않으면 해당 온라인 상담의 진행이 어려울 수 있습니다. 선택 정보에는 동의하지 않아도 기본 상담을 이용할 수 있습니다.</p>'
      + '        </div>'
      + '      </details>'
      + '      <p class="bp-consent-links"><a href="' + esc(base) + 'policy/privacy.html' + esc(q) + '#rental" data-bp-policy-link="privacy">개인정보처리방침 전문 보기</a></p>'
      + '    </div>'
      + '  </div>'
      + '  <div class="bp-consent-optional">'
      + '    <p class="bp-consent-opt-head">[선택] 아래 항목은 동의하지 않아도 상담·가입에 불이익이 없습니다. 필요한 항목만 선택해 주세요.</p>'
      + '    <div class="bp-consent-item bp-consent-item-optional" data-bp-consent-item="OPT_MARKETING_PRIVACY">'
      + '      <div class="bp-consent-check"><input type="checkbox" id="fOptMarketing" name="opt_marketing_privacy" data-bp-consent="OPT_MARKETING_PRIVACY"></div>'
      + '      <div class="bp-consent-body">'
      + '        <label for="fOptMarketing" class="bp-consent-title">' + esc(C.CONSENT.optional.marketingPrivacy.title) + '</label>'
      + '        <details class="bp-consent-more" data-bp-consent-more>'
      + '          ' + moreSum
      + '          <div class="bp-consent-more-body">'
      + '            <p class="bp-consent-desc">' + esc(C.CONSENT.optional.marketingPrivacy.text) + '</p>'
      + '          </div>'
      + '        </details>'
      + '      </div>'
      + '    </div>'
      + '    <div class="bp-consent-item bp-consent-item-optional bp-consent-item-blocked" data-bp-consent-item="OPT_AD_RECEIPT">'
      + '      <div class="bp-consent-check"><input type="checkbox" id="fOptAdReceipt" data-bp-consent="OPT_AD_RECEIPT" disabled aria-describedby="bpAdNote-' + esc(pageId || 'x') + '"></div>'
      + '      <div class="bp-consent-body">'
      + '        <label for="fOptAdReceipt" class="bp-consent-title">' + esc(C.CONSENT.optional.adReceipt.title) + ' <span class="bp-state-tag">발송 비활성</span></label>'
      + '        <details class="bp-consent-more" data-bp-consent-more>'
      + '          ' + moreSum
      + '          <div class="bp-consent-more-body">'
      + '            <p class="bp-consent-desc">' + esc(C.CONSENT.optional.adReceipt.text) + '</p>'
      + '            <fieldset class="bp-ad-choices" disabled aria-label="광고성 정보 수신 상품과 채널 선택">'
      + '              <div class="bp-ad-row"><span class="bp-ad-row-k">상품</span><div class="bp-ad-row-v">' + productChecks + '</div></div>'
      + '              <div class="bp-ad-row"><span class="bp-ad-row-k">채널</span><div class="bp-ad-row-v">' + adChannelHTML('SMS', '문자') + adChannelHTML('KAKAO', '카카오톡') + '</div></div>'
      + '            </fieldset>'
      + '            <p class="bp-consent-desc bp-ad-note" id="bpAdNote-' + esc(pageId || 'x') + '">현재 광고성 정보 발송은 발송 요건(무료 수신거부 수단·발신자 표시·채널 정책) 확정 및 대표 별도 승인 전까지 <strong>비활성(차단)</strong>입니다. 문자·카카오톡 채널은 구조만 제공되며 지금은 선택·발송할 수 없습니다.</p>'
      + '          </div>'
      + '        </details>'
      + '      </div>'
      + '    </div>'
      + crossShareHTML
      + '  </div>'
      + '  <p class="bp-consent-meta">문서 버전 ' + esc(C.CONSENT.version) + ' (' + (C.CONSENT.approvalStatus === 'APPROVED' ? '시행일 ' + esc(C.CONSENT.effectiveAt || '') : '개발 검증용 초안 · 시행일 승인 후 확정') + ') · 상담 종료 후 90일 보관 · 마지막 회신 요청 후 30일 무응답 종결 · 마케팅 최대 2년</p>'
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

  /* ---------------------------------------------------------------
     고객 접수 ID·중복 접수 방지용 idempotencyKey (실패 후 재시도 동일 키 유지, 성공 reset 시 새 키)
     --------------------------------------------------------------- */
  function newKey(prefix) {
    return prefix + '_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 10);
  }
  function ensureIdempotencyKey(form) {
    if (!form || !form.getAttribute) return newKey('idem');
    var k = form.getAttribute('data-bp-idempotency-key');
    if (!k) { k = newKey('idem'); form.setAttribute('data-bp-idempotency-key', k); }
    return k;
  }

  function reset(form) {
    if (!form) return;
    if (form.removeAttribute) form.removeAttribute('data-bp-idempotency-key');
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

  /* 동의 원문 canonical text — server/consent_registry.json(documentIndex.canonicalText) 과 같은 단일 규칙.
     실제 화면 itemText(렌더된 문구)와 서버 원문 해시 대조가 어긋나지 나지 않도록, 이력에는 canonical text 해시를 기록한다. */
  function canonicalText(documentType) {
    var K = C.CONSENT, cs = K.optional.crossShare;
    function doc(title, parts) { return [title].concat(parts).join(' | '); }
    if (documentType === K.required.documentType) {
      return doc(K.required.title, ['목적: ' + K.required.purpose, '항목: ' + K.required.items, '보유·이용기간: ' + K.required.retention]);
    }
    if (documentType === K.optional.marketingPrivacy.documentType) {
      return doc(K.optional.marketingPrivacy.title, [K.optional.marketingPrivacy.text, '보유·이용기간: ' + K.optional.marketingPrivacy.retention]);
    }
    if (documentType === K.optional.adReceipt.documentType) {
      return doc(K.optional.adReceipt.title, [K.optional.adReceipt.text]);
    }
    if (documentType === cs.documentType) {
      var parts = [cs.text, '철회: ' + cs.withdraw.method + ' ' + cs.withdraw.effect];
      (cs.combinations || []).forEach(function (c) {
        parts.push(c.id + ': 대상 ' + c.toBusinessName + ' / 목적 ' + c.purpose + ' / 항목 ' + (c.items || []).join(', ') + ' / 보유기간 ' + c.retention);
      });
      return doc(cs.title, parts);
    }
    return '';
  }

  function makeEvent(form, code, documentType, purposeCode, decision, recipientId, state, pageId) {
    var now = new Date();
    var textHash = fnv1a(canonicalText(documentType));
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
    var cs = C.CONSENT.optional.crossShare;
    var now = new Date();
    var nowIso = now.toISOString();
    var events = [];
    if (st.requiredPrivacy) events.push(makeEvent(form, 'REQUIRED_PRIVACY', C.CONSENT.required.documentType, C.CONSENT.required.purposeCode, 'GRANTED', null, st, pageId));
    events.push(makeEvent(form, 'OPT_MARKETING_PRIVACY', C.CONSENT.optional.marketingPrivacy.documentType, C.CONSENT.optional.marketingPrivacy.purposeCode, st.marketingPrivacy ? 'GRANTED' : 'DENIED', null, st, pageId));
    events.push(makeEvent(form, 'OPT_AD_RECEIPT', C.CONSENT.optional.adReceipt.documentType, C.CONSENT.optional.adReceipt.purposeCode, st.adReceipt.granted ? 'GRANTED' : 'DENIED', null, st, pageId));
    var other = st.businessId === 'RENTAL' ? 'TELECOM' : (st.businessId === 'TELECOM' ? 'RENTAL' : null);
    var csGranted = !!st.crossShare;
    events.push(makeEvent(form, 'OPT_CROSS_SHARE', cs.documentType, cs.purposeCode, csGranted ? 'GRANTED' : 'DENIED', csGranted ? other : null, st, pageId));
    var crossState = {
      businessId: st.businessId || null,
      crossShare: csGranted,
      grantedAt: csGranted ? nowIso : null,
      consentVersion: C.CONSENT.version,
      evidenceRef: pageId || 'web',
      documentTextHash: fnv1a(canonicalText(cs.documentType)) ,
      pageId: pageId
    };
    var crossMatrix = getCrossShareStatuses(crossState, now, null);
    var idem = ensureIdempotencyKey(form);
    var extra = {
      businessId: st.businessId || null,
      businessName: biz ? biz.legalName : null,
      pageId: pageId,
      formVersion: 'V1.2',
      consentVersion: C.CONSENT.version,
      idempotencyKey: idem,
      requestId: 'req_' + idem,
      submittedAt: nowIso,
      consents: {
        requiredPrivacy: { granted: st.requiredPrivacy, documentType: C.CONSENT.required.documentType, version: C.CONSENT.version },
        marketingPrivacy: { granted: st.marketingPrivacy, documentType: C.CONSENT.optional.marketingPrivacy.documentType, version: C.CONSENT.version },
        adReceipt: { granted: false, sms: false, kakao: false, channelsEnabled: false, note: '광고 발송 차단 플래그(false) — 발송 요건 확정·대표 승인 전 수집·발송하지 않음' },
        crossShare: { granted: csGranted, documentType: cs.documentType, version: C.CONSENT.version, recipientId: csGranted ? other : null, transferAllowed: false, withdrawn: false, withdrawable: true, grantedAt: csGranted ? nowIso : null },
      },
      marketingOptIn: !!(st.marketingPrivacy && st.businessId),
      adReceipt: { products: [], channels: { SMS: false, KAKAO: false }, enabled: false },
      crossShare: csGranted,
      crossShareMatrix: crossMatrix,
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
  function isNonEmptyArray(x) { return Object.prototype.toString.call(x) === '[object Array]' && x.length > 0; }
  var HASH_RE = /^[0-9a-f]{8,}$/i;

  /* 동의 증빙 공통 검증(원문 해시·버전·접수 ID·증빙 참조·필수 동의 증빙) — 하나라도 누락 시 fail-closed */
  function evidenceGate(ev, Consent) {
    var e = ev || {};
    if (e.requiredPrivacyGranted !== true) return gate('REQUIRED_CONSENT_EVIDENCE_MISSING', '필수 상담 동의 증빙 누락');
    if (!e.intakeId) return gate('INTAKE_ID_MISSING', '고객 접수 ID 누락');
    if (!e.evidenceRef) return gate('EVIDENCE_REF_MISSING', '동의 증빙 참조 누락');
    if (!e.documentTextHash || !HASH_RE.test(String(e.documentTextHash))) return gate('CONSENT_TEXT_HASH_MISSING', '동의 원문 해시 누락');
    var v = e.consentVersion || e.documentVersion;
    if (!v) return gate('CONSENT_VERSION_MISSING', '동의 문구 버전 누락');
    if (v !== Consent.version) return gate('STALE_VERSION', '동의 문구 버전 불일치');
    if (e.consentVersion && e.documentVersion && e.consentVersion !== e.documentVersion) return gate('STALE_VERSION', '동의 문구 버전 불일치');
    return null;
  }

  function canSendAds(record, now, cfg) {
    var M = (cfg && cfg.MARKETING) || C.MARKETING;
    var Consent = (cfg && cfg.CONSENT) || C.CONSENT;
    var r = record || {};
    if (M.adSendEnabled !== true) return gate('ADS_DISABLED', '실제 광고 발송 비활성(대표 별도 승인 전)');
    var svc = C.getService(r.product);
    if (!svc || svc.public !== true || svc.marketing !== true) return gate('PRODUCT_NOT_ALLOWED', '공개·마케팅 허용 상품 아님');
    if (svc.businessId !== r.businessId) return gate('BUSINESS_PRODUCT_MISMATCH', '상품과 사업자 불일치');
    if (!r.senderBusinessId || r.senderBusinessId !== r.businessId) return gate('SENDER_MISMATCH', '발신 사업자 불일치');
    var ch = M.channels && M.channels[r.channel];
    if (!ch || ch.enabled !== true) return gate('CHANNEL_DISABLED', '채널 발송 요건 미확정·비활성');
    if (r.channel === 'SMS' && !ch.freeOptOut) return gate('FREE_OPT_OUT_NOT_READY', '무료 수신거부 수단(080 등) 미확정');
    if (ch.senderApproved !== true) return gate('SENDER_NOT_APPROVED', '발신자 승인 전');
    if (r.documentType !== 'PRIVACY_CONSENT_AD_RECEIPT' || r.decision !== 'GRANTED') return gate('NO_CONSENT', '광고 수신 동의 없음');
    if (r.withdrawnAt) return gate('WITHDRAWN', '수신 철회');
    /* P0 강화: 상품·채널 동의 목록이 비어 있거나([], null, undefined) 필수 동의 증빙이 누락되면 무조건 차단 */
    if (!isNonEmptyArray(r.products)) return gate('PRODUCT_CONSENT_LIST_MISSING', '동의한 상품 목록이 비어 있음([]·null·undefined) — 발송 차단');
    if (!isNonEmptyArray(r.channels)) return gate('CHANNEL_CONSENT_LIST_MISSING', '동의한 채널 목록이 비어 있음([]·null·undefined) — 발송 차단');
    var evG = evidenceGate(r, Consent); if (evG) return evG;
    if (Consent.approvalStatus !== 'APPROVED' || (cfg && cfg.META && cfg.META.approvalStatus !== 'APPROVED')) return gate('VERSION_NOT_APPROVED', '동의 문구 버전 미승인(초안)');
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
    if (r.products.indexOf(r.product) < 0) return gate('PRODUCT_NOT_CONSENTED', '동의한 상품 아님');
    if (r.channels.indexOf(r.channel) < 0) return gate('CHANNEL_NOT_CONSENTED', '동의한 채널 아님');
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

  /* ---------------------------------------------------------------
     교차마케팅 조합별 게이트 (코웨이↔통신 제3자 제공 / 통신↔휴대폰 등 상품 간 이용)
     --------------------------------------------------------------- */
  function findCombo(comboId, cfg) {
    var list = (cfg && cfg.CROSS_COMBINATIONS) || C.getCrossCombinations();
    for (var i = 0; i < list.length; i++) { if (list[i].id === comboId) return list[i]; }
    return null;
  }

  function canCrossShare(comboId, record, now, cfg) {
    var M = (cfg && cfg.MARKETING) || C.MARKETING;
    var Consent = (cfg && cfg.CONSENT) || C.CONSENT;
    var r = record || {};
    var combo = findCombo(comboId, cfg);
    if (!combo) return gate('UNKNOWN_COMBINATION', '알 수 없는 교차마케팅 조합');
    if (r.withdrawnAt) return gate('WITHDRAWN', '교차마케팅 동의 철회 — 즉시 차단');
    var toSvc = C.getService(combo.toProduct);
    if (!toSvc || toSvc.public !== true) return gate('TARGET_PRODUCT_BLOCKED', '대상 상품 판매·공개 승인 전 차단(휴대폰 등)');
    var fromSvc = C.getService(combo.fromProduct);
    if (!fromSvc || fromSvc.businessId !== combo.fromBusinessId) return gate('INVALID_COMBINATION', '조합 정의 오류');
    if (fromSvc.public !== true) return gate('SOURCE_PRODUCT_BLOCKED', '송신 상품이 공개·승인 전');
    if (combo.transferType === 'THIRD_PARTY_PROVISION') {
      if (M.crossShareEnabled !== true) return gate('CROSS_SHARE_DISABLED', '교차 사업자 공유 비활성(실제 처리관계 확인 전 차단)');
    } else {
      if (M.crossProductEnabled !== true) return gate('CROSS_PRODUCT_DISABLED', '동일 사업자 내 상품 간 교차마케팅 비활성');
    }
    if (r.documentType && r.documentType !== 'PRIVACY_CONSENT_CROSS_SHARE') return gate('NO_CROSS_SHARE_CONSENT', '교차마케팅 별도 동의 아님');
    if (r.decision !== 'GRANTED') return gate('NO_CROSS_SHARE_CONSENT', '교차마케팅 별도 동의 없음');
    if (combo.transferType === 'THIRD_PARTY_PROVISION') {
      if (r.recipientId !== combo.toBusinessId) return gate('RECIPIENT_MISMATCH', '수령 사업자 불일치');
      if (r.businessId && r.businessId !== combo.fromBusinessId) return gate('WRONG_SOURCE_BUSINESS', '송신 사업자 불일치');
    }
    if (combo.approved !== true) return gate('COMBINATION_NOT_APPROVED', '조합별 처리관계·계약 미승인(기본 차단)');
    if ((M.approvedCombinations || []).indexOf(combo.id) < 0) return gate('COMBINATION_NOT_APPROVED', '조합별 처리관계·계약 미승인');
    if (Consent.approvalStatus !== 'APPROVED' || (cfg && cfg.META && cfg.META.approvalStatus !== 'APPROVED')) return gate('VERSION_NOT_APPROVED', '동의 문구 버전 미승인(초안)');
    var evG = evidenceGate(r, Consent); if (evG) return evG;
    var granted = Date.parse(r.grantedAt || '');
    if (!isFinite(granted)) return gate('NO_GRANT_TIME', '유효한 동의 시각 없음');
    var t = nowMs(now);
    if (t < granted) return gate('INVALID_TIME', '동의 시각 이전');
    if (t >= addYearsKST(new Date(granted), M.marketingMaxYears || 2).getTime()) return gate('CONSENT_EXPIRED', '교차마케팅 동의 최대 2년 만료');
    return { allowed: true, code: 'OK', reason: '' };
  }

  /* 조합별 동의 상태표: 조합마다 applicable/consentGiven/status/allowed 를 분리 산출 */
  function getCrossShareStatuses(state, now, cfg) {
    var st = state || {};
    var combos = (cfg && cfg.CROSS_COMBINATIONS) || C.getCrossCombinations();
    var Consent = (cfg && cfg.CONSENT) || C.CONSENT;
    return combos.map(function (combo) {
      var applicable = !st.businessId || st.businessId === combo.fromBusinessId;
      var base = {
        comboId: combo.id, transferType: combo.transferType,
        fromBusinessId: combo.fromBusinessId, toBusinessId: combo.toBusinessId,
        fromProduct: combo.fromProduct, toProduct: combo.toProduct,
        applicable: applicable, consentGiven: false, withdrawn: !!st.withdrawnAt
      };
      if (!applicable) { base.status = 'NOT_APPLICABLE'; base.allowed = false; return base; }
      var granted = st.crossShare === true;
      var decision = st.withdrawnAt ? 'WITHDRAWN' : (granted ? 'GRANTED' : 'DENIED');
      var rec = {
        businessId: combo.fromBusinessId, recipientId: combo.toBusinessId,
        product: combo.fromProduct, targetProduct: combo.toProduct,
        documentType: 'PRIVACY_CONSENT_CROSS_SHARE', decision: decision,
        grantedAt: st.grantedAt || null, withdrawnAt: st.withdrawnAt || null,
        consentVersion: st.consentVersion || Consent.version, documentVersion: st.consentVersion || Consent.version,
        evidenceRef: st.evidenceRef || st.pageId || 'web',
        documentTextHash: st.documentTextHash || '00000000',
        intakeId: st.intakeId || 'PENDING', requiredPrivacyGranted: st.requiredPrivacyGranted !== false
      };
      var res = canCrossShare(combo.id, rec, now, cfg);
      base.consentGiven = granted && !st.withdrawnAt;
      base.status = res.code; base.allowed = res.allowed;
      return base;
    });
  }

  /* ---------------------------------------------------------------
     휴대폰 판매·접수·API 차단 게이트 (P1-8): noindex/robots 외에 판매·접수 자체를 차단
     --------------------------------------------------------------- */
  function guardMobileSales(payload) {
    var p = payload || {};
    var mobile = C.getService('MOBILE');
    var page = p.pageId ? C.getPage(p.pageId) : null;
    var isMobilePage = !!(page && (page.serviceTypes || []).indexOf('MOBILE') >= 0);
    var wantsMobile = /휴대폰|알뜰폰/.test(String(p.interest || '')) || p.product === 'MOBILE' || p.serviceCode === 'MOBILE';
    if (isMobilePage || wantsMobile) {
      if (!(mobile && mobile.public === true && mobile.intake === true && mobile.marketing === true)) {
        return { ok: false, code: 'MOBILE_SALES_DISABLED', message: '휴대폰 판매·접수·공개는 사전승낙서 발급 및 재개 승인 전까지 차단됩니다.' };
      }
    }
    return null;
  }

  /* ---------------------------------------------------------------
     광고 발송 통합 검증 (P0-4): 마케팅 동의 + 광고 수신동의 + 상품 + 채널 + 발신 사업자
     + 필요한 교차 제공 동의를 전부 함께 검증 — 하나라도 빠지면 차단
     --------------------------------------------------------------- */
  function canSendMarketingMessage(request, now, cfg) {
    var M = (cfg && cfg.MARKETING) || C.MARKETING;
    var Consent = (cfg && cfg.CONSENT) || C.CONSENT;
    var r = request || {};
    if (M.adSendEnabled !== true) return gate('ADS_DISABLED', '실제 광고 발송 비활성(대표 별도 승인 전)');
    var svc = C.getService(r.product);
    if (!svc || svc.public !== true || svc.marketing !== true) return gate('PRODUCT_NOT_ALLOWED', '공개·마케팅 허용 상품 아님');
    if (svc.businessId !== r.businessId) return gate('BUSINESS_PRODUCT_MISMATCH', '상품과 사업자 불일치');
    if (!r.senderBusinessId || r.senderBusinessId !== r.businessId) return gate('SENDER_MISMATCH', '발신 사업자 불일치');
    var ch = M.channels && M.channels[r.channel];
    if (!ch || ch.enabled !== true) return gate('CHANNEL_DISABLED', '채널 발송 요건 미확정·비활성');
    if (r.channel === 'SMS' && !ch.freeOptOut) return gate('FREE_OPT_OUT_NOT_READY', '무료 수신거부 수단(080 등) 미확정');
    if (ch.senderApproved !== true) return gate('SENDER_NOT_APPROVED', '발신자 승인 전');
    if (Consent.approvalStatus !== 'APPROVED' || (cfg && cfg.META && cfg.META.approvalStatus !== 'APPROVED')) return gate('VERSION_NOT_APPROVED', '동의 문구 버전 미승인(초안)');
    if (r.isSubcontractedData === true) return gate('SUBCONTRACTED_DATA', '수탁 목적 데이터는 자체 광고에 사용 불가');
    if (r.existingCustomer === true && r.proofVerified !== true) return gate('EXISTING_CUSTOMER_UNVERIFIED', '기존 고객 동의 이력 미입증');
    var t = nowMs(now);

    /* 1) 마케팅 목적 개인정보 처리 동의 (선택 1) */
    var mk = r.marketingConsent || {};
    if (mk.documentType !== 'PRIVACY_CONSENT_MARKETING' || mk.decision !== 'GRANTED') return gate('MARKETING_CONSENT_MISSING', '마케팅용 개인정보 처리 동의 없음');
    if (mk.withdrawnAt) return gate('MARKETING_WITHDRAWN', '마케팅 개인정보 동의 철회');
    var mkEv = evidenceGate(mk, Consent); if (mkEv) return mkEv;
    var mkG = Date.parse(mk.grantedAt || '');
    if (!isFinite(mkG)) return gate('NO_GRANT_TIME', '마케팅 동의 시각 없음');
    if (t < mkG) return gate('INVALID_TIME', '마케팅 동의 시각 이전');
    if (t >= addYearsKST(new Date(mkG), M.marketingMaxYears || 2).getTime()) return gate('CONSENT_EXPIRED', '마케팅 동의 최대 2년 만료');
    if (mk.reconfirmDueAt) { var mkRc = Date.parse(mk.reconfirmDueAt); if (isFinite(mkRc) && t >= mkRc) return gate('RECONFIRM_DUE', '2년 수신동의 확인 기한 도과'); }

    /* 2) 광고성 정보 수신 동의 (선택 2) — 상품·채널 목록이 비어 있으면 무조건 차단 */
    var ad = r.adReceiptConsent || {};
    if (ad.documentType !== 'PRIVACY_CONSENT_AD_RECEIPT' || ad.decision !== 'GRANTED') return gate('AD_RECEIPT_CONSENT_MISSING', '광고성 정보 수신 동의 없음');
    if (ad.withdrawnAt) return gate('AD_RECEIPT_WITHDRAWN', '광고 수신 동의 철회');
    var adEv = evidenceGate(ad, Consent); if (adEv) return adEv;
    if (!isNonEmptyArray(ad.products)) return gate('PRODUCT_CONSENT_LIST_MISSING', '동의한 상품 목록이 비어 있음 — 발송 차단');
    if (!isNonEmptyArray(ad.channels)) return gate('CHANNEL_CONSENT_LIST_MISSING', '동의한 채널 목록이 비어 있음 — 발송 차단');
    if (ad.products.indexOf(r.product) < 0) return gate('PRODUCT_NOT_CONSENTED', '해당 상품 수신 동의 없음');
    if (ad.channels.indexOf(r.channel) < 0) return gate('CHANNEL_NOT_CONSENTED', '해당 채널 수신 동의 없음');
    var adG = Date.parse(ad.grantedAt || '');
    if (!isFinite(adG)) return gate('NO_GRANT_TIME', '광고 수신 동의 시각 없음');
    if (t < adG) return gate('INVALID_TIME', '광고 수신 동의 시각 이전');
    if (t >= addYearsKST(new Date(adG), M.marketingMaxYears || 2).getTime()) return gate('CONSENT_EXPIRED', '광고 수신 동의 최대 2년 만료');
    if (ad.reconfirmDueAt) { var adRc = Date.parse(ad.reconfirmDueAt); if (isFinite(adRc) && t >= adRc) return gate('RECONFIRM_DUE', '2년 수신동의 확인 기한 도과'); }

    /* 3) 다른 사업자로부터 교차 제공된 데이터라면 해당 조합의 교차마케팅 동의까지 함께 검증 */
    if (r.sourceBusinessId && r.sourceBusinessId !== r.businessId) {
      var comboId = r.sourceBusinessId + '>' + r.businessId;
      var csRes = canCrossShare(comboId, r.crossShareConsent || {}, now, cfg);
      if (!csRes.allowed) return gate(csRes.code === 'OK' ? 'CROSS_SHARE_CONSENT_REQUIRED' : csRes.code, '교차 제공 동의 검증 실패: ' + csRes.reason);
    } else if (r.crossSharedConsentRequired === true && !r.crossShareConsent) {
      return gate('CROSS_SHARE_CONSENT_REQUIRED', '교차 제공 동의 필요');
    }
    var hr = kstHour(t);
    if (hr >= M.quietHours.startHour || hr < M.quietHours.endHour) return gate('QUIET_HOURS', '21시~08시 발송 차단(내부 기준)');
    return { allowed: true, code: 'OK', reason: '' };
  }

  function validatePayload(payload, now, cfg) {
    var p = payload || {};
    /* 휴대폰 판매·접수·API 게이트(P1-8): 휴대폰 페이지·휴대폰 상품은 페이지/항목 검증보다 먼저 차단 */
    var mg = guardMobileSales(p);
    if (mg) return mg;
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
    normalized.crossShareMatrix = getCrossShareStatuses({
      businessId: p.businessId, crossShare: !!(cross && cross.granted),
      grantedAt: (cross && cross.grantedAt) || null, pageId: p.pageId
    }, now, cfg);
    normalized._gate = { transferAllowed: false, adSendAllowed: false, mobileSalesAllowed: false };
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
    canCrossShare: canCrossShare,
    getCrossShareStatuses: getCrossShareStatuses,
    guardMobileSales: guardMobileSales,
    canSendMarketingMessage: canSendMarketingMessage,
    validatePayload: validatePayload,
    /* 시간 도우미 (테스트·설명용) */
    _util: { fnv1a: fnv1a, canonicalText: canonicalText, kstIso: kstIso, addDays: addDays, addYearsKST: addYearsKST, kstHour: kstHour, itemText: itemText }
  };
});
