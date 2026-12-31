#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BPICK-PLATFORM-LEGAL-20261231 — B픽 PLATFORM 공통 운영 표준 V1.2 빌드 스크립트
=====================================================================
· 단일 소스(assets/bpick-config.js) + 공통 모듈(bpick-footer.js / bpick-consent.js)을
  읽어 정적 문자열을 생성해 각 페이지와 policy/ 정책 화면 6종에 삽입한다.
  (V1.2 §09: "빌드 시 정적 문자열을 생성하여 각 페이지에 삽입" · 스크립트 실패 시에도 법정 정보가 HTML에 남음)
· 이 스크립트는 테스트 사본(로컬 브랜치 feat/platform-legal-v12)에서만 실행한다.
· 실제 운영 원본·main 브랜치·운영 DB·배포에는 아무것도 반영하지 않는다.
"""
import argparse
import json
import re
import sys
from pathlib import Path
import quickjs

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


class Platform:
    def __init__(self):
        self.ctx = quickjs.Context()
        for name in ("bpick-config.js", "bpick-footer.js", "bpick-consent.js"):
            self.ctx.eval((ASSETS / name).read_text(encoding="utf-8"))
        self.ctx.eval("var __CFG = BPickConfig;")
        self.cfg = json.loads(self.ctx.eval("JSON.stringify(BPickConfig.META)") and self.ctx.eval("JSON.stringify({META:BPickConfig.META,COMMON:BPickConfig.COMMON,BUSINESSES:BPickConfig.BUSINESSES,SERVICES:BPickConfig.SERVICES,MARKETING:BPickConfig.MARKETING,CONSENT:BPickConfig.CONSENT,LEGAL_DOCS:BPickConfig.LEGAL_DOCS,PAGES:BPickConfig.PAGES,ROOT_SEO:BPickConfig.ROOT_SEO,COMPONENTS:BPickConfig.COMPONENTS,EXPANSION:BPickConfig.EXPANSION})"))

    def _str(self, expr):
        return json.loads(self.ctx.eval("JSON.stringify(" + expr + ")"))

    def footer(self, ftype, base, page_id, cta=True, collapsible=False):
        return self._str(
            "BPickFooter.renderHTML(%s, {base:%s, pageId:%s, cta:%s, year:2026, collapsible:%s})"
            % (json.dumps(ftype), json.dumps(base), json.dumps(page_id), "true" if cta else "false",
               "true" if collapsible else "false")
        )

    def picker(self, context):
        return self._str("BPickConsent.businessPickerHTML({context:%s})" % json.dumps(context))

    def consent(self, context, base, page_id):
        return self._str(
            "BPickConsent.renderConsentHTML({context:%s, base:%s, pageId:%s})"
            % (json.dumps(context), json.dumps(base), json.dumps(page_id))
        )


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


CSS_START = "<!-- BPICK-PLATFORM:CSS:START -->"
CSS_END = "<!-- BPICK-PLATFORM:CSS:END -->"
TAIL_START = "<!-- BPICK-PLATFORM:TAIL:START -->"
TAIL_END = "<!-- BPICK-PLATFORM:TAIL:END -->"
PICKER_START = "<!-- BPICK-PLATFORM:BUSINESS:START -->"
PICKER_END = "<!-- BPICK-PLATFORM:BUSINESS:END -->"
CONSENT_START = "<!-- BPICK-PLATFORM:CONSENT:START -->"
CONSENT_END = "<!-- BPICK-PLATFORM:CONSENT:END -->"


def upsert_marked(text, start_mark, end_mark, content, anchor_before=None):
    """start_mark..end_mark 블록이 있으면 교체, 없으면 anchor_before 앞에 삽입."""
    if start_mark in text and end_mark in text:
        a = text.index(start_mark)
        b = text.index(end_mark, a) + len(end_mark)
        return text[:a] + start_mark + "\n" + content + "\n" + end_mark + text[b:]
    if anchor_before is None or anchor_before not in text:
        raise RuntimeError("anchor not found: %r" % (anchor_before,))
    i = text.index(anchor_before)
    return text[:i] + start_mark + "\n" + content + "\n" + end_mark + "\n" + text[i:]


BANNER_START = "<!-- BPICK-PLATFORM:BANNER:START -->"
BANNER_END = "<!-- BPICK-PLATFORM:BANNER:END -->"
SLOT_START = "<!-- BPICK-PLATFORM:MODULE-SLOT:START -->"
SLOT_END = "<!-- BPICK-PLATFORM:MODULE-SLOT:END -->"
ROOT_ANCHOR = "<!-- 신뢰 · 소개 -->"


# =====================================================================
#  공개 빌드 차단 게이트 (P0-5) — --mode=production/release 에서 법정 필수값 미확정 시 실패
#  V1.2 최종 교차검증 보완 3: 사업 공개 조건(코웨이·인터넷·IPTV)과 휴대폰 재개 조건(사전승낙서·확인 링크)을 분리.
#  휴대폰 공개·판매·접수·마케팅이 모두 비활성이고 실제 판매 목적 노출이 차단된 경우에는
#  사전승낙서 미확정이 다른 사업(코웨이·인터넷·IPTV)의 공개를 막지 않는다.
#  휴대폰이 하나라도 활성화되면 사전승낙서·확인 링크를 필수 검증(없으면 차단)한다.
# =====================================================================
def mobile_activation_state(cfg):
    """휴대폰(MOBILE) 활성화 여부와 실제 판매 목적 노출 차단 상태를 판정한다."""
    c = cfg
    svc = ((c.get("SERVICES") or {}).get("MOBILE") or {})
    flags = {k: svc.get(k) is True for k in ("public", "intake", "marketing")}
    active = any(flags.values())
    problems = []
    pages = {p.get("pageId"): p for p in (c.get("PAGES") or []) if isinstance(p, dict)}
    for pid in ("mobile", "landing-mobile"):
        pg = pages.get(pid)
        if not pg:
            problems.append("PAGES.%s 없음" % pid)
            continue
        if pg.get("role") != "BLOCKED_NOTICE":
            problems.append("PAGES.%s.role=%r (BLOCKED_NOTICE 아님)" % (pid, pg.get("role")))
        if pg.get("canIntake") is not False or pg.get("canView") is not False:
            problems.append("PAGES.%s.canIntake/canView 가 false 아님" % pid)
        if pg.get("salesDisabled") is not True:
            problems.append("PAGES.%s.salesDisabled!=true" % pid)
        if pg.get("noindex") is not True:
            problems.append("PAGES.%s.noindex!=true" % pid)
    marketing = c.get("MARKETING") or {}
    if "MOBILE" in (marketing.get("allowedProducts") or []):
        problems.append("MARKETING.allowedProducts 에 MOBILE 포함")
    for ch_name, ch in (marketing.get("channels") or {}).items():
        if "MOBILE" in (ch.get("products") or []):
            problems.append("MARKETING.channels.%s 에 MOBILE 포함" % ch_name)
    cross = (((c.get("CONSENT") or {}).get("optional") or {}).get("crossShare") or {})
    approved_combos = set(marketing.get("approvedCombinations") or [])
    for combo in (cross.get("combinations") or []):
        is_mobile = ("MOBILE" in (combo.get("id") or "") or combo.get("fromProduct") == "MOBILE"
                     or combo.get("toProduct") == "MOBILE")
        if is_mobile and (combo.get("approved") is True or combo.get("id") in approved_combos):
            problems.append("교차마케팅 MOBILE 조합 승인됨(%s)" % combo.get("id"))
    exposure_blocked = (not active) and (not problems)
    if active:
        status = "ACTIVE"
    elif exposure_blocked:
        status = "READY_INACTIVE_BLOCKED"
    else:
        status = "INACTIVE_BUT_EXPOSED"
    return {"active": active, "flags": flags, "exposureBlocked": exposure_blocked,
            "exposureProblems": problems, "status": status}


def mobile_resume_blockers(cfg):
    """휴대폰 활성화(재개) 시에만 적용되는 필수 조건(사전승낙서·확인 링크).
    휴대폰이 완전 비활성·노출 차단 상태이면 이 조건들은 다른 사업 공개를 막지 않는다."""
    tel = (cfg.get("BUSINESSES") or {}).get("TELECOM") or {}
    out = []
    if not tel.get("preApprovalDocument"):
        out.append("BUSINESSES.TELECOM.preApprovalDocument=null (휴대폰 사전승낙서 발급·확인 정보 미확정 — 휴대폰 활성화 시 필수)")
    if tel.get("preApprovalConfirmed") is not True:
        out.append("BUSINESSES.TELECOM.preApprovalConfirmed!=true (휴대폰 사전승낙서 확인 완료 전 — 휴대폰 활성화 시 필수)")
    if not tel.get("preApprovalUrl"):
        out.append("BUSINESSES.TELECOM.preApprovalUrl=null (사전승낙 확인 링크 미확정 — 휴대폰 활성화 시 필수)")
    return out


def business_release_blockers(cfg):
    """코웨이·인터넷·IPTV 등 사업 공개(운영 빌드)를 막아야 하는 미확정·미승인 설정 목록."""
    c = cfg
    blockers = []
    meta = c.get("META", {})
    common = c.get("COMMON", {})
    consent = c.get("CONSENT", {})
    legal = c.get("LEGAL_DOCS", {})
    marketing = c.get("MARKETING", {})
    if meta.get("approvalStatus") != "APPROVED":
        blockers.append("META.approvalStatus=%r (대표 승인·운영 배포 승인 전)" % meta.get("approvalStatus"))
    if consent.get("approvalStatus") != "APPROVED":
        blockers.append("CONSENT.approvalStatus=%r (동의 문구 승인 전)" % consent.get("approvalStatus"))
    if not consent.get("effectiveAt"):
        blockers.append("CONSENT.effectiveAt=null (시행일 미정)")
    if not common.get("hostingProvider"):
        blockers.append("COMMON.hostingProvider=null (호스팅서비스 제공자 확인 필요)")
    for bid, b in (c.get("BUSINESSES") or {}).items():
        for field in ("complaintAddress", "businessVerifyUrl"):
            if not b.get(field):
                blockers.append("BUSINESSES.%s.%s=null (확인 필요)" % (bid, field))
    for key, doc in legal.items():
        if not doc.get("effectiveAt"):
            blockers.append("LEGAL_DOCS.%s.effectiveAt=null (시행일 미정)" % key)
        if "DRAFT" in str(doc.get("approvalStatus", "")).upper():
            blockers.append("LEGAL_DOCS.%s.approvalStatus=%r (초안)" % (key, doc.get("approvalStatus")))
    # 광고 발송을 켤 경우의 필수 요건(켜져 있는데 미확정이면 차단)
    if marketing.get("adSendEnabled") is True:
        for ch_name, ch in (marketing.get("channels") or {}).items():
            if ch.get("enabled") is True:
                if ch_name == "SMS" and not ch.get("freeOptOut"):
                    blockers.append("MARKETING.channels.SMS.freeOptOut=null (무료 수신거부 수단 미확정)")
                if ch.get("senderApproved") is not True:
                    blockers.append("MARKETING.channels.%s.senderApproved!=true" % ch_name)
    return blockers


def release_gate_details(cfg):
    """공개 빌드 게이트를 [사업 공개] 와 [휴대폰 재개 조건] 으로 분리해 반환한다."""
    business = business_release_blockers(cfg)
    st = mobile_activation_state(cfg)
    resume = mobile_resume_blockers(cfg)
    mobile_blockers = []
    if st["active"]:
        mobile_blockers.extend(resume)
    if st["exposureProblems"]:
        mobile_blockers.append("휴대폰 판매·접수 노출 차단 조건 위반: " + "; ".join(st["exposureProblems"]))
    return {"business": business, "mobileResumeConditions": resume, "mobileBlockers": mobile_blockers,
            "mobileState": st, "blockers": business + mobile_blockers}


def release_blockers(cfg):
    """공개(운영) 빌드를 막아야 하는 미확정·미승인 설정 목록을 반환한다."""
    return release_gate_details(cfg)["blockers"]


def root_banner_html(cfg):
    b = cfg["COMPONENTS"]["rootBanner"]
    if not b.get("enabled"):
        return "<!-- V1.2: 루트 대표 배너 비활성 (COMPONENTS.rootBanner.enabled=false) -->"
    return (
        '  <!-- 대표 배너 v2 — 기존 assets/card/banner.webp 재사용 (브랜드·안내 배너, '
        '휴대폰 판매·접수 활성화와 분리: SERVICES.MOBILE=false 유지) -->\n'
        '  <section class="sec banner-sec" aria-label="%s" data-bp-banner="root" data-bp-banner-kind="%s">\n'
        '    <img class="banner" src="%s" width="%d" height="%d" alt="%s" loading="lazy">\n'
        '  </section>'
    ) % (
        esc(b["ariaLabel"]), esc(b["kind"]), esc(b["src"]), int(b["width"]), int(b["height"]), esc(b["alt"])
    )


def module_slots_html(cfg):
    parts = []
    for name, slot in (cfg.get("EXPANSION") or {}).items():
        parts.append(
            '  <!-- BPICK-PLATFORM:MODULE-SLOT:%s flag=%s enabled=%s route=%s -->\n'
            '  <div id="%s" data-bp-module-slot="%s" data-flag="%s" data-enabled="%s" data-route="%s" hidden></div>'
            % (esc(name), esc(slot["featureFlag"]), "true" if slot.get("enabled") else "false", esc(slot["route"]),
               esc(slot["moduleSlot"]), esc(slot["moduleName"]), esc(slot["featureFlag"]),
               "true" if slot.get("enabled") else "false", esc(slot["route"]))
        )
    return "\n".join(parts)


def ensure_root_seo(text, seo):
    """루트 SEO(타이틀·description·keywords·OG·트위터·JSON-LD knowsAbout)를 설정값으로 강제 반영."""
    def sub1(pattern, repl, s, label):
        new, n = re.subn(pattern, lambda m: repl, s, count=1)
        if n != 1:
            raise RuntimeError("SEO pattern not found: %s" % label)
        return new

    t = esc(seo["title"])
    d = esc(seo["description"])
    k = esc(seo["keywords"])
    o = esc(seo["ogTitle"])
    od = esc(seo["ogDescription"])
    alt = esc(seo["ogImageAlt"])
    known = json.dumps(seo["knowsAbout"], ensure_ascii=False)
    text = sub1(r'<title>[^<]*</title>', '<title>%s</title>' % t, text, "title")
    text = sub1(r'<meta name="description" content="[^"]*">', '<meta name="description" content="%s">' % d, text, "description")
    text = sub1(r'<meta name="keywords" content="[^"]*">', '<meta name="keywords" content="%s">' % k, text, "keywords")
    text = sub1(r'<meta property="og:title" content="[^"]*">', '<meta property="og:title" content="%s">' % o, text, "og:title")
    text = sub1(r'<meta property="og:description" content="[^"]*">', '<meta property="og:description" content="%s">' % od, text, "og:description")
    text = sub1(r'<meta property="og:image:alt" content="[^"]*">', '<meta property="og:image:alt" content="%s">' % alt, text, "og:image:alt")
    text = sub1(r'<meta name="twitter:title" content="[^"]*">', '<meta name="twitter:title" content="%s">' % t, text, "twitter:title")
    text = sub1(r'<meta name="twitter:description" content="[^"]*">', '<meta name="twitter:description" content="%s">' % od, text, "twitter:description")
    text = sub1(r'<meta name="twitter:image:alt" content="[^"]*">', '<meta name="twitter:image:alt" content="%s">' % alt, text, "twitter:image:alt")
    text = sub1(r'"knowsAbout":\s*\[[^\]]*\]', '"knowsAbout": %s' % known, text, "knowsAbout")
    return text


def ensure_css(text, base):
    link = '<link rel="stylesheet" href="%sassets/bpick-platform.css" />' % base
    return upsert_marked(text, CSS_START, CSS_END, link, anchor_before="</head>")


def tail_block(pl, base, ftype, page_id, consent=False, cta=True, collapsible=False, analytics=False):
    scripts = [
        '<script src="%sassets/bpick-config.js"></script>' % base,
        '<script src="%sassets/bpick-footer.js"></script>' % base,
    ]
    if analytics:
        scripts.append('<script src="%sassets/bpick-analytics.js"></script>' % base)
    if consent:
        scripts.append('<script src="%sassets/bpick-consent.js"></script>' % base)
        scripts.append(
            "<script>(function(){function go(){if(window.BPickConsent)BPickConsent.initAll();if(window.BPickFooter)BPickFooter.mount();}"
            "if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',go);else go();})();</script>"
        )
    else:
        scripts.append(
            "<script>(function(){if(window.BPickFooter)BPickFooter.mount();})();</script>"
        )
    return pl.footer(ftype, base, page_id, cta=cta, collapsible=collapsible) + "\n" + "\n".join(scripts)


def ensure_tail(text, block):
    if TAIL_START not in text and "</body>" not in text:
        text = text.rstrip() + "\n</body>\n</html>\n"
    return upsert_marked(text, TAIL_START, TAIL_END, block, anchor_before="</body>")


FOOTER_RE = re.compile(r'\s*<footer class="foot">.*?</footer>\s*', re.S)


def drop_old_footer(text):
    return FOOTER_RE.sub("\n", text, count=1)


def replace_old_consent(text, consent_html):
    if CONSENT_START in text and CONSENT_END in text:
        return upsert_marked(text, CONSENT_START, CONSENT_END, consent_html)
    start = text.index('<div class="field full" data-field="consent">')
    p = text.index('id="errConsent"', start)
    end_span = text.index("</span>", p) + len("</span>")
    end_div = text.index("</div>", end_span) + len("</div>")
    return text[:start] + CONSENT_START + "\n" + consent_html + "\n" + CONSENT_END + text[end_div:]


def cut_div_block(text, start_idx):
    """start_idx 위치의 '<div' 부터 짝이 맞는 '</div>' 끝까지 잘라낸다."""
    depth = 0
    i = start_idx
    while True:
        m = re.compile(r'<div\b|</div>').search(text, i)
        if not m:
            raise RuntimeError("unbalanced div at %d" % start_idx)
        if m.group(0).startswith("</"):
            depth -= 1
            if depth == 0:
                return m.end()
        else:
            depth += 1
        i = m.end()


def remove_once(text, old, new="", count=1):
    n = text.count(old)
    if n < count:
        raise RuntimeError("pattern not found (%d/%d): %r" % (n, count, old[:120]))
    return text.replace(old, new, count)


# =====================================================================
#  랜딩 3종 공통 폼 스크립트 패치 (동의 검증·담당 사업자·payload 확장)
# =====================================================================
VALIDATE_RE = re.compile(r"  function validate\(\) \{\n    var ok = true[,;].*?\n    if \(firstBad\) firstBad\.focus\(\);\n    return ok;\n  \}", re.S)

NEW_VALIDATE = """  function validate() {
    var ok = true, firstBad = null;
    /* V1.2 공통 동의·담당 사업자 검증 (BPickConsent) — 필수 상담 동의만으로 접수, 선택 동의는 미체크여도 통과 */
    var cv = window.BPickConsent ? BPickConsent.validate(form) : { ok: !!fConsent.checked, errors: fConsent.checked ? [] : [{ field: 'consent' }] };
    if (!cv.ok) {
      ok = false;
      for (var ci = 0; ci < cv.errors.length; ci++) {
        var ce = cv.errors[ci];
        setFieldError(ce.field, true);
        if (!firstBad) firstBad = (ce.field === 'business') ? (form.querySelector('input[name="bp_business"]') || fName) : fConsent;
      }
    } else { clearFieldError('business'); clearFieldError('consent'); }
    if (!fName.value.trim()) { setFieldError('name', true); ok = false; firstBad = firstBad || fName; } else clearFieldError('name');
    if (!validPhone(fPhone.value)) { setFieldError('phone', true); ok = false; firstBad = firstBad || fPhone; } else clearFieldError('phone');
    if (!fInterest.value) { setFieldError('interest', true); ok = false; firstBad = firstBad || fInterest; } else clearFieldError('interest');
    if (firstBad) firstBad.focus();
    return ok;
  }"""

PAYLOAD_ANCHOR = """      page: '%s',
      source: (location && location.href) ? String(location.href).slice(0, 200) : ''
    };"""

PAYLOAD_ADDED = """      page: '%s',
      source: (location && location.href) ? String(location.href).slice(0, 200) : ''
    };
    if (window.BPickConsent) {
      var extra = BPickConsent.buildPayloadExtra(form);
      for (var ek in extra) { if (Object.prototype.hasOwnProperty.call(extra, ek)) payload[ek] = extra[ek]; }
      try { BPickConsent.appendEventsLocal(extra.consentEvents || []); } catch (e2) {}
    }"""

SUMMARY_LINE = """      '<div><dt>성함</dt><dd>' + esc(payload.name) + '</dd></div>' +"""
SUMMARY_NEW = """      (payload.businessName ? '<div><dt>담당 사업자</dt><dd>' + esc(payload.businessName) + '</dd></div>' : '') +
      '<div><dt>성함</dt><dd>' + esc(payload.name) + '</dd></div>' +"""

RESET_LINE = "form.reset(); fDetail.value = ''; pickedNote.classList.remove('on');"
RESET_NEW = "form.reset(); fDetail.value = ''; pickedNote.classList.remove('on'); if (window.BPickConsent && BPickConsent.reset) BPickConsent.reset(form);"


def patch_landing_js(text, page_key):
    if "BPickConsent.buildPayloadExtra" not in text:
        text, n = VALIDATE_RE.subn(lambda m: NEW_VALIDATE, text, count=1)
        if n != 1:
            raise RuntimeError("validate() not found in %s" % page_key)
        text = remove_once(text, PAYLOAD_ANCHOR % page_key, PAYLOAD_ADDED % page_key)
        text = remove_once(text, SUMMARY_LINE, SUMMARY_NEW)
        if RESET_LINE not in text:
            raise RuntimeError("reset line not found in %s" % page_key)
        text = text.replace(RESET_LINE, RESET_NEW)  # 2곳 (google.script 성공 · fetch 성공)
    return text


# =====================================================================
#  페이지별 패치
# =====================================================================
def patch_simple_page(pl, path, base, ftype, page_id, cta=True, drop_footer=True, analytics=False):
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    s = ensure_css(s, base)
    if drop_footer:
        s = drop_old_footer(s)
    s = ensure_tail(s, tail_block(pl, base, ftype, page_id, consent=False, cta=cta, analytics=analytics))
    p.write_text(s, encoding="utf-8")


def patch_root(pl):
    p = ROOT / "index.html"
    s = p.read_text(encoding="utf-8")
    base, ftype, page_id = "", "INTEGRATED", "home"
    s = ensure_css(s, base)

    # --- 휴대폰(보류/차단) 공개 노출 제거 (V1.2 §04·§07) ---
    if "js-mobile-soon" in s:
        s = remove_once(s, '<p class="cover-sub">렌탈 · 인터넷 · IPTV · 휴대폰</p>', '<p class="cover-sub">렌탈 · 인터넷 · IPTV</p>')
        s = remove_once(s, '<p class="intro">렌탈 · 인터넷 · IPTV · 휴대폰 직접 상담</p>', '<p class="intro">렌탈 · 인터넷 · IPTV 직접 상담</p>')
        s = remove_once(s, '<p class="hook-sub">렌탈 · 인터넷/IPTV · 휴대폰 조건만 물어보셔도 괜찮습니다.</p>', '<p class="hook-sub">렌탈 · 인터넷/IPTV 조건만 물어보셔도 괜찮습니다.</p>')
        # 바로가기 3열 → 2열 (휴대폰 카드 제거)
        a = s.index('<a class="shortcut js-mobile-soon"')
        b = s.index("</a>", a) + len("</a>")
        s = s[:a].rstrip() + "\n" + s[b:].lstrip("\n")
        s = s.replace(".shortcuts { display: grid; grid-template-columns: repeat(3, 1fr);", ".shortcuts { display: grid; grid-template-columns: repeat(2, 1fr);")
        s = s.replace(".prod-strip.prod-strip-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }", ".prod-strip.prod-strip-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }\n  .prod-strip.prod-strip-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }")
        # 섹션 제목·설명
        s = remove_once(s, "인터넷 · IPTV · 휴대폰</h2>", "인터넷 · IPTV</h2>")
        s = remove_once(s,
            '<p class="sec-lead">온라인 매장으로 휴대폰은 원하시는 곳으로 택배 받아 개통하고, 인터넷은 주문 접수 후 통신사에서 직접 설치합니다.</p>',
            '<p class="sec-lead">인터넷은 주문 접수 후 통신사에서 직접 설치합니다.</p>')
        s = remove_once(s, 'aria-label="취급 인터넷·IPTV·휴대폰 서비스"', 'aria-label="취급 인터넷·IPTV 서비스"')
        s = s.replace('<ul class="prod-strip prod-strip-3" aria-label="취급 인터넷·IPTV 서비스">', '<ul class="prod-strip prod-strip-2" aria-label="취급 인터넷·IPTV 서비스">')
        # prod-strip 3칸 → 2칸(휴대폰 li 제거)
        li_start = s.index('<li><svg viewBox="0 0 48 48"', s.index('aria-label="취급 인터넷·IPTV 서비스"'))
        li_start = s.rindex('<li>', 0, s.index('</ul>', li_start))  # 마지막 li = 휴대폰
        li_end = s.index("</li>", li_start) + len("</li>")
        s = s[:li_start].rstrip() + "\n    " + s[li_end:].lstrip()
        # 휴대폰 하위 카드 제거
        sub = s.index('<div class="subgroup tel-card">', s.index('<h3 class="sub-title">인터넷 · IPTV</h3>') + 10)
        sub = s.index('<div class="subgroup tel-card">', sub)
        sub_end = cut_div_block(s, sub)
        s = s[:sub].rstrip() + "\n    " + s[sub_end:].lstrip()
        # 상담·문의 문구
        s = s.replace('data-track="인터넷·휴대폰 카톡 상담"', 'data-track="인터넷·TV 카톡 상담"')
        s = s.replace('<span class="link-label">인터넷·휴대폰 카톡 상담</span>', '<span class="link-label">인터넷·TV 카톡 상담</span>')
        s = s.replace('data-track="인터넷·휴대폰 전화상담 (010-6442-2516)"', 'data-track="인터넷·TV 전화상담 (010-6442-2516)"')
        s = s.replace('<span class="link-label">인터넷·휴대폰 전화상담</span>', '<span class="link-label">인터넷·TV 전화상담</span>')
        # 휴대폰 오픈 준비 중 모달 제거
        m = s.find('<!-- 휴대폰 오픈 준비 중 안내 모달 -->')
        if m >= 0:
            me = cut_div_block(s, s.index('<div class="soon-modal"', m))
            s = s[:m] + s[me:]
        # 구조화 데이터·키워드·주석 정리
        s = s.replace(", 천안 휴대폰", "")
        s = s.replace(', "휴대폰 개통"', "")
        s = s.replace("<!-- 인터넷 · IPTV · 휴대폰 -->", "<!-- 인터넷 · IPTV -->")
        # 대표 배너는 잠시 비워 두고 마지막에 설정값(COMPONENTS.rootBanner)으로 다시 삽입한다
        m = s.find("<!-- 대표 배너 v2 -->")
        if m >= 0:
            me = s.index("</section>", m) + len("</section>")
            s = s[:m] + s[me:]
        # 휴대폰 오픈 준비 중 모달 스크립트 블록 제거
        m = s.find("  /* ---- 8. 휴대폰 오픈 준비 중 안내 모달 ---- */")
        if m >= 0:
            me = s.index("\n})();\n</script>", m)
            s = s[:m].rstrip() + "\n" + s[me+1:]
        # 헤드 문구 (휴대폰 노출 제거)
        s = s.replace("복헌수 | B픽몰 — 코웨이·인터넷·IPTV·휴대폰 상담", "복헌수 | B픽몰 — 코웨이·인터넷·IPTV 상담")
        s = s.replace("오늘의 휴대폰 가격", "인터넷·IPTV 요금표")
        s = s.replace("휴대폰 가격, 휴대폰 개통, ", "")
        s = s.replace(", 휴대폰 개통\"", "\"")
        s = s.replace("렌탈 · 인터넷 · IPTV · 휴대폰", "렌탈 · 인터넷 · IPTV")
        # 기존 단일 '상담 및 계약 안내/신고증' 접이식 영역 → 새 공통 푸터·정책 6종 링크로 대체 (중복 제거)
        info_start = s.find('<!-- 하단 접이식 안내 -->')
        if info_start >= 0:
            info_end = s.index("</section>", info_start) + len("</section>")
            s = s[:info_start] + "<!-- V1.2: 기존 단일 상담·계약 안내/신고증 접이식 영역은 공통 푸터 + policy/ 6종 링크로 대체 -->" + s[info_end:]
    # --- 루트 대표 배너(기존 banner.webp 재사용) · 루트 SEO · 확장 모듈 슬롯 ---
    s = s.replace("<!-- V1.2: 휴대폰·알뜰폰이 표시된 대표 배너는 재개 승인 전까지 공개 노출 보류(assets/card/banner.webp 파일은 보존) -->", "")
    s = upsert_marked(s, BANNER_START, BANNER_END, root_banner_html(pl.cfg), anchor_before=ROOT_ANCHOR)
    s = upsert_marked(s, SLOT_START, SLOT_END, module_slots_html(pl.cfg), anchor_before=ROOT_ANCHOR)
    s = ensure_root_seo(s, pl.cfg["ROOT_SEO"])
    s = drop_old_footer(s)
    # 루트 명함(/)만 사업자 정보 푸터를 기본 접힘(details/summary)으로 표시한다
    s = ensure_tail(s, tail_block(pl, base, ftype, page_id, consent=False, cta=True, collapsible=True))
    p.write_text(s, encoding="utf-8")


MOBILE_OLD_FOOT_RE = re.compile(r'\s*<p class="foot">[^<]*</p>\s*', re.S)


def patch_mobile_page(pl, path, base, page_id):
    """휴대폰 차단 안내 페이지(/mobile/, /landing/mobile/)에도 공통 TELECOM 푸터를 적용한다.
    판매·접수 기능은 없고(폼·버튼 없음), 푸터 유형만 TELECOM(다쏜다 B픽통신점)으로 통일한다."""
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    s = ensure_css(s, base)
    s = MOBILE_OLD_FOOT_RE.sub("\n", s, count=1)  # 기존 두 사업자 합칭 한 줄 .foot 제거 (TELECOM 푸터로 대체)
    s = ensure_tail(s, tail_block(pl, base, "TELECOM", page_id, consent=False, cta=True))
    p.write_text(s, encoding="utf-8")


def patch_internet(pl):
    p = ROOT / "internet/index.html"
    s = p.read_text(encoding="utf-8")
    base, ftype, page_id = "../", "TELECOM", "internet"
    s = ensure_css(s, base)
    if "bizNoteHTML()" in s and "bizNoteHTML() + '</div>'" in s:
        old = "\n    + '  <div class=\"foot\">' + bizNoteHTML() + '</div>'"
        assert s.count(old) == 4, s.count(old)
        s = s.replace(old, "")
    s = ensure_tail(s, tail_block(pl, base, ftype, page_id, consent=False, cta=True, analytics=True))
    p.write_text(s, encoding="utf-8")


def patch_customer(pl):
    p = ROOT / "customer/index.html"
    s = p.read_text(encoding="utf-8")
    base, ftype, page_id = "../", "INTEGRATED", "customer"
    s = ensure_css(s, base)
    # 휴대폰 카드 제거 (공개 경로 차단)
    if "mobile" in s and "B픽몰(휴대폰)" in s:
        a = s.rindex('<article class="card card-big">', 0, s.index('B픽몰(휴대폰)'))
        b = s.index("</article>", a) + len("</article>")
        s = s[:a].rstrip() + "\n      " + s[b:].lstrip()
        s = s.replace("휴대폰, 코웨이 고객용 페이지를 한곳에서 확인하세요.", "인터넷·TV, 코웨이 고객용 페이지를 한곳에서 확인하세요.")
        s = s.replace("고객에게 보내는 링크 4개를 모았어요.", "고객에게 보내는 링크 3개를 모았어요.")
    s = drop_old_footer(s)
    s = ensure_tail(s, tail_block(pl, base, ftype, page_id, consent=False, cta=True, analytics=True))
    p.write_text(s, encoding="utf-8")


def patch_landing(pl, path, base, context, page_id, cta=True):
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    s = ensure_css(s, base)

    # 1) 담당 사업자 선택(통합 전용) 을 form-grid 맨 앞에 삽입
    picker_html = pl.picker(context)
    if picker_html.strip():
        if PICKER_START in s and PICKER_END in s:
            s = upsert_marked(s, PICKER_START, PICKER_END, picker_html)
        else:
            anchor = '<form id="consultForm"'
            fi = s.index(anchor)
            gi = s.index('<div class="form-grid">', fi) + len('<div class="form-grid">')
            block = "\n              " + PICKER_START + "\n" + picker_html + "\n              " + PICKER_END
            s = s[:gi] + block + s[gi:]
        # 통합 페이지의 관심 항목 select: 정적 옵션에 휴대폰·여러 상품이 남지 않게 비우고, 사업자 선택 후 JS가 채운다
        if context == "INTEGRATED":
            sel_old = re.search(r'<select class="input" id="fInterest" name="interest" required>.*?</select>', s, re.S)
            if sel_old:
                s = s[:sel_old.start()] + '<select class="input" id="fInterest" name="interest" required disabled><option value="">상담 분야를 먼저 선택해 주세요</option></select>' + s[sel_old.end():]

    # 2) 개인정보 동의 UI 교체
    consent_html = pl.consent(context, base, page_id)
    s = replace_old_consent(s, consent_html)

    # 3) 통합 페이지: 휴대폰(보류/차단) 상품 탭·패널·데이터·FAQ 노출 제거 (V1.2 §04·§07)
    if context == "INTEGRATED" and "panel-mobile" in s:
        tab = re.search(r'\s*<button class="tab" role="tab" id="top-mobile"[^>]*>휴대폰</button>', s)
        if tab:
            s = s[:tab.start()] + s[tab.end():]
        pm = s.find('<!-- 휴대폰 -->\n      <div class="panel" id="panel-mobile"')
        if pm < 0:
            pm = s.find('id="panel-mobile"')
            pm = s.rfind("<!--", 0, pm)
        if pm >= 0:
            div_start = s.index('<div class="panel" id="panel-mobile"', pm)
            div_end = cut_div_block(s, div_start)
            s = s[:pm].rstrip() + "\n    " + s[div_end:].lstrip()
        # 통합 FAQ 중 휴대폰 항목 제거
        for q in ["휴대폰 '기계값 0원 +@'는 무슨 뜻인가요?", "휴대폰 요금제 유지 기간이 있나요?", "여러 상품을 한 번에 상담받아도 되나요?"]:
            m = re.search(r'\s*<details class="faq-item"[^>]*>\s*<summary>' + re.escape(q) + r'</summary>.*?</details>', s, re.S)
            if m:
                s = s[:m.start()] + s[m.end():]
        # 휴대폰 프로모션 카드 제거
        m = re.search(r'\s*<div class="promo-card">\s*<span class="k">휴대폰</span>.*?</div>', s, re.S)
        if m:
            s = s[:m.start()] + s[m.end():]
        # JS: 휴대폰 데이터·카드 함수 제거
        a = s.find("  /* 휴대폰 — 2026.12.26 기준")
        if a >= 0:
            b = s.index("  var CARRIERS = ", a)
            s = s[:a] + s[b:]
        a = s.find("  var CARRIERS = ")
        if a >= 0:
            b = s.index("  var CARRIER_LOGO = ", a)
            s = s[:a] + s[b:]
        a = s.find("  /* ---------- 휴대폰 카드 ---------- */")
        if a >= 0:
            b = s.index("  /* ---------- 상태 · 렌더 ---------- */", a)
            s = s[:a] + s[b:]
        s = s.replace("function renderPhones() {", "function renderPhones() { return;")
        s = s.replace("var panels = { coway: $('panel-coway'), internet: $('panel-internet'), mobile: $('panel-mobile') };",
                      "var panels = { coway: $('panel-coway'), internet: $('panel-internet') };")
        old_listener = """  $('phoneChips').addEventListener('click', function (e) {
    var b = e.target.closest('.chip');
    if (!b) return;
    state.phone = b.getAttribute('data-phone');
    renderPhones();
  });"""
        if old_listener in s:
            s = s.replace(old_listener, "")
        # JS: 상품 카드 상담 신청 시 담당 사업자 자동 선택
        old_pick = """  function pickConsult(interest, detail) {
    if (interest) {"""
        new_pick = """  function pickConsult(interest, detail) {
    if (window.BPickConsent && BPickConsent.pickBusinessForInterest) { BPickConsent.pickBusinessForInterest(form, interest, detail); }
    if (interest) {"""
        if old_pick in s:
            s = s.replace(old_pick, new_pick, 1)
        # 문구 정리 (휴대폰 노출 제거)
        reps = [
            ("정수기·인터넷·TV·휴대폰 통합 상담 · B픽", "정수기·인터넷·TV 통합 상담 · B픽"),
            ("코웨이 렌탈, 인터넷·TV, 휴대폰을 한 곳에서 비교하고 무료로 상담받으세요.", "코웨이 렌탈, 인터넷·TV를 한 곳에서 비교하고 무료로 상담받으세요."),
            ("<span class=\"brand-kicker\">코웨이 · 인터넷·TV · 휴대폰</span>", "<span class=\"brand-kicker\">코웨이 · 인터넷·TV</span>"),
            ("2026년 12월 기준 · 코웨이 렌탈 · 인터넷·TV · 휴대폰", "2026년 12월 기준 · 코웨이 렌탈 · 인터넷·TV"),
            ("정수기·인터넷·휴대폰,<br>조건만 비교하면 답이 보입니다", "정수기·인터넷·TV,<br>조건만 비교하면 답이 보입니다"),
            ("코웨이 렌탈부터 인터넷·TV, 휴대폰까지 한 곳에서. 항목별 조건을 나란히 비교하고, 필요한 것만 골라 무료로 상담받으세요.", "코웨이 렌탈부터 인터넷·TV까지 한 곳에서. 항목별 조건을 나란히 비교하고, 필요한 것만 골라 무료로 상담받으세요."),
            ("인터넷·TV·휴대폰 카카오톡 상담", "인터넷·TV 카카오톡 상담"),
            ("인터넷·TV·휴대폰 <a class=\"hero-tel\"", "인터넷·TV <a class=\"hero-tel\""),
            ("코웨이·인터넷·TV·휴대폰 혜택을 한 화면에서", "코웨이·인터넷·TV 혜택을 한 화면에서"),
            ("코웨이 · 인터넷·TV · 휴대폰 한 번에", "코웨이 · 인터넷·TV 한 번에"),
            ("인터넷·TV·휴대폰 전화 상담", "인터넷·TV 전화 상담"),
            ("탭을 눌러 코웨이 정수기·가전, 인터넷·TV, 휴대폰의 12월 기준 조건을 확인하세요.", "탭을 눌러 코웨이 정수기·가전, 인터넷·TV의 12월 기준 조건을 확인하세요."),
            ("정수기·인터넷·TV·휴대폰 중 필요한 항목과 사용 환경, 원하시는 조건을 알려 주세요.", "정수기·인터넷·TV 중 필요한 항목과 사용 환경, 원하시는 조건을 알려 주세요."),
            ("상담부터 설치·개통까지 3단계", "상담부터 설치까지 3단계"),
            ("인터넷·TV·휴대폰 결합 할인도 받을 수 있나요?", "인터넷·TV 결합 할인도 받을 수 있나요?"),
        ]
        for old, new in reps:
            s = s.replace(old, new)

    # 4) 폼 스크립트 패치
    s = patch_landing_js(s, page_id.replace("landing-", ""))

    s = drop_old_footer(s)
    s = ensure_tail(s, tail_block(pl, base, "INTEGRATED" if context == "INTEGRATED" else context, page_id, consent=True, cta=cta))
    p.write_text(s, encoding="utf-8")


# =====================================================================
#  정책 화면 6종 생성
# =====================================================================
TABS = [
    ("terms", "이용약관"),
    ("privacy", "개인정보처리방침"),
    ("contract-guide", "가입 및 계약 안내"),
    ("subsidy-refund", "가입지원금 및 반환 안내"),
    ("support-faq", "고객지원 및 FAQ"),
    ("business-info", "사업자정보확인"),
]
DOC_KEYS = {
    "terms": "terms", "privacy": "privacy", "contract-guide": "contractGuide",
    "subsidy-refund": "subsidyRefund", "support-faq": "supportFaq", "business-info": "businessInfo",
}


def biz_dl(b):
    """사업자 정보 목록(고객용). 고객 화면에는 확정된 사실값만 표시한다."""
    rows = [
        ("상호", b["legalName"]),
        ("대표자", b["repName"]),
        ("사업자등록번호", b["registrationNo"]),
        ("통신판매업 신고번호", b["mailOrderNo"]),
    ]
    if b.get("medicalDeviceNo"):
        rows.append(("의료기기 판매업 신고번호", b["medicalDeviceNo"]))
    rows += [
        ("사업장 소재지", b["fullAddress"]),
        ("민원처리 주소", b.get("complaintAddress") or b["fullAddress"]),
        ("고객센터", b["phone"]),
        ("공통 이메일", b["email"]),
        ("카카오톡 채널", b["kakaoUrl"]),
        ("사업자정보확인 (공정위)", b.get("businessVerifyUrl") or ""),
    ]
    if b.get("preApprovalUrl"):
        rows.append(("온라인 판매점 사전승낙 확인 링크", b["preApprovalUrl"]))
    parts = []
    for k, v in rows:
        if not v:
            continue
        if k == "사업자정보확인 (공정위)" and str(v).startswith("https://"):
            dd = '<a class="bp-biz-link" href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (esc(v), esc(v))
        else:
            dd = esc(v)
        parts.append("<div><dt>%s</dt><dd>%s</dd></div>" % (esc(k), dd))
    return '<dl class="bp-policy-dl">' + "".join(parts) + "</dl>"


def policy_bodies(pl):
    c = pl.cfg
    C = c["COMMON"]
    R = c["BUSINESSES"]["RENTAL"]
    T = c["BUSINESSES"]["TELECOM"]
    M = c["MARKETING"]
    K = c["CONSENT"]
    APPROVED = (c["META"].get("approvalStatus") == "APPROVED")
    bodies = {}

    # ---------------- 이용약관 ----------------
    articles = [
        ("제1조 (목적 및 운영자)", "B픽몰은 상품 정보 제공, 조건 비교, 견적 및 상담 신청 서비스를 제공합니다. 운영 사업자는 페이지에 표시된 코웨이 B픽 대리점 또는 다쏜다 B픽통신점이며, 통합 페이지에서는 신청 분야에 따라 담당 사업자가 구분됩니다."),
        ("제2조 (이용과 상담)", "별도의 회원가입은 필요하지 않습니다. 이용자는 상담에 필요한 정확한 정보를 제공해 주시고, 타인의 정보를 무단으로 사용해서는 안 됩니다. 상담 요청은 원칙적으로 상품 계약·결제·개통의 확정이 아닙니다. 정식 청약 기능이 추가되는 경우에는 청약 전에 거래 조건과 계약 주체, 확인·정정 절차를 안내합니다."),
        ("제3조 (정보와 견적)", "표시 요금·혜택은 제시한 약정, 관리 방식, 설치 조건, 결합, 할인 기준 및 기준일에 따릅니다. 고객별 자격과 실제 계약 조건을 확인한 후 확정하며, 확인되지 않은 금액을 확정된 값으로 제공하지 않습니다. 약정 만료는 자동 계약 해지를 의미하지 않습니다."),
        ("제4조 (계약 당사자 및 역할)", "계약을 체결하는 사업자·상품 제공자·설치 및 A/S 주체는 개별 견적 및 정식 계약 전에 안내합니다. B픽이 판매 당사자인 경우 책임을 이행하며, 중개 또는 위탁 접수인 경우에도 법령과 실제 맡은 업무에 따른 책임을 부담합니다."),
        ("제5조 (요금·지원금)", "계약별 월 요금, 총액, 설치비, 별도 할인, 지급 주체·금액·지급일, 유지기간·반환 사유·액수와 예외는 최신으로 확인된 견적 및 개별 가입 조건에서 구분해 안내합니다. 계약 시 확인한 조건을 일방적으로 소급 변경하지 않습니다. 본사 위약금과 B픽 지원금 반환은 별도입니다."),
        ("제6조 (취소·철회·해지 및 분쟁)", "이용자는 담당 고객센터에 문의할 수 있으며, 계약 체결 사업자와 관계 법령에 따라 절차·기간·비용을 안내받습니다. 적용 법령에 따른 청약철회·환급 및 손해배상 권리를 제한하지 않으며, 정당한 청약철회에 위약금을 부당하게 요구하지 않습니다. 전자상거래 등에서의 소비자보호에 관한 법률 제17조·제18조 등에 따른 정당한 청약철회·반품권은 우선하며, 지원금 안내는 개별 혜택 조건에 한정됩니다. 단순 철회를 이유로 위약금이나 손해배상 성격의 금액을 일률적으로 부과하지 않습니다. 기존 지급액의 반환과 교체 차액 정산은 계약별 원상회복 여부와 예외를 관계 법령 및 해당 계약의 약관에 따라 안내하며, 약관의 포괄 동의로 갈음하지 않습니다."),
        ("제7조 (개인정보)", "개인정보는 별도 개인정보처리방침 및 수집·이용 고지에 따라 처리합니다. 선택 동의를 거부하셔도 기본 상담을 이용하실 수 있습니다."),
        ("제8조 (서비스 변경·민원)", "서비스 변경·중단 시 필요한 사항을 안내하고 이용자의 법적 권리를 보장합니다. 불만은 사업자별 고객센터와 공통 이메일을 통해 접수·처리합니다. 사업자는 자신의 귀책에 따른 책임을 배제하지 않습니다. 고객센터는 평일 09:00~18:00에 운영하며 온라인 문의는 24시간 접수합니다. 주말·공휴일 문의도 접수하며 상담 가능한 순서대로 회신하나, 실시간 응답은 보장하지 않습니다."),
        ("제9조 (시행 및 개정)", "시행일은 %s입니다. 변경 내용과 시행일을 쉽게 확인할 수 있도록 공지하고, 필요한 경우 개별 고지와 동의를 거칩니다. 기존에 적용된 조건과 법적 권리는 보존합니다. 준거법은 대한민국 법령이며, 분쟁 관할은 법령에 따릅니다." % (c["LEGAL_DOCS"]["terms"].get("effectiveAt") or "별도 공지일")),
    ]
    terms_html = '<section class="bp-policy-card"><p class="bp-policy-tag">비회원 상담형</p>'
    for h, body in articles:
        terms_html += '<div class="bp-article"><strong>%s</strong><p>%s</p></div>' % (esc(h), esc(body))
    if not APPROVED:
        terms_html += '<p class="bp-policy-tag warn">개정 준비 중</p><p>이 약관은 개정 절차가 완료된 후 시행됩니다.</p></section>'
    else:
        terms_html += '</section>'
    terms_html += ('<section class="bp-policy-card"><h2>운영 사업자</h2>'
                   '<h3>코웨이 B픽 대리점 (렌탈)</h3>' + biz_dl(R) +
                   '<h3>다쏜다 B픽통신점 (인터넷·IPTV)</h3>' + biz_dl(T) +
                   '<p>통합몰과 통합 랜딩은 두 사업자를 구분된 블록으로 표시하며, 상품별 랜딩·고객용 견적·상담 화면에는 해당 사업자의 약관이 적용됩니다.</p></section>')
    bodies["terms"] = terms_html

    # ---------------- 개인정보처리방침 (사업자별 생성) ----------------
    combo_purpose_ko = {
        "RENTAL>TELECOM": "코웨이 렌탈을 상담한 고객에게 다쏜다 B픽통신점이 인터넷·IPTV 상품·프로모션을 안내하고 상담을 권유합니다.",
        "TELECOM>RENTAL": "인터넷·IPTV를 상담한 고객에게 코웨이 B픽 대리점이 코웨이 렌탈 상품·프로모션을 안내하고 상담을 권유합니다.",
        "TELECOM>MOBILE": "인터넷·IPTV를 상담한 고객에게 다쏜다 B픽통신점이 휴대폰 상품·프로모션을 안내합니다.",
        "MOBILE>TELECOM": "휴대폰을 상담한 고객에게 다쏜다 B픽통신점이 인터넷·IPTV 상품·프로모션을 안내합니다.",
        "RENTAL>MOBILE": "코웨이 렌탈을 상담한 고객에게 다쏜다 B픽통신점이 휴대폰 상품·프로모션을 안내합니다.",
        "MOBILE>RENTAL": "휴대폰을 상담한 고객에게 코웨이 B픽 대리점이 코웨이 렌탈 상품·프로모션을 안내하고 상담을 권유합니다.",
    }

    def cross_marketing_policy_html(business_id):
        cs = K["optional"]["crossShare"]
        combos = [c for c in cs["combinations"] if business_id in (c["fromBusinessId"], c["toBusinessId"])]
        rows = "".join(
            '<li data-bp-policy-combo="%s"><strong>%s → %s</strong> (%s: %s → %s, 대상 사업자 %s) · 목적: %s · 제공 항목: %s · 보유기간: %s · 현재 상태: 시행 전</li>' % (
                esc(c["id"]), esc(c["fromBusinessName"]), esc(c["toBusinessName"]),
                esc("제3자 제공" if c["transferType"] == "THIRD_PARTY_PROVISION" else "동일 사업자 내 상품 간 이용"),
                esc(c["fromProductLabel"]), esc(c["toProductLabel"]), esc(c["toBusinessName"]),
                esc(combo_purpose_ko.get(c["id"], c["purpose"]).rstrip(".")),
                esc(", ".join(c["items"])), esc(c["retention"])
            ) for c in combos
        )
        return (
            '<h4>교차마케팅(선택 동의) 조합별 제공·이용 안내</h4>'
            '<p>선택한 조합에 한해 보내는 사업자가 받는 사업자에게 최소 항목(성명(필요한 경우), 연락처, 관심 상품)을 코웨이 렌탈·인터넷·IPTV·휴대폰 상품·프로모션 안내 및 상담 권유 목적으로 제공·이용하는 것에 동의합니다. 각 조합의 목적·대상 사업자·제공 항목·보유기간은 아래와 같이 구분되며, 동의하지 않으셔도 상담·가입에 불이익이 없습니다.</p>'
            '<ul>' + rows + '</ul>'
            '<p><strong>언제든 철회 가능</strong> — 고객센터(010-8817-2515 · 010-6442-2516), 공통 이메일(bpick88s@gmail.com), 각 사업자 카카오톡 채널로 언제든 철회를 요청하실 수 있습니다. 철회 요청을 접수한 시점부터 해당 조합의 교차마케팅(이용·제3자 제공·광고 발송)을 즉시 중단하고 관련 기록을 지체 없이 파기하며, 처리 결과는 14일 이내에 알려 드립니다. 철회는 상담·가입에 불이익이 없습니다.</p>'
            '<p><small>교차마케팅 동의는 선택 항목이며 기본값은 선택하지 않은 상태입니다. 현재는 모든 조합의 처리관계 확인과 계약이 완료되기 전까지 교차마케팅을 위한 제공·이용을 시행하지 않으며, 동의하지 않으셔도 상담·가입에 불이익이 없습니다.</small></p>'
        )

    def privacy_section(b):
        rows = K["retention"]["legalRecords"]
        legal_li = "".join("<li>%s: %s</li>" % (esc(x["kind"]), ("%d개월" % x["months"] if x["months"] < 60 else "%d년(%d개월)" % (x["months"] // 12, x["months"]))) for x in rows)
        out = []
        out.append('<section class="bp-policy-card" id="%s">' % esc(b["businessInfoAnchor"]))
        out.append('<p class="bp-policy-tag">%s</p>' % esc(b["legalName"]))
        out.append('<h2>%s 개인정보처리방침</h2>' % esc(b["legalName"]))
        complaint_txt = b.get("complaintAddress") or b["fullAddress"]
        out.append('<h3>1. 개인정보처리자</h3><p>%s, 대표 %s, %s, 고객센터 %s · 공통 이메일 %s. 민원처리 주소: %s. 통합 페이지에서는 문의 분야에 따라 담당 사업자를 구분하며, 문의하신 사업자가 해당 개인정보를 처리합니다.</p>' % (
            esc(b["legalName"]), esc(b["repName"]), esc(b["fullAddress"]), esc(b["phone"]), esc(C["commonEmail"]), esc(complaint_txt)))
        out.append('<h3>2. 목적·항목·근거</h3><p>문의 회신 및 견적 상담을 위해 성명(필요한 경우), 연락처, 희망 상품을 수집합니다. 설치 가능 여부 확인이 필요한 경우에는 시·구 또는 필요한 주소 범위와 현재 이용 조건을 단계적으로 요청합니다. 기본 상담은 동의를 근거로 하며, 계약 체결 요청에 따른 조치나 법적 보존 등 동의 외 근거를 사용하는 부분은 항목별로 별도 안내합니다. 자유 기재란에는 주민등록번호·계좌번호·인증번호·건강정보 등을 입력하지 마세요.</p>')
        out.append('<h3>3. 보유기간</h3><p>일반 상담정보는 상담 종료일로부터 90일 동안 보관한 후 지체 없이 파기합니다. 상담 종료는 정상 종결, 고객의 거절·철회 또는 마지막 회신 요청 후 30일 무응답을 기준으로 합니다. 목적이 소멸하면 법적 보존 근거가 없는 정보는 지체 없이 파기하고, 보유기간 연장을 위한 반복 연락은 하지 않습니다. 마케팅 동의 정보는 유효한 동의일부터 최대 2년 동안 처리하며, 철회 또는 목적 소멸 중 먼저 도래하는 시점까지 처리합니다. 기간을 연장하려면 별도의 적법한 근거가 필요합니다. 이 기간은 B픽의 자체 보유기간이며 법정 2년 수신동의 확인 주기와 구분됩니다.</p>')
        out.append('<p>계약·청약철회·결제·공급·분쟁 기록과 보안기록은 법적 근거와 기간에 따라 분리해 보관합니다. 동의 증빙의 별도 보존기간은 적법한 근거를 확인한 후 안내하며, 무기한으로 보관하지 않습니다. 법정 보존 기록은 마케팅에 재사용하지 않습니다.</p><ul>' + legal_li + '</ul><p><small>위 기간은 전자상거래법 시행령 제6조에 따라 실제 해당하는 거래기록에 적용되는 기간이며, 단순 상담 개인정보 전체에 적용되지 않습니다. 접근권한 부여·변경·말소 내역은 최소 3년, 정보주체를 제외한 시스템 접속자 로그는 최소 1년(5만 명 이상·고유식별정보·민감정보·기간통신사업자 해당 시 최소 2년) 동안 보관합니다.</small></p>')
        out.append('<h3>4. 제3자 제공</h3><p>원칙적으로 별도의 법적 근거 없이 개인정보를 외부에 제공하지 않습니다. 실제로 제공하는 경우에는 제공 전에 받는 분(법인)·목적·항목·보유기간·거부권을 안내하고 필요한 별도 동의를 받습니다. 관련 정보가 확정되지 않은 경우에는 제공 기능을 운영하지 않습니다.</p>')
        out.append(cross_marketing_policy_html(b["businessId"]))
        out.append('<h3>5. 처리위탁</h3><p>개인정보 처리 업무를 외부에 위탁하는 경우에는 수탁자의 명칭, 위탁 업무, 재수탁자, 연락 경로와 감독 근거를 이 방침에 안내합니다. 위탁이 확인되는 경우 개인정보 보호법 제26조제3항에 따라 위탁 업무와 수탁자를 개별 안내하고, 수탁자가 위탁 목적 밖으로 개인정보를 이용하거나 제공하지 못하도록 관리·감독합니다(같은 법 제26조제5항).</p>')
        out.append('<h3>6. 국외이전</h3><p>개인정보를 국외로 이전하거나 국외에서 처리·보관하는 경우에는 이전되는 항목, 국가, 시기·방법, 받는 자, 이용 목적, 보유기간과 거부 방법·효과를 이 방침에 안내합니다. 정보주체와의 계약 체결·이행에 필요한 국외 처리위탁·보관의 경우에는 개인정보 보호법 제28조의8제1항제3호 및 같은 조 제2항에 따라 처리방침에 공개하거나 대통령령이 정한 방법으로 알립니다. 해당하지 않는 국외이전은 별도 동의나 법령이 허용한 다른 근거를 갖춘 경우에만 시행하며, 독립된 제3자 제공에는 위 예외를 적용하지 않습니다.</p>')
        out.append('<h3>7. 파기</h3><p>목적이 달성되거나 보유기간이 끝나면 지체 없이 파기합니다. 법정 보존 기록은 별도로 분리해 접근을 제한하고 그 근거·항목·기간을 관리합니다. 전자파일은 복구하기 어렵도록 삭제하고 종이는 파쇄합니다. 저장 시트, 메일 알림, 다운로드 파일, 백업 및 휴지통에 남은 사본도 함께 삭제합니다.</p>')
        out.append('<h3>8. 이용자 권리</h3><p>열람, 정정·삭제, 처리정지 및 동의 철회 등 법정 권리를 개인정보 담당 이메일(%s) 또는 고객센터(%s)를 통해 행사하실 수 있습니다. 본인 또는 적법한 대리인인지 확인한 후 법적 절차에 따라 처리합니다. 만 14세 미만 아동의 개인정보는 직접 수집하지 않는 것을 원칙으로 하며, 필요한 경우 법정대리인의 동의와 확인 절차를 거칩니다.</p>' % (esc(C["commonEmail"]), esc(b["phone"])))
        out.append('<h3>9. 안전성 확보 및 사고 대응</h3><p>개인정보의 안전한 관리와 권리 보호를 위해 필요한 기술적·관리적·물리적 보호조치를 시행하고, 법정 통지·신고와 피해 구제 절차를 이행합니다. 사업주 복헌수는 개인정보 보호법 제30조의3에 따른 개인정보 보호의 최종 책임자로서 인력·예산·관리조치를 마련합니다.</p><p>개인정보의 분실·도난·유출·위조·변조·훼손에 대비해 즉시 접근 차단, 증거 보존, 영향 범위 조사와 피해 최소화, 회수·삭제 및 보호책임자·대표 보고 절차를 운영합니다. 개인정보 유출이 확정된 경우에는 개인정보 보호법 제34조제1항 및 시행령 제39조에 따라 지체 없이, 법정 시한인 72시간 이내에 통지합니다(부득이한 사유가 있는 경우는 법령에 따릅니다). 통지에는 유출 항목, 시점·경위, 피해 최소화 방법, 대응·구제 절차, 담당 연락처, 손해배상·법정손해배상·분쟁조정 권리와 행사 방법을 포함합니다. 유출 가능성을 알게 된 경우에도 같은 법 제34조제2항 및 시행령 제39조의2·제39조의3에 따라 해당 시점부터 72시간 이내에 가능성 통지를 하고, 추가 통지 예정 사실과 실제 유출이 아님이 확인되면 즉시 통지합니다. 시행령 제40조에 따른 신고 요건에 해당하면 그 시한(해당 시 72시간 이내)에 따라 신고합니다.</p>')
        out.append('<h3>10. 자동 수집</h3><p>견적 페이지에서는 이용자가 선택한 값을 이용자의 브라우저에만 저장(localStorage)하며, 이를 통해 상담 화면을 편리하게 이용하실 수 있습니다. 쿠키·로컬 저장소·서버 접속기록·분석 도구·유입 파라미터를 통해 자동으로 수집되는 정보가 있는 경우에는 그 목적, 항목, 보유기간, 거부 방법을 이 방침에 안내합니다. 개인을 식별할 수 있는 정보는 주소(URL)나 분석 도구에 포함하지 않습니다.</p>')
        eff = c["LEGAL_DOCS"]["privacy"].get("effectiveAt") or "별도 공지일"
        out.append('<h3>11. 보호책임자 및 권익침해</h3><p>개인정보 보호책임자: 복헌수 / %s / 고객센터 %s. 개인정보 침해 신고는 개인정보침해신고센터(privacy.kisa.or.kr / 118), 개인정보 분쟁조정은 개인정보분쟁조정위원회(kopico.co.kr / 1833-6972)를 이용하실 수 있습니다. 시행일 %s입니다. 변경 이력과 이전 버전은 요청 시 확인하실 수 있습니다.</p>' % (esc(C["commonEmail"]), esc(b["phone"]), esc(eff)))
        if not APPROVED:
            out.append('<p class="bp-policy-tag warn">개정 준비 중</p><p>이 개인정보처리방침은 개정 절차가 완료된 후 시행됩니다.</p>')
        out.append('</section>')
        return "".join(out)

    privacy_intro = ('<section class="bp-policy-card"><h2>사업자별 개인정보처리방침 안내</h2>'
                     '<p>개인정보처리방침은 사업자별로 제공합니다. 아래에서 해당 사업자의 방침을 확인해 주세요. 통합 페이지에서는 문의 분야(코웨이 렌탈 / 인터넷·IPTV)에 따라 담당 사업자를 구분하며, 두 사업자는 같은 대표가 운영하지만 문의하신 사업자가 해당 개인정보를 각각 처리합니다. 제3자 제공·처리위탁·국외이전이 필요한 경우에는 아래 방침에 따라 안내하고 법령상 요건을 갖추어 시행합니다.</p>'
                     '<div class="bp-policy-biz-tabs"><a href="#rental">코웨이 B픽 대리점</a><a href="#telecom">다쏜다 B픽통신점</a></div>'
                     '<p><a href="support-faq.html">개인정보 열람·정정·삭제·처리정지·동의 철회 안내 보기 →</a></p></section>')
    bodies["privacy"] = privacy_intro + privacy_section(R) + privacy_section(T)

    # ---------------- 가입 및 계약 안내 ----------------
    cg = []
    cg.append('<section class="bp-policy-card"><h2>상담·가입 절차</h2>'
              '<ol>'
              '<li>단순 정보 조회 (개인정보 입력 없음)</li>'
              '<li>상담 신청 — 담당 사업자를 선택합니다. 통합 페이지에서는 상품을 먼저 선택하며, 상품을 선택하지 않으면 담당 사업자가 정해지지 않아 입력과 제출이 진행되지 않습니다.</li>'
              '<li>필수 동의 및 법적 근거 확인 — 필수 상담 동의만으로 정상 접수되며, 회원가입과 자동 광고 수신은 기본으로 설정되지 않습니다.</li>'
              '<li>상담 내용 저장</li><li>상세 견적 안내</li>'
              '<li>필요한 경우 상대방(제공받는 자) 특정 및 별도 제공 동의</li>'
              '<li>본사 공식 계약 및 본인 인증</li><li>가입지원금 고지 확인</li><li>사후관리</li></ol>'
              '<p>신청하신 상품의 상담, 견적, 계약 이행, 설치일 안내, 지원금 지급, 필요한 사후관리 연락은 해당 목적과 적법한 근거 범위에서 처리하며 광고를 함께 보내지 않습니다. 상담 요청은 원칙적으로 상품 계약·결제·개통의 확정이 아닙니다.</p></section>')
    cg.append('<section class="bp-policy-card"><h2>계약 당사자·역할</h2>'
              '<p>계약을 체결하는 사업자, 상품 제공자, 설치 및 A/S 주체는 개별 견적과 정식 계약 전에 안내합니다. 실제 계약을 체결하기 전에 담당 사업자의 역할과 계약 조건을 개별적으로 안내하며, 통합 상담을 운영하는 사업자와 상품별 판매·중개·위탁 접수 역할은 상품별로 구분해 안내합니다.</p>'
              '<p>복수 상품은 담당 사업자별로 신청, 고지, 동의, 저장을 분리하며, 고객이 선택하지 않은 사업자에게 임의로 귀속하거나 두 사업자의 정보를 일괄 공유하지 않습니다.</p>'
              '<p>휴대폰 신규 접수와 개통은 온라인 판매점 사전승낙서 발급 등 준비가 완료될 때까지 중단하고 있으며, 준비가 완료된 후 관련 기준을 확인해 별도로 안내합니다.</p></section>')
    cg.append('<section class="bp-policy-card"><h2>계약별 가입조건·지원금 확인</h2>'
              '<p>가입지원금 조건 확인은 개인정보 수집·이용 동의와 구분해 처리합니다. 고객님의 ‘지원금 조건을 확인했습니다’ 회신은 개인정보 동의로 자동 전환되지 않습니다.</p>'
              '<h3>코웨이 렌탈 — 가입지원금 반환 핵심 조건</h3>'
              '<ul><li>실제 지원금 금액은 설치 후 14일이 지난 뒤 지급됩니다.</li>'
              '<li>설치 후 14일 이내에 철회하거나 교체하면 지급받은 지원금을 반환하거나 차액을 정산해야 합니다.</li>'
              '<li>설치일부터 1년이 되는 날까지 해지하는 경우 반환 대상입니다.</li>'
              '<li>12번째 납부예정일까지 최초 12회분을 납부하지 않으면 반환 대상입니다.</li>'
              '<li>3개월 연속 연체하면 전액 반환해야 합니다.</li>'
              '<li>제품 하자나 본사 사정으로 계약이 종료된 경우는 예외입니다.</li>'
              '<li>본사 약정에 따른 비용은 별도입니다.</li></ul>'
              '<p>약정 기간을 계산할 때 2월 29일은 평년에는 2월 28일로 봅니다. 자세한 반환 기준과 절차는 <a href="subsidy-refund.html">가입지원금 및 반환 안내</a>에서 확인해 주세요.</p>'
              '<p>고객님께는 ‘지원금 조건을 확인했습니다’ 회신을 요청드리며, 휴대폰 문자 인증 등 별도 절차를 강제하지 않습니다. 지원금 조건 확인 회신은 개인정보 수집·이용 동의와 별개입니다. 본사 위약금과 B픽 지원금 반환은 별도입니다.</p>'
              '<h3>인터넷·IPTV — 가입 혜택과 반환 기준</h3>'
              '<ul><li>가입 혜택은 기본 제공 혜택과 추가 혜택, 현금과 상품권을 구분해 안내하며 서로 대조해 확인하실 수 있습니다.</li>'
              '<li>회선별로 유지해야 하는 기간과 요금제 하향·해지가 가능한 시점이 다릅니다.</li>'
              '<li>요금 미납 또는 일시정지가 발생하면 혜택 반환 기준이 달라질 수 있습니다.</li>'
              '<li>혜택 반환의 근거·금액·예외는 상품별로 안내하며, 통신사 약정에 따른 위약금은 별도입니다.</li></ul>'
              '<p>표시 요금은 3년 약정·부가세 포함 기준이며 결합·설치비·셋톱박스·프로모션 조건에 따라 달라질 수 있습니다. 실제 적용 조건은 상담 시 최신 기준으로 다시 확인합니다.</p>'
              '<h3>휴대폰 (준비 중)</h3>'
              '<p>휴대폰 신규 접수와 개통은 온라인 판매점 사전승낙서 발급 등 준비가 완료될 때까지 중단하고 있습니다. 준비가 완료되면 관련 기준을 확인한 뒤 안내해 드립니다.</p>'
              '<p>지원금 반환 금액은 실제 계약 조건과 고객님께 안내한 내용을 기준으로 산정하며, 안내 당시의 고지 내용을 보존합니다. 조건이 달라지는 경우에는 다시 확인해 안내합니다.</p></section>')
    cg.append('<section class="bp-policy-card"><h2>취소·청약철회·해지·분쟁</h2>'
              '<p>이용자는 담당 고객센터에 문의할 수 있으며, 계약 체결 사업자와 관계 법령에 따라 절차·기간·비용을 안내받습니다. 적용 법령에 따른 청약철회·환급 및 손해배상 권리를 제한하지 않으며, 정당한 청약철회에 위약금을 부당하게 요구하지 않습니다.</p>'
              '<p>기존 지급액의 반환과 교체 차액 정산은 계약별 원상회복 여부와 예외를 관계 법령 및 해당 계약의 약관에 따라 안내하며, 약관의 포괄 동의로 갈음하지 않습니다.</p>'
              '<p>문의: 코웨이 B픽 대리점 ' + esc(R["phone"]) + ' · 다쏜다 B픽통신점 ' + esc(T["phone"]) + ' · 공통 이메일 ' + esc(C["commonEmail"]) + '</p></section>')
    cg.append('<section class="bp-policy-card"><h2>교차마케팅 동의·철회 (선택)</h2>'
              '<p>코웨이·인터넷·IPTV·휴대폰 간 교차마케팅은 <strong>선택 동의</strong>이며 기본값은 선택하지 않은 상태입니다. 조합별로 제3자 제공 목적, 대상 사업자(코웨이 B픽 대리점 / 다쏜다 B픽통신점), 제공 항목, 보유기간을 나누어 안내합니다. 동의하지 않으셔도 상담·가입에 불이익이 없습니다.</p>'
              '<ul><li>코웨이 B픽 대리점 → 다쏜다 B픽통신점: 코웨이 렌탈 상담 고객에게 인터넷·IPTV 상품·프로모션 안내 (제3자 제공)</li>'
              '<li>다쏜다 B픽통신점 → 코웨이 B픽 대리점: 인터넷·IPTV 상담 고객에게 코웨이 렌탈 상품·프로모션 안내 (제3자 제공)</li>'
              '<li>다쏜다 B픽통신점 내 인터넷·IPTV ↔ 휴대폰: 같은 사업자 내 상품 간 교차 안내 (휴대폰은 사전승낙서 발급과 재개 준비 전까지 시행하지 않습니다)</li>'
              '<li>코웨이 B픽 대리점 → 다쏜다 B픽통신점(휴대폰): 사전승낙서 발급과 재개 준비 전까지 시행하지 않습니다</li>'
              '<li>다쏜다 B픽통신점(휴대폰) → 코웨이 B픽 대리점: 휴대폰 상담 고객에게 코웨이 렌탈 상품·프로모션 안내 (제3자 제공, 휴대폰 판매·접수 재개 전까지 시행하지 않습니다)</li></ul>'
              '<p><strong>철회:</strong> 고객센터(010-8817-2515 · 010-6442-2516) · 공통 이메일(bpick88s@gmail.com) · 각 사업자 카카오톡 채널로 언제든 철회하실 수 있습니다. 철회 요청을 접수한 시점부터 해당 조합의 교차마케팅(이용·제3자 제공·광고 발송)을 즉시 중단하고 처리 결과를 14일 이내에 알려 드립니다.</p>'
              '<p>교차마케팅을 위한 제공·이용은 현재 시행 전이며, 처리관계 확인과 계약이 완료된 조합부터 시행합니다. 시행 전에는 어떤 조합도 교차마케팅에 이용되지 않습니다.</p></section>')
    bodies["contract-guide"] = "".join(cg)

    # ---------------- 가입지원금 및 반환 안내 ----------------
    sr = []
    sr.append('<section class="bp-policy-card"><h2>안내 원칙</h2>'
              '<p>이 페이지는 가입지원금(지원금) 반환 기준을 한곳에 모아 안내하는 페이지이며, 개별 계약의 조건이 우선합니다. 본사 위약금과 B픽 지원금 반환은 별도입니다.</p></section>')
    sr.append('<section class="bp-policy-card"><h2>코웨이 렌탈 — 지원금 반환 기준</h2>'
              '<ul>'
              '<li>실제 지원금 금액은 설치 후 14일이 지난 뒤 지급됩니다.</li>'
              '<li>설치 후 14일 이내에 철회하거나 교체하면 지급받은 지원금을 반환하거나 차액을 정산해야 합니다.</li>'
              '<li>설치일부터 1년이 되는 날까지 해지하는 경우 반환 대상입니다.</li>'
              '<li>12번째 납부예정일까지 최초 12회분을 납부하지 않으면 반환 대상입니다.</li>'
              '<li>3개월 연속 연체하면 전액 반환해야 합니다.</li>'
              '<li>제품 하자나 본사 사정으로 계약이 종료된 경우는 예외입니다.</li>'
              '<li>본사 약정에 따른 비용은 별도입니다.</li>'
              '<li>약정 기간을 계산할 때 2월 29일은 평년에는 2월 28일로 봅니다.</li>'
              '</ul>'
              '<p>고객님께는 ‘지원금 조건을 확인했습니다’ 회신을 요청드리며, 모바일 체크 등 별도 절차를 강제하지 않습니다. 지원금 조건 확인 회신은 개인정보 수집·이용 동의와 별개이며, 법령에 따른 청약철회 권리를 제한하지 않습니다.</p></section>')
    sr.append('<section class="bp-policy-card"><h2>인터넷·IPTV — 가입 혜택 반환</h2>'
              '<ul><li>가입 혜택은 기본 제공 혜택과 추가 혜택, 현금과 상품권을 구분해 안내하며 서로 대조해 확인하실 수 있습니다.</li>'
              '<li>회선별로 유지해야 하는 기간과 요금제 하향·해지가 가능한 시점이 다릅니다.</li>'
              '<li>요금 미납 또는 일시정지가 발생하면 혜택 반환 기준이 달라질 수 있습니다.</li>'
              '<li>혜택 반환의 근거·금액·예외는 상품별로 안내하며, 통신사 약정에 따른 위약금은 별도입니다.</li></ul>'
              '<p>사은품·설치비 지원 등 가입 혜택은 일정 기간 서비스를 유지하는 조건으로 지급됩니다. 개통 후 해지, 요금제 하향, 자동이체(전자청구)를 지로 납부로 변경, 결합 해지 등의 경우 혜택이 반환될 수 있습니다. 해지 최대 12개월, 요금제 하향 9~12개월 기준이며 통신사별로 다릅니다.</p>'
              '<p>통신사별 상세 기준은 <a href="../internet/">인터넷·TV 고객 견적 페이지</a>의 ‘지원금 환수 안내’에서 확인할 수 있습니다.</p></section>')
    sr.append('<section class="bp-policy-card"><h2>휴대폰 (준비 중)</h2>'
              '<p>휴대폰 신규 접수와 개통은 온라인 판매점 사전승낙서 발급 등 준비가 완료될 때까지 중단하고 있으며, 그 전까지 휴대폰 관련 가입지원금 안내·발송·접수는 하지 않습니다.</p></section>')
    sr.append('<section class="bp-policy-card"><h2>법정 권리 우선</h2>'
              '<p>전자상거래 등에서의 소비자보호에 관한 법률 제17조·제18조 등에 따른 정당한 청약철회·반품권은 우선하며, 지원금 안내는 개별 혜택 조건에 한정됩니다. 단순 철회를 이유로 위약금이나 손해배상 성격의 금액을 일률적으로 부과하지 않으며, 기존 지급액의 반환과 교체 차액 정산은 계약별 원상회복 여부와 예외를 관계 법령 및 해당 계약의 약관에 따라 안내합니다.</p></section>')
    bodies["subsidy-refund"] = "".join(sr)

    # ---------------- 고객지원 및 FAQ ----------------
    faq_coway = [
        ("반값 할인은 얼마 동안 적용되나요?", "정수기·공기청정기·비데는 <b>3년 약정 3개월, 5년 6개월, 6년 9개월, 7년 12개월</b> 반값입니다. 침대군(매트리스·프레임)은 <b>5년 6개월, 7년 12개월, 9년 15개월</b>, 아이콘2 리퍼브는 <b>3년 3개월, 5년 6개월, 6년 18개월</b>(7년 약정 없음)입니다."),
        ("정수기 순신규 +3개월과 결합플러스 +3개월은 무엇인가요?", "정수기 순신규는 최근 6개월 동안 코웨이 관리계정이 없던 고객이 정수기를 새로 렌탈할 때 반값 기간이 3개월 추가되는 혜택입니다(3년 6·5년 9·6년 12·7년 15개월). 결합플러스는 주문월 1일 기준 코웨이 렌탈 3계정 이상에 결합요금제(5%)를 적용해 추가 렌탈할 때 반값 3개월이 추가됩니다(2026.12.30~2027.1.27). 두 혜택은 서로 중복 적용되지 않습니다."),
        ("동시구매·결합요금제 할인도 있나요?", "네. 코웨이 렌탈을 2대 이상 함께 하면 <b>동시구매요금제</b>(신규렌탈 10%·재렌탈 6%), 기존 코웨이 렌탈 고객이 결합요금제를 적용하면 <b>결합요금제</b>(신규렌탈 5%·재렌탈 3%) 할인이 적용됩니다. 두 할인은 함께 적용되지 않으며, 적용 기준가와 중복 가능 조합은 상담 시 확인해 드립니다."),
        ("반값 할인과 타사보상을 함께 받을 수 있나요?", "주요 프로모션과 타사보상은 일부 중복이 제한됩니다. 순신규·결합플러스 3개월 추가는 타사보상과 함께 적용되지 않고, 동시구매와 결합요금제도 함께 적용되지 않습니다. 같은 제품과 약정으로 첫 1년 납부액과 약정 기간 전체 납부액을 각각 비교해 보시는 게 좋습니다."),
        ("제휴카드 할인은 어떻게 적용되나요?", "1월 제휴카드 프로모션은 카드사 공지에 따라 달라집니다. 카드 종류와 전월 이용 실적, 할인 한도에 따라 달라지므로 공지되는 대로 상담 시 안내해 드립니다."),
        ("방문관리와 자가관리는 무엇이 다른가요?", "방문관리는 정해진 주기(예: 2개월·4개월·6개월)에 관리사가 방문하는 방식이고, 자가관리는 고객이 직접 관리하는 방식입니다. 관리 방식에 따라 월 렌탈료가 달라집니다."),
        ("약정 중 해지하면 위약금이 있나요?", "의무사용기간 중 해지하면 기본 위약금과 할인받은 금액에 대한 프로모션 위약금이 청구됩니다. 계약 전 상세 조건을 함께 확인해 주세요."),
        ("타사 정수기를 쓰고 있는데 타사보상을 받을 수 있나요?", "네. 대상 모델에 한해 <b>정수기 약정할인가 10% 할인 + 1년간 월 2만원 추가 할인</b>(일부 스탠드는 월 10,000원, 얼음 데스크탑은 10%만)이 적용됩니다. 공기청정기·비데는 약정할인가 10% 할인입니다. 타사보상 대상은 설치 당일 기존 제품이 설치 장소에 있어야 하고 인증번호를 확인할 수 있어야 합니다. 정확한 조건은 상담 시 안내해 드립니다."),
        ("상담과 견적에 비용이 있나요?", "상담과 견적은 무료입니다. 조건을 비교해 보시고 결정하셔도 됩니다."),
    ]
    faq_net = [
        ("요금은 어떤 기준으로 표시되나요?", "3년 약정·부가세 포함 기준(요금 기준 2026-12-21)입니다. 결합·설치비·셋톱박스·프로모션 조건에 따라 달라질 수 있습니다."),
        ("인터넷·TV 예상 사은품은 어떻게 정해지나요?", "통신사·상품 유형(인터넷 단독 / 인터넷+TV)·속도별 사은품 범위를 1만 원 단위로 안내합니다(상품권 포함). 가입 시점과 조건에 따라 달라질 수 있고, 소호·TV 단독 등 표에 없는 조건은 상담 시 안내해 드립니다."),
        ("인터넷·TV 혜택이 반환되는 경우가 있나요?", "사은품·설치비 지원 등 가입 혜택은 일정 기간 서비스를 유지하는 조건으로 지급됩니다. 개통 후 해지, 요금제 하향, 자동이체(전자청구)를 지로 납부로 변경, 결합 해지 등의 경우 혜택이 반환될 수 있습니다. 해지 최대 12개월, 요금제 하향 9~12개월 기준이며 통신사별로 다릅니다."),
        ("인터넷·TV 결합 할인도 받을 수 있나요?", "네. 통신사 공식 결합 할인 기준으로 상담 시 안내해 드립니다. 결합 가능한 상품과 신청 기한 등 세부 조건도 함께 확인해 드립니다."),
        ("알뜰브랜드와 소호(사업자)도 상담되나요?", "네. KT 스카이라이프, LG 헬로비전, SK B tv POP 같은 알뜰브랜드와 사업장용 SK소호·LG소호까지 상담해 드립니다. 소호는 상담 시 조건을 안내해 드립니다."),
        ("인터넷 단독이나 TV만 원해도 되나요?", "인터넷 단독 요금은 통신사별로 안내하고 있고, TV 단독 등 표에 없는 조건은 상담 시 확인해 드립니다."),
        ("설치비나 셋톱박스 비용이 있나요?", "설치비·셋톱박스 조건은 통신사·상품·가입 조건에 따라 달라집니다. 상담 시 현재 기준으로 안내해 드립니다."),
        ("상담과 견적에 비용이 있나요?", "상담과 견적은 무료입니다. 조건을 비교해 보시고 결정하셔도 됩니다."),
    ]
    sf = []
    sf.append('<section class="bp-policy-card"><h2>고객센터</h2>'
              '<div class="bp-policy-dl">'
              '<div><dt>코웨이 B픽 대리점</dt><dd>' + esc(R["phone"]) + ' · <a href="' + esc(R["kakaoUrl"]) + '" target="_blank" rel="noopener noreferrer">카카오톡 상담</a></dd></div>'
              '<div><dt>다쏜다 B픽통신점</dt><dd>' + esc(T["phone"]) + ' · <a href="' + esc(T["kakaoUrl"]) + '" target="_blank" rel="noopener noreferrer">카카오톡 상담</a></dd></div>'
              '<div><dt>공통 이메일</dt><dd><a href="mailto:' + esc(C["commonEmail"]) + '">' + esc(C["commonEmail"]) + '</a></dd></div>'
              '<div><dt>개인정보 보호책임자</dt><dd>' + esc(C["privacyOfficer"]) + '</dd></div>'
              '<div><dt>상담 시간</dt><dd>' + esc(C["supportHours"]) + ' · ' + esc(C["onlineIntakeHours"]) + '</dd></div>'
              '<div><dt>주말·공휴일</dt><dd>' + esc(C["weekendReplyPolicy"]) + '</dd></div>'
              '</div></section>')
    sf.append('<section class="bp-policy-card"><h2>민원 접수·처리</h2>'
              '<ol><li>담당 사업자 고객센터 또는 공통 이메일로 문의·불만을 접수합니다.</li>'
              '<li>담당 사업자가 내용을 확인하고 접수된 연락처로 회신합니다.</li>'
              '<li>계약·철회·분쟁은 계약 체결 사업자와 관계 법령에 따른 절차·기간·비용을 안내합니다.</li></ol>'
              '<p>광고성 정보 수신 동의·거부·철회 처리 결과는 14일 이내에 발신자, 의사표시의 구체적 날짜(YYYY-MM-DD), 처리 결과를 광고 없이 통지합니다. 2년마다 수신동의 여부를 확인합니다(동의한 날짜와 전송자·유지/철회 방법 안내).</p>'
              '<p>개인정보 열람·정정·삭제·처리정지·동의 철회는 공통 이메일 또는 사업자별 고객센터로 요청할 수 있습니다.</p></section>')
    faq_html = '<section class="bp-policy-card"><h2>자주 묻는 질문 — 코웨이 렌탈</h2>'
    for q, a in faq_coway:
        faq_html += '<div class="bp-article"><strong>%s</strong><p>%s</p></div>' % (esc(q), a)
    faq_html += '</section><section class="bp-policy-card"><h2>자주 묻는 질문 — 인터넷·IPTV</h2>'
    for q, a in faq_net:
        faq_html += '<div class="bp-article"><strong>%s</strong><p>%s</p></div>' % (esc(q), a)
    faq_html += '<p><small>위 내용은 안내 기준이며, 조건이 달라지면 최신 기준으로 다시 확인해 주세요.</small></p></section>'
    sf.append(faq_html)
    bodies["support-faq"] = "".join(sf)

    # ---------------- 사업자정보확인 ----------------
    bi = []
    bi.append('<section class="bp-policy-card"><h2>코웨이 B픽 대리점</h2><div id="rental"></div>' + biz_dl(R) + '</section>')
    bi.append('<section class="bp-policy-card"><h2>다쏜다 B픽통신점</h2><div id="telecom"></div>' + biz_dl(T) + '</section>')
    bi.append('<section class="bp-policy-card"><h2>공통 정보</h2><div class="bp-policy-dl">'
              '<div><dt>공통 이메일</dt><dd>' + esc(C["commonEmail"]) + '</dd></div>'
              '<div><dt>개인정보 보호책임자</dt><dd>' + esc(C["privacyOfficer"]) + ' (각 사업자에 적용)</dd></div>'
              '<div><dt>고객센터 운영시간</dt><dd>' + esc(C["supportHours"]) + '</dd></div>'
              '<div><dt>온라인 문의</dt><dd>' + esc(C["onlineIntakeHours"]) + '</dd></div>'
              '<div><dt>주말·공휴일</dt><dd>' + esc(C["weekendReplyPolicy"]) + '</dd></div>'
              '<div><dt>호스팅서비스 제공자</dt><dd>' + esc(C.get("hostingProvider") or "별도 안내") + '</dd></div>'
              '</div></section>')
    bi.append('<section class="bp-policy-card"><h2>안내</h2>'
              '<p>위 사업자 정보는 사업자등록증과 신고증에 기재된 내용을 기준으로 하며, 변경이 있는 경우 지체 없이 반영합니다. 각 사업자의 사업자정보는 공정위 홈페이지의 ‘사업자정보확인’ 링크에서도 확인하실 수 있습니다.</p></section>')
    bodies["business-info"] = "".join(bi)

    return bodies


def policy_page(pl, key, body):
    c = pl.cfg
    doc = c["LEGAL_DOCS"][DOC_KEYS[key]]
    tabs = "".join(
        '<a href="%s.html"%s>%s</a>' % (k, ' aria-current="page"' if k == key else '', esc(label))
        for k, label in TABS
    )
    footer = pl.footer("INTEGRATED", "../", "policy-" + key, cta=False)
    title = doc["title"]
    approved = (c["META"].get("approvalStatus") == "APPROVED")
    effective = doc.get("effectiveAt") if approved else None
    meta_line = ("시행일 " + effective) if effective else "시행일 추후 공지"
    badge = meta_line
    title_suffix = ""
    draft_note = ("" if approved else
        '<div class="bp-draft-note"><strong>개정 준비 중입니다.</strong> 이 문서는 개정 절차가 완료된 후 시행됩니다.</div>')
    return """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="color-scheme" content="only light" />
<meta name="theme-color" content="#0B1B33" />
<meta name="robots" content="noindex, nofollow" />
<title>%(title)s · B픽몰%(titleSuffix)s</title>
<link rel="canonical" href="https://bpickmall.co.kr/policy/%(key)s.html" />
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css" />
<link rel="stylesheet" href="../assets/bpick-platform.css" />
</head>
<body class="bp-policy">
<a class="bp-skip" href="#main">본문으로</a>
<div class="bp-policy-body">
<header class="bp-policy-head"><div class="bp-policy-head-in">
  <a class="bp-policy-brand" href="../">BPICK · B픽몰</a>
  <span class="bp-policy-badge">%(badge)s</span>
  <a class="bp-policy-home" href="../">홈으로</a>
</div></header>
<nav class="bp-policy-tabs" aria-label="정책 및 고객지원 문서"><div class="bp-policy-tabs-in">%(tabs)s</div></nav>
<main id="main" class="bp-policy-main">
  <h1>%(title)s</h1>
  <p class="bp-policy-meta">%(metaLine)s</p>
  %(draftNote)s
  %(body)s
</main>
</div>
<!-- BPICK-PLATFORM:TAIL:START -->
%(footer)s
<script src="../assets/bpick-config.js"></script>
<script src="../assets/bpick-footer.js"></script>
<script>(function(){if(window.BPickFooter)BPickFooter.mount();})();</script>
<!-- BPICK-PLATFORM:TAIL:END -->
</body>
</html>
""" % {
        "title": esc(title), "key": key, "tabs": tabs,
        "metaLine": esc(meta_line), "body": body, "footer": footer,
        "badge": esc(badge), "titleSuffix": esc(title_suffix), "draftNote": draft_note,
    }


def build_policies(pl):
    out = ROOT / "policy"
    out.mkdir(exist_ok=True)
    bodies = policy_bodies(pl)
    for key, _ in TABS:
        (out / (key + ".html")).write_text(policy_page(pl, key, bodies[key]), encoding="utf-8")
    return [key + ".html" for key, _ in TABS]


def main(argv=None):
    ap = argparse.ArgumentParser(description="B픽 PLATFORM V1.2 빌드 (테스트 사본 전용)")
    ap.add_argument("--mode", default="staging", choices=["staging", "production", "release"],
                    help="staging(기본, 테스트 사본) | production/release(공개 빌드 — 법정 필수값 미확정 시 exit code != 0 차단)")
    ap.add_argument("--check-release", action="store_true", help="파일을 쓰지 않고 공개 빌드 가능 여부만 점검")
    args = ap.parse_args(argv)

    pl = Platform()
    details = release_gate_details(pl.cfg)
    blockers = details["blockers"]
    if args.mode in ("production", "release"):
        if blockers:
            sys.stderr.write("[RELEASE GATE] 공개 빌드 차단 — 미확정·미승인 법정 설정 %d건 (사업 공개 %d건 · 휴대폰 재개 %d건):\n"
                             % (len(blockers), len(details["business"]), len(details["mobileBlockers"])))
            for b in blockers:
                sys.stderr.write("  - " + b + "\n")
            if details["mobileBlockers"]:
                sys.stderr.write("[RELEASE GATE] 휴대폰 활성화 상태: %s — 사전승낙서·확인 링크 필수 검증으로 차단.\n" % details["mobileState"]["status"])
            sys.stderr.write("공개 빌드(운영 배포)를 중단했습니다. 테스트 사본 빌드는 --mode=staging을 사용하세요.\n")
            return 2
    if args.check_release:
        st = details["mobileState"]
        print("release blockers:", len(blockers))
        print("[사업 공개(코웨이·인터넷·IPTV) 차단 사유] %d건" % len(details["business"]))
        for b in details["business"]:
            print("  - " + b)
        print("[휴대폰 재개 조건 — 휴대폰 비활성·판매 노출 차단 시 다른 사업 공개를 막지 않음] 상태=%s active=%s exposureBlocked=%s"
              % (st["status"], st["active"], st["exposureBlocked"]))
        for b in details["mobileResumeConditions"]:
            print("  - (휴대폰 활성화 시 필수) " + b)
        print("[휴대폰 활성화 차단 사유] %d건" % len(details["mobileBlockers"]))
        for b in details["mobileBlockers"]:
            print("  - " + b)
        return 0
    if blockers:
        print("[staging] 공개 빌드 차단 사유 %d건 (테스트 사본 빌드는 계속 진행)" % len(blockers))

    patch_root(pl)
    patch_simple_page(pl, "coway/index.html", "../", "RENTAL", "coway", analytics=True)
    patch_simple_page(pl, "coway-photo/index.html", "../", "RENTAL", "coway-photo", analytics=True)
    patch_simple_page(pl, "coway/best/index.html", "../../", "RENTAL", "coway-best", analytics=True)
    patch_simple_page(pl, "coway/refurb/index.html", "../../", "RENTAL", "coway-refurb", analytics=True)
    patch_internet(pl)
    patch_simple_page(pl, "internet-chart/index.html", "../", "TELECOM", "internet-chart", drop_footer=False, analytics=True)
    patch_customer(pl)
    patch_mobile_page(pl, "mobile/index.html", "../", "mobile")
    patch_mobile_page(pl, "landing/mobile/index.html", "../../", "landing-mobile")
    patch_landing(pl, "landing/coway/index.html", "../../", "RENTAL", "landing-coway")
    patch_landing(pl, "landing/internet/index.html", "../../", "TELECOM", "landing-internet")
    patch_landing(pl, "landing/integrated/index.html", "../../", "INTEGRATED", "landing-integrated")
    built = build_policies(pl)
    print("built policy pages:", ", ".join(built))
    print("mode=%s · release blockers=%d" % (args.mode, len(blockers)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
    main()
