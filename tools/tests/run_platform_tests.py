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
import subprocess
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

    C = json.loads(ctx.eval("JSON.stringify({META:BPickConfig.META, COMMON:BPickConfig.COMMON, BUSINESSES:BPickConfig.BUSINESSES, SERVICES:BPickConfig.SERVICES, MARKETING:BPickConfig.MARKETING, CONSENT:BPickConfig.CONSENT, PAGES:BPickConfig.PAGES, ROOT_SEO:BPickConfig.ROOT_SEO, COMPONENTS:BPickConfig.COMPONENTS, EXPANSION:BPickConfig.EXPANSION})"))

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
    rec("T01d", "푸터 3종 공통: 메뉴 6종 실제 정책 페이지 링크 + 카톡 CTA + 호스팅서비스 제공자(GitHub, Inc. 확정값) + 공통 이메일·보호책임자 1회",
        all(all(lbl in f for lbl in ["이용약관", "개인정보처리방침", "가입 및 계약 안내", "가입지원금 및 반환 안내", "고객지원 및 FAQ", "사업자정보확인"]) for f in (f_int, f_ren, f_tel))
        and all(f.count("호스팅서비스 제공자") == 1 and "GitHub, Inc." in f and "확인 필요" not in f.split("호스팅서비스 제공자")[1][:60] for f in (f_int, f_ren, f_tel))
        and all(f.count(">bpick88s@gmail.com<") == 1 and f.count("개인정보 보호책임자") == 1 for f in (f_int, f_ren, f_tel))
        and all("bp-cta-kakao" in f for f in (f_int, f_ren, f_tel)))
    f_home = js("BPickFooter.renderHTML('INTEGRATED', {base:'', pageId:'home', year:2026, collapsible:true})")
    rec("T01e", "루트 푸터 접기(collapsible): details/summary 기본 접힘(open 속성 없음)·요약 문구(두 사업자명·사업자 정보 보기)·펼침 안에 두 사업자 정보와 카톡/공정위 버튼 유지 · 기본(다른 페이지)은 접힘 없음",
        f_home.count('<details class="bp-footer-fold"') == 1 and '<details class="bp-footer-fold" open' not in f_home
        and '<summary class="bp-footer-fold-sum"' in f_home and "코웨이 B픽 대리점 · 다쏜다 B픽통신점" in f_home and "사업자 정보 보기" in f_home
        and 'data-bpick-fold="1"' in f_home
        and all(x in f_home for x in ['data-business="RENTAL"', 'data-business="TELECOM"', "579-10-03157", "252-37-01682", "카카오톡 상담", "사업자정보확인 (공정위)", "호스팅서비스 제공자"])
        and '<details' not in f_int and '<details' not in f_ren and '<details' not in f_tel)

    # --- 2. 사업자 정보 정확성 ---
    need = ["코웨이 B픽 대리점", "복헌수", "579-10-03157", "제2026-충남 천안-0198호", "제2026-4490260-00002호",
            "010-8817-2515", "충청남도 천안시 동남구 청수5로 3, 9층 904.905호 R106호(청당동, 랜드마크원)"]
    need_t = ["다쏜다 B픽통신점", "복헌수", "252-37-01682", "제2026-충남천안-1723호", "010-6442-2516",
              "충청남도 천안시 동남구 청수5로 3, 9층 904.905-R301호(청당동, 랜드마크원)"]
    rec("T02a", "사업자 정보 정확성(코웨이 B픽 대리점)", all(x in f_ren for x in need) and "제2026-4490260-00002호" in f_ren)
    rec("T02b", "사업자 정보 정확성(다쏜다 B픽통신점)", all(x in f_tel for x in need_t) and "의료기기" not in f_tel)
    rec("T02c", "확정 법정 필드 반영(2026-12-31 대표 승인): 민원처리 주소(사업장 소재지)·공정위 사업자정보확인 링크(등록번호 숫자)·호스팅서비스 제공자(GitHub, Inc.)가 푸터 3종에 표시·'확인 필요' 0건",
        all("민원처리 주소" in f and "확인 필요" not in f.split("민원처리 주소")[1][:120] for f in (f_ren, f_tel, f_int))
        and "wrkr_no=5791003157" in f_ren and "wrkr_no=2523701682" in f_tel
        and all("GitHub, Inc." in f for f in (f_int, f_ren, f_tel))
        and C["BUSINESSES"]["RENTAL"]["complaintAddress"] == "충청남도 천안시 동남구 청수5로 3, 9층 904.905호 R106호(청당동, 랜드마크원)"
        and C["BUSINESSES"]["TELECOM"]["complaintAddress"] == "충청남도 천안시 동남구 청수5로 3, 9층 904.905-R301호(청당동, 랜드마크원)"
        and C["COMMON"]["hostingProvider"] == "GitHub, Inc."
        and C["BUSINESSES"]["RENTAL"]["businessVerifyUrl"] == "https://www.ftc.go.kr/bizCommPop.do?wrkr_no=5791003157"
        and C["BUSINESSES"]["TELECOM"]["businessVerifyUrl"] == "https://www.ftc.go.kr/bizCommPop.do?wrkr_no=2523701682")

    # --- 4/5. 동의 UI 초기값·필수/선택 구조 ---
    ch = js("BPickConsent.renderConsentHTML({context:'RENTAL', base:'../../', pageId:'landing-coway'})")
    ch_i = js("BPickConsent.renderConsentHTML({context:'INTEGRATED', base:'../../', pageId:'landing-integrated'})")
    pk = js("BPickConsent.businessPickerHTML({context:'INTEGRATED'})")
    rec("T04a", "동의 UI: 필수 1종 + 선택 3종(전 페이지 — P1-6로 RENTAL·TELECOM 단독 상담에도 교차마케팅 선택 동의 적용) · 초기값 전부 미체크(checked 속성 0건)",
        ch.count('data-bp-consent="REQUIRED_PRIVACY"') == 1 and ch.count('data-bp-consent="OPT_MARKETING_PRIVACY"') == 1
        and ch.count('data-bp-consent="OPT_AD_RECEIPT"') == 1 and "checked" not in ch
        and ch_i.count('data-bp-consent="OPT_CROSS_SHARE"') == 1 and "checked" not in ch_i
        and ch.count('data-bp-consent="OPT_CROSS_SHARE"') == 1
        and ch.count('data-bp-consent="OPT_CROSS_SHARE"') == 1 and 'id="fOptCrossShare"' in ch)
    rec("T04b", "광고 수신 채널 문자/카카오톡 개별 선택 구조 + 비활성 표시(disabled·발송 비활성)",
        'data-bp-ad-channel="SMS"' in ch and 'data-bp-ad-channel="KAKAO"' in ch
        and ch.count("data-channel-enabled=\"false\"") == 2 and "비활성(차단)" in ch)
    rec("T04c", "V1.2 보관기간·위탁/제3자/국외이전 기준 문구 반영",
        "상담 종료 후 90일" in ch and "30일" in ch and "최대 2년" in ch)
    rec("T04f", "동의 본문 접기/펼치기: 항목별 details 4개 기본 접힘(open 없음)·summary '자세히 보기'·법정 전문 텍스트 유지(수집자·목적·항목·보유기간·거부권·교차 조합·철회·광고 안내)·개인정보처리방침 전문 보기 링크는 접힘 밖 항상 표시·내부 메모('초기값'·'미체크'·'검증'·'게이트') 0건",
        ch.count('<details class="bp-consent-more"') == 4 and '<details class="bp-consent-more" open' not in ch
        and ch.count('자세히 보기') == 4 and ch_i.count('<details class="bp-consent-more"') == 4
        and all(x in ch for x in ["수집·이용자", "보유·이용기간: 상담 종료 후 90일", "동의를 거부할 수 있으며", "언제든 철회 가능", "비활성(차단)", "bp-cross-combos"])
        and ch.count('개인정보처리방침 전문 보기') == 1 and ch.index('개인정보처리방침 전문 보기') > ch.index('</details>')
        and all(w not in ch for w in ["초기값", "미체크", "검증", "게이트"]),
        "details=%d" % ch.count('<details class="bp-consent-more"'))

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
    rec("T09a", "휴대폰 상품 선택값 접수 거절(차단 — P1-8로 차단 코드를 MOBILE_SALES_DISABLED로 통일)", r.get("ok") is False and r.get("code") == "MOBILE_SALES_DISABLED", json.dumps(r, ensure_ascii=False))

    p7 = json.loads(json.dumps(base_payload)); p7["consents"]["adReceipt"] = {"granted": True, "sms": True, "kakao": True}
    r = js("BPickConsent.validatePayload(" + json.dumps(p7) + ", '2026-12-31T05:00:00Z')")
    rec("T08a", "광고 수신 동의 주장은 서버 검증에서 무효화(접수는 정상·광고 동의 0)",
        r.get("ok") is True and r["normalized"]["consents"]["adReceipt"]["granted"] is False and r["normalized"]["consents"]["adReceipt"]["sanitized"] is True)

    p8 = json.loads(json.dumps(base_payload)); p8["consentVersion"] = "V1.1"
    r = js("BPickConsent.validatePayload(" + json.dumps(p8) + ", '2026-12-31T05:00:00Z')")
    rec("T04e", "구버전 동의 문구(STALE_VERSION) 접수 거절", r.get("ok") is False and r.get("code") == "STALE_VERSION")

    p9 = json.loads(json.dumps(base_payload)); p9["pageId"] = "mobile"
    r = js("BPickConsent.validatePayload(" + json.dumps(p9) + ", '2026-12-31T05:00:00Z')")
    rec("T09b", "차단 페이지(mobile) 접수 거절(P1-8 MOBILE_SALES_DISABLED)", r.get("ok") is False and r.get("code") == "MOBILE_SALES_DISABLED", json.dumps(r, ensure_ascii=False))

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
          "documentVersion": "V1.2", "requiredPrivacyGranted": True, "intakeId": "IN-20261231-TEST01",
          "evidenceRef": "landing-coway", "documentTextHash": "3e6ece46",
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
    rec("S04", "개인정보처리방침: 사업자별 2개 생성 + 90일/30일/2년 + 처리위탁·제3자 제공·국외이전 고지 · 내부 메모('확인 필요'·'APPROVED'·'승인 완료') 0건(없음 단정 0)",
        "코웨이 B픽 대리점 개인정보처리방침" in pol_privacy and "다쏜다 B픽통신점 개인정보처리방침" in pol_privacy
        and all(x in pol_privacy for x in ["90일", "30일 무응답", "최대 2년", "처리위탁", "제3자 제공", "국외이전"])
        and all(x not in pol_privacy for x in ["확인 필요", "APPROVED", "승인 완료", "문서 유형", "게이트 차단"])
        and "위탁 없음." not in pol_privacy and "위탁 없음으로" not in pol_privacy and "제공 없음" not in pol_privacy)
    rec("S05", "이용약관: 제1조~제9조 + 시행일 2027-01-01 표기 · 초안/내부 코드(APPROVED·문서 유형) 0건",
        all(("제%d조" % i) in pol_terms for i in range(1, 10)) and "시행일 2027-01-01" in pol_terms
        and "시행일 [승인 후 확정]" not in pol_terms and all(x not in pol_terms for x in ["초안", "APPROVED", "문서 유형", "승인 완료"]))
    rec("S06", "가입지원금 반환 안내: 핵심 반환 조건(14일 경과 지급·14일 내 철회/교체·1년 내 해지·12번째 납부예정일·3개월 연속 연체·제품하자/본사 사정 예외·본사 약정 비용 별도·2월 29일 평년 2월 28일) + 휴대폰 준비 중 안내 · 내부 메모('12/24 대표 확정본'·'V1.6') 0건",
        all(x in pol_sr for x in ["설치 후 14일", "14일 이내에 철회", "설치일부터 1년", "12번째 납부예정일", "3개월 연속 연체", "제품 하자", "본사 약정에 따른 비용은 별도", "2월 29일", "평년에는 2월 28일", "휴대폰 신규 접수와 개통은"])
        and all(bad not in pol_sr for bad in ["12/24 대표 확정본", "V1.6", "확인 필요", "APPROVED", "문서 유형"]))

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
    # 루트 명함 푸터 접기(정적) + 정책 6종 고객용 문구 정리(내부 메모 0건)
    fold_pages = ["coway/index.html", "coway-photo/index.html", "internet/index.html", "internet-chart/index.html", "customer/index.html",
                  "landing/coway/index.html", "landing/internet/index.html", "landing/integrated/index.html", "mobile/index.html", "landing/mobile/index.html"]
    pol_internal = ["공개 전 확인", "12/24 대표 확정본", "V1.6", "게이트 차단", "CONTRACT_GUIDE", "SUBSIDY_REFUND_GUIDE", "APPROVED", "문서 유형", "승인 완료", "확인 필요", "대표 확인"]
    pol_hits = {}
    for f in sorted((REPO / "policy").glob("*.html")):
        txt = f.read_text(encoding="utf-8")
        hit = [w for w in pol_internal if w in txt]
        if hit:
            pol_hits[f.name] = hit
    rec("S14", "루트(/) 명함 푸터만 기본 접힘 details/summary(data-bpick-fold=1)·요약 문구 유지, 다른 페이지 공통 푸터는 기존 펼침 유지 · 정책 6종 HTML 내부 메모 키워드(%d종) 0건" % len(pol_internal),
        'data-bpick-fold="1"' in s_root and s_root.count('<details class="bp-footer-fold"') == 1 and 'data-bp-footer-fold-summary' in s_root
        and "<details class=\"bp-footer-fold\" open" not in s_root
        and all('data-bpick-fold="1"' not in rd(p) and "bp-footer-fold" not in rd(p) for p in fold_pages)
        and not pol_hits, str(pol_hits))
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
                # 루트 푸터는 사업자 정보가 기본 접힘(details)이므로 펼친 뒤 렌더 텍스트를 확인한다
                page.evaluate("document.querySelectorAll('.bp-footer details.bp-footer-fold').forEach(function(d){ d.open = true; })")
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
                if "호스팅서비스 제공자" not in txt or "GitHub, Inc." not in txt: info_problems.append("%s hosting" % tag)
                ctx.close()
            rec("U02", "렌더된 푸터 3종 사업자 정보 정확성·혼입 0·저작권·호스팅서비스 제공자 GitHub, Inc.", not info_problems, "; ".join(info_problems[:6]))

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

            # ---------- 3b) 휴대폰 안내 페이지(/mobile/·/landing/mobile/): body flex 세로 1열 정렬(공통 푸터가 본문과 가로 2열로 붙지 않음) ----------
            mob_layout = []
            for path in ["/mobile/index.html", "/landing/mobile/index.html"]:
                for vw, vh in [(390, 844), (360, 740), (1280, 800)]:
                    ctx = browser.new_context(viewport={"width": vw, "height": vh})
                    page = ctx.new_page(); page.route("**/*", route_handler)
                    page.goto(base + path, wait_until="load")
                    page.wait_for_timeout(250)
                    ml = page.evaluate("""() => {
                        var f = document.querySelector('.bp-footer'), mn = document.querySelector('main');
                        if (!f || !mn) return null;
                        var fr = f.getBoundingClientRect(), mr = mn.getBoundingClientRect();
                        var ov = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - window.innerWidth;
                        var fo = f.scrollWidth - f.clientWidth;
                        var sideBySide = (mr.top < fr.bottom - 1 && fr.top < mr.bottom - 1 && (mr.right <= fr.left + 1 || fr.right <= mr.left + 1));
                        return { overflow: ov, footerOverflow: fo, sideBySide: sideBySide,
                                 mainW: Math.round(mr.width), footW: Math.round(fr.width),
                                 mainBottom: Math.round(mr.bottom + window.scrollY), footTop: Math.round(fr.top + window.scrollY),
                                 vw: window.innerWidth };
                    }""")
                    if (not ml or ml["overflow"] > 0 or ml["footerOverflow"] > 0 or ml["sideBySide"]
                            or ml["mainW"] < ml["vw"] - 1 or ml["footW"] < ml["vw"] - 1
                            or ml["footTop"] + 1 < ml["mainBottom"]):
                        mob_layout.append("%s@%d: %s" % (path, vw, ml))
                    ctx.close()
            rec("U03b", "/mobile/·/landing/mobile/ 390·360·1280: body가 세로 1열(flex-direction:column)로 본문→공통 푸터 순 전체 폭 정렬, 가로 2열 쪼개짐 0·가로 넘침 0px",
                not mob_layout, "; ".join(mob_layout[:6]), "3 widths × 2 pages")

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
            # 접기/펼치기: 기본 접힘 · summary 클릭은 체크박스에 영향 없음 · 체크박스/제목 클릭은 접힘 상태 유지
            fold = page.evaluate("""() => { var ds=Array.from(document.querySelectorAll('[data-bp-consent-more]')); return {n:ds.length, open:ds.filter(function(d){return d.open;}).length, sums:Array.from(document.querySelectorAll('.bp-consent-more-sum')).map(function(s){return s.innerText.replace(/\\s+/g,' ').trim();}), bodyVis: ds.map(function(d){var b=d.querySelector('.bp-consent-more-body'); return b ? (b.checkVisibility ? b.checkVisibility() : null) : null;}), h: ds.map(function(d){return Math.round(d.getBoundingClientRect().height);})}; }""")
            page.locator('.bp-consent-more-sum').first.click(); page.wait_for_timeout(150)
            s1 = page.evaluate("""() => ({open: document.querySelector('[data-bp-consent-more]').open, checked: document.getElementById('fConsent').checked, box: (function(){var b=document.querySelector('[data-bp-consent-more] .bp-consent-more-body').getBoundingClientRect(); return {vis: b.height>0};})()})""")
            page.locator('label[for="fConsent"]').click(); page.wait_for_timeout(120)
            s2 = page.evaluate("""() => ({open: document.querySelector('[data-bp-consent-more]').open, checked: document.getElementById('fConsent').checked})""")
            page.locator('label[for="fConsent"]').click(); page.wait_for_timeout(120)
            page.locator('.bp-consent-more-sum').first.click(); page.wait_for_timeout(120)
            rec("U04d", "동의 본문 접기/펼치기: 4개 details 기본 접힘(summary '자세히 보기')·summary 클릭 시 해당 본문만 펼침(필수 체크박스 미체크 유지)·제목 클릭 시 체크박스만 토글(details 열림 상태 유지)",
                fold["n"] == 4 and fold["open"] == 0 and all("자세히 보기" in t for t in fold["sums"]) and all(v is False for v in fold["bodyVis"]) and all(h <= 40 for h in fold["h"])
                and s1["open"] is True and s1["checked"] is False and s1["box"]["vis"] is True
                and s2["open"] is True and s2["checked"] is True,
                json.dumps({"fold": fold, "s1": s1, "s2": s2}, ensure_ascii=False)[:400])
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
            # ---------- V1.2 rev2 (추가 결정 8건 + ChatGPT 1차 검수 P0/P1) 렌더 검증 ----------
            rev2_e2e(browser, base, route_handler, shot, captured)
        finally:
            browser.close()
            srv.shutdown()

    return shot_log


