/* =====================================================================
   B픽몰 공용 유입·클릭 추적 (BPICK-ANALYTICS · GA4 G-WNQ7LRX363)
   · 루트(/)의 인라인 추적 스크립트와 같은 규칙: ?src= · utm_* 를 sessionStorage 에 보관,
     page_view 1회 · 버튼·링크 클릭을 구글 시트 'B픽몰_유입_로그'와 GA4(click_link)로 전송한다.
   · 개인식별 정보(IP·이름·전화번호)는 보내지 않는다.
   · 같은 세션 키(bpick_card_attr_v1)를 써서 루트 → /coway/ 이동 시 유입경로가 유지된다.
   · 중복 실행 방지: 한 페이지에서 한 번만 동작하고, 루트 인라인 스크립트가 이미 실행된
     페이지(__BPICK_ANALYTICS_ACTIVE__)에서는 아무것도 하지 않는다(page_view 중복 0).
   ===================================================================== */
(function () {
  'use strict';
  if (window.__BPICK_ANALYTICS_LOADED__ || window.__BPICK_ANALYTICS_ACTIVE__) return;
  window.__BPICK_ANALYTICS_LOADED__ = true;

  var GA4_ID = 'G-WNQ7LRX363';
  var CARD_LOG_ENDPOINT = 'https://script.google.com/macros/s/AKfycbx8dNgNAoLNb1UVQ5YuyaMN55w-HXI5G-WYbpquWzVcAvQ6O8GL5TRlmHShit_Xzs_3/exec';

  /* ---- 1. 유입경로(?src= · utm_*) 보관 ---- */
  var ATTR_KEY = 'bpick_card_attr_v1';
  var attr = { src: '', us: '', um: '', uc: '' };
  function getParam(k) {
    var m = new RegExp('[?&]' + k + '=([^&#]*)').exec(window.location.search);
    if (!m) return '';
    try { return decodeURIComponent(m[1].replace(/\+/g, ' ')).trim(); } catch (e) { return ''; }
  }
  try {
    var saved = JSON.parse(window.sessionStorage.getItem(ATTR_KEY) || 'null');
    if (saved && typeof saved === 'object') {
      attr.src = String(saved.src || ''); attr.us = String(saved.us || '');
      attr.um = String(saved.um || ''); attr.uc = String(saved.uc || '');
    }
  } catch (e) {}
  var fresh = false;
  var pSrc = getParam('src'), pUs = getParam('utm_source'), pUm = getParam('utm_medium'), pUc = getParam('utm_campaign');
  if (pSrc) { attr.src = pSrc; fresh = true; }
  if (pUs) { attr.us = pUs; fresh = true; }
  if (pUm) { attr.um = pUm; fresh = true; }
  if (pUc) { attr.uc = pUc; fresh = true; }
  if (fresh) { try { window.sessionStorage.setItem(ATTR_KEY, JSON.stringify(attr)); } catch (e) {} }
  if (!attr.src && attr.us) attr.src = attr.us;

  /* ---- 2. 기기 · 화면크기 ---- */
  function device() {
    var ua = navigator.userAgent || '';
    if (/iPad|Tablet/i.test(ua)) return 'tablet';
    if (/Mobile|Android|iPhone|iPod/i.test(ua)) return 'mobile';
    return 'pc';
  }
  function screenSize() {
    var w = (window.screen && window.screen.width) ? window.screen.width : window.innerWidth;
    var h = (window.screen && window.screen.height) ? window.screen.height : window.innerHeight;
    return w + 'x' + h;
  }

  /* ---- 3. 전송 : sendBeacon → fetch(keepalive, no-cors) → Image GET ---- */
  function toQuery(d) {
    var out = [];
    for (var k in d) {
      if (d[k] !== '' && d[k] !== null && d[k] !== undefined) out.push(encodeURIComponent(k) + '=' + encodeURIComponent(d[k]));
    }
    return out.join('&');
  }
  function send(d) {
    var body = JSON.stringify(d);
    try {
      if (navigator.sendBeacon) {
        var blob = new Blob([body], { type: 'text/plain;charset=UTF-8' });
        if (navigator.sendBeacon(CARD_LOG_ENDPOINT, blob)) return;
      }
    } catch (e) {}
    try {
      if (window.fetch) {
        window.fetch(CARD_LOG_ENDPOINT, {
          method: 'POST', mode: 'no-cors', keepalive: true,
          headers: { 'Content-Type': 'text/plain;charset=UTF-8' }, body: body
        });
        return;
      }
    } catch (e2) {}
    try {
      var img = new Image();
      img.src = CARD_LOG_ENDPOINT + '?' + toQuery(d);
    } catch (e3) {}
  }
  function payload(ev, extra) {
    var d = { ev: ev, src: attr.src, us: attr.us, um: attr.um, uc: attr.uc,
              ref: document.referrer || '', dev: device(), scr: screenSize(), path: window.location.pathname };
    if (extra) { for (var k in extra) d[k] = extra[k]; }
    return d;
  }

  /* ---- 4. GA4 ---- */
  function loadGA() {
    if (!GA4_ID) return;
    var s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(GA4_ID);
    document.head.appendChild(s);
    window.dataLayer = window.dataLayer || [];
    window.gtag = window.gtag || function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    window.gtag('config', GA4_ID, { send_page_view: false });
    window.gtag('event', 'page_view', { page_path: window.location.pathname, src_code: attr.src || '(direct)' });
  }
  function gaClick(label, url) {
    if (!GA4_ID || typeof window.gtag !== 'function') return;
    window.gtag('event', 'click_link', { link_label: label, link_url: url || '', src_code: attr.src || '(direct)' });
  }

  /* ---- 5. 페이지 진입(page_view) 1회 ---- */
  send(payload('page_view'));
  loadGA();

  /* ---- 6. 버튼·링크 클릭 기록 (상담 링크 포함) ---- */
  document.addEventListener('click', function (ev) {
    var el = ev.target && ev.target.closest ? ev.target.closest('a[href], button[data-track], [data-track]') : null;
    if (!el) return;
    var label = el.getAttribute('data-track') || el.getAttribute('aria-label') || (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
    var url = el.tagName === 'A' ? el.href : '';
    send(payload('click', { label: label, url: url }));
    gaClick(label, url);
  }, true);
})();
