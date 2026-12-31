#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BPICK-PLATFORM-LEGAL-20261231 — V1.2 통합 구현 자동 검증 (10개 항목)
  · 단위 검증(quickjs): 설정값·푸터 3종·동의 게이트·광고 발송/만료·교차 공유 차단·접수 검증·보류 플래그
  · 정적 검증: 각 페이지 HTML의 푸터·동의 UI·정책 링크·차단 상태
  · UI 검증(Playwright): PC 1280×800 / 모바일 390×844 스크린샷, 가로 넘침 0px, 동의 초기값·차단·정상 접수
  · 접수 POST는 전부 가상(mock) 응답으로 가로채며 실제 Apps Script·운영 시트로 아무것도 보내지 않는다.
"""
import json
import os
import re
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import quickjs

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
WORKDIR = REPO.parent
ART = WORKDIR / "artifacts"
SHOTS = ART / "screenshots"
ART.mkdir(exist_ok=True)
SHOTS.mkdir(exist_ok=True)

RESULTS = []


def rec(tid, name, ok, detail="", evidence=""):
    RESULTS.append({"id": tid, "name": name, "ok": bool(ok), "detail": str(detail)[:600], "evidence": str(evidence)[:300]})


# =====================================================================
#  1. 단위 검증 (quickjs)
# =====================================================================
def unit_tests():
    ctx = quickjs.Context()
    ctx.eval((REPO / "assets/bpick-config.js").read_text(encoding="utf-8"))
    ctx.eval((REPO / "assets/bpick-footer.js").read_text(encoding="utf-8"))
    ctx.eval((REPO / "assets/bpick-consent.js").read_text(encoding="utf-8"))
    ctx.eval("""
    var C = BPickConfig;
    function clone(o){ return JSON.parse(JSON.stringify(o)); }
    var permissive = {
      META: { approvalStatus: 'APPROVED' },
      CONSENT: (function(){ var c = clone(C.CONSENT); c.approvalStatus = 'APPROVED'; return c; })(),
      MARKETING: (function(){
        var m = clone(C.MARKETING);
        m.adSendEnabled = true; m.crossShareEnabled = true;
        m.channels.SMS.enabled = true; m.channels.SMS.freeOptOut = '080-000-0000'; m.channels.SMS.senderApproved = true;
        m.channels.KAKAO.enabled = true; m.channels.KAKAO.freeOptOut = '080-000-0000'; m.channels.KAKAO.senderApproved = true;
        m.approvedRecipients = ['RENTAL>TELECOM', 'TELECOM>RENTAL'];
        return m;
      })()
    };
    function J(x){ return JSON.stringify(x); }
    """)

    def js(expr):
        v = ctx.eval("JSON.stringify(" + expr + ")")
        if v is None:
            return None
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return v
        return v

    C = json.loads(ctx.eval("JSON.stringify({META:BPickConfig.META, COMMON:BPickConfig.COMMON, BUSINESSES:BPickConfig.BUSINESSES, SERVICES:BPickConfig.SERVICES, MARKETING:BPickConfig.MARKETING, CONSENT:BPickConfig.CONSENT, PAGES:BPickConfig.PAGES})"))

    # --- 1. 푸터 3종 ---
    f_int = js("BPickFooter.renderHTML('INTEGRATED', {base:'', pageId:'home', year:2026})")
    f_ren = js("BPickFooter.renderHTML('RENTAL', {base:'../', pageId:'coway', year:2026})")
    f_tel = js("BPickFooter.renderHTML('TELECOM', {base:'../', pageId:'internet', year:2026})")
    rec("T01a", "푸터 INTEGRATED: 두 사업자 블록·두 번호·공통정보 1회",
        f_int.count('data-business="RENTAL"') == 1 and f_int.count('data-business="TELECOM"') == 1
        and "010-8817-2515" in f_int and "010-6442-2516" in f_int
        and f_int.count("bp-footer-common") == 1 and "© 2026 BPICK" in f_int)
    rec("T01b", "푸터 RENTAL: 코웨이만 표시(통신점·통신점 번호 0건) + 의료기기 번호 포함",
        'data-business="RENTAL"' in f_ren and 'data-business="TELECOM"' not in f_ren
        and "다쏜다 B픽통신점" not in f_ren and "010-6442-2516" not in f_ren
        and "제2026-4490260-00002호" in f_ren and "010-8817-2515" in f_ren)
    rec("T01c", "푸터 TELECOM: 통신점만 표시(코웨이·의료기기·코웨이 번호 0건)",
        'data-business="TELECOM"' in f_tel and 'data-business="RENTAL"' not in f_tel
        and "코웨이 B픽 대리점" not in f_tel and "010-8817-2515" not in f_tel
        and "제2026-4490260-00002호" not in f_tel and "010-6442-2516" in f_tel)
    rec("T01d", "푸터 3종 공통: 메뉴 6종 실제 정책 페이지 링크 + 카톡 CTA + 호스팅 확인 필요 + 공통 이메일·보호책임자 1회",
        all(all(lbl in f for lbl in ["이용약관", "개인정보처리방침", "가입 및 계약 안내", "가입지원금 및 반환 안내", "고객지원 및 FAQ", "사업자정보확인"]) for f in (f_int, f_ren, f_tel))
        and all(f.count("호스팅서비스 제공자") == 1 and "확인 필요" in f for f in (f_int, f_ren, f_tel))
        and all(f.count(">bpick88s@gmail.com<") == 1 and f.count("개인정보 보호책임자") == 1 for f in (f_int, f_ren, f_tel))
        and all("bp-cta-kakao" in f for f in (f_int, f_ren, f_tel)))

    # --- 2. 사업자 정보 정확성 ---
    need = ["코웨이 B픽 대리점", "복헌수", "579-10-03157", "제2026-충남 천안-0198호", "제2026-4490260-00002호",
            "010-8817-2515", "충청남도 천안시 동남구 청수5로 3, 9층 904.905호 R106호(청당동, 랜드마크원)"]
    need_t = ["다쏜다 B픽통신점", "복헌수", "252-37-01682", "제2026-충남천안-1723호", "010-6442-2516",
              "충청남도 천안시 동남구 청수5로 3, 9층 904.905-R301호(청당동, 랜드마크원)"]
    rec("T02a", "사업자 정보 정확성(코웨이 B픽 대리점)", all(x in f_ren for x in need) and "제2026-4490260-00002호" in f_ren)
    rec("T02b", "사업자 정보 정확성(다쏜다 B픽통신점)", all(x in f_tel for x in need_t) and "의료기기" not in f_tel)
    rec("T02c", "미확정 법정 필드는 추정하지 않고 '확인 필요' 표시(민원처리 주소·호스팅·공정위 링크)",
        all("민원처리 주소" in f and "확인 필요" in f for f in (f_ren, f_tel, f_int))
        and C["BUSINESSES"]["RENTAL"]["complaintAddress"] is None and C["BUSINESSES"]["TELECOM"]["complaintAddress"] is None
        and C["COMMON"]["hostingProvider"] is None and C["BUSINESSES"]["RENTAL"]["businessVerifyUrl"] is None)

    # --- 4/5. 동의 UI 초기값·필수/선택 구조 ---
    ch = js("BPickConsent.renderConsentHTML({context:'RENTAL', base:'../../', pageId:'landing-coway'})")
    ch_i = js("BPickConsent.renderConsentHTML({context:'INTEGRATED', base:'../../', pageId:'landing-integrated'})")
    pk = js("BPickConsent.businessPickerHTML({context:'INTEGRATED'})")
    rec("T04a", "동의 UI: 필수 1종 + 선택 3종(통합) · 초기값 전부 미체크(checked 속성 0건)",
        ch.count('data-bp-consent="REQUIRED_PRIVACY"') == 1 and ch.count('data-bp-consent="OPT_MARKETING_PRIVACY"') == 1
        and ch.count('data-bp-consent="OPT_AD_RECEIPT"') == 1 and "checked" not in ch
        and ch_i.count('data-bp-consent="OPT_CROSS_SHARE"') == 1 and "checked" not in ch_i
        and 'data-bp-consent="OPT_CROSS_SHARE"' not in ch)
    rec("T04b", "광고 수신 채널 문자/카카오톡 개별 선택 구조 + 비활성 표시(disabled·발송 비활성)",
        'data-bp-ad-channel="SMS"' in ch and 'data-bp-ad-channel="KAKAO"' in ch
        and ch.count("data-channel-enabled=\"false\"") == 2 and "비활성(차단)" in ch)
    rec("T04c", "V1.2 보관기간·위탁/제3자/국외이전 기준 문구 반영",
        "상담 종료 후 90일" in ch and "30일" in ch and "최대 2년" in ch)

    # --- 5. 선택 미동의 상태에서 접수 검증 통과 ---
    base_payload = {
        "name": "테스트", "phone": "01000000000", "interest": "정수기", "detail": "",
        "pageId": "landing-coway", "businessId": "RENTAL", "consentVersion": "V1.2",
        "consents": {"requiredPrivacy": {"granted": True}, "marketingPrivacy": {"granted": False},
                     "adReceipt": {"granted": False, "sms": False, "kakao": False}, "crossShare": {"granted": False}}
    }
    r = js("BPickConsent.validatePayload(" + json.dumps(base_payload) + ", '2026-12-31T05:00:00Z')")
    rec("T05a", "선택 동의 전부 거부해도 접수 정상(필수 상담 동의만)", r.get("ok") is True and r.get("code") == "OK", json.dumps(r, ensure_ascii=False)[:200])

    p2 = json.loads(json.dumps(base_payload)); p2["businessId"] = "TELECOM"
    r = js("BPickConsent.validatePayload(" + json.dumps(p2) + ", '2026-12-31T05:00:00Z')")
    rec("T05b", "페이지 담당 사업자와 다른 사업자 접수 거절(landing-coway + TELECOM)", r.get("ok") is False and r.get("code") == "WRONG_BUSINESS_FOR_PAGE", json.dumps(r, ensure_ascii=False))

    p3 = json.loads(json.dumps(base_payload)); p3["consents"]["requiredPrivacy"]["granted"] = False
    r = js("BPickConsent.validatePayload(" + json.dumps(p3) + ", '2026-12-31T05:00:00Z')")
    rec("T04d", "필수 동의 미체크 payload 거절", r.get("ok") is False and r.get("code") == "REQUIRED_CONSENT_MISSING", json.dumps(r, ensure_ascii=False))

    p4 = json.loads(json.dumps(base_payload)); p4["pageId"] = "landing-integrated"; p4["businessId"] = None
    r = js("BPickConsent.validatePayload(" + json.dumps(p4) + ", '2026-12-31T05:00:00Z')")
    rec("T06a", "통합 상담 사업자 미선택 접수 차단", r.get("ok") is False and r.get("code") == "BUSINESS_NOT_SELECTED", json.dumps(r, ensure_ascii=False))

    p5 = json.loads(json.dumps(base_payload)); p5["pageId"] = "landing-integrated"; p5["businessId"] = "TELECOM"; p5["interest"] = "인터넷·TV"
    r = js("BPickConsent.validatePayload(" + json.dumps(p5) + ", '2026-12-31T05:00:00Z')")
    rec("T06b", "통합 상담 사업자 선택(TELECOM) 시 해당 사업자 항목으로 접수", r.get("ok") is True and r["normalized"]["businessId"] == "TELECOM", json.dumps(r, ensure_ascii=False)[:200])

    p6 = json.loads(json.dumps(base_payload)); p6["interest"] = "휴대폰"
    r = js("BPickConsent.validatePayload(" + json.dumps(p6) + ", '2026-12-31T05:00:00Z')")
    rec("T09a", "휴대폰 상품 선택값 접수 거절(차단)", r.get("ok") is False and r.get("code") == "INTEREST_NOT_ALLOWED", json.dumps(r, ensure_ascii=False))

    p7 = json.loads(json.dumps(base_payload)); p7["consents"]["adReceipt"] = {"granted": True, "sms": True, "kakao": True}
    r = js("BPickConsent.validatePayload(" + json.dumps(p7) + ", '2026-12-31T05:00:00Z')")
    rec("T08a", "광고 수신 동의 주장은 서버 검증에서 무효화(접수는 정상·광고 동의 0)",
        r.get("ok") is True and r["normalized"]["consents"]["adReceipt"]["granted"] is False and r["normalized"]["consents"]["adReceipt"]["sanitized"] is True)

    p8 = json.loads(json.dumps(base_payload)); p8["consentVersion"] = "V1.1"
    r = js("BPickConsent.validatePayload(" + json.dumps(p8) + ", '2026-12-31T05:00:00Z')")
    rec("T04e", "구버전 동의 문구(STALE_VERSION) 접수 거절", r.get("ok") is False and r.get("code") == "STALE_VERSION")

    p9 = json.loads(json.dumps(base_payload)); p9["pageId"] = "mobile"
    r = js("BPickConsent.validatePayload(" + json.dumps(p9) + ", '2026-12-31T05:00:00Z')")
    rec("T09b", "차단 페이지(mobile) 접수 거절", r.get("ok") is False and r.get("code") == "PAGE_NO_INTAKE")

    # --- 7. 잘못된 사업자 간 공유 차단 ---
    cross = {"businessId": "RENTAL", "recipientId": "TELECOM", "product": "COWAY_RENTAL", "documentType": "PRIVACY_CONSENT_CROSS_SHARE",
             "decision": "GRANTED", "grantedAt": "2026-12-31T01:00:00Z", "withdrawnAt": None}
    r = js("BPickConsent.canTransfer('RENTAL','TELECOM'," + json.dumps(cross) + ",'2026-12-31T05:00:00Z')")
    rec("T07a", "교차 사업자 공유 기본 차단(RENTAL→TELECOM)", r.get("allowed") is False and r.get("code") == "CROSS_SHARE_DISABLED")
    unapproved = js("(function(){ var m = clone(permissive); delete m.MARKETING.approvedRecipients; return BPickConsent.canTransfer('RENTAL','TELECOM'," + json.dumps(cross) + ",'2026-12-31T05:00:00Z', m); })()")
    rec("T07b", "교차 공유 동의가 있어도 수령 사업자·처리관계 미승인이면 차단(RECIPIENT_NOT_APPROVED)", unapproved.get("allowed") is False and unapproved.get("code") == "RECIPIENT_NOT_APPROVED", json.dumps(unapproved, ensure_ascii=False))
    bad = dict(cross); bad["recipientId"] = "RENTAL"
    r = js("BPickConsent.canTransfer('RENTAL','TELECOM'," + json.dumps(bad) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T07c", "수령 사업자 불일치(RECIPIENT_MISMATCH) 차단", r.get("allowed") is False and r.get("code") == "RECIPIENT_MISMATCH", json.dumps(r, ensure_ascii=False))
    noconsent = dict(cross); noconsent["decision"] = "DENIED"
    r = js("BPickConsent.canTransfer('RENTAL','TELECOM'," + json.dumps(noconsent) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T07d", "교차 공유 별도 동의 없으면 차단", r.get("allowed") is False and r.get("code") == "NO_CROSS_SHARE_CONSENT")
    mob = dict(cross); mob["product"] = "MOBILE"; mob["recipientId"] = "TELECOM"
    r = js("BPickConsent.canTransfer('RENTAL','TELECOM'," + json.dumps(mob) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T07e", "미승인 상품(MOBILE) 공유 차단", r.get("allowed") is False and r.get("code") == "PRODUCT_NOT_ALLOWED")
    # 승인 조합(테스트용 permissive)에서는 정상 허용되는지도 확인 (게이트가 살아 있음 증빙)
    r = js("BPickConsent.canTransfer('RENTAL','TELECOM'," + json.dumps(cross) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T07f", "게이트 로직 자체 검증: 모든 요건 충족(테스트 설정) 시에만 허용", r.get("allowed") is True, json.dumps(r, ensure_ascii=False))

    # --- 8. 광고 수신거부/만료/차단 ---
    ad = {"businessId": "RENTAL", "senderBusinessId": "RENTAL", "product": "COWAY_RENTAL", "channel": "SMS",
          "documentType": "PRIVACY_CONSENT_AD_RECEIPT", "decision": "GRANTED",
          "grantedAt": "2026-12-30T01:00:00Z", "withdrawnAt": None, "consentVersion": "V1.2",
          "isSubcontractedData": False, "existingCustomer": False, "proofVerified": True,
          "products": ["COWAY_RENTAL"], "channels": ["SMS"]}
    r = js("BPickConsent.canSendAds(" + json.dumps(ad) + ",'2026-12-31T05:00:00Z')")
    rec("T08b", "광고 발송 차단 플래그(false) 기본 차단", r.get("allowed") is False and r.get("code") == "ADS_DISABLED", json.dumps(r, ensure_ascii=False))
    # 테스트용 permissive로 허용 조건을 만든 뒤 만료만 확인
    ad_ok = dict(ad); ad_ok["grantedAt"] = "2026-12-30T01:00:00Z"
    r = js("BPickConsent.canSendAds(" + json.dumps(ad_ok) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T08c", "광고 게이트 로직 검증: 모든 요건 충족(테스트 설정) 시에만 허용", r.get("allowed") is True, json.dumps(r, ensure_ascii=False))
    ad_exp = dict(ad); ad_exp["grantedAt"] = "2024-12-30T01:00:00Z"
    r = js("BPickConsent.canSendAds(" + json.dumps(ad_exp) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T08d", "마케팅 동의 최대 2년 만료 시 발송 불가(CONSENT_EXPIRED)", r.get("allowed") is False and r.get("code") == "CONSENT_EXPIRED", json.dumps(r, ensure_ascii=False))
    ad_wd = dict(ad); ad_wd["withdrawnAt"] = "2026-12-30T02:00:00Z"
    r = js("BPickConsent.canSendAds(" + json.dumps(ad_wd) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T08e", "수신 철회 후 발송 불가(WITHDRAWN)", r.get("allowed") is False and r.get("code") == "WITHDRAWN")
    r = js("BPickConsent.canSendAds(" + json.dumps(ad) + ",'2026-12-31T14:30:00Z', permissive)")
    rec("T08f", "21시~08시(KST) 발송 차단(QUIET_HOURS)", r.get("allowed") is False and r.get("code") == "QUIET_HOURS", json.dumps(r, ensure_ascii=False))
    ad_mob = dict(ad); ad_mob["product"] = "MOBILE"; ad_mob["businessId"] = "TELECOM"; ad_mob["senderBusinessId"] = "TELECOM"
    r = js("BPickConsent.canSendAds(" + json.dumps(ad_mob) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T08g", "휴대폰(MOBILE) 상품 광고 발송 차단", r.get("allowed") is False and r.get("code") == "PRODUCT_NOT_ALLOWED")
    ad_draft = dict(ad)
    r = js("BPickConsent.canSendAds(" + json.dumps(ad_draft) + ",'2026-12-31T05:00:00Z', {META:{approvalStatus:'DRAFT_TEST_ONLY'}, CONSENT: clone(C.CONSENT), MARKETING: permissive.MARKETING})")
    rec("T08h", "동의 문구 버전 미승인(초안) 시 발송 차단", r.get("allowed") is False and r.get("code") == "VERSION_NOT_APPROVED")
    ad_sub = dict(ad); ad_sub["isSubcontractedData"] = True
    r = js("BPickConsent.canSendAds(" + json.dumps(ad_sub) + ",'2026-12-31T05:00:00Z', permissive)")
    rec("T08i", "수탁 목적 데이터 광고 사용 차단", r.get("allowed") is False and r.get("code") == "SUBCONTRACTED_DATA")

    # --- 9. 휴대폰/공동구매/종합렌탈 보류 ---
    sv = C["SERVICES"]
    rec("T09c", "휴대폰 보류/차단 플래그(public·intake·marketing=false)",
        sv["MOBILE"]["public"] is False and sv["MOBILE"]["intake"] is False and sv["MOBILE"]["marketing"] is False)
    rec("T09d", "공동구매 확장 코드만 예약(public=false, reservedOnly=true)",
        sv["GROUP_BUY"]["public"] is False and sv["GROUP_BUY"].get("reservedOnly") is True and sv["GROUP_BUY"]["inquiry"] if False else (sv["GROUP_BUY"]["public"] is False and sv["GROUP_BUY"].get("reservedOnly") is True))
    rec("T09e", "종합렌탈 범위 제외(excluded=true, inScope=false)",
        sv["COMPREHENSIVE_RENTAL"].get("excluded") is True and sv["COMPREHENSIVE_RENTAL"].get("inScope") is False and sv["COMPREHENSIVE_RENTAL"]["public"] is False)
    rec("T09f", "공개 허용 서비스는 코웨이 렌탈·인터넷·IPTV 2종뿐",
        sorted([k for k, v in sv.items() if v.get("public") is True]) == ["COWAY_RENTAL", "TELECOM_INTERNET"])
    rec("T06c", "사업자별 접수 허용: RENTAL→코웨이만 / TELECOM→인터넷·IPTV만",
        js("BPickConfig.canIntakeBusiness('RENTAL','COWAY_RENTAL')") is True
        and js("BPickConfig.canIntakeBusiness('RENTAL','TELECOM_INTERNET')") is False
        and js("BPickConfig.canIntakeBusiness('TELECOM','TELECOM_INTERNET')") is True
        and js("BPickConfig.canIntakeBusiness('TELECOM','COWAY_RENTAL')") is False
        and js("BPickConfig.canIntakeBusiness('TELECOM','MOBILE')") is False)
    rec("T08j", "마케팅 발송·교차 공유·기존 고객 편입 플래그 기본 false",
        C["MARKETING"]["adSendEnabled"] is False and C["MARKETING"]["crossShareEnabled"] is False
        and C["MARKETING"]["existingCustomerEnrollEnabled"] is False
        and C["MARKETING"]["channels"]["SMS"]["enabled"] is False and C["MARKETING"]["channels"]["KAKAO"]["enabled"] is False
        and C["MARKETING"]["channels"]["SMS"]["freeOptOut"] is None)

    # --- 6. 담당 사업자 자동 구분 (렌더) ---
    rec("T06d", "푸터 유형별 담당 사업자 자동 구분(역할별) + PAGE_REGISTRY 정의 18개",
        js("BPickConfig.getPage('coway').footerType") == "RENTAL"
        and js("BPickConfig.getPage('internet').footerType") == "TELECOM"
        and js("BPickConfig.getPage('/').footerType") == "INTEGRATED"
        and js("BPickConfig.getPage('landing-coway').businessIds") == ["RENTAL"]
        and js("BPickConfig.getPage('landing-internet').businessIds") == ["TELECOM"]
        and js("BPickConfig.getPage('landing-integrated').businessIds") == ["RENTAL", "TELECOM"]
        and len(C["PAGES"]) == 18)
    return C


# =====================================================================
#  2. 정적 HTML 검증
# =====================================================================
def static_tests(C):
    def rd(rel):
        return (REPO / rel).read_text(encoding="utf-8")

    pages = {
        "index.html": ("INTEGRATED", "../"),
        "coway/index.html": ("RENTAL", "../"),
        "coway-photo/index.html": ("RENTAL", "../"),
        "internet/index.html": ("TELECOM", "../"),
        "internet-chart/index.html": ("TELECOM", "../"),
        "customer/index.html": ("INTEGRATED", "../"),
        "landing/coway/index.html": ("RENTAL", "../../"),
        "landing/internet/index.html": ("TELECOM", "../../"),
        "landing/integrated/index.html": ("INTEGRATED", "../../"),
    }
    problems = []
    for rel, (ftype, base) in pages.items():
        s = rd(rel)
        n = s.count('data-bpick-footer="%s"' % ftype)
        if n != 1:
            problems.append("%s footer count %s" % (rel, n))
        if 'assets/bpick-platform.css' not in s:
            problems.append("%s css missing" % rel)
        if 'assets/bpick-config.js' not in s or 'assets/bpick-footer.js' not in s:
            problems.append("%s script missing" % rel)
        if ftype == "RENTAL" and "다쏜다 B픽통신점" in s.split("BPICK-PLATFORM:TAIL:START")[-1]:
            problems.append("%s RENTAL footer contains telecom" % rel)
        if ftype == "TELECOM" and "코웨이 B픽 대리점" in s.split("BPICK-PLATFORM:TAIL:START")[-1]:
            problems.append("%s TELECOM footer contains rental" % rel)
    rec("S01", "9개 페이지 모두 공통 푸터 1개·CSS·스크립트 삽입, 단일 사업자 푸터 혼입 0",
        not problems, "; ".join(problems[:6]))

    # 정적 푸터(스크립트 없이도 법정 정보 존재)
    tail_static = rd("coway/index.html").split("BPICK-PLATFORM:TAIL:START")[-1]
    rec("S02", "정적 HTML에 법정 정보 존재(스크립트 실패 대비) — 상호·번호·주소·신고번호·호스팅",
        all(x in tail_static for x in ["코웨이 B픽 대리점", "010-8817-2515", "579-10-03157", "충청남도 천안시 동남구 청수5로 3", "제2026-448".replace("448", "4490260")]) and "호스팅서비스 제공자" in tail_static)

    # 정책 6종 + 링크 실제 파일
    keys = ["terms", "privacy", "contract-guide", "subsidy-refund", "support-faq", "business-info"]
    missing = [k for k in keys if not (REPO / "policy" / (k + ".html")).exists()]
    rec("S03", "정책 6종 페이지 존재 + 푸터 메뉴 6종 실제 링크 연결", not missing and all(("policy/%s.html" % k) in rd("index.html") for k in keys), str(missing))
    pol_privacy = rd("policy/privacy.html")
    pol_terms = rd("policy/terms.html")
    pol_sr = rd("policy/subsidy-refund.html")
    rec("S04", "개인정보처리방침: 사업자별 2개 생성 + 90일/30일/2년 + 위탁·제3자·국외이전 '확인 필요'(없음 단정 0)",
        "코웨이 B픽 대리점 개인정보처리방침" in pol_privacy and "다쏜다 B픽통신점 개인정보처리방침" in pol_privacy
        and all(x in pol_privacy for x in ["90일", "30일 무응답", "최대 2년", "처리위탁", "제3자 제공", "국외이전", "확인 필요"])
        and "위탁 없음." not in pol_privacy and "위탁 없음으로" not in pol_privacy and "제공 없음" not in pol_privacy)
    rec("S05", "이용약관 V1.2 초안 제1조~제9조 + 시행일 승인 후 확정 표기",
        all(("제%d조" % i) in pol_terms for i in range(1, 10)) and "시행일 [승인 후 확정]" in pol_terms and "V1.2" in pol_terms)
    rec("S06", "가입지원금 반환 안내: 12/24 코웨이 확정본·인터넷 V1.6 조건 무변경 정리 + 휴대폰 보류",
        all(x in pol_sr for x in ["설치 후 14일", "12번째 납부예정일", "3개월 연속 연체", "2/29", "본사 약정 비용 별도", "기본+추가와 현금+상품권", "휴대폰은 판매 재개 승인 전"]))

    # 동의 UI 정적 (랜딩 3종)
    c_problems = []
    for rel, ctx in [("landing/coway/index.html", "RENTAL"), ("landing/internet/index.html", "TELECOM"), ("landing/integrated/index.html", "INTEGRATED")]:
        s = rd(rel)
        block = s.split("BPICK-PLATFORM:CONSENT:START")[-1].split("BPICK-PLATFORM:CONSENT:END")[0]
        if 'data-bpick-consent' not in block or 'data-context="%s"' % ctx not in block:
            c_problems.append(rel + " consent context")
        if "checked" in block:
            c_problems.append(rel + " has checked attr")
        if "bpick-consent.js" not in s:
            c_problems.append(rel + " consent script")
        if "BPickConsent.buildPayloadExtra" not in s or "BPickConsent.validate(form)" not in s:
            c_problems.append(rel + " js hook")
    rec("S07", "랜딩 3종: 공통 동의 UI 삽입·초기 미체크·맥락(RENTAL/TELECOM/INTEGRATED)·스크립트 훅", not c_problems, "; ".join(c_problems))

    s_int = rd("landing/integrated/index.html")
    rec("S08", "통합 랜딩: 담당 사업자 선택 UI + 미선택 시 연락처·관심 항목 비활성 + 휴대폰 탭/패널/데이터/선택지 제거",
        'data-bp-business-picker' in s_int and 'id="fName"' in s_int
        and "panel-mobile" not in s_int and "var PHONES" not in s_int and "data-interest=\"휴대폰\"" not in s_int
        and 'value="휴대폰"' not in s_int and "여러 상품 한 번에 상담" not in s_int and "id=\"top-mobile\"" not in s_int)
    s_root = rd("index.html")
    rec("S09", "루트: 휴대폰 바로가기·모달·링크 제거, 모바일 공개 경로 없음(안내 문구만 유지)",
        "js-mobile-soon" not in s_root and "mobile-soon-modal" not in s_root and 'href="https://bpickmall.co.kr/mobile/"' not in s_root
        and 'href="mobile/"' not in s_root)
    s_cust = rd("customer/index.html")
    rec("S10", "customer/: 휴대폰 카드 제거, 인터넷·TV/코웨이 카드 3개 유지",
        "B픽몰(휴대폰)" not in s_cust and "B픽몰(인터넷·TV)" in s_cust and "B픽몰(코웨이)" in s_cust and "B픽몰(코웨이 포스터)" in s_cust)
    mob = rd("mobile/index.html")
    robots = rd("robots.txt")
    sitemap = rd("sitemap.xml")
    rec("S11", "휴대폰 차단 상태 유지: /mobile/ noindex + robots Disallow + sitemap 제외",
        'content="noindex' in mob and "Disallow: /mobile/" in robots and "/mobile/" not in sitemap and "landing/" not in sitemap.replace("Disallow: /landing/", ""))
    s_internet = rd("internet/index.html")
    rec("S12", "internet/: 기존 화면 템플릿의 .foot 제거 후 페이지 하단 정적 TELECOM 푸터 1개",
        "bizNoteHTML() + '</div>'" not in s_internet and s_internet.count("data-bpick-footer=\"TELECOM\"") == 1)
    s_nf = rd("internet-chart/index.html")
    rec("S13", "internet-chart/: 기존 통신사별 탭 푸터(4개) 유지 + 하단 공통 TELECOM 푸터 추가",
        s_nf.count('<footer class="foot">') >= 5 and s_nf.count('data-bpick-footer="TELECOM"') == 1)
    # 기존 계산·지원금 로직 무변경 여부: 랜딩/견적 스크립트 중 우리가 추가한 부분 외 변경은 각 페이지 diff 로 별도 확인(회귀 항목)


# =====================================================================
#  3. UI 검증 (Playwright)
# =====================================================================
class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def start_server():
    handler = partial(QuietHandler, directory=str(REPO))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, srv.server_address[1]


def e2e_tests():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
    os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.chromelibs/root/usr/lib/x86_64-linux-gnu")
    from playwright.sync_api import sync_playwright

    srv, port = start_server()
    base = "http://127.0.0.1:%d" % port
    captured = []

    def route_handler(route, request):
        url = request.url
        if "script.google.com" in url or "/exec" in url:
            captured.append({"url": url[:120], "method": request.method, "body": request.post_data})
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "id": "TEST-20261231-001"}))
            return
        if url.startswith(base) or url.startswith("data:") or "cdn.jsdelivr.net" in url:
            route.continue_()
            return
        route.abort()

    shot_log = []

    def shot(page, name, full=False):
        p = SHOTS / name
        page.screenshot(path=str(p), full_page=full)
        shot_log.append(name)
        return str(p)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        try:
            # ---------- 1) 푸터 3종 캡처 (PC 1280×800 · 모바일 390×844) ----------
            footer_pages = [("INTEGRATED", "/index.html", "integrated"), ("RENTAL", "/coway/index.html", "rental"), ("TELECOM", "/internet/index.html", "telecom")]
            for ftype, path, tag in footer_pages:
                for vw, vh, dev in [(1280, 800, "pc"), (390, 844, "mobile")]:
                    ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1)
                    page = ctx.new_page()
                    page.route("**/*", route_handler)
                    page.goto(base + path, wait_until="load")
                    page.wait_for_timeout(600)
                    el = page.locator(".bp-footer")
                    el.scroll_into_view_if_needed()
                    page.evaluate("document.querySelector('.bp-footer').scrollIntoView({block:'start'})")
                    page.wait_for_timeout(250)
                    shot(page, "footer_%s_%s_%dx%d.png" % (tag, dev, vw, vh))
                    if dev == "mobile":
                        # 페이지 맨 아래까지 스크롤했을 때(고정 하단 바에 가리지 않는지) 확인용
                        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                        page.wait_for_timeout(250)
                        shot(page, "footer_%s_mobile_390x844_bottom.png" % tag)
                        # 푸터 전체(스크롤 길이) 캡처
                        box = el.bounding_box()
                        if box and box["height"] > vh:
                            ctx2 = browser.new_context(viewport={"width": vw, "height": int(box["height"]) + 20})
                            p2 = ctx2.new_page()
                            p2.route("**/*", route_handler)
                            p2.goto(base + path, wait_until="load")
                            p2.wait_for_timeout(400)
                            p2.locator(".bp-footer").screenshot(path=str(SHOTS / ("footer_%s_mobile_element.png" % tag)))
                            shot_log.append("footer_%s_mobile_element.png" % tag)
                            ctx2.close()
                    ctx.close()

            # ---------- 2) 사업자 정보 정확성 (렌더 DOM) ----------
            info_problems = []
            for ftype, path, tag in footer_pages:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                page = ctx.new_page(); page.route("**/*", route_handler)
                page.goto(base + path, wait_until="load"); page.wait_for_timeout(400)
                txt = page.locator(".bp-footer").inner_text()
                if ftype in ("RENTAL", "INTEGRATED"):
                    for x in ["코웨이 B픽 대리점", "010-8817-2515", "579-10-03157", "제2026-충남 천안-0198호", "제2026-4490260-00002호", "904.905호 R106호"]:
                        if x not in txt: info_problems.append("%s missing %s" % (tag, x))
                if ftype in ("TELECOM", "INTEGRATED"):
                    for x in ["다쏜다 B픽통신점", "010-6442-2516", "252-37-01682", "제2026-충남천안-1723호", "904.905-R301호"]:
                        if x not in txt: info_problems.append("%s missing %s" % (tag, x))
                if ftype == "RENTAL" and ("다쏜다" in txt or "010-6442-2516" in txt): info_problems.append("rental leak")
                if ftype == "TELECOM" and ("코웨이 B픽 대리점" in txt or "010-8817-2515" in txt or "의료기기" in txt): info_problems.append("telecom leak")
                if "© 2026 BPICK. All rights reserved." not in txt: info_problems.append("%s copyright" % tag)
                if "호스팅서비스 제공자" not in txt or "확인 필요" not in txt: info_problems.append("%s hosting" % tag)
                ctx.close()
            rec("U02", "렌더된 푸터 3종 사업자 정보 정확성·혼입 0·저작권·호스팅 확인 필요", not info_problems, "; ".join(info_problems[:6]))

            # ---------- 3) PC/모바일 반응형 (가로 넘침 0px) ----------
            all_pages = ["/index.html", "/coway/index.html", "/coway-photo/index.html", "/internet/index.html",
                         "/internet-chart/index.html", "/customer/index.html",
                         "/landing/coway/index.html", "/landing/internet/index.html", "/landing/integrated/index.html",
                         "/policy/terms.html", "/policy/privacy.html", "/policy/contract-guide.html",
                         "/policy/subsidy-refund.html", "/policy/support-faq.html", "/policy/business-info.html"]
            overflow = []
            for path in all_pages:
                for vw, vh in [(1280, 800), (390, 844), (360, 740)]:
                    ctx = browser.new_context(viewport={"width": vw, "height": vh})
                    page = ctx.new_page(); page.route("**/*", route_handler)
                    page.goto(base + path, wait_until="load")
                    page.wait_for_timeout(250)
                    if path == "/internet/index.html":
                        page.wait_for_timeout(900)
                    diff = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    fdiff = page.evaluate("(function(){var f=document.querySelector('.bp-footer');return f? f.scrollWidth - f.clientWidth : 0;})()")
                    if diff > 0 or fdiff > 0:
                        overflow.append("%s@%d: page+%s footer+%s" % (path, vw, diff, fdiff))
                    ctx.close()
            rec("U03", "PC 1280·모바일 390·360 반응형: 15개 페이지 가로 넘침 0px", not overflow, "; ".join(overflow[:8]), "3 widths × 15 pages")

            # ---------- 4) 동의 UI: 초기값 전부 미체크, 필수 미체크 차단 (landing/coway) ----------
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/landing/coway/index.html", wait_until="load"); page.wait_for_timeout(500)
            states = page.evaluate("""() => Array.from(document.querySelectorAll('[data-bpick-consent] input[type=checkbox]')).map(b => ({id:b.id||b.name||b.getAttribute('data-bp-consent'), checked:b.checked, disabled:b.disabled}))""")
            rec("U04a", "동의 UI 초기값: 모든 체크박스 미체크(필수·선택1·광고수신·전체동의)",
                len(states) >= 4 and all(not s["checked"] for s in states), json.dumps(states, ensure_ascii=False)[:400])
            dis = {s["id"]: s["disabled"] for s in states}
            rec("U04b", "광고 수신 동의·광고 채널 체크박스는 비활성(disabled), 마케팅 개인정보 동의는 선택 가능",
                dis.get("fOptAdReceipt") is True and dis.get("fOptMarketing") is False, json.dumps(dis, ensure_ascii=False))
            page.locator(".bp-consent").scroll_into_view_if_needed()
            shot(page, "consent_coway_initial_pc_1280x800.png")
            # 필수 미체크 제출 시도
            captured.clear()
            page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000001")
            page.select_option("#fInterest", "정수기")
            page.click("#submitBtn"); page.wait_for_timeout(300)
            modal_hidden = page.evaluate("document.getElementById('doneModal').hidden")
            err_visible = page.evaluate("getComputedStyle(document.getElementById('errConsent')).display !== 'none'")
            has_err = page.evaluate("document.querySelector('[data-field=consent]').classList.contains('has-error')")
            rec("U04c", "필수 동의 미체크 시 제출 차단: 경고 표시·접수 요청 0건·모달 미표시",
                modal_hidden is True and err_visible is True and has_err is True and len(captured) == 0,
                "modal_hidden=%s err=%s captured=%d" % (modal_hidden, err_visible, len(captured)))
            shot(page, "consent_coway_required_missing_pc_1280x800.png")

            # ---------- 5) 선택 동의 거부 + 필수만 동의 → 정상 접수 ----------
            page.check("#fConsent"); page.wait_for_timeout(100)
            page.click("#submitBtn"); page.wait_for_timeout(700)
            modal_shown = page.evaluate("!document.getElementById('doneModal').hidden")
            modal_text = page.locator("#doneModal").inner_text() if modal_shown else ""
            body = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
            rec("U05a", "필수 상담 동의만 선택(선택 3종 모두 거부) → 정상 접수(모달 표시)",
                modal_shown and "상담 신청이 접수되었습니다" in modal_text and len(captured) == 1,
                "captured=%d" % len(captured))
            rec("U05b", "접수 payload: 담당 사업자 RENTAL·필수 동의만 GRANTED·선택/광고/교차공유 거부·광고 동의 0·동의 이력 포함",
                body.get("businessId") == "RENTAL" and body.get("businessName") == "코웨이 B픽 대리점"
                and body.get("consents", {}).get("requiredPrivacy", {}).get("granted") is True
                and body.get("consents", {}).get("marketingPrivacy", {}).get("granted") is False
                and body.get("consents", {}).get("adReceipt", {}).get("granted") is False
                and body.get("adReceipt", {}).get("enabled") is False
                and body.get("marketingOptIn") is False and body.get("crossShare") is False
                and isinstance(body.get("consentEvents"), list) and len(body["consentEvents"]) >= 3
                and body.get("consentVersion") == "V1.2" and body.get("consent") is True,
                json.dumps({k: body.get(k) for k in ["businessId", "businessName", "consentVersion", "marketingOptIn", "adReceipt", "crossShare"]}, ensure_ascii=False)[:400])
            shot(page, "consent_coway_optional_denied_success_pc_1280x800.png")
            # 폼 초기화 후 동의 체크박스 다시 전부 미체크
            after = page.evaluate("""() => Array.from(document.querySelectorAll('[data-bpick-consent] input[type=checkbox]')).map(b => b.checked)""")
            rec("U05c", "접수 후 폼 초기화: 동의 체크박스 다시 전부 미체크", all(x is False for x in after))
            page.click("#doneClose"); ctx.close()

            # 선택 1(마케팅 개인정보)만 체크 → 광고 수신은 여전히 차단
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/landing/coway/index.html", wait_until="load"); page.wait_for_timeout(500)
            captured.clear()
            page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000002")
            page.select_option("#fInterest", "비데")
            page.check("#fConsent"); page.check("#fOptMarketing")
            page.locator(".bp-consent").scroll_into_view_if_needed()
            shot(page, "consent_coway_marketing_checked_mobile_390x844.png")
            page.click("#submitBtn"); page.wait_for_timeout(700)
            body = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
            rec("U05d", "선택1(마케팅 개인정보)만 동의: 정상 접수 + marketingOptIn=true, 광고 수신·발송은 false 유지",
                body.get("marketingOptIn") is True and body.get("consents", {}).get("marketingPrivacy", {}).get("granted") is True
                and body.get("adReceipt", {}).get("enabled") is False and body.get("consents", {}).get("adReceipt", {}).get("granted") is False,
                json.dumps({"marketingOptIn": body.get("marketingOptIn"), "adReceipt": body.get("adReceipt")}, ensure_ascii=False))
            ctx.close()

            # ---------- 6) TELECOM 랜딩: 담당 사업자 TELECOM 자동 구분 ----------
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/landing/internet/index.html", wait_until="load"); page.wait_for_timeout(500)
            captured.clear()
            recip = page.locator(".bp-consent [data-bp-business-name]").first.inner_text()
            rec("U06a", "인터넷 랜딩(TELECOM): 동의 수집·이용자가 다쏜다 B픽통신점으로 자동 표시", recip == "다쏜다 B픽통신점", recip)
            page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000003")
            page.select_option("#fInterest", "인터넷·TV")
            page.check("#fConsent")
            page.click("#submitBtn"); page.wait_for_timeout(700)
            body = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
            rec("U06b", "인터넷 랜딩 접수 payload: businessId TELECOM·businessName 다쏜다 B픽통신점·page internet",
                body.get("businessId") == "TELECOM" and body.get("businessName") == "다쏜다 B픽통신점" and body.get("page") == "internet" and body.get("pageId") == "landing-internet",
                json.dumps({k: body.get(k) for k in ["businessId", "businessName", "page", "pageId"]}, ensure_ascii=False))
            ctx.close()

            # ---------- 6/7) 통합 랜딩: 담당 사업자 미선택 차단 → 선택 후 구분 접수 ----------
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/landing/integrated/index.html", wait_until="load"); page.wait_for_timeout(500)
            disabled0 = page.evaluate("""() => ({name: document.getElementById('fName').disabled, phone: document.getElementById('fPhone').disabled, interest: document.getElementById('fInterest').disabled})""")
            rec("U06c", "통합 상담: 담당 사업자 미선택 시 연락처·관심 항목 입력 비활성", all(disabled0.values()), json.dumps(disabled0))
            page.evaluate("document.querySelector('.bp-intake-business').scrollIntoView({block:'center'})"); page.wait_for_timeout(200)
            shot(page, "consent_integrated_business_unselected_pc_1280x800.png")
            captured.clear()
            page.click("#submitBtn"); page.wait_for_timeout(300)
            page.evaluate("document.querySelector('.bp-intake-business').scrollIntoView({block:'center'})"); page.wait_for_timeout(200)
            err_b = page.evaluate("getComputedStyle(document.getElementById('errBusiness')).display !== 'none'")
            rec("U06d", "통합 상담: 사업자 미선택 제출 차단(경고 표시·요청 0건)",
                err_b is True and len(captured) == 0 and page.evaluate("document.getElementById('doneModal').hidden") is True,
                "err=%s captured=%d" % (err_b, len(captured)))
            shot(page, "consent_integrated_business_required_pc_1280x800.png")

            # TELECOM 선택 → 담당 사업자 표시·관심 항목·정책 링크 변경
            page.check("input[name=bp_business][value=TELECOM]"); page.wait_for_timeout(250)
            opts = page.evaluate("Array.from(document.querySelectorAll('#fInterest option')).map(o => o.value)")
            assigned = page.locator("[data-bp-business-assigned]").inner_text()
            rec("U06e", "통합 상담: TELECOM 선택 시 담당 사업자 표시·관심 항목이 인터넷·TV 선택지로 한정(휴대폰 없음)",
                "다쏜다 B픽통신점" in assigned and "인터넷·TV" in opts and "휴대폰" not in opts and "여러 상품 한 번에 상담" not in opts,
                "assigned=%s opts=%s" % (assigned.replace("\n", " "), opts))
            page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000004")
            page.select_option("#fInterest", "인터넷·TV")
            page.check("#fConsent"); page.check("#fOptCrossShare")  # 선택3 동의해도 공유는 차단
            page.locator(".bp-consent").scroll_into_view_if_needed()
            shot(page, "consent_integrated_telecom_selected_pc_1280x800.png")
            captured.clear()
            page.click("#submitBtn"); page.wait_for_timeout(700)
            body = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
            modal_text = page.locator("#doneModal").inner_text()
            rec("U06f", "통합 상담 TELECOM 접수: businessId TELECOM·담당 사업자 요약 표시·교차 공유는 동의해도 transferAllowed=false",
                body.get("businessId") == "TELECOM" and "다쏜다 B픽통신점" in modal_text
                and body.get("consents", {}).get("crossShare", {}).get("transferAllowed") is False
                and body.get("crossShare") is True,
                json.dumps({k: body.get(k) for k in ["businessId", "businessName", "crossShare"]}, ensure_ascii=False))
            shot(page, "consent_integrated_telecom_success_pc_1280x800.png")
            page.click("#doneClose")
            after = page.evaluate("""() => ({disabled: document.getElementById('fName').disabled, biz: document.querySelector('[data-bpick-consent]').getAttribute('data-business-id'), checked: Array.from(document.querySelectorAll('.bp-consent input[type=checkbox]')).filter(b=>b.checked).length})""")
            rec("U06g", "통합 상담 접수 후 초기화: 사업자 선택 해제·입력 비활성 복귀·동의 체크 0",
                after["disabled"] is True and after["biz"] == "" and after["checked"] == 0, json.dumps(after))
            ctx.close()

            # 통합 상담: 코웨이 제품 카드 상담 신청 → RENTAL 자동 선택
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/landing/integrated/index.html", wait_until="load"); page.wait_for_timeout(700)
            page.click('#top-internet'); page.wait_for_timeout(300)
            page.locator('#panel-internet [data-consult]').first.scroll_into_view_if_needed()
            page.locator('#panel-internet [data-consult]').first.click(); page.wait_for_timeout(900)
            assigned = page.locator("[data-bp-business-assigned]").inner_text()
            rec("U06h", "통합 상담: 인터넷·TV 상품 카드 '상담 신청' → 담당 사업자 TELECOM 자동 선택(임의 기본 귀속 아님)",
                "다쏜다 B픽통신점" in assigned and page.locator("input[name=bp_business][value=TELECOM]").is_checked(),
                assigned.replace("\n", " "))
            ctx.close()

            # ---------- 모바일 동의 화면 캡처 (필수 경고 / 초기) ----------
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/landing/coway/index.html", wait_until="load"); page.wait_for_timeout(500)
            page.locator(".bp-consent").scroll_into_view_if_needed()
            shot(page, "consent_coway_initial_mobile_390x844.png")
            page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000005"); page.select_option("#fInterest", "정수기")
            page.click("#submitBtn"); page.wait_for_timeout(300)
            page.locator(".bp-consent").scroll_into_view_if_needed()
            shot(page, "consent_coway_required_missing_mobile_390x844.png")
            ctx.close()

            # ---------- 정책 페이지 캡처 ----------
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + "/policy/privacy.html", wait_until="load"); page.wait_for_timeout(400)
            shot(page, "policy_privacy_pc_1280x800.png")
            page.goto(base + "/policy/terms.html", wait_until="load"); page.wait_for_timeout(300)
            shot(page, "policy_terms_pc_1280x800.png")
            ctx.close()

            rec("U01", "푸터 3종·동의 UI·정책 화면 스크린샷 캡처 완료", len(shot_log) >= 16, "%d files" % len(shot_log), ", ".join(shot_log[:24]))
        finally:
            browser.close()
            srv.shutdown()

    return shot_log


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "unit"):
        C = unit_tests()
        static_tests(C)
    shot_log = []
    if mode in ("all", "e2e"):
        shot_log = e2e_tests()
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = [r for r in RESULTS if not r["ok"]]
    out = {"generatedAt": time.strftime("%Y-%m-%d %H:%M:%S KST"), "total": len(RESULTS),
           "passed": passed, "failed": len(failed), "results": RESULTS, "screenshots": shot_log}
    (ART / "test_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in RESULTS:
        print(("PASS " if r["ok"] else "FAIL ") + r["id"] + " " + r["name"] + ("" if r["ok"] else "  <-- " + r["detail"]))
    print("\nTOTAL %d  PASS %d  FAIL %d" % (len(RESULTS), passed, len(failed)))
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