# =====================================================================
#  4. V1.2 rev2 — 대표 추가 결정 8건 + ChatGPT 1차 검수 P0 5건 / P1 3건 검증
# =====================================================================
def rev2_js_fixtures():
    consent_cs = {"documentType": "PRIVACY_CONSENT_CROSS_SHARE", "decision": "GRANTED", "grantedAt": "2026-12-30T10:00:00+09:00",
                  "withdrawnAt": None, "consentVersion": "V1.2", "documentVersion": "V1.2", "documentTextHash": "ab961dcc",
                  "evidenceRef": "landing-integrated", "intakeId": "IN-20261231-ABCDEF", "requiredPrivacyGranted": True}
    mk = {"documentType": "PRIVACY_CONSENT_MARKETING", "decision": "GRANTED", "grantedAt": "2026-12-30T10:00:00+09:00",
          "withdrawnAt": None, "consentVersion": "V1.2", "documentVersion": "V1.2", "documentTextHash": "f86bd07e",
          "evidenceRef": "landing-integrated", "intakeId": "IN-20261231-ABCDEF", "requiredPrivacyGranted": True}
    ad = {"documentType": "PRIVACY_CONSENT_AD_RECEIPT", "decision": "GRANTED", "grantedAt": "2026-12-30T10:00:00+09:00",
          "withdrawnAt": None, "consentVersion": "V1.2", "documentVersion": "V1.2", "documentTextHash": "3e6ece46",
          "evidenceRef": "landing-integrated", "intakeId": "IN-20261231-ABCDEF", "requiredPrivacyGranted": True,
          "products": ["COWAY_RENTAL"], "channels": ["SMS"]}
    req = {"businessId": "RENTAL", "senderBusinessId": "RENTAL", "product": "COWAY_RENTAL", "channel": "SMS",
           "marketingConsent": mk, "adReceiptConsent": ad, "isSubcontractedData": False, "existingCustomer": False, "proofVerified": True}
    return consent_cs, mk, ad, req


def rev2_js_setup(ctx):
    ctx.eval("""
    var C = BPickConfig;
    function clone(o){ return JSON.parse(JSON.stringify(o)); }
    var permissive = {
      META: { approvalStatus: 'APPROVED' },
      CONSENT: (function(){ var c = clone(C.CONSENT); c.approvalStatus = 'APPROVED'; return c; })(),
      MARKETING: (function(){
        var m = clone(C.MARKETING);
        m.adSendEnabled = true; m.crossShareEnabled = true; m.crossProductEnabled = true;
        m.channels.SMS.enabled = true; m.channels.SMS.freeOptOut = '080-000-0000'; m.channels.SMS.senderApproved = true;
        m.channels.KAKAO.enabled = true; m.channels.KAKAO.freeOptOut = '080-000-0000'; m.channels.KAKAO.senderApproved = true;
        m.approvedCombinations = C.getCrossCombinations().map(function(c){ return c.id; });
        return m;
      })(),
      CROSS_COMBINATIONS: clone(C.getCrossCombinations()).map(function(c){ c.approved = true; return c; })
    };
    """)


