/* =====================================================================
   B픽 PLATFORM 공통 운영 표준 V1.2 — 공통 푸터 3종 단일 모듈
   INTEGRATED(PC 2열·모바일 세로) / RENTAL(코웨이 B픽 대리점만) / TELECOM(다쏜다 B픽통신점만)
   · 디자인: Pretendard · 딥네이비 #0B1B33 · 강조 #FFC400 · 흰색 고객센터 번호 · 화이트 상담 CTA 영역
   · 문구·번호·주소·신고번호·호스팅 제공자는 전부 BPickConfig 한 곳에서 가져온다.
   · build_platform.py 가 이 모듈로 정적 HTML을 생성해 각 페이지에 삽입하므로
     스크립트/쿠키 실패 시에도 법정 정보가 정적 HTML에 남는다.
   ===================================================================== */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./bpick-config.js'));
  else root.BPickFooter = factory(root.BPickConfig);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (C) {
  'use strict';

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function telHref(phone) { return 'tel:' + String(phone || '').replace(/[^0-9+]/g, ''); }

  function ctaHTML(bizList) {
    var buttons = bizList.map(function (b) {
      return ''
        + '<a class="bp-cta-btn bp-cta-kakao" href="' + esc(b.kakaoUrl) + '" target="_blank" rel="noopener noreferrer">'
        + esc(b.legalName) + ' 카카오톡 상담</a>'
        + '<a class="bp-cta-btn bp-cta-tel" href="' + esc(telHref(b.phone)) + '">'
        + '<span class="bp-cta-tel-k">' + esc(b.legalName) + ' 전화 상담</span>'
        + '<strong>' + esc(b.phone) + '</strong></a>';
    }).join('');
    return ''
      + '<div class="bp-footer-cta" data-bp-footer-cta>'
      + '  <div class="bp-footer-cta-in">'
      + '    <div class="bp-cta-copy">'
      + '      <p class="bp-cta-title">상담 · 문의</p>'
      + '      <p class="bp-cta-sub">' + esc(C.COMMON.supportHours) + ' · ' + esc(C.COMMON.onlineIntakeHours) + '</p>'
      + '      <p class="bp-cta-sub">' + esc(C.COMMON.weekendReplyPolicy) + '</p>'
      + '    </div>'
      + '    <div class="bp-cta-actions">' + buttons + '</div>'
      + '  </div>'
      + '</div>';
  }

  function bizHTML(b, base) {
    var rows = [];
    rows.push('<div class="bp-biz-row"><dt>대표자</dt><dd>' + esc(b.repName) + '</dd></div>');
    rows.push('<div class="bp-biz-row"><dt>사업자등록번호</dt><dd>' + esc(b.registrationNo) + '</dd></div>');
    rows.push('<div class="bp-biz-row"><dt>통신판매업 신고번호</dt><dd>' + esc(b.mailOrderNo) + '</dd></div>');
    if (b.medicalDeviceNo) rows.push('<div class="bp-biz-row"><dt>의료기기 판매업 신고번호</dt><dd>' + esc(b.medicalDeviceNo) + '</dd></div>');
    rows.push('<div class="bp-biz-row"><dt>사업장 소재지</dt><dd>' + esc(b.fullAddress) + '</dd></div>');
    rows.push('<div class="bp-biz-row"><dt>민원처리 주소</dt><dd>' + (b.complaintAddress ? esc(b.complaintAddress) : '확인 필요 <span class="bp-unverified">(등록증상 주소와 동일 여부 확인 전 미확정)</span>') + '</dd></div>');
    var verify = b.businessVerifyUrl
      ? '<a class="bp-biz-link" href="' + esc(b.businessVerifyUrl) + '" target="_blank" rel="noopener noreferrer">사업자정보확인 (공정위)</a>'
      : '<a class="bp-biz-link" href="' + esc(base) + 'policy/business-info.html#' + esc(b.businessInfoAnchor) + '">사업자정보확인</a>';
    return ''
      + '<section class="bp-biz" data-business="' + esc(b.businessId) + '" aria-label="' + esc(b.legalName) + ' 사업자 정보">'
      + '  <h2 class="bp-biz-name">' + esc(b.legalName) + '</h2>'
      + '  <a class="bp-biz-tel" href="' + esc(telHref(b.phone)) + '"><span class="bp-biz-tel-k">고객센터</span><strong>' + esc(b.phone) + '</strong></a>'
      + '  <dl class="bp-biz-info">' + rows.join('') + '</dl>'
      + '  <div class="bp-biz-links">'
      + '    <a class="bp-biz-link bp-biz-kakao" href="' + esc(b.kakaoUrl) + '" target="_blank" rel="noopener noreferrer">카카오톡 상담</a>'
      + '    ' + verify
      + '  </div>'
      + '</section>';
  }

  function foldSummaryHTML(bizList) {
    var names = bizList.map(function (b) { return b.legalName; }).join(' · ');
    return ''
      + '<summary class="bp-footer-fold-sum" data-bp-footer-fold-summary>'
      + '  <span class="bp-footer-fold-names">' + esc(names) + '</span>'
      + '  <span class="bp-footer-fold-act">사업자 정보 보기<span class="bp-footer-fold-caret" aria-hidden="true"></span></span>'
      + '</summary>';
  }

  function renderHTML(type, opts) {
    opts = opts || {};
    var base = opts.base || '';
    var bizList = C.getFooterBusinesses(type);
    if (!bizList.length) return '';
    var links = C.policyLinks(base).map(function (l) {
      return '<a href="' + esc(l.href) + '"' + (l.emphasize ? ' class="bp-nav-em"' : '') + '>' + esc(l.label) + '</a>';
    }).join('');
    var year = opts.year || 2026;
    var pageAttr = opts.pageId ? ' data-page-id="' + esc(opts.pageId) + '"' : '';
    /* collapsible: 루트 명함 하단처럼 사업자 정보 2블록이 길게 느껴지는 화면에서 기본 접힘(details/summary)으로 표시 */
    var fold = opts.collapsible === true;
    var foldAttr = fold ? ' data-bpick-fold="1"' : '';
    var bizGrid = '<div class="bp-footer-biz-grid bp-count-' + bizList.length + '">' + bizList.map(function (b) { return bizHTML(b, base); }).join('') + '</div>';
    var common = ''
      + '      <div class="bp-footer-common">'
      + '        <p class="bp-common-line"><span class="bp-common-k">공통 이메일</span> <a href="mailto:' + esc(C.COMMON.commonEmail) + '">' + esc(C.COMMON.commonEmail) + '</a>'
      + '          <span class="bp-common-sep" aria-hidden="true">·</span> <span class="bp-common-k">개인정보 보호책임자</span> ' + esc(C.COMMON.privacyOfficer) + ' <span class="bp-common-apply">(각 사업자에 적용)</span></p>'
      + '        <p class="bp-common-line">' + esc(C.COMMON.supportHours) + ' · ' + esc(C.COMMON.onlineIntakeHours) + ' · ' + esc(C.COMMON.weekendReplyPolicy) + '</p>'
      + '        <p class="bp-common-line"><span class="bp-common-k">호스팅서비스 제공자</span> ' + esc(C.hostingProviderText()) + '</p>'
      + '        <p class="bp-copy">' + esc(C.copyright(year)) + '</p>'
      + '      </div>';
    var footerBody = fold
      ? '      <details class="bp-footer-fold" data-bp-footer-fold>\n        ' + foldSummaryHTML(bizList) + '\n        <div class="bp-footer-fold-body">\n          ' + bizGrid + '\n' + common + '\n        </div>\n      </details>'
      : '      ' + bizGrid + '\n' + common;
    return ''
      + '<footer class="bp-footer" data-bpick-footer="' + esc(type) + '"' + pageAttr + foldAttr + ' role="contentinfo">'
      + (opts.cta === false ? '' : ctaHTML(bizList))
      + '  <div class="bp-footer-main">'
      + '    <div class="bp-footer-in">'
      + '      <nav class="bp-footer-nav" aria-label="정책 및 고객지원">' + links + '</nav>\n'
      + footerBody + '\n'
      + '    </div>'
      + '  </div>'
      + '</footer>';
  }

  /* 동적 마운트: [data-bpick-footer] 가 비어 있을 때만 렌더 (정적 삽입본이 있으면 그대로 둔다) */
  function mount(rootEl) {
    if (typeof document === 'undefined') return 0;
    var nodes = (rootEl || document).querySelectorAll('[data-bpick-footer]');
    var n = 0;
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (el.getAttribute('data-bpick-mounted') === '1') continue;
      if (el.children && el.children.length > 0) { el.setAttribute('data-bpick-mounted', '1'); continue; }
      var type = el.getAttribute('data-bpick-footer');
      var base = el.getAttribute('data-base') || '';
      var pageId = el.getAttribute('data-page-id') || '';
      var collapsible = el.getAttribute('data-bpick-fold') === '1';
      var wrap = document.createElement('div');
      wrap.innerHTML = renderHTML(type, { base: base, pageId: pageId, collapsible: collapsible });
      if (wrap.firstChild) { el.parentNode.replaceChild(wrap.firstChild, el); n++; }
    }
    return n;
  }

  return { renderHTML: renderHTML, mount: mount, esc: esc, telHref: telHref };
});
