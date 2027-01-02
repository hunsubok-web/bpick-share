/* B픽 휴대폰 기종별 조건 가이드 — 탭 전환 · 부가서비스 선택 계산 · 인덱스 필터
   외부 라이브러리 없음. 콘솔 오류 0건 목표로 모든 조회에 null 방어를 둔다. */
(function () {
  'use strict';

  function won(n) {
    var v = Math.round(Number(n) || 0);
    return v.toLocaleString('en-US');
  }

  function parseData(panel) {
    var el = panel.querySelector('.panel-data');
    if (!el) return null;
    try {
      return JSON.parse(el.textContent);
    } catch (e) {
      return null;
    }
  }

  function offOf(panel) {
    var off = 0;
    var cbs = panel.querySelectorAll('.buga-cb');
    for (var i = 0; i < cbs.length; i++) {
      if (!cbs[i].checked) off += Number(cbs[i].getAttribute('data-ded') || 0);
    }
    return off;
  }

  function stateAt(d, off) {
    if (!d.hasCash) return { F: Number(d.F || 0) + off, cash: false };
    var m = d.offMap || {};
    var r = m[String(off)];
    if (!r) {
      var bk = -1;
      var bv = null;
      for (var k in m) {
        if (Object.prototype.hasOwnProperty.call(m, k)) {
          var kn = Number(k);
          if (kn <= off && kn > bk) {
            bk = kn;
            bv = m[k];
          }
        }
      }
      r = bv || [0, 1];
    }
    return { F: Number(r[0] || 0), cash: Number(r[1] || 0) > 0 };
  }

  function bugaOnStats(panel) {
    var n = 0;
    var total = 0;
    var m24 = 0;
    var cbs = panel.querySelectorAll('.buga-cb');
    for (var i = 0; i < cbs.length; i++) {
      var cb = cbs[i];
      if (!cb.checked) continue;
      n += 1;
      total += Number(cb.getAttribute('data-total') || 0);
      if (cb.getAttribute('data-price-known') === '1') {
        var p = Number(cb.getAttribute('data-price') || 0);
        var m = Number(cb.getAttribute('data-months') || 0);
        if (m > 0) m24 += p * Math.min(m, 24);
      }
    }
    return { n: n, totalCount: cbs.length, total: total, m24: m24 };
  }

  function priceHtml(F, cash) {
    if (F <= 0 && cash) return '<b>0원</b> <span class="ph-plus">+@</span>';
    return '<b>' + won(F) + '</b><small>원</small>';
  }

  function plainPriceHtml(F, cash) {
    if (F <= 0 && cash) return '0원 <span class="plus">+@</span>';
    return won(F) + '원';
  }

  function setText(panel, sel, text) {
    var el = panel.querySelector(sel);
    if (el) el.textContent = text;
  }

  function refreshCompare(panel, threshold) {
    var rows = panel.querySelectorAll('[data-cmp-kind]');
    var numeric = [];
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (r.getAttribute('data-cmp-kind') === 'na') continue;
      numeric.push({
        el: r,
        total: Number(r.getAttribute('data-total') || 0),
        name: r.getAttribute('data-cmp-name') || '',
        particle: r.getAttribute('data-cmp-particle') || '',
      });
    }
    if (!numeric.length) return;
    var max = 0;
    var min = Infinity;
    for (var a = 0; a < numeric.length; a++) {
      if (numeric[a].total > max) max = numeric[a].total;
      if (numeric[a].total < min) min = numeric[a].total;
    }
    var winners = [];
    for (var b = 0; b < numeric.length; b++) {
      if (numeric[b].total === min) winners.push(numeric[b]);
    }
    var thr = Number(threshold || 0);
    var highlight = false;
    var margin = null;
    if (winners.length === 1) {
      var w0 = winners[0];
      var rest = [];
      for (var q = 0; q < numeric.length; q++) {
        if (numeric[q] !== w0) rest.push(numeric[q].total);
      }
      if (rest.length) {
        margin = Math.min.apply(null, rest) - w0.total;
        highlight = margin >= thr;
      } else {
        highlight = true;
      }
    }
    for (var c = 0; c < numeric.length; c++) {
      var x = numeric[c];
      var fill = x.el.querySelector('[data-cmp-fill]');
      if (fill) fill.style.width = Math.max(8, Math.round(x.total / (max || 1) * 100)) + '%';
      var isBest = highlight && x.total === min;
      if (isBest) x.el.classList.add('is-best');
      else x.el.classList.remove('is-best');
      var best = x.el.querySelector('.cmp-best');
      if (best) best.hidden = !isBest;
    }
    var concl = panel.querySelector('[data-cmp-concl]');
    if (concl) {
      var txt = '';
      var soft = true;
      if (winners.length > 1) {
        txt = '24개월 총비용이 같은 조건이 있어요.';
      } else if (winners.length === 1) {
        var w = winners[0];
        if (highlight) {
          txt = w.name + w.particle + ' 24개월 총비용 기준 가장 저렴해요.';
          if (margin !== null) txt += ' 다음 조건보다 ' + won(margin) + '원 적어요.';
          soft = false;
        } else {
          txt = w.name + w.particle + ' ' + won(margin) + '원 낮아요. 차이가 ' + won(thr) + '원 이내라 조건을 함께 비교해 보세요.';
        }
      }
      concl.textContent = txt;
      if (soft) concl.classList.add('is-soft');
      else concl.classList.remove('is-soft');
    }
  }

  function modeTotalSub(d, F, m24) {
    var sel = d.mode === '선택약정';
    var txt = '최종 구매가 ' + won(F) + '원 + ' + (sel ? '요금제(25% 할인) 6개월 ' : '요금제 6개월 ') + won(d.planFirst6) + '원 + ';
    if (d.planHasChange) {
      var cname = d.changePlanName || '';
      var nm = '';
      if (cname) nm = '(' + cname + (sel ? ', 25% 할인' : '') + ')';
      else if (sel) nm = '(25% 할인)';
      txt += '하향선' + nm + ' 18개월 ' + won(d.planRest18) + '원';
    } else {
      txt += (sel ? '요금제(25% 할인) 18개월 ' : '요금제 18개월 ') + won(d.planRest18) + '원 (하향선 정보 없음 — 24개월 유지 기준)';
    }
    txt += ' + 부가서비스 ' + won(m24) + '원';
    return txt;
  }

  function recompute(panel) {
    var d = parseData(panel);
    if (!d) return;
    var off = offOf(panel);
    var st = stateAt(d, off);
    var F = st.F;
    var cash = st.cash;
    var l0 = d.mode === '선택약정' ? Number(d.P || 0) : Math.max(0, Number(d.P || 0) - Number(d.S || 0));
    var A = d.hasCash ? Math.max(0, l0 - F) : Number(d.A || 0);
    var stats = bugaOnStats(panel);

    var wrap = panel.querySelector('[data-f="final-wrap"]');
    if (wrap) wrap.innerHTML = priceHtml(F, cash);

    var day = panel.querySelector('[data-f="per-day"]');
    if (day) day.textContent = '하루 약 ' + won(Math.round(F / 720)) + '원';

    var sup = panel.querySelector('[data-f="bpick-support"]');
    if (sup) {
      sup.innerHTML = A > 0
        ? ('−<b>' + won(A) + '원</b>' + (cash ? ' <span class="hint-inline">· 기계값 전액 지원 +@</span>' : ''))
        : '0원';
    }

    var offRow = panel.querySelector('[data-f="off-row"]');
    if (offRow) offRow.hidden = !(off > 0);
    setText(panel, '[data-f="off-amount"]', won(off) + '원');

    var fb = panel.querySelector('[data-f="final-break"]');
    if (fb) fb.innerHTML = plainPriceHtml(F, cash);

    setText(panel, '[data-f="discount-total"]', won(Math.max(0, Number(d.P || 0) - F)) + '원');
    var dc = panel.querySelector('[data-f="discount-cash"]');
    if (dc) dc.hidden = !cash;
    var cn = panel.querySelector('[data-f="cash-note"]');
    if (cn) cn.hidden = !cash;
    var ch = panel.querySelector('[data-f="cash-hint"]');
    if (ch) ch.hidden = !cash;

    setText(panel, '[data-f="buga-total"]', won(stats.total) + '원');

    var sl = panel.querySelector('[data-f="state-line"]');
    if (sl) {
      var joinTxt = stats.n
        ? ('부가서비스 ' + stats.n + '/' + stats.totalCount + '개 가입')
        : '부가서비스 전체 미가입';
      var extra = off > 0
        ? (cash ? ' (부가서비스 미가입 시 +@ 혜택 조정)' : ' (미가입 추가금 +' + won(off) + '원 포함)')
        : '';
      sl.innerHTML = '현재 선택: ' + joinTxt + ' · 기기값 <b>' + (F <= 0 && cash ? '0원 +@' : won(F) + '원') + '</b>' + extra;
    }

    var row = panel.querySelector('[data-cmp-kind="mode"][data-cmp-mode="' + d.key + '"]');
    if (row) {
      var total = F + Number(d.planFirst6 || 0) + Number(d.planRest18 || 0) + stats.m24;
      row.setAttribute('data-total', String(total));
      var amt = row.querySelector('.cmp-amt');
      if (amt) {
        amt.innerHTML = '<b>' + won(total) + '</b>원' + ((F <= 0 && cash) ? ' <span class="cmp-plus">+@</span>' : '');
      }
      var sub = row.querySelector('[data-cmp-sub]');
      if (sub) sub.textContent = modeTotalSub(d, F, stats.m24);
    }
    refreshCompare(panel, d.bestMarginThreshold);
  }

  function initTabs() {
    var bars = document.querySelectorAll('[data-tabs]');
    for (var i = 0; i < bars.length; i++) {
      (function (bar) {
        var btns = bar.querySelectorAll('.tab[data-tab]');
        for (var j = 0; j < btns.length; j++) {
          btns[j].addEventListener('click', function () {
            var key = this.getAttribute('data-tab');
            for (var k = 0; k < btns.length; k++) {
              var on = btns[k] === this;
              if (on) btns[k].classList.add('is-on');
              else btns[k].classList.remove('is-on');
              btns[k].setAttribute('aria-selected', on ? 'true' : 'false');
              btns[k].setAttribute('tabindex', on ? '0' : '-1');
            }
            var panels = document.querySelectorAll('.panel[data-panel]');
            for (var p = 0; p < panels.length; p++) {
              panels[p].hidden = panels[p].getAttribute('data-panel') !== key;
            }
          });
        }
      })(bars[i]);
    }
  }

  function initPanels() {
    var panels = document.querySelectorAll('.panel[data-panel]');
    for (var i = 0; i < panels.length; i++) {
      (function (panel) {
        panel.addEventListener('change', function (ev) {
          var t = ev.target;
          if (t && t.classList && t.classList.contains('buga-cb')) recompute(panel);
        });
      })(panels[i]);
    }
  }

  function initFilter() {
    var grid = document.getElementById('dev-grid');
    if (!grid) return;
    var cards = grid.querySelectorAll('.dev-card');
    var input = document.getElementById('dev-search');
    var countEl = document.getElementById('result-count');
    var emptyEl = document.getElementById('empty-filter');
    var state = { carrier: 'all', gubun: 'all' };

    function apply() {
      var raw = input && input.value ? input.value.toLowerCase() : '';
      var tokens = raw.split(/\s+/).filter(function (t) { return t.length > 0; });
      var visible = 0;
      for (var i = 0; i < cards.length; i++) {
        var c = cards[i];
        var carriers = (c.getAttribute('data-carriers') || '').split(' ');
        var gubuns = (c.getAttribute('data-gubuns') || '').split(' ');
        var hay = c.getAttribute('data-search') || '';
        var ok = true;
        if (state.carrier !== 'all' && carriers.indexOf(state.carrier) < 0) ok = false;
        if (state.gubun !== 'all' && gubuns.indexOf(state.gubun) < 0) ok = false;
        if (ok) {
          for (var t = 0; t < tokens.length; t++) {
            if (hay.indexOf(tokens[t]) < 0) {
              ok = false;
              break;
            }
          }
        }
        c.hidden = !ok;
        if (ok) visible += 1;
      }
      if (countEl) countEl.textContent = '기종 ' + visible + '종 표시';
      if (emptyEl) emptyEl.hidden = visible !== 0;
    }

    var chips = document.querySelectorAll('.chip[data-filter-group]');
    for (var j = 0; j < chips.length; j++) {
      chips[j].addEventListener('click', function () {
        var g = this.getAttribute('data-filter-group');
        var v = this.getAttribute('data-filter-value');
        if (g !== 'carrier' && g !== 'gubun') return;
        state[g] = v;
        var group = document.querySelectorAll('.chip[data-filter-group="' + g + '"]');
        for (var k = 0; k < group.length; k++) {
          if (group[k] === this) group[k].classList.add('is-on');
          else group[k].classList.remove('is-on');
        }
        apply();
      });
    }
    if (input) input.addEventListener('input', apply);
    apply();
  }

  function init() {
    initTabs();
    initPanels();
    initFilter();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