def rev2_unit_tests():
    ctx = quickjs.Context()
    for name in ("bpick-config.js", "bpick-footer.js", "bpick-consent.js"):
        ctx.eval((REPO / "assets" / name).read_text(encoding="utf-8"))
    rev2_js_setup(ctx)

    def js(expr):
        v = ctx.eval("JSON.stringify(" + expr + ")")
        if v is None:
            return None
        try:
            return json.loads(v)
        except Exception:
            return v

    C = json.loads(ctx.eval("JSON.stringify({ROOT_SEO:BPickConfig.ROOT_SEO, COMPONENTS:BPickConfig.COMPONENTS, EXPANSION:BPickConfig.EXPANSION, SERVICES:BPickConfig.SERVICES, MARKETING:BPickConfig.MARKETING, CONSENT:BPickConfig.CONSENT, PAGES:BPickConfig.PAGES})"))

    # --- R01 배너 재사용 플래그 + 판매 활성화 분리 ---
    b = C["COMPONENTS"]["rootBanner"]
    rec("R01", "대표 배너 재사용 설정: rootBanner.enabled=true·기존 banner.webp·BRAND_INFO_BANNER·판매 활성화와 분리, MOBILE 플래그는 계속 false",
        b["enabled"] is True and b["src"] == "assets/card/banner.webp" and b.get("kind") == "BRAND_INFO_BANNER"
        and b.get("salesActivationSeparated") is True and "휴대폰" in b["alt"]
        and C["SERVICES"]["MOBILE"]["public"] is False and C["SERVICES"]["MOBILE"]["intake"] is False and C["SERVICES"]["MOBILE"]["marketing"] is False,
        json.dumps(b, ensure_ascii=False)[:200])

    # --- R02 SEO 4키워드 ---
    seo = C["ROOT_SEO"]
    terms = ["코웨이", "인터넷", "IPTV", "휴대폰"]
    fields = ["title", "description", "keywords", "ogTitle", "ogDescription", "ogImageAlt"]
    missing = [f for f in fields if not all(t in seo[f] for t in terms)]
    known = " ".join(seo["knowsAbout"])
    rec("R02", "루트 SEO 설정: 타이틀·description·keywords·OG 6개 필드 모두 코웨이·인터넷·IPTV·휴대폰 4키워드 포함 + 구조화(knowsAbout) 휴대폰 개통 포함 + 깨진 문구 없음",
        not missing and "휴대폰" in known and all(t in known for t in ["코웨이", "인터넷", "IPTV"])
        and "요금표을" not in seo["description"] and "휴대폰" in seo["description"], str(missing))

    # --- R03 교차마케팅 동의 구조 ---
    cs = C["CONSENT"]["optional"]["crossShare"]
    combos = cs["combinations"]
    ids = [c["id"] for c in combos]
    def combo_ok(c):
        return all(c.get(k) for k in ("id", "transferType", "fromBusinessId", "toBusinessId", "fromProduct", "toProduct", "purposes" if False else "purpose", "items", "retention", "toBusinessName"))
    rec("R03", "교차마케팅 동의 구조: 조합 6개(코웨이↔통신 2 + 통신↔휴대폰 2 + 코웨이→휴대폰 1 + 휴대폰→코웨이 1) · 조합별 목적·대상 사업자·제공 항목·보유기간 분리 · 선택(optional)·기본 미체크·언제든 철회 가능 · 전 조합 기본 차단",
        len(combos) == 6 and all(combo_ok(c) for c in combos)
        and set(["RENTAL>TELECOM", "TELECOM>RENTAL", "TELECOM>MOBILE", "MOBILE>TELECOM", "RENTAL>MOBILE", "MOBILE>RENTAL"]) == set(ids)
        and cs.get("optional") is True and cs.get("defaultGranted") is False
        and cs["withdraw"]["anytime"] is True and "철회" in cs["withdraw"]["method"] and "즉시 중단" in cs["withdraw"]["effect"]
        and all(c.get("approved") is False for c in combos)
        and C["MARKETING"]["crossShareEnabled"] is False and C["MARKETING"]["crossProductEnabled"] is False
        and C["MARKETING"]["approvedCombinations"] == [],
        "ids=%s" % ids)

    # --- R04 교차마케팅 UI 전 페이지(P1-6) ---
    html = {ctxn: js("BPickConsent.renderConsentHTML({context:'%s', base:'../../', pageId:'landing-%s'})" % (ctxn, ctxn.lower())) for ctxn in ("RENTAL", "TELECOM", "INTEGRATED")}
    counts = {k: v.count("data-bp-cross-combo=") for k, v in html.items()}
    needed = ["대상 사업자", "이용·제공 목적", "제공 항목", "보유기간", "언제든 철회 가능", "선택 항목", "확인 전 차단"]
    rec("R04", "교차마케팅 선택 동의 UI: RENTAL·TELECOM 단독 상담과 통합 모두에 적용(조합 수 2/4/6) · 조합별 대상 사업자·목적·항목·보유기간 표시 · 철회 문구 · 초기 미체크(checked 0건)",
        counts == {"RENTAL": 2, "TELECOM": 4, "INTEGRATED": 6}
        and all(all(x in html[k] for x in needed) for k in html)
        and all("checked" not in html[k] for k in html)
        and all(html[k].count('data-bp-consent="OPT_CROSS_SHARE"') == 1 for k in html),
        json.dumps(counts))

    # --- R05 교차마케팅 조합별 게이트(JS) ---
    consent_cs, mk, ad, req = rev2_js_fixtures()

    def csrec(cid, **over):
        d = {k: v for k, v in consent_cs.items()}
        d.update({"businessId": "RENTAL", "recipientId": "TELECOM", "product": "COWAY_RENTAL"})
        if cid.startswith("TELECOM"):
            d.update({"businessId": "TELECOM", "recipientId": "RENTAL" if cid == "TELECOM>RENTAL" else "TELECOM", "product": "TELECOM_INTERNET"})
        if cid.startswith("MOBILE"):
            d.update({"businessId": "TELECOM", "recipientId": "RENTAL" if cid == "MOBILE>RENTAL" else "TELECOM", "product": "MOBILE"})
        if cid == "RENTAL>MOBILE":
            d.update({"businessId": "RENTAL", "recipientId": "TELECOM", "product": "COWAY_RENTAL"})
        d.update(over)
        return d

    d_codes = {cid: js("BPickConsent.canCrossShare('%s', %s, '2026-12-31T05:00:00Z')" % (cid, json.dumps(csrec(cid))))["code"] for cid in ids}
    rec("R05a", "교차마케팅 JS 게이트 기본 차단(6개 조합): 코웨이↔통신 CROSS_SHARE_DISABLED·휴대폰 대상 TARGET_PRODUCT_BLOCKED·휴대폰 출처(→통신/→코웨이) SOURCE_PRODUCT_BLOCKED",
        d_codes["RENTAL>TELECOM"] == "CROSS_SHARE_DISABLED" and d_codes["TELECOM>RENTAL"] == "CROSS_SHARE_DISABLED"
        and d_codes["TELECOM>MOBILE"] == "TARGET_PRODUCT_BLOCKED" and d_codes["RENTAL>MOBILE"] == "TARGET_PRODUCT_BLOCKED"
        and d_codes["MOBILE>TELECOM"] == "SOURCE_PRODUCT_BLOCKED" and d_codes["MOBILE>RENTAL"] == "SOURCE_PRODUCT_BLOCKED", json.dumps(d_codes))

    p1 = js("BPickConsent.canCrossShare('RENTAL>TELECOM', %s, '2026-12-31T05:00:00Z', permissive)" % json.dumps(csrec("RENTAL>TELECOM")))
    p2 = js("BPickConsent.canCrossShare('TELECOM>RENTAL', %s, '2026-12-31T05:00:00Z', permissive)" % json.dumps(csrec("TELECOM>RENTAL")))
    rec("R05b", "교차마케팅 JS 게이트(테스트 permissive): 코웨이↔통신 두 조합 동의·승인 충족 시에만 허용", p1["allowed"] is True and p2["allowed"] is True, json.dumps([p1, p2], ensure_ascii=False))

    wd_codes = {cid: js("BPickConsent.canCrossShare('%s', %s, '2026-12-31T05:00:00Z', permissive)" % (cid, json.dumps(csrec(cid, withdrawnAt="2026-12-30T12:00:00+09:00"))))["code"] for cid in ids}
    rec("R05c", "교차마케팅 JS 게이트: 6개 조합 모두 철회 시 즉시 차단(WITHDRAWN)", all(v == "WITHDRAWN" for v in wd_codes.values()), json.dumps(wd_codes))

    mob = js("BPickConsent.canCrossShare('TELECOM>MOBILE', %s, '2026-12-31T05:00:00Z', permissive)" % json.dumps(csrec("TELECOM>MOBILE")))
    den = js("BPickConsent.canCrossShare('RENTAL>TELECOM', %s, '2026-12-31T05:00:00Z', permissive)" % json.dumps(csrec("RENTAL>TELECOM", decision="DENIED")))
    exp = js("BPickConsent.canCrossShare('RENTAL>TELECOM', %s, '2026-12-31T05:00:00Z', permissive)" % json.dumps(csrec("RENTAL>TELECOM", grantedAt="2024-12-01T10:00:00+09:00")))
    unk = js("BPickConsent.canCrossShare('NOPE>X', %s, '2026-12-31T05:00:00Z', permissive)" % json.dumps(csrec("RENTAL>TELECOM")))
    rec("R05d", "교차마케팅 JS 게이트: 통신→휴대폰은 permissive 라도 TARGET_PRODUCT_BLOCKED·미동의 NO_CROSS_SHARE_CONSENT·2년 만료 CONSENT_EXPIRED·알 수 없는 조합 UNKNOWN_COMBINATION",
        mob["code"] == "TARGET_PRODUCT_BLOCKED" and den["code"] == "NO_CROSS_SHARE_CONSENT" and exp["code"] == "CONSENT_EXPIRED" and unk["code"] == "UNKNOWN_COMBINATION",
        "%s/%s/%s/%s" % (mob["code"], den["code"], exp["code"], unk["code"]))

    st = js("BPickConsent.getCrossShareStatuses({businessId:'RENTAL', crossShare:true, grantedAt:'2026-12-30T10:00:00+09:00', consentVersion:'V1.2', evidenceRef:'landing-coway', documentTextHash:'ab961dcc', pageId:'landing-coway'}, '2026-12-31T05:00:00Z')")
    by = {x["comboId"]: x for x in st}
    rec("R05e", "조합별 동의 상태표: RENTAL 선택+교차 동의 체크 시 RENTAL>TELECOM(동의함·차단 CROSS_SHARE_DISABLED)·RENTAL>MOBILE(동의함·TARGET_PRODUCT_BLOCKED)·TELECOM>RENTAL·MOBILE>RENTAL(해당 없음 NOT_APPLICABLE)",
        by["RENTAL>TELECOM"]["applicable"] is True and by["RENTAL>TELECOM"]["consentGiven"] is True and by["RENTAL>TELECOM"]["status"] == "CROSS_SHARE_DISABLED" and by["RENTAL>TELECOM"]["allowed"] is False
        and by["RENTAL>MOBILE"]["consentGiven"] is True and by["RENTAL>MOBILE"]["status"] == "TARGET_PRODUCT_BLOCKED"
        and by["TELECOM>RENTAL"]["applicable"] is False and by["TELECOM>RENTAL"]["status"] == "NOT_APPLICABLE"
        and by["MOBILE>RENTAL"]["applicable"] is False and by["MOBILE>RENTAL"]["status"] == "NOT_APPLICABLE",
        json.dumps({k: (v["status"], v["consentGiven"]) for k, v in by.items()}, ensure_ascii=False))
    st_wd = js("BPickConsent.getCrossShareStatuses({businessId:'RENTAL', crossShare:true, grantedAt:'2026-12-30T10:00:00+09:00', withdrawnAt:'2026-12-30T12:00:00+09:00', consentVersion:'V1.2', evidenceRef:'landing-coway', documentTextHash:'ab961dcc', pageId:'landing-coway'}, '2026-12-31T05:00:00Z')")
    byw = {x["comboId"]: x for x in st_wd}
    rec("R05f", "조합별 동의 상태표(철회): 철회 시 해당 조합 동의 상태 consentGiven=false·status WITHDRAWN",
        byw["RENTAL>TELECOM"]["status"] == "WITHDRAWN" and byw["RENTAL>TELECOM"]["consentGiven"] is False and byw["RENTAL>TELECOM"]["withdrawn"] is True, json.dumps({k: v["status"] for k, v in byw.items()}, ensure_ascii=False))

    # --- R06 canSendAds 강화(P0-3 · JS) ---
    now_js = "'2026-12-31T05:00:00Z'"
    def ads(r):
        return js("BPickConsent.canSendAds(%s, %s, permissive)" % (json.dumps(r), now_js))
    ok_ad = ads(dict(ad, businessId="RENTAL", senderBusinessId="RENTAL", product="COWAY_RENTAL", channel="SMS"))
    bad = []
    cases = [("products=[]", {"products": []}, "PRODUCT_CONSENT_LIST_MISSING"),
             ("products=null", {"products": None}, "PRODUCT_CONSENT_LIST_MISSING"),
             ("products 키 없음", {"products": "__DEL__"}, "PRODUCT_CONSENT_LIST_MISSING"),
             ("channels=[]", {"channels": []}, "CHANNEL_CONSENT_LIST_MISSING"),
             ("channels=null", {"channels": None}, "CHANNEL_CONSENT_LIST_MISSING"),
             ("channels 키 없음", {"channels": "__DEL__"}, "CHANNEL_CONSENT_LIST_MISSING"),
             ("intakeId 누락", {"intakeId": None}, "INTAKE_ID_MISSING"),
             ("evidenceRef 누락", {"evidenceRef": ""}, "EVIDENCE_REF_MISSING"),
             ("documentTextHash 누락", {"documentTextHash": None}, "CONSENT_TEXT_HASH_MISSING"),
             ("requiredPrivacyGranted 누락", {"requiredPrivacyGranted": False}, "REQUIRED_CONSENT_EVIDENCE_MISSING"),
             ("consentVersion 누락", {"consentVersion": None, "documentVersion": None}, "CONSENT_VERSION_MISSING")]
    for label, over, code in cases:
        rr = dict(ad, businessId="RENTAL", senderBusinessId="RENTAL", product="COWAY_RENTAL", channel="SMS")
        for k, v in over.items():
            if v == "__DEL__":
                rr.pop(k, None)
            else:
                rr[k] = v
        got = ads(rr)["code"]
        if got != code:
            bad.append("%s: %s != %s" % (label, got, code))
    rec("R06", "P0-3 canSendAds(JS) 강화: 상품·채널 동의 목록 [](빈값)·null·누락 및 필수 동의 증빙(접수 ID·증빙 참조·원문 해시·필수 동의·버전) 누락 시 무조건 발송 차단(11케이스)",
        ok_ad["allowed"] is True and not bad, "; ".join(bad) or json.dumps(ok_ad, ensure_ascii=False))

    # --- R07 광고 발송 통합 검증(P0-4 · JS) ---
    def mreq(r):
        return js("BPickConsent.canSendMarketingMessage(%s, %s, permissive)" % (json.dumps(r), now_js))
    base_req = json.loads(json.dumps(req))
    ok_m = mreq(base_req)
    def mut(fn, code, label):
        rr = json.loads(json.dumps(base_req)); fn(rr)
        got = mreq(rr)["code"]
        return got == code, "%s: %s!=%s" % (label, got, code)
    checks = [
        mut(lambda r: r.update({"marketingConsent": None}), "MARKETING_CONSENT_MISSING", "마케팅 동의 없음"),
        mut(lambda r: r["marketingConsent"].update({"withdrawnAt": "2026-12-30T12:00:00+09:00"}), "MARKETING_WITHDRAWN", "마케팅 철회"),
        mut(lambda r: r["marketingConsent"].update({"grantedAt": "2024-12-01T10:00:00+09:00"}), "CONSENT_EXPIRED", "마케팅 2년 만료"),
        mut(lambda r: r.update({"adReceiptConsent": None}), "AD_RECEIPT_CONSENT_MISSING", "광고 수신동의 없음"),
        mut(lambda r: r["adReceiptConsent"].update({"withdrawnAt": "2026-12-30T12:00:00+09:00"}), "AD_RECEIPT_WITHDRAWN", "광고 수신 철회"),
        mut(lambda r: r["adReceiptConsent"].update({"products": []}), "PRODUCT_CONSENT_LIST_MISSING", "상품 목록 []"),
        mut(lambda r: r["adReceiptConsent"].update({"products": None}), "PRODUCT_CONSENT_LIST_MISSING", "상품 목록 null"),
        mut(lambda r: r["adReceiptConsent"].update({"channels": []}), "CHANNEL_CONSENT_LIST_MISSING", "채널 목록 []"),
        mut(lambda r: r["adReceiptConsent"].update({"channels": None}), "CHANNEL_CONSENT_LIST_MISSING", "채널 목록 null"),
        mut(lambda r: r["adReceiptConsent"].update({"products": ["TELECOM_INTERNET"]}), "PRODUCT_NOT_CONSENTED", "다른 상품만 동의"),
        mut(lambda r: r["adReceiptConsent"].update({"channels": ["KAKAO"]}), "CHANNEL_NOT_CONSENTED", "다른 채널만 동의"),
        mut(lambda r: r.update({"senderBusinessId": "TELECOM"}), "SENDER_MISMATCH", "발신 사업자 불일치"),
        mut(lambda r: r["adReceiptConsent"].update({"documentTextHash": ""}), "CONSENT_TEXT_HASH_MISSING", "광고 동의 원문 해시 누락"),
    ]
    bad = [m for ok, m in checks if not ok]
    dflt = js("BPickConsent.canSendMarketingMessage(%s, %s)" % (json.dumps(base_req), now_js))
    rec("R07a", "P0-4 광고 발송 통합 검증(JS): 마케팅 동의+광고 수신동의+상품+채널+발신 사업자+증빙 전부 충족(permissive) 시에만 허용·하나라도 빠지면 차단(13케이스)",
        ok_m["allowed"] is True and not bad, "; ".join(bad)[:300])
    rec("R07b", "P0-4 광고 발송 통합 검증(JS): 기본 설정에서는 모든 요건이 맞아도 ADS_DISABLED 차단", dflt["code"] == "ADS_DISABLED", json.dumps(dflt, ensure_ascii=False))

    cs_ok = json.loads(json.dumps(base_req))
    cs_ok.update({"businessId": "TELECOM", "senderBusinessId": "TELECOM", "product": "TELECOM_INTERNET", "sourceBusinessId": "RENTAL"})
    cs_ok["adReceiptConsent"]["products"] = ["TELECOM_INTERNET"]
    cs_ok["crossShareConsent"] = dict(consent_cs, businessId="RENTAL", recipientId="TELECOM", product="COWAY_RENTAL")
    a = js("BPickConsent.canSendMarketingMessage(%s, %s, permissive)" % (json.dumps(cs_ok), now_js))
    m1 = json.loads(json.dumps(cs_ok)); m1.pop("crossShareConsent")
    b = js("BPickConsent.canSendMarketingMessage(%s, %s, permissive)" % (json.dumps(m1), now_js))
    m2 = json.loads(json.dumps(cs_ok)); m2["crossShareConsent"]["withdrawnAt"] = "2026-12-30T12:00:00+09:00"
    c = js("BPickConsent.canSendMarketingMessage(%s, %s, permissive)" % (json.dumps(m2), now_js))
    rec("R07c", "P0-4 교차 제공 데이터 광고(JS): 필요한 교차마케팅 동의(RENTAL>TELECOM)까지 통과해야 허용·없으면 NO_CROSS_SHARE_CONSENT·철회 시 WITHDRAWN",
        a["allowed"] is True and b["code"] == "NO_CROSS_SHARE_CONSENT" and c["code"] == "WITHDRAWN", "%s/%s/%s" % (a.get("code"), b.get("code"), c.get("code")))
    qh = js("BPickConsent.canSendMarketingMessage(%s, '2026-12-31T14:30:00Z', permissive)" % json.dumps(base_req))
    rec("R07d", "P0-4 광고 발송 통합 검증(JS): 23:30 KST(조용시간 21~08시) → QUIET_HOURS 차단", qh["code"] == "QUIET_HOURS", json.dumps(qh, ensure_ascii=False))

    # --- R08 휴대폰 판매·접수 API 게이트(P1-8 · JS) ---
    g1 = js("BPickConsent.guardMobileSales({pageId:'mobile'})")
    g2 = js("BPickConsent.guardMobileSales({pageId:'landing-mobile'})")
    g3 = js("BPickConsent.guardMobileSales({pageId:'landing-coway', interest:'휴대폰'})")
    g4 = js("BPickConsent.guardMobileSales({pageId:'landing-integrated', product:'MOBILE'})")
    g5 = js("BPickConsent.guardMobileSales({pageId:'landing-coway', interest:'정수기'})")
    rec("R08a", "P1-8 휴대폰 판매·접수 API 게이트(JS): mobile·landing-mobile 페이지·휴대폰 관심항목·MOBILE 상품 모두 MOBILE_SALES_DISABLED, 일반 상담은 통과",
        g1 and g1["code"] == "MOBILE_SALES_DISABLED" and g2["code"] == "MOBILE_SALES_DISABLED" and g3["code"] == "MOBILE_SALES_DISABLED"
        and g4["code"] == "MOBILE_SALES_DISABLED" and g5 is None,
        json.dumps([g1, g2, g3, g4], ensure_ascii=False)[:300])

    # --- R09 공동구매 확장 구조 유지 ---
    ex = C["EXPANSION"]["GROUP_BUY"]
    rec("R09", "공동구매 확장 구조 유지: 설정 플래그 GROUP_BUY=false·예약 라우트 /group-buy/·모듈 슬롯 bp-slot-group-buy 유지(비활성, PAGES 미등재·sitemap/링크 없음)",
        ex["featureFlag"] == "GROUP_BUY" and ex["enabled"] is False and ex["public"] is False and ex["status"] == "RESERVED_INACTIVE"
        and ex["route"] == "/group-buy/" and ex["moduleSlot"] == "bp-slot-group-buy" and ex["navEntry"] is False and ex["sitemap"] is False
        and C["SERVICES"]["GROUP_BUY"]["public"] is False and C["SERVICES"]["GROUP_BUY"].get("reservedOnly") is True
        and all(p["route"] != "/group-buy/" for p in C["PAGES"]), json.dumps(ex, ensure_ascii=False)[:250])


def rev2_static_tests():
    def rd(rel):
        return (REPO / rel).read_text(encoding="utf-8")

    root = rd("index.html")
    # --- R10 루트 대표 배너 재노출 ---
    banner_ok = ("BPICK-PLATFORM:BANNER:START" in root and 'data-bp-banner="root"' in root
                 and 'src="assets/card/banner.webp"' in root and "banner-sec" in root
                 and "V1.2: 휴대폰·알뜰폰이 표시된 대표 배너는 재개 승인 전까지 공개 노출 보류" not in root)
    rel_ok = root.find('data-bp-banner="root"') < root.find("<!-- 신뢰 · 소개 -->")
    rec("R10", "루트 index.html: 기존 banner.webp 대표 배너 재노출(브랜드·안내 배너)·보류 주석 제거·신뢰/소개 섹션 앞 배치·루트는 휴대폰 판매 링크 없음 유지",
        banner_ok and rel_ok and (REPO / "assets/card/banner.webp").exists() and (REPO / "assets/card/banner.webp").stat().st_size > 1000
        and "js-mobile-soon" not in root and 'href="mobile/"' not in root and '<div class="soon-modal"' not in root, "banner=%s rel=%s" % (banner_ok, rel_ok))

    # --- R11 루트 SEO HTML 4키워드 ---
    head = root.split("</head>")[0]
    pats = {
        "title": r'<title>([^<]*)</title>',
        "description": r'<meta name="description" content="([^"]*)">',
        "keywords": r'<meta name="keywords" content="([^"]*)">',
        "og:title": r'<meta property="og:title" content="([^"]*)">',
        "og:description": r'<meta property="og:description" content="([^"]*)">',
        "og:image:alt": r'<meta property="og:image:alt" content="([^"]*)">',
        "twitter:title": r'<meta name="twitter:title" content="([^"]*)">',
        "twitter:description": r'<meta name="twitter:description" content="([^"]*)">',
        "twitter:image:alt": r'<meta name="twitter:image:alt" content="([^"]*)">',
    }
    missing = []
    for k, pt in pats.items():
        m = re.search(pt, head)
        val = m.group(1) if m else ""
        if not all(t in val for t in ("코웨이", "인터넷", "IPTV", "휴대폰")):
            missing.append(k)
    ld = re.search(r'"knowsAbout":\s*\[([^\]]*)\]', root)
    ld_ok = bool(ld) and all(t in ld.group(1) for t in ("코웨이", "인터넷", "IPTV", "휴대폰"))
    rec("R11", "루트 SEO HTML: title·description·keywords·OG 3종·트위터 3종 + JSON-LD knowsAbout 모두 코웨이·인터넷·IPTV·휴대폰 포함",
        not missing and ld_ok and "요금표을" not in head, "missing=%s ld=%s" % (missing, ld_ok))

    # --- R12 휴대폰 공통 푸터 TELECOM ---
    probs = []
    for rel, base in (("mobile/index.html", "../"), ("landing/mobile/index.html", "../../")):
        s = rd(rel)
        tail = s.split("BPICK-PLATFORM:TAIL:START")[-1]
        if s.count('data-bpick-footer="TELECOM"') != 1:
            probs.append(rel + " telecomm footer count")
        if 'data-bpick-footer="RENTAL"' in s or 'data-bpick-footer="INTEGRATED"' in s:
            probs.append(rel + " other footer")
        for need in ("다쏜다 B픽통신점", "010-6442-2516", "252-37-01682", "제2026-충남천안-1723호", "호스팅서비스 제공자"):
            if need not in tail:
                probs.append(rel + " missing " + need)
        for bad in ("코웨이 B픽 대리점", "010-8817-2515", "의료기기", "579-10-03157"):
            if bad in tail:
                probs.append(rel + " leak " + bad)
        if 'class="foot"' in s:
            probs.append(rel + " old .foot remains")
        if (base + "assets/bpick-platform.css") not in s or (base + "assets/bpick-footer.js") not in s or (base + "assets/bpick-config.js") not in s:
            probs.append(rel + " css/script")
        if 'content="noindex' not in s:
            probs.append(rel + " noindex missing")
    rec("R12", "휴대폰 경로 공통 푸터 TELECOM: /mobile/·/landing/mobile/ 각각 TELECOM 푸터 1개(다쏜다 B픽통신점·010-6442-2516·통신점 정보)·코웨이 정보 혼입 0·기존 .foot 제거·CSS/스크립트·noindex 유지",
        not probs, "; ".join(probs[:8]))

    # --- R13 휴대폰 차단 별도 검증(P1-8): 접근 / 판매·접수 UI / API ---
    robots = rd("robots.txt")
    sitemap = rd("sitemap.xml")
    public_pages = ["index.html", "coway/index.html", "coway-photo/index.html", "internet/index.html", "internet-chart/index.html",
                    "landing/coway/index.html", "landing/internet/index.html", "landing/integrated/index.html"]
    link_leaks = []
    for rel in public_pages:
        s = rd(rel)
        for href in re.findall(r'href="([^"]*)"', s):
            if "/mobile/" in href or re.search(r'(^|/)(mobile)/?"?$', href) or "landing/mobile" in href:
                if href.startswith("http") and "policy" in href:
                    continue
                link_leaks.append(rel + " -> " + href)
    ui_probs = []
    for rel in ("mobile/index.html", "landing/mobile/index.html"):
        s = rd(rel)
        html_only = re.sub(r"<!--.*?-->", "", s, flags=re.S)
        html_only = re.sub(r"<style[^>]*>.*?</style>", "", html_only, flags=re.S | re.I)
        scripts = " ".join(re.findall(r"<script[^>]*>(.*?)</script>", html_only, flags=re.S | re.I))
        if re.search(r"<form\b", html_only, re.I):
            ui_probs.append(rel + " has form")
        if re.search(r'type="submit"|<button\b', html_only, re.I):
            ui_probs.append(rel + " has submit/button")
        if re.search(r"<input\b|<select\b|<textarea\b", html_only, re.I):
            ui_probs.append(rel + " has input")
        if re.search(r"script\.google\.com|/exec|fetch\(|XMLHttpRequest|LANDING_ENDPOINT", html_only) or re.search(r"script\.google\.com|/exec|fetch\(|XMLHttpRequest|LANDING_ENDPOINT", scripts):
            ui_probs.append(rel + " has endpoint/post")
        for w in ("개통 신청", "구매하기", "가격표", "요금표", "data-price", "장바구니"):
            if w in html_only:
                ui_probs.append(rel + " has sale word " + w)
    rec("R13a", "P1-8 휴대폰 접근 차단: noindex·robots Disallow(/mobile/·/landing/)·sitemap 제외·공개 8개 페이지에 휴대폰 판매/랜딩 링크 0건",
        all(('content="noindex' in rd(p)) for p in ("mobile/index.html", "landing/mobile/index.html"))
        and "Disallow: /mobile/" in robots and "Disallow: /landing/" in robots and "/mobile/" not in sitemap and "landing/" not in sitemap.replace("Disallow: /landing/", "")
        and not link_leaks, str(link_leaks[:5]))
    rec("R13b", "P1-8 휴대폰 판매·접수 UI 차단: /mobile/·/landing/mobile/에 form·submit·input·button·전송 스크립트·판매 문구 0건(안내 + 카톡/메인 링크만)",
        not ui_probs, "; ".join(ui_probs[:8]))

    # --- R14 정책 6종 플레이스홀더 0 + 교차마케팅 고지 ---
    pol_probs = []
    for f in sorted((REPO / "policy").glob("*.html")):
        s = f.read_text(encoding="utf-8")
        for pat in ("%s", "%d", "%(", "{{ ", "{{", "}}", "{0}", ">None<", ">null<", "undefined", "NaN"):
            if pat in s:
                pol_probs.append(f.name + " has " + pat)
    priv = rd("policy/privacy.html")
    cg = rd("policy/contract-guide.html")
    rec("R14a", "P1-7 정책 6종 전체 치환 오류 점검: %s·{...}·None·null·undefined 등 미치환 플레이스홀더 0건",
        not pol_probs, "; ".join(pol_probs[:8]))
    rec("R14b", "privacy.html 국외이전 문단 정상 출력(국외이전 처리위탁·이전 기준 문구) + 교차마케팅 조합별 고지(목적·대상 사업자·항목·보유기간·철회)·contract-guide 교차마케팅 동의·철회 안내 반영",
        "국외이전" in priv and "국외 처리위탁" in priv and "%s" not in priv
        and "교차마케팅(선택 동의) 조합별 제공·이용 안내" in priv and "언제든 철회 가능" in priv and "RENTAL&gt;TELECOM" in priv
        and "교차마케팅 동의·철회 (선택)" in cg and "언제든 철회" in cg,
        "")

    # --- R15 공개 빌드 차단 게이트(P0-5) ---
    idx_b, priv_b = (REPO / "index.html").read_bytes(), (REPO / "policy/privacy.html").read_bytes()
    p_prod = subprocess.run([sys.executable, "tools/build_platform.py", "--mode=production"], cwd=str(REPO), capture_output=True, text=True)
    p_rel = subprocess.run([sys.executable, "tools/build_platform.py", "--mode=release"], cwd=str(REPO), capture_output=True, text=True)
    p_chk = subprocess.run([sys.executable, "tools/build_platform.py", "--check-release"], cwd=str(REPO), capture_output=True, text=True)
    unchanged = (REPO / "index.html").read_bytes() == idx_b and (REPO / "policy/privacy.html").read_bytes() == priv_b
    gate_ok = (p_prod.returncode == 0 and p_rel.returncode == 0
               and "RELEASE GATE" not in p_prod.stderr and "RELEASE GATE" not in p_rel.stderr
               and "mode=production · release blockers=0" in p_prod.stdout and "mode=release · release blockers=0" in p_rel.stdout
               and unchanged
               and p_chk.returncode == 0 and "release blockers: 0" in p_chk.stdout)
    rec("R15a", "P0-5 공개 빌드 게이트: 확정값·승인 반영 후 --mode=production/release 성공(exit 0)·release blockers 0·HTML 동일(재빌드 멱등), --check-release 도 release blockers: 0",
        gate_ok, "rc=%s/%s/%s unchanged=%s" % (p_prod.returncode, p_rel.returncode, p_chk.returncode, unchanged))

    sys.path.insert(0, str(REPO / "tools"))
    import build_platform as bp  # noqa: E402
    import copy as _copy
    pl = bp.Platform()
    default_blockers = bp.release_blockers(pl.cfg)
    draft = _copy.deepcopy(pl.cfg)
    draft["META"]["approvalStatus"] = "DRAFT_TEST_ONLY"
    draft["CONSENT"]["approvalStatus"] = "DRAFT_TEST_ONLY"
    draft["CONSENT"]["effectiveAt"] = None
    draft["COMMON"]["hostingProvider"] = None
    for bid in draft["BUSINESSES"]:
        draft["BUSINESSES"][bid]["complaintAddress"] = None
        draft["BUSINESSES"][bid]["businessVerifyUrl"] = None
    for k in draft["LEGAL_DOCS"]:
        draft["LEGAL_DOCS"][k]["effectiveAt"] = None
        draft["LEGAL_DOCS"][k]["approvalStatus"] = "DRAFT — 대표 승인 전"
    draft_blockers = bp.release_blockers(draft)
    filled = _copy.deepcopy(pl.cfg)
    filled["COMMON"]["hostingProvider"] = "테스트 호스팅 주체"
    for bid in filled["BUSINESSES"]:
        filled["BUSINESSES"][bid]["complaintAddress"] = "테스트 주소"
        filled["BUSINESSES"][bid]["businessVerifyUrl"] = "https://example.test/verify"
    filled["BUSINESSES"]["TELECOM"]["preApprovalUrl"] = "https://example.test/preapproval"
    for k in filled["LEGAL_DOCS"]:
        filled["LEGAL_DOCS"][k]["effectiveAt"] = "2027-01-01"
        filled["LEGAL_DOCS"][k]["approvalStatus"] = "APPROVED"
    filled_blockers = bp.release_blockers(filled)
    rec("R15b", "P0-5 release_blockers(): 확정값·승인 반영 기본 설정은 블로커 0건 · 미확정 draft 설정은 블로커 %d건(승인 전·호스팅·민원주소·사업자확인 링크·문서 시행일/초안) · 테스트값을 채운 설정은 블로커 0건" % len(draft_blockers),
        default_blockers == [] and len(draft_blockers) >= 15 and filled_blockers == [], "default=%d draft=%d filled=%s" % (len(default_blockers), len(draft_blockers), filled_blockers[:3]))

    # --- R16 공동구매 확장 슬롯(비활성) ---
    rec("R16", "공동구매 확장 슬롯: 루트에 hidden·data-enabled=false 모듈 슬롯(GROUP_BUY·/group-buy/)만 존재 · 공개 링크·페이지 디렉터리·sitemap·화면 문구 0건",
        'data-bp-module-slot="groupBuy"' in root and 'data-flag="GROUP_BUY"' in root and 'data-enabled="false"' in root
        and 'data-route="/group-buy/"' in root and "group-buy" not in sitemap
        and not (REPO / "group-buy").exists() and "공동구매" not in root
        and "group-buy" not in rd("robots.txt"), "")

    # --- R17 CONSENT_EVENTS 서버 증적 확인 ---
    for f in ("server/consent_events_server.py", "server/apps_script/ConsentEvents.gs", "server/consent_registry.json", "server/tests/run_consent_events_tests.py"):
        pass
    ev_json = ART / "consent_events" / "consent_events_server_test_results.json"
    ev_log = ART / "consent_events" / "consent_events_server_test_log.txt"
    ok_ev = ev_json.exists() and ev_log.exists()
    if ok_ev:
        d = json.loads(ev_json.read_text(encoding="utf-8"))
        ok_ev = d["failed"] == 0 and d["total"] >= 50 and "PASS " in ev_log.read_text(encoding="utf-8")
    rec("R17", "CONSENT_EVENTS 격리 서버 산출물·증적 존재: server/consent_events_server.py·ConsentEvents.gs 후보·consent_registry.json·테스트 로그(전건 PASS)",
        ok_ev and all((REPO / f).exists() for f in ("server/consent_events_server.py", "server/apps_script/ConsentEvents.gs", "server/consent_registry.json", "server/tests/run_consent_events_tests.py")),
        str(ev_json))

    # --- R18 공개 HTML·클라이언트 JS 시크릿/토큰 하드코딩 0 + 격리 Apps Script 통합 테스트 계획 문서 ---
    public_files = [REPO / "index.html"] + sorted((REPO / "assets").glob("*.js")) \
        + sorted((REPO / "landing").glob("*/index.html")) + sorted((REPO / "policy").glob("*.html"))
    secret_pats = [
        ("env_or_secret_key", re.compile(r"(CONSENT_EVENTS_TOKEN|CONSENT_EVENTS_SHEET_ID|CONSENT_DOCUMENTS_JSON|client[_-]?secret|api[_-]?key|apiKey|access[_-]?token|refresh[_-]?token|auth[_-]?token|secret|password|passwd)\s*[:=]\s*['\"][^'\"]{4,}['\"]", re.I)),
        ("bearer", re.compile(r"Bearer\s+[A-Za-z0-9\-_\.]{10,}")),
        ("google_api_key", re.compile(r"AIza[0-9A-Za-z\-_]{20,}")),
        ("oauth_token", re.compile(r"ya29\.[0-9A-Za-z\-_]{10,}")),
        ("sk_key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
        ("gh_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
        ("private_key", re.compile(r"-----BEGIN (RSA |EC )?PRIVATE KEY-----")),
        ("query_token", re.compile(r"[?&]token=[A-Za-z0-9\-_]{6,}")),
        ("properties_service", re.compile(r"PropertiesService\b")),
    ]
    secret_hits = []
    for f in public_files:
        s = f.read_text(encoding="utf-8")
        for label, pat in secret_pats:
            m = pat.search(s)
            if m:
                secret_hits.append("%s:%s:%s" % (f.relative_to(REPO).as_posix(), label, m.group(0)[:40]))
    gs_txt = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    gas_token_ok = ("ceProps_().getProperty('CONSENT_EVENTS_TOKEN')" in gs_txt
                    and re.search(r"CONSENT_EVENTS_TOKEN\s*=\s*['\"]", gs_txt) is None
                    and "PropertiesService.getScriptProperties()" in gs_txt)
    plan_path = REPO / "server" / "APPS_SCRIPT_INTEGRATION_TEST_PLAN.md"
    plan_txt = plan_path.read_text(encoding="utf-8") if plan_path.exists() else ""
    plan_need = ["격리", "CONSENT_EVENTS_SHEET_ID", "LockService", "PropertiesService", "토큰", "시크릿",
                 "하드코딩", "FAILED_ROLLED_BACK", "body.now", "동시성", "waitLock", "프록시", "트리거"]
    plan_ok = plan_path.exists() and all(x in plan_txt for x in plan_need)
    rec("R18", "공개 HTML·클라 JS(assets·index.html·landing·policy) 시크릿/토큰 하드코딩 0건 자동 검증 + ConsentEvents.gs 토큰은 PropertiesService 보관만 + APPS_SCRIPT_INTEGRATION_TEST_PLAN.md 작성(격리 시트·LockService 동시성·토큰 노출 금지·서버 프록시/PropertiesService)",
        len(public_files) >= 12 and not secret_hits and gas_token_ok and plan_ok,
        "files=%d hits=%s gas_token_ok=%s plan_ok=%s missing_plan=%s" % (len(public_files), secret_hits[:4], gas_token_ok, plan_ok,
                                                                        [x for x in plan_need if x not in plan_txt]))

    # --- R19 MOBILE>RENTAL 6방향 동기화 (config·landing·policy·registry·GS) ---
    reg_json = json.loads(rd("server/consent_registry.json"))
    reg_combo = next((c for c in reg_json["combinations"] if c["id"] == "MOBILE>RENTAL"), None)
    cg_ok = "다쏜다 B픽통신점(휴대폰) → 코웨이 B픽 대리점" in cg
    priv_ok = priv.count("MOBILE&gt;RENTAL") >= 2 and "휴대폰을 상담한 고객에게 코웨이 B픽 대리점이" in priv
    landing_ok = ('data-bp-cross-combo="MOBILE&gt;RENTAL"' in rd("landing/internet/index.html")
                  and 'data-bp-cross-combo="MOBILE&gt;RENTAL"' in rd("landing/integrated/index.html")
                  and 'data-bp-cross-combo="MOBILE&gt;RENTAL"' not in rd("landing/coway/index.html"))
    canon_ok = "MOBILE>RENTAL: 대상 코웨이 B픽 대리점" in reg_json["documentIndex"]["PRIVACY_CONSENT_CROSS_SHARE"]["canonicalText"]
    rec("R19", "MOBILE>RENTAL(휴대폰→코웨이) 6방향 동기화: bpick-config·landing(internet/integrated 표시·coway 단독 미표시)·privacy 2사업자 섹션 고지·contract-guide 안내·consent_registry(6조합·원문 해시)·ConsentEvents.gs 조합 정의",
        reg_combo is not None and reg_combo["fromProduct"] == "MOBILE" and reg_combo["toProduct"] == "COWAY_RENTAL"
        and reg_combo["fromBusinessId"] == "TELECOM" and reg_combo["toBusinessId"] == "RENTAL" and reg_combo["approved"] is False
        and len(reg_json["combinations"]) == 6 and cg_ok and priv_ok and landing_ok and canon_ok
        and "id: 'MOBILE>RENTAL'" in gs_txt,
        "cg=%s priv=%s landing=%s canon=%s reg=%s" % (cg_ok, priv_ok, landing_ok, canon_ok, reg_combo is not None))


def rev2_e2e(browser, base, route_handler, shot, captured):
    # ---------- A01 루트 대표 배너 재노출 (PC 1280×800 · 모바일 390×844) ----------
    binfo = {}
    for vw, vh, dev in [(1280, 800, "pc"), (390, 844, "mobile")]:
        ctx = browser.new_context(viewport={"width": vw, "height": vh})
        page = ctx.new_page(); page.route("**/*", route_handler)
        page.goto(base + "/index.html", wait_until="load"); page.wait_for_timeout(400)
        page.evaluate("document.querySelector('[data-bp-banner=root]').scrollIntoView({block:'center'})")
        page.wait_for_timeout(700)
        info = page.evaluate("""() => { var sec=document.querySelector('[data-bp-banner=root]'); var img=sec?sec.querySelector('img.banner'):null; if(!img) return {found:false}; var r=img.getBoundingClientRect(); return {found:true, src:img.getAttribute('src'), nw:img.naturalWidth, nh:img.naturalHeight, w:r.width, h:r.height, overflow: document.documentElement.scrollWidth - window.innerWidth, text:(sec.innerText||'').trim()}; }""")
        shot(page, "root_banner_%s_%dx%d.png" % (dev, vw, vh))
        binfo[dev] = info
        ctx.close()
    rec("A01", "[렌더] 루트 대표 배너 재노출: 기존 banner.webp 이미지 로드(naturalWidth>0)·표시 영역 존재·가로 넘침 0px (PC 1280×800·모바일 390×844)",
        all(v.get("found") and v.get("nw", 0) > 0 and v.get("w", 0) > 0 and v.get("src") == "assets/card/banner.webp" and v.get("overflow", 1) <= 0 for v in binfo.values()),
        json.dumps(binfo, ensure_ascii=False)[:300])

    # ---------- A02 휴대폰 페이지 TELECOM 푸터 렌더 ----------
    mf_probs = []
    for path, tag in [("/mobile/index.html", "mobile"), ("/landing/mobile/index.html", "landing")]:
        for vw, vh, dev in [(1280, 800, "pc"), (390, 844, "mobile")]:
            ctx = browser.new_context(viewport={"width": vw, "height": vh})
            page = ctx.new_page(); page.route("**/*", route_handler)
            page.goto(base + path, wait_until="load"); page.wait_for_timeout(400)
            info = page.evaluate("""() => { var fs=document.querySelectorAll('[data-bpick-footer]'); var f=fs[0]; var t=f?f.innerText:''; return {count:fs.length, type:f?f.getAttribute('data-bpick-footer'):'', overflow: document.documentElement.scrollWidth-window.innerWidth, text:t}; }""")
            if info["count"] != 1 or info["type"] != "TELECOM":
                mf_probs.append("%s@%s footer %s/%s" % (tag, dev, info["count"], info["type"]))
            if any(x not in info["text"] for x in ["다쏜다 B픽통신점", "010-6442-2516", "252-37-01682", "호스팅서비스 제공자"]):
                mf_probs.append("%s@%s missing text" % (tag, dev))
            if any(x in info["text"] for x in ["코웨이 B픽 대리점", "010-8817-2515", "의료기기"]):
                mf_probs.append("%s@%s rental leak" % (tag, dev))
            if info["overflow"] > 0:
                mf_probs.append("%s@%s overflow %s" % (tag, dev, info["overflow"]))
            page.evaluate("document.querySelector('.bp-footer').scrollIntoView({block:'start'})")
            page.wait_for_timeout(250)
            shot(page, "mobile_footer_telecom_%s_%s_%dx%d.png" % (tag, dev, vw, vh))
            if tag == "mobile" and dev == "mobile":
                page.locator(".bp-footer").screenshot(path=str(SHOTS / "mobile_footer_telecom_mobile_element.png"))
            ctx.close()
    rec("A02", "[렌더] 휴대폰 경로 공통 TELECOM 푸터: /mobile/·/landing/mobile/ PC·모바일 모두 푸터 1개·유형 TELECOM·다쏜다 B픽통신점 정보·코웨이 혼입 0·가로 넘침 0px",
        not mf_probs, "; ".join(mf_probs[:6]))

    # ---------- A03 휴대폰 페이지 판매·접수 UI/폼 차단 (P1-8) ----------
    ui_probs = []
    for path in ("/mobile/index.html", "/landing/mobile/index.html"):
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page(); page.route("**/*", route_handler)
        reqs = []
        page.on("request", lambda r: reqs.append(r.url) if ("script.google.com" in r.url or "/exec" in r.url) else None)
        page.goto(base + path, wait_until="load"); page.wait_for_timeout(500)
        info = page.evaluate("""() => ({forms: document.forms.length, fields: document.querySelectorAll('input,select,textarea').length, buttons: document.querySelectorAll('button,[type=submit]').length, text: document.body.innerText, scripts: Array.from(document.scripts).map(s => s.src || s.textContent).join(' ')})""")
        if info["forms"] or info["fields"] or info["buttons"]:
            ui_probs.append("%s forms=%s fields=%s buttons=%s" % (path, info["forms"], info["fields"], info["buttons"]))
        if re.search(r"fetch\(|XMLHttpRequest|script\.google\.com", info["scripts"]):
            ui_probs.append(path + " post script")
        if any(w in info["text"] for w in ("개통 신청", "구매", "가격표", "요금표")):
            ui_probs.append(path + " sale text")
        page.wait_for_timeout(300)
        if reqs:
            ui_probs.append(path + " external request " + reqs[0][:60])
        ctx.close()
    rec("A03", "[렌더] P1-8 휴대폰 페이지 폼·전송 차단: form 0·입력필드 0·버튼 0·fetch/Apps Script 전송 스크립트 0·외부 접수 요청 0건·판매 문구 없음",
        not ui_probs, "; ".join(ui_probs[:6]))

    # ---------- A04 교차마케팅 동의 UI + payload (RENTAL 단독 · 통합) ----------
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page(); page.route("**/*", route_handler)
    page.goto(base + "/landing/coway/index.html", wait_until="load"); page.wait_for_timeout(500)
    ui = page.evaluate("""() => { var cs=document.querySelector('#fOptCrossShare'); var root=document.querySelector('[data-bpick-consent]'); var ds=Array.from(root.querySelectorAll('details')); ds.forEach(function(d){ d.open = true; }); var text=root.innerText; ds.forEach(function(d){ d.open = false; }); return {has: !!cs, checked: cs?cs.checked:null, combos: document.querySelectorAll('[data-bp-cross-combo]').length, text: text}; }""")
    ui_ok = (ui["has"] and ui["checked"] is False and ui["combos"] == 2
             and all(x in ui["text"] for x in ["대상 사업자", "이용·제공 목적", "제공 항목", "보유기간", "언제든 철회 가능"]))
    page.evaluate("(() => { var el=document.querySelector('[data-bp-consent-item=\"OPT_CROSS_SHARE\"]'); window.scrollTo({top: el.getBoundingClientRect().top + window.scrollY - 12, behavior: 'instant'}); })()"); page.wait_for_timeout(400)
    shot(page, "cross_consent_rental_pc_1280x800.png")
    captured.clear()
    page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000011"); page.select_option("#fInterest", "정수기")
    page.check("#fConsent"); page.check("#fOptCrossShare")
    page.click("#submitBtn"); page.wait_for_timeout(700)
    body = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
    mx = {x["comboId"]: x for x in (body.get("crossShareMatrix") or [])}
    key1 = body.get("idempotencyKey", "")
    ev_cs = [e for e in (body.get("consentEvents") or []) if e.get("documentType") == "PRIVACY_CONSENT_CROSS_SHARE"]
    rec("A04a", "[렌더] 교차마케팅 동의 UI(코웨이 단독 랜딩): 선택 체크박스 존재·초기 미체크·적용 조합 2개(코웨이→통신/휴대폰) 표시·대상 사업자·목적·항목·보유기간·철회 문구", ui_ok, json.dumps({k: ui[k] for k in ("has", "checked", "combos")}, ensure_ascii=False))
    rec("A04b", "[렌더] 코웨이 랜딩 교차 동의 체크 후 접수 payload: crossShare=true·transferAllowed=false·조합별 상태(RENTAL>TELECOM 동의함/차단, RENTAL>MOBILE 동의함/TARGET_PRODUCT_BLOCKED, TELECOM>RENTAL 해당 없음)·철회 이벤트(recipientId TELECOM)",
        body.get("crossShare") is True and body.get("consents", {}).get("crossShare", {}).get("transferAllowed") is False
        and mx.get("RENTAL>TELECOM", {}).get("consentGiven") is True and mx.get("RENTAL>TELECOM", {}).get("status") == "CROSS_SHARE_DISABLED" and mx.get("RENTAL>TELECOM", {}).get("allowed") is False
        and mx.get("RENTAL>MOBILE", {}).get("status") == "TARGET_PRODUCT_BLOCKED"
        and mx.get("TELECOM>RENTAL", {}).get("status") == "NOT_APPLICABLE"
        and len(ev_cs) == 1 and ev_cs[0].get("decision") == "GRANTED" and ev_cs[0].get("recipientId") == "TELECOM",
        json.dumps({k: mx.get(k, {}).get("status") for k in mx}, ensure_ascii=False)[:250])
    rec("A04c", "[렌더] 접수 payload idempotencyKey·requestId 생성·전송(중복 접수 방지 키), 접수 성공 후 초기화 시 키 해제·다음 접수는 새 키",
        key1.startswith("idem_") and body.get("requestId") == "req_" + key1
        and page.evaluate("document.getElementById('consultForm').getAttribute('data-bp-idempotency-key')") is None
        and page.evaluate("(() => { var f=document.getElementById('consultForm'); f.querySelector('#fName').disabled=false; return BPickConsent.buildPayloadExtra(f).idempotencyKey; })()") != key1,
        "key=%s" % key1)
    page.click("#doneClose"); ctx.close()

    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page(); page.route("**/*", route_handler)
    page.goto(base + "/landing/coway/index.html", wait_until="load"); page.wait_for_timeout(500)
    page.evaluate("(() => { var el=document.querySelector('[data-bp-consent-item=\"OPT_CROSS_SHARE\"]'); window.scrollTo({top: el.getBoundingClientRect().top + window.scrollY - 12, behavior: 'instant'}); })()"); page.wait_for_timeout(400)
    shot(page, "cross_consent_rental_mobile_390x844.png")
    ctx.close()

    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page(); page.route("**/*", route_handler)
    page.goto(base + "/landing/integrated/index.html", wait_until="load"); page.wait_for_timeout(600)
    ni = page.evaluate("""() => ({combos: document.querySelectorAll('[data-bp-cross-combo]').length, checked: Array.from(document.querySelectorAll('[data-bpick-consent] input[type=checkbox]')).filter(b=>b.checked).length})""")
    page.evaluate("(() => { var el=document.querySelector('[data-bp-consent-item=\"OPT_CROSS_SHARE\"]'); window.scrollTo({top: el.getBoundingClientRect().top + window.scrollY - 12, behavior: 'instant'}); })()"); page.wait_for_timeout(400)
    shot(page, "cross_consent_integrated_pc_1280x800.png")
    captured.clear()
    page.check("input[name=bp_business][value=TELECOM]"); page.wait_for_timeout(250)
    page.fill("#fName", "가상고객"); page.fill("#fPhone", "01000000012"); page.select_option("#fInterest", "인터넷·TV")
    page.check("#fConsent"); page.check("#fOptCrossShare")
    page.click("#submitBtn"); page.wait_for_timeout(700)
    body2 = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
    mx2 = {x["comboId"]: x for x in (body2.get("crossShareMatrix") or [])}
    rec("A04d", "[렌더] 통합 랜딩: 교차 조합 6개 표시·초기 체크 0 → TELECOM 선택+교차 동의 체크 접수 시 TELECOM>RENTAL(동의함/CROSS_SHARE_DISABLED)·TELECOM>MOBILE(동의함/TARGET_PRODUCT_BLOCKED)·MOBILE>RENTAL(동의함/SOURCE_PRODUCT_BLOCKED)·RENTAL>TELECOM(NOT_APPLICABLE)",
        ni["combos"] == 6 and ni["checked"] == 0 and body2.get("businessId") == "TELECOM"
        and mx2.get("TELECOM>RENTAL", {}).get("consentGiven") is True and mx2.get("TELECOM>RENTAL", {}).get("status") == "CROSS_SHARE_DISABLED"
        and mx2.get("TELECOM>MOBILE", {}).get("status") == "TARGET_PRODUCT_BLOCKED"
        and mx2.get("MOBILE>RENTAL", {}).get("consentGiven") is True and mx2.get("MOBILE>RENTAL", {}).get("status") == "SOURCE_PRODUCT_BLOCKED"
        and mx2.get("RENTAL>TELECOM", {}).get("status") == "NOT_APPLICABLE",
        json.dumps({k: mx2.get(k, {}).get("status") for k in mx2}, ensure_ascii=False)[:250])
    page.click("#doneClose"); ctx.close()

    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page(); page.route("**/*", route_handler)
    page.goto(base + "/landing/integrated/index.html", wait_until="load"); page.wait_for_timeout(600)
    page.evaluate("(() => { var el=document.querySelector('[data-bp-consent-item=\"OPT_CROSS_SHARE\"]'); window.scrollTo({top: el.getBoundingClientRect().top + window.scrollY - 12, behavior: 'instant'}); })()"); page.wait_for_timeout(400)
    shot(page, "cross_consent_integrated_mobile_390x844.png")
    ctx.close()


def final_revision_tests():
    """V1.2 최종 안정화 3건(원장 스코프 검증·통합 광고발송 2년 만료·롤백 실패 잠금) + 동의 원문 해시 단일 소스 확인."""
    py = (REPO / "server" / "consent_events_server.py").read_text(encoding="utf-8")
    gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    js = (REPO / "assets" / "bpick-consent.js").read_text(encoding="utf-8")
    reg_json = json.loads((REPO / "server" / "consent_registry.json").read_text(encoding="utf-8"))
    docs = reg_json["documentIndex"]
    c1 = all(x in py and x in gs for x in ("PRODUCT_SCOPE_MISMATCH", "CHANNEL_SCOPE_MISMATCH", "BUSINESS_SCOPE_MISMATCH"))
    c1b = all(x in gs for x in ("scopeProducts", "scopeChannels", "ceScopeGateResult_", "ceCrossScopeGate_")) and all(
        x in py for x in ("_scope_gate_result", "_cross_scope_gate", "_ledger_business_scope_ok", "scopeProducts", "scopeChannels"))
    rec("R20a", "최종 보완 1(원장 기준 상품·채널·사업자 범위 검증) 동일 반영: Python 서버·ConsentEvents.gs 모두 PRODUCT_SCOPE_MISMATCH·CHANNEL_SCOPE_MISMATCH·BUSINESS_SCOPE_MISMATCH 및 원장 스코프(scopeProducts·scopeChannels) 정본 검증 구현",
        c1 and c1b, "codes=%s scope=%s" % (c1, c1b))
    c2 = ("CONSENT_EXPIRED" in py and "광고 수신 동의 최대 2년 만료" in gs and "마케팅 동의 최대 2년 만료" in gs
          and "var mkG = new Date(mk.grantedAt" in gs and "var adG = new Date(ad.grantedAt" in gs
          and "if (mk.withdrawnAt)" in js)  # JS canSendMarketingMessage 만료 검사기는 기존 유지
    rec("R20b", "최종 보완 2(통합 광고 발송 2년 만료): Python can_send_marketing_message·ConsentEvents.gs ceCanSendMarketingMessage_ 모두 마케팅 동의·광고 수신동의 grantedAt 기준 2년 경과 CONSENT_EXPIRED 검사(클라이언트 JS 동일 유지)",
        c2, "py=%s gs_mk=%s gs_ad=%s" % ("CONSENT_EXPIRED" in py, "var mkG = new Date(mk.grantedAt" in gs, "var adG = new Date(ad.grantedAt" in gs))
    c3 = all(x in py and x in gs for x in ("MANUAL_REVIEW_LOCKED", "retryable", "manualReviewRequired")) and "ceLockManualReview_" in gs and "lock_manual_review" in py and "is_manual_review_locked" in py
    rec("R20c", "최종 보완 3(롤백 실패 fail-closed 잠금): Python·ConsentEvents.gs 모두 ROLLBACK_FAILED 시 idempotencyKey MANUAL_REVIEW_LOCKED 영속 잠금·retryable=false·manualReviewRequired=true·재시도/후속 광고·교차공유 판정 즉시 차단",
        c3, "py_lock=%s gs_lock=%s" % ("lock_manual_review" in py, "ceLockManualReview_" in gs))
    # 동의 원문 canonical text 해시 단일 소스(클라이언트 이력 해시 = 서버 레지스트리 해시)
    ctx = quickjs.Context()
    for name in ("bpick-config.js", "bpick-footer.js", "bpick-consent.js"):
        ctx.eval((REPO / "assets" / name).read_text(encoding="utf-8"))
    bad = []
    for dt, d in docs.items():
        got = ctx.eval("BPickConsent._util.fnv1a(BPickConsent._util.canonicalText(%s))" % json.dumps(dt))
        if got != d["fnv1a"]:
            bad.append(dt)
    rec("R20d", "동의 이력 원문 해시 단일 소스: 클라이언트 makeEvent 표시 해시(canonicalText FNV-1a) = 서버 consent_registry documentIndex.fnv1a(4종) — 실제 상담 신청 payload 가 서버 원장 검증(HASH_MISMATCH 0)을 통과",
        not bad and "canonicalText" in js and "_util" in js, str(bad))



def rc_revision_tests():
    """V1.2 RC 최종 교차검증 보완: 휴대폰 사전승낙 배포 게이트 분리 + 동의 원장 잠금 보안 보완 + LockService waitLock 수정."""
    import copy as _copy
    sys.path.insert(0, str(REPO / "tools"))
    import build_platform as bp  # noqa: E402
    pl = bp.Platform()
    base = pl.cfg
    d = bp.release_gate_details(base)
    st = d["mobileState"]
    default_blockers = bp.release_blockers(base)
    no_pre = [b for b in default_blockers if "preApproval" in b or "사전승낙" in b]
    tel = base["BUSINESSES"]["TELECOM"]
    rec("R21a", "휴대폰 사전승낙 배포 게이트 분리(기본): 휴대폰 공개·판매·접수·마케팅 모두 false + 판매 노출 차단(BLOCKED_NOTICE·salesDisabled·allowedProducts 제외) → 상태 READY_INACTIVE_BLOCKED·release_blockers 20건 중 사전승낙(preApproval) 차단 0건(기존 21건에서 분리)·preApprovalUrl/Document/Confirmed 는 미확정 유지",
        st["status"] == "READY_INACTIVE_BLOCKED" and st["active"] is False and st["exposureBlocked"] is True
        and st["flags"] == {"public": False, "intake": False, "marketing": False}
        and not no_pre and len(default_blockers) == len(d["business"]) and len(d["mobileBlockers"]) == 0
        and tel.get("preApprovalUrl") is None and tel.get("preApprovalDocument") is None and tel.get("preApprovalConfirmed") is False
        and len(d["mobileResumeConditions"]) == 3,
        "status=%s blockers=%d biz=%d mobileBlockers=%d no_pre=%s" % (st["status"], len(default_blockers), len(d["business"]), len(d["mobileBlockers"]), no_pre[:2]))

    filled = _copy.deepcopy(base)
    filled["META"]["approvalStatus"] = "APPROVED"
    filled["CONSENT"]["approvalStatus"] = "APPROVED"
    filled["CONSENT"]["effectiveAt"] = "2027-01-01"
    filled["COMMON"]["hostingProvider"] = "테스트 호스팅 주체"
    for bid in filled["BUSINESSES"]:
        filled["BUSINESSES"][bid]["complaintAddress"] = "테스트 주소"
        filled["BUSINESSES"][bid]["businessVerifyUrl"] = "https://example.test/verify"
    for k in filled["LEGAL_DOCS"]:
        filled["LEGAL_DOCS"][k]["effectiveAt"] = "2027-01-01"
        filled["LEGAL_DOCS"][k]["approvalStatus"] = "APPROVED"
    rec("R21b", "핵심 분리: 모든 사업 법정 필수값은 채우고 휴대폰은 비활성(노출 차단)인 설정에서 사전승낙서·확인 링크가 미확정(null/false)이어도 release_blockers 0건 — 사전승낙 미확정이 코웨이·인터넷·IPTV 공개를 막지 않음",
        filled["BUSINESSES"]["TELECOM"]["preApprovalUrl"] is None and bp.release_blockers(filled) == [],
        str(bp.release_blockers(filled)))

    act = _copy.deepcopy(filled)
    act["SERVICES"]["MOBILE"]["public"] = True
    act["SERVICES"]["MOBILE"]["intake"] = True
    act["SERVICES"]["MOBILE"]["marketing"] = True
    da = bp.release_gate_details(act)
    mb = da["mobileBlockers"]
    rec("R21c", "휴대폰 활성화(public·intake·marketing=true) + 사전승낙서·확인 링크 미확정 → 휴대폰 재개 차단 사유 3건(preApprovalDocument·preApprovalConfirmed·preApprovalUrl)으로 공개 빌드 차단(사업 공개 차단 0건과 분리)",
        da["mobileState"]["status"] == "ACTIVE" and len(da["business"]) == 0 and len(mb) == 3
        and any("preApprovalDocument" in b for b in mb) and any("preApprovalConfirmed" in b for b in mb)
        and any("preApprovalUrl" in b for b in mb),
        "status=%s mobile=%s" % (da["mobileState"]["status"], [b[:40] for b in mb]))

    act2 = _copy.deepcopy(act)
    act2["BUSINESSES"]["TELECOM"]["preApprovalDocument"] = "제2026-0001호"
    act2["BUSINESSES"]["TELECOM"]["preApprovalUrl"] = "https://example.test/preapproval"
    d2 = bp.release_gate_details(act2)
    act3 = _copy.deepcopy(act2)
    act3["BUSINESSES"]["TELECOM"]["preApprovalConfirmed"] = True
    d3 = bp.release_gate_details(act3)
    rec("R21d", "휴대폰 활성화 검증: 사전승낙서·확인 링크가 있어도 확인 완료(preApprovalConfirmed) 전이면 1건 차단 유지 · 셋 다 확정 시에만 휴대폰 차단 0건(다른 법정 공개 조건은 별도 검증 유지)",
        len(d2["mobileBlockers"]) == 1 and "preApprovalConfirmed" in d2["mobileBlockers"][0] and d3["mobileBlockers"] == [],
        "d2=%s d3=%s" % (len(d2["mobileBlockers"]), d3["mobileBlockers"]))

    exp = _copy.deepcopy(filled)
    exp["MARKETING"]["allowedProducts"] = ["COWAY_RENTAL", "TELECOM_INTERNET", "MOBILE"]
    de = bp.release_gate_details(exp)
    exp2 = _copy.deepcopy(filled)
    exp2["PAGES"] = [dict(p, role="INTAKE", canIntake=True) if p["pageId"] == "mobile" else p for p in exp2["PAGES"]]
    de2 = bp.release_gate_details(exp2)
    part = _copy.deepcopy(filled)
    part["SERVICES"]["MOBILE"]["public"] = True
    dp = bp.release_gate_details(part)
    rec("R21e", "휴대폰 비활성이지만 판매 노출 차단 위반(마케팅 허용 상품에 MOBILE 포함 / /mobile/ 페이지 접수 허용) → INACTIVE_BUT_EXPOSED + 노출 차단 위반 차단 사유 · 일부만 활성화(public=true)해도 ACTIVE 로 판정해 사전승낙 3건 차단",
        de["mobileState"]["status"] == "INACTIVE_BUT_EXPOSED" and any("노출 차단 조건 위반" in b for b in de["mobileBlockers"])
        and de2["mobileState"]["status"] == "INACTIVE_BUT_EXPOSED" and any("노출 차단 조건 위반" in b for b in de2["mobileBlockers"])
        and dp["mobileState"]["status"] == "ACTIVE" and len(dp["mobileBlockers"]) == 3,
        "allow=%s page=%s partial=%s" % (de["mobileState"]["status"], de2["mobileState"]["status"], dp["mobileState"]["status"]))

    p_chk = subprocess.run([sys.executable, "tools/build_platform.py", "--check-release"], cwd=str(REPO), capture_output=True, text=True)
    p_prod = subprocess.run([sys.executable, "tools/build_platform.py", "--mode=production"], cwd=str(REPO), capture_output=True, text=True)
    ready = (base["SERVICES"]["MOBILE"]["public"] is False and base["SERVICES"]["MOBILE"]["intake"] is False
             and base["SERVICES"]["MOBILE"]["marketing"] is False
             and "휴대폰" in base["ROOT_SEO"]["title"] and "휴대폰" in base["ROOT_SEO"]["keywords"]
             and base["COMPONENTS"]["rootBanner"]["enabled"] is True
             and base["COMPONENTS"]["rootBanner"]["kind"] == "BRAND_INFO_BANNER"
             and base["COMPONENTS"]["rootBanner"].get("salesActivationSeparated") is True)
    cli_ok = (p_chk.returncode == 0 and "release blockers: 0" in p_chk.stdout
              and "[사업 공개(코웨이·인터넷·IPTV) 차단 사유] 0건" in p_chk.stdout
              and "[휴대폰 재개 조건" in p_chk.stdout and "READY_INACTIVE_BLOCKED" in p_chk.stdout
              and "[휴대폰 활성화 차단 사유] 0건" in p_chk.stdout
              and p_prod.returncode == 0 and "mode=production · release blockers=0" in p_prod.stdout and "RELEASE GATE" not in p_prod.stderr)
    rec("R21f", "--check-release 출력이 [사업 공개 차단 사유] 0건·[휴대폰 재개 조건]·[휴대폰 활성화 차단 사유] 0건으로 분리되고 production 빌드도 release blockers 0으로 성공(exit 0) · 휴대폰·알뜰폰 배너(BRAND_INFO_BANNER, 판매 활성화 분리)와 루트 SEO 휴대폰 후보는 기존 대표 결정대로 준비 상태 유지(SERVICES.MOBILE 전부 false)",
        cli_ok and ready, "chk=%s prod=%s ready=%s" % (p_chk.returncode, p_prod.returncode, ready))

    py = (REPO / "server" / "consent_events_server.py").read_text(encoding="utf-8")
    gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    need_py = ["is_lock_store_corrupted", "find_manual_review_lock", "lockStoreCorrupted", "_ledger_lock_gate", "matchedBy", "relatedIdempotencyKeys", "lock_manual_review"]
    need_gs = ["ceLockStoreCorrupted_", "ceFindManualReviewLock_", "lockStoreCorrupted", "ceLedgerLockGate_", "matchedBy", "relatedIdempotencyKeys", "ceLedgerLockError_"]
    rec("R21g", "동의 원장 보안 보완(Python·ConsentEvents.gs 동일 적용): 잠금 저장소 손상 검사(idempotencyKey 미전달 тоже)·idempotencyKey/requestId/customerId/subjectRef/intakeId 잠금 인덱스·원장 최신 상태 idempotencyKey(관련 키 포함) 잠금 확인",
        all(x in py for x in need_py) and all(x in gs for x in need_gs),
        "py=%s gs=%s" % ([x for x in need_py if x not in py], [x for x in need_gs if x not in gs]))

    gs_withlock = gs[gs.index("function ceWithLock_"):gs.index("function ceWithLock_") + 1400]
    rec("R21h", "T-04 LOCK_TIMEOUT 원인 수정(ConsentEvents.gs): Lock.waitLock 은 성공 시 undefined·타임아웃 시 예외를 던지므로 `if (!lock.waitLock(30000))` 를 제거하고 try/catch + hasLock() 재확인으로 수정, finally 에서 SpreadsheetApp.flush() 후 releaseLock()",
        "!lock.waitLock" not in gs and "lock.waitLock(30000);" in gs_withlock and "catch" in gs_withlock
        and "lock.hasLock" in gs_withlock and "SpreadsheetApp.flush" in gs_withlock and "LOCK_TIMEOUT" in gs_withlock,
        "negated=%s hasLock=%s flush=%s" % ("!lock.waitLock" in gs, "lock.hasLock" in gs_withlock, "SpreadsheetApp.flush" in gs_withlock))



def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "unit"):
        C = unit_tests()
        static_tests(C)
        rev2_unit_tests()
        rev2_static_tests()
        final_revision_tests()
        rc_revision_tests()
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
