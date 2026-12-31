#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BPICK-PLATFORM-LEGAL-20261231 — CONSENT_EVENTS 격리 테스트 서버 자동 검증
=====================================================================
· server/consent_events_server.py (Python 시뮬레이터) 와 server/apps_script/ConsentEvents.gs (후보) 를 검증.
· 운영 Apps Script / 운영 Sheets / 운영 DB 는 호출하지 않는다. 모든 원장은 임시 폴더 또는
  artifacts/consent_events 아래 테스트 파일만 사용한다.
· 실행: python3 server/tests/run_consent_events_tests.py [로그저장경로] [증적폴더]
"""
import copy
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER_DIR = HERE.parent
REPO = SERVER_DIR.parent
sys.path.insert(0, str(SERVER_DIR))

import consent_events_server as S  # noqa: E402

KST = S.KST
RESULTS = []
LOG_LINES = []


def log(line=""):
    LOG_LINES.append(line)


def rec(tid, name, ok, detail=""):
    RESULTS.append({"id": tid, "name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    log(("PASS " if ok else "FAIL ") + tid + " " + name + ("" if ok else "  <-- " + str(detail)[:400]))


def expect_error(fn, code):
    try:
        fn()
    except S.LedgerError as e:
        return e.code == code, "code=%s status=%s msg=%s" % (e.code, e.status, e.message)
    except S.StorageError as e:
        return e.code == code, "storage code=%s msg=%s" % (e.code, e)
    except Exception as e:  # noqa
        return False, "unexpected %r" % (e,)
    return False, "no error raised (expected %s)" % code


REG = S.load_registry()
DOCS = REG["documentIndex"]
PERM = S.permissive_rules(REG)
T0 = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)  # 06:00Z / 15:00 KST
NOW = T0


def new_ledger(registry=None, now_fn=None):
    d = tempfile.mkdtemp(prefix="bpick_consent_ledger_")
    lg = S.ConsentLedger(Path(d) / "consent_events.jsonl", registry or REG, now_fn=now_fn or (lambda: NOW))
    return lg, d


def mk_event(doc_type, decision="GRANTED", **over):
    if doc_type not in DOCS:
        e = {"eventId": "evt_" + secrets.token_hex(6), "documentType": doc_type, "documentVersion": "V1.2",
             "displayedTextHash": "00000000", "decision": decision, "businessId": "RENTAL"}
        e.update(over)
        return e
    d = DOCS[doc_type]
    e = {
        "eventId": "evt_" + secrets.token_hex(6),
        "documentType": doc_type, "documentVersion": d["version"], "purposeCode": d["purposeCode"],
        "displayedTextHash": d["fnv1a"], "decision": decision, "businessId": "RENTAL",
        "pageId": "landing-coway", "evidenceRef": "landing-coway",
        "clientTimestamp": {"utc": "2026-12-31T05:00:00Z", "kst": "2026-12-31T14:00:00+09:00"},
    }
    e.update(over)
    return e


def mk_intake(idem=None, page_id="landing-coway", business_id="RENTAL", interest="정수기", phone="01000000000"):
    idem = idem or ("idem_" + secrets.token_hex(5))
    events = [
        mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED", businessId=business_id, pageId=page_id),
        mk_event("PRIVACY_CONSENT_MARKETING", "DENIED", businessId=business_id, pageId=page_id),
        mk_event("PRIVACY_CONSENT_AD_RECEIPT", "DENIED", businessId=business_id, pageId=page_id),
        mk_event("PRIVACY_CONSENT_CROSS_SHARE", "DENIED", businessId=business_id, pageId=page_id),
    ]
    return {
        "name": "테스트고객", "phone": phone, "interest": interest, "detail": "",
        "consent": True, "page": "coway", "source": "http://127.0.0.1/landing/coway/",
        "businessId": business_id, "businessName": "코웨이 B픽 대리점", "pageId": page_id,
        "consentVersion": "V1.2", "idempotencyKey": idem, "requestId": "req_" + idem,
        "consents": {"requiredPrivacy": {"granted": True}, "marketingPrivacy": {"granted": False},
                     "adReceipt": {"granted": False}, "crossShare": {"granted": False}},
        "consentEvents": events,
    }


EVID = {
    "requiredPrivacyGranted": True, "intakeId": "IN-20261231-ABCDEF", "evidenceRef": "landing-coway",
    "documentTextHash": DOCS["PRIVACY_CONSENT_AD_RECEIPT"]["fnv1a"],
    "consentVersion": "V1.2", "documentVersion": "V1.2",
}


def ad_record(**over):
    r = {
        "businessId": "RENTAL", "senderBusinessId": "RENTAL", "product": "COWAY_RENTAL", "channel": "SMS",
        "documentType": "PRIVACY_CONSENT_AD_RECEIPT", "decision": "GRANTED",
        "grantedAt": "2026-12-30T10:00:00+09:00", "withdrawnAt": None,
        "products": ["COWAY_RENTAL"], "channels": ["SMS"], "isSubcontractedData": False, "existingCustomer": False,
        "proofVerified": True,
    }
    r.update(EVID)
    r.update(over)
    return r


def mk_consent(doc_type, **over):
    d = DOCS[doc_type]
    c = {
        "documentType": doc_type, "decision": "GRANTED", "grantedAt": "2026-12-30T10:00:00+09:00",
        "withdrawnAt": None, "consentVersion": "V1.2", "documentVersion": "V1.2",
        "documentTextHash": d["fnv1a"], "evidenceRef": "landing-integrated", "intakeId": "IN-20261231-ABCDEF",
        "requiredPrivacyGranted": True,
    }
    c.update(over)
    return c


def ad_request(**over):
    r = {
        "businessId": "RENTAL", "senderBusinessId": "RENTAL", "product": "COWAY_RENTAL", "channel": "SMS",
        "marketingConsent": mk_consent("PRIVACY_CONSENT_MARKETING"),
        "adReceiptConsent": mk_consent("PRIVACY_CONSENT_AD_RECEIPT", products=["COWAY_RENTAL"], channels=["SMS"]),
        "isSubcontractedData": False, "existingCustomer": False, "proofVerified": True,
    }
    r.update(over)
    return r


def cs_record(combo_id, **over):
    combo = next(c for c in REG["combinations"] if c["id"] == combo_id)
    r = {
        "businessId": combo["fromBusinessId"], "recipientId": combo["toBusinessId"],
        "product": combo["fromProduct"], "targetProduct": combo["toProduct"],
        "documentType": "PRIVACY_CONSENT_CROSS_SHARE", "decision": "GRANTED",
        "grantedAt": "2026-12-30T10:00:00+09:00", "withdrawnAt": None,
        "consentVersion": "V1.2", "documentVersion": "V1.2",
        "documentTextHash": DOCS["PRIVACY_CONSENT_CROSS_SHARE"]["fnv1a"],
        "evidenceRef": "landing-integrated", "intakeId": "IN-20261231-ABCDEF", "requiredPrivacyGranted": True,
    }
    r.update(over)
    return r


# =====================================================================
def test_ledger_core():
    lg, d = new_ledger()
    try:
        ev = mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED",
                      serverTimestamp={"utc": "1999-01-01T00:00:00Z", "kst": "1999-01-01T09:00:00+09:00", "source": "CLIENT_SPOOF"})
        r = lg.append_event(ev)
        ok = (r["ledgerSeq"] == 1 and r["prevHash"] == S.GENESIS_HASH and r["serverTimestamp"]["utc"] == "2026-12-31T06:00:00Z"
              and r["serverTimestamp"]["source"] == "SERVER" and r["clientTimestamp"]["utc"] == "2026-12-31T05:00:00Z"
              and r["serverTimestamp"]["utc"] != "1999-01-01T00:00:00Z"
              and r["documentVersion"] == "V1.2" and r["displayedTextHash"] == DOCS["PRIVACY_CONSENT_INTAKE"]["fnv1a"]
              and len(r["documentTextSha256"]) == 64)
        rec("SE01", "단일 동의 이벤트 append: ledgerSeq 1·GENESIS 연결·serverTimestamp 서버 부여(클라이언트 위조값 무시)·버전/원문 해시 기록", ok, json.dumps(r["serverTimestamp"], ensure_ascii=False))

        before = lg.count()
        ok, msg = expect_error(lambda: lg.append_event(mk_event("PRIVACY_CONSENT_INTAKE", displayedTextHash="deadbeef")), "HASH_MISMATCH")
        rec("SE02", "동의 원문 해시 불일치 → HASH_MISMATCH 거절·원장 무변경", ok and lg.count() == before, msg)

        ok, msg = expect_error(lambda: lg.append_event(mk_event("PRIVACY_CONSENT_INTAKE", documentVersion="V1.1")), "STALE_VERSION")
        rec("SE03", "동의 문서 버전 불일치(V1.1) → STALE_VERSION 거절", ok and lg.count() == before, msg)

        ok, msg = expect_error(lambda: lg.append_event(mk_event("UNKNOWN_DOC")), "UNKNOWN_DOCUMENT")
        rec("SE04", "알 수 없는 동의 문서 유형 → UNKNOWN_DOCUMENT 거절", ok, msg)

        ok, msg = expect_error(lambda: lg.append_event(dict(ev)), "DUPLICATE_EVENT")
        rec("SE05", "중복 eventId → DUPLICATE_EVENT 거절", ok and lg.count() == before, msg)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_intake_and_idempotency():
    lg, d = new_ledger()
    try:
        # 필수 동의 누락
        p = mk_intake(); p["consents"]["requiredPrivacy"]["granted"] = False
        ok, msg = expect_error(lambda: lg.record_intake(p), "REQUIRED_CONSENT_MISSING")
        rec("SE06", "필수 상담 동의 미동의 접수 → REQUIRED_CONSENT_MISSING 거절·원장 무변경", ok and lg.count() == 0, msg)

        p = mk_intake(); p["consentVersion"] = "V1.1"
        ok, msg = expect_error(lambda: lg.record_intake(p), "STALE_VERSION")
        rec("SE07", "구버전 동의(consentVersion V1.1) 접수 → STALE_VERSION 거절", ok and lg.count() == 0, msg)

        p = mk_intake(); p["consentEvents"] = [e for e in p["consentEvents"] if e["documentType"] != "PRIVACY_CONSENT_INTAKE"]
        ok, msg = expect_error(lambda: lg.record_intake(p), "REQUIRED_CONSENT_MISSING")
        rec("SE08", "동의 이력에 필수 상담 동의(GRANTED) 이벤트 누락 → REQUIRED_CONSENT_MISSING", ok and lg.count() == 0, msg)

        p = mk_intake(page_id="mobile", business_id="TELECOM", interest="인터넷·TV")
        ok, msg = expect_error(lambda: lg.record_intake(p), "MOBILE_SALES_DISABLED")
        rec("SE09", "휴대폰 차단 페이지(/mobile/) 접수 → 서버 API 게이트 MOBILE_SALES_DISABLED", ok and lg.count() == 0, msg)

        p = mk_intake(interest="휴대폰")
        ok, msg = expect_error(lambda: lg.record_intake(p), "MOBILE_SALES_DISABLED")
        rec("SE10", "휴대폰 상품 선택값 접수 → 서버 API 게이트 MOBILE_SALES_DISABLED", ok and lg.count() == 0, msg)

        p = mk_intake(idem="idem_fixed_0001")
        res = lg.record_intake(p)
        recs = lg.records()
        ok = (res["ok"] and res["dedupe"] is False and res["intakeId"].startswith("IN-20261231-") and res["events"] == 4
              and len(recs) == 4 and len({r["intakeId"] for r in recs}) == 1
              and all(r["serverTimestamp"]["utc"] == "2026-12-31T06:00:00Z" for r in recs)
              and all(r["documentTextSha256"] and r["documentVersion"] == "V1.2" for r in recs)
              and recs[0]["subjectRef"].startswith("sub_") and "01000000000" not in json.dumps(recs, ensure_ascii=False))
        rec("SE11", "정상 접수: 서버 intakeId 발급·이벤트 4건 일괄 기록·serverTimestamp 서버 시각·원문 해시/버전·전화번호는 해시(subjectRef)만 저장", ok, "intakeId=%s events=%s" % (res.get("intakeId"), res.get("events")))

        res2 = lg.record_intake(p)
        rec("SE12a", "중복 접수 방지: 같은 idempotencyKey+같은 내용 재전송 → 기존 intakeId 반환·append 0건(dedupe=true)",
            res2.get("dedupe") is True and res2.get("intakeId") == res.get("intakeId") and lg.count() == 4, json.dumps(res2, ensure_ascii=False))

        p_diff = copy.deepcopy(p); p_diff["detail"] = "내용 변경"
        ok, msg = expect_error(lambda: lg.record_intake(p_diff), "IDEMPOTENCY_CONFLICT")
        rec("SE12b", "같은 idempotencyKey+다른 내용 → IDEMPOTENCY_CONFLICT(409) 거절·원장 무변경", ok and lg.count() == 4, msg)

        p_nokey = mk_intake(); p_nokey.pop("idempotencyKey"); p_nokey.pop("requestId")
        ok, msg = expect_error(lambda: lg.record_intake(p_nokey), "IDEMPOTENCY_KEY_REQUIRED")
        rec("SE12c", "idempotencyKey/requestId 누락 → IDEMPOTENCY_KEY_REQUIRED(400)", ok and lg.count() == 4, msg)

        # 저장 실패 fail-closed
        p_fail = mk_intake(idem="idem_fail_case")
        lg.fail_next_append = True
        ok, msg = expect_error(lambda: lg.record_intake(p_fail), "STORAGE_WRITE_FAILED")
        rec("SE13a", "저장 실패 시 fail-closed: STORAGE_WRITE_FAILED 반환·원장 무변경·성공 처리 없음", ok and lg.count() == 4, msg)
        res_retry = lg.record_intake(p_fail)
        rec("SE13b", "저장 실패 후 같은 idempotencyKey 재시도 → 정상 기록(dedupe=false, 새 intakeId)", res_retry.get("ok") and res_retry.get("dedupe") is False and lg.count() == 8, json.dumps(res_retry, ensure_ascii=False)[:200])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_withdraw_and_immutability():
    lg, d = new_ledger()
    try:
        e1 = lg.append_event(mk_event("PRIVACY_CONSENT_AD_RECEIPT", "GRANTED"), subject_ref="sub_test_1", intake_id="IN-20261231-000001")
        h1 = e1["recordHash"]
        w, dup = lg.withdraw({"priorEventId": e1["eventId"], "evidenceRef": "WITHDRAW_REQUEST", "clientTimestamp": {"utc": "2026-12-31T05:30:00Z"}})
        recs = lg.records()
        ok = (dup is False and w["decision"] == "WITHDRAWN" and w["priorEventId"] == e1["eventId"] and w["ledgerSeq"] == 2
              and recs[0]["recordHash"] == h1 and recs[0]["decision"] == "GRANTED" and len(recs) == 2
              and w["serverTimestamp"]["source"] == "SERVER")
        rec("SE14a", "철회 이벤트 append-only: WITHDRAWN 레코드 추가(priorEventId 연결)·기존 GRANTED 레코드 무변경", ok, json.dumps({"prior": e1["eventId"], "withdraw": w["eventId"]}, ensure_ascii=False))

        w2, dup2 = lg.withdraw({"priorEventId": e1["eventId"]})
        rec("SE14b", "같은 이벤트 철회 재요청 → 중복 append 없이 기존 철회 레코드 반환(dedupe=true)", dup2 is True and w2["eventId"] == w["eventId"] and lg.count() == 2, "dup=%s count=%d" % (dup2, lg.count()))

        ok, msg = expect_error(lambda: lg.withdraw({"priorEventId": "evt_does_not_exist"}), "PRIOR_EVENT_NOT_FOUND")
        rec("SE14c", "존재하지 않는 이벤트 철회 → PRIOR_EVENT_NOT_FOUND(404)", ok, msg)

        ok, msg = expect_error(lambda: lg.withdraw({"priorEventId": w["eventId"]}), "ALREADY_WITHDRAWN")
        rec("SE14d", "이미 철회된 이벤트 재철회 → ALREADY_WITHDRAWN(409)", ok, msg)

        v = lg.verify_chain()
        rec("SE15a", "해시 체인 무결성 검증(append 후): ok·count 2", v["ok"] is True and v["count"] == 2, json.dumps(v))

        # 변조 감지 (복사본에서 한 글자 변경)
        copy_dir = tempfile.mkdtemp(prefix="bpick_tamper_")
        try:
            txt = (Path(d) / "consent_events.jsonl").read_text(encoding="utf-8").splitlines()
            obj = json.loads(txt[0]); obj["decision"] = "DENIED"
            txt[0] = json.dumps(obj, ensure_ascii=False, sort_keys=True)
            (Path(copy_dir) / "t.jsonl").write_text("\n".join(txt) + "\n", encoding="utf-8")
            lg2 = S.ConsentLedger(Path(copy_dir) / "t.jsonl", REG)
            v2 = lg2.verify_chain()
            rec("SE15b", "원장 변조 감지: 기존 레코드를 바꾸면 해시 체인 검증 실패(변조 감지)", v2["ok"] is False and "변조" in v2.get("reason", ""), json.dumps(v2, ensure_ascii=False))
        finally:
            shutil.rmtree(copy_dir, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_gates():
    now_day = datetime(2026, 12, 31, 14, 0, 0, tzinfo=KST)  # KST 14:00
    ok = S.can_send_ads(ad_record(), now_day, REG)["code"] == "ADS_DISABLED"
    rec("SE16a", "canSendAds 기본 설정(adSendEnabled=false) → ADS_DISABLED 차단", ok)

    r = S.can_send_ads(ad_record(), now_day, PERM)
    rec("SE16b", "canSendAds(테스트 전용 permissive) 모든 요건 충족 시에만 허용", r["allowed"] is True, json.dumps(r, ensure_ascii=False))

    cases = [
        ("products=[]", {"products": []}, "PRODUCT_CONSENT_LIST_MISSING"),
        ("products=null", {"products": None}, "PRODUCT_CONSENT_LIST_MISSING"),
        ("products=undefined(키 없음)", {"products": "__DEL__"}, "PRODUCT_CONSENT_LIST_MISSING"),
        ("channels=[]", {"channels": []}, "CHANNEL_CONSENT_LIST_MISSING"),
        ("channels=null", {"channels": None}, "CHANNEL_CONSENT_LIST_MISSING"),
        ("channels 없음", {"channels": "__DEL__"}, "CHANNEL_CONSENT_LIST_MISSING"),
        ("intakeId 누락", {"intakeId": None}, "INTAKE_ID_MISSING"),
        ("evidenceRef 누락", {"evidenceRef": ""}, "EVIDENCE_REF_MISSING"),
        ("documentTextHash 누락", {"documentTextHash": None}, "CONSENT_TEXT_HASH_MISSING"),
        ("requiredPrivacyGranted 누락", {"requiredPrivacyGranted": False}, "REQUIRED_CONSENT_EVIDENCE_MISSING"),
        ("consentVersion 누락", {"consentVersion": None, "documentVersion": None}, "CONSENT_VERSION_MISSING"),
    ]
    bad = []
    for label, over, code in cases:
        rr = ad_record()
        for k, v in over.items():
            if v == "__DEL__":
                rr.pop(k, None)
            else:
                rr[k] = v
        got = S.can_send_ads(rr, now_day, PERM)["code"]
        if got != code:
            bad.append("%s: got %s expected %s" % (label, got, code))
    rec("SE17", "P0-3 canSendAds 강화: 상품·채널 목록 [](빈값)·null·누락 및 필수 동의 증빙 누락 시 무조건 발송 차단(11케이스)", not bad, "; ".join(bad))

    # 조용시간 21~08시 KST 경계
    def at(hh, mm, ss=0):
        return datetime(2026, 12, 31, hh, mm, ss, tzinfo=KST)
    res = {
        "20:59:59": S.can_send_ads(ad_record(), at(20, 59, 59), PERM)["code"],
        "21:00:00": S.can_send_ads(ad_record(), at(21, 0, 0), PERM)["code"],
        "07:59:59": S.can_send_ads(ad_record(), at(7, 59, 59), PERM)["code"],
        "08:00:00": S.can_send_ads(ad_record(), at(8, 0, 0), PERM)["code"],
    }
    rec("SE18", "조용시간 21~08시(KST) 경계: 20:59:59 허용·21:00 차단·07:59:59 차단·08:00 허용",
        res == {"20:59:59": "OK", "21:00:00": "QUIET_HOURS", "07:59:59": "QUIET_HOURS", "08:00:00": "OK"}, json.dumps(res))

    # 2년 만료 경계
    g = "2024-12-31T10:00:00+09:00"
    c1 = S.can_send_ads(ad_record(grantedAt=g), datetime(2026, 12, 30, 10, 0, 0, tzinfo=KST), PERM)["code"]
    c2 = S.can_send_ads(ad_record(grantedAt=g), datetime(2026, 12, 31, 10, 0, 0, tzinfo=KST), PERM)["code"]
    rec("SE19", "마케팅 동의 최대 2년 만료: 2024-12-31 10:00 동의 → 2026-12-30 10:00 허용·2026-12-31 10:00 CONSENT_EXPIRED",
        c1 == "OK" and c2 == "CONSENT_EXPIRED", "c1=%s c2=%s" % (c1, c2))

    # 광고 발송 통합 검증 (P0-4)
    base = ad_request()
    ok0 = S.can_send_marketing_message(base, now_day, PERM)
    rec("SE20a", "광고 발송 통합 검증: 마케팅 동의+광고 수신동의+상품+채널+발신 사업자 전부 충족(테스트 permissive) 시에만 허용", ok0["allowed"] is True, json.dumps(ok0, ensure_ascii=False))

    mut = [
        ("마케팅 동의 없음", lambda r: r.update({"marketingConsent": None}), "MARKETING_CONSENT_MISSING"),
        ("마케팅 동의 철회", lambda r: r["marketingConsent"].update({"withdrawnAt": "2026-12-30T12:00:00+09:00"}), "MARKETING_WITHDRAWN"),
        ("마케팅 동의 만료", lambda r: r["marketingConsent"].update({"grantedAt": "2024-12-01T10:00:00+09:00"}), "CONSENT_EXPIRED"),
        ("광고 수신동의 없음", lambda r: r.update({"adReceiptConsent": None}), "AD_RECEIPT_CONSENT_MISSING"),
        ("광고 수신동의 철회", lambda r: r["adReceiptConsent"].update({"withdrawnAt": "2026-12-30T12:00:00+09:00"}), "AD_RECEIPT_WITHDRAWN"),
        ("광고 상품 목록 비어 있음", lambda r: r["adReceiptConsent"].update({"products": []}), "PRODUCT_CONSENT_LIST_MISSING"),
        ("광고 채널 목록 비어 있음", lambda r: r["adReceiptConsent"].update({"channels": []}), "CHANNEL_CONSENT_LIST_MISSING"),
        ("해당 상품 미동의", lambda r: r["adReceiptConsent"].update({"products": ["TELECOM_INTERNET"]}), "PRODUCT_NOT_CONSENTED"),
        ("해당 채널 미동의", lambda r: r["adReceiptConsent"].update({"channels": ["KAKAO"]}), "CHANNEL_NOT_CONSENTED"),
        ("발신 사업자 불일치", lambda r: r.update({"senderBusinessId": "TELECOM"}), "SENDER_MISMATCH"),
        ("광고 동의 증빙 누락", lambda r: r["adReceiptConsent"].update({"intakeId": None}), "INTAKE_ID_MISSING"),
    ]
    bad = []
    for label, fn, code in mut:
        rr = ad_request(); fn(rr)
        got = S.can_send_marketing_message(rr, now_day, PERM)["code"]
        if got != code:
            bad.append("%s: got %s expected %s" % (label, got, code))
    rec("SE20b", "P0-4 광고 발송 통합 검증: 한 항목이라도 빠지면 차단(마케팅 동의·광고 수신동의·상품·채널·발신 사업자·증빙 11케이스)", not bad, "; ".join(bad))

    # 교차 제공받은 데이터: 교차마케팅 동의까지 함께 검증
    cs_ok = ad_request(businessId="TELECOM", senderBusinessId="TELECOM", product="TELECOM_INTERNET",
                       marketingConsent=mk_consent("PRIVACY_CONSENT_MARKETING"),
                       adReceiptConsent=mk_consent("PRIVACY_CONSENT_AD_RECEIPT", products=["TELECOM_INTERNET"], channels=["SMS"]),
                       sourceBusinessId="RENTAL", crossShareConsent=cs_record("RENTAL>TELECOM"))
    a = S.can_send_marketing_message(cs_ok, now_day, PERM)["allowed"]
    cs_missing = copy.deepcopy(cs_ok); cs_missing.pop("crossShareConsent")
    b = S.can_send_marketing_message(cs_missing, now_day, PERM)["code"]
    cs_withdrawn = copy.deepcopy(cs_ok); cs_withdrawn["crossShareConsent"]["withdrawnAt"] = "2026-12-30T12:00:00+09:00"
    c = S.can_send_marketing_message(cs_withdrawn, now_day, PERM)["code"]
    rec("SE21", "P0-4 교차 제공 데이터 광고: 필요한 교차마케팅 동의(RENTAL>TELECOM)까지 통과해야 허용·동의 없으면 차단·철회 시 WITHDRAWN",
        a is True and b == "NO_CROSS_SHARE_CONSENT" and c == "WITHDRAWN", "allow=%s missing=%s withdrawn=%s" % (a, b, c))

    # 교차마케팅 조합별 게이트
    combos = [c["id"] for c in REG["combinations"]]
    default_codes = {cid: S.can_cross_share(cid, cs_record(cid), now_day, REG)["code"] for cid in combos}
    rec("SE22a", "교차마케팅 조합별 기본 차단(6개 조합 전부 승인 전): RENTAL↔TELECOM·통신↔휴대폰·코웨이→휴대폰·휴대폰→코웨이",
        len(combos) == 6 and "MOBILE>RENTAL" in combos
        and all(v != "OK" for v in default_codes.values()) and default_codes["RENTAL>TELECOM"] == "CROSS_SHARE_DISABLED"
        and default_codes["TELECOM>RENTAL"] == "CROSS_SHARE_DISABLED"
        and default_codes["TELECOM>MOBILE"] == "TARGET_PRODUCT_BLOCKED"
        and default_codes["MOBILE>TELECOM"] == "SOURCE_PRODUCT_BLOCKED"
        and default_codes["RENTAL>MOBILE"] == "TARGET_PRODUCT_BLOCKED"
        and default_codes["MOBILE>RENTAL"] == "SOURCE_PRODUCT_BLOCKED", json.dumps(default_codes, ensure_ascii=False))

    p1 = S.can_cross_share("RENTAL>TELECOM", cs_record("RENTAL>TELECOM"), now_day, PERM)
    p2 = S.can_cross_share("TELECOM>RENTAL", cs_record("TELECOM>RENTAL"), now_day, PERM)
    rec("SE22b", "permissive: 코웨이↔통신 조합(RENTAL>TELECOM·TELECOM>RENTAL) 동의·승인 충족 시 허용", p1["allowed"] and p2["allowed"], "%s / %s" % (p1, p2))

    wd = {cid: S.can_cross_share(cid, cs_record(cid, withdrawnAt="2026-12-30T12:00:00+09:00"), now_day, PERM)["code"] for cid in combos}
    rec("SE22c", "각 조합 철회 시 즉시 차단(WITHDRAWN): 6개 조합 전부", all(v == "WITHDRAWN" for v in wd.values()), json.dumps(wd, ensure_ascii=False))

    mob = {cid: S.can_cross_share(cid, cs_record(cid), now_day, PERM)["code"] for cid in ("TELECOM>MOBILE", "MOBILE>TELECOM", "RENTAL>MOBILE", "MOBILE>RENTAL")}
    rec("SE22d", "휴대폰 대상/출처 조합(TELECOM>MOBILE·MOBILE>TELECOM·RENTAL>MOBILE·MOBILE>RENTAL): 동의·permissive 라도 대상 TARGET_PRODUCT_BLOCKED·출처 SOURCE_PRODUCT_BLOCKED",
        mob["TELECOM>MOBILE"] == "TARGET_PRODUCT_BLOCKED" and mob["RENTAL>MOBILE"] == "TARGET_PRODUCT_BLOCKED"
        and mob["MOBILE>TELECOM"] == "SOURCE_PRODUCT_BLOCKED" and mob["MOBILE>RENTAL"] == "SOURCE_PRODUCT_BLOCKED",
        json.dumps(mob, ensure_ascii=False))

    # 동의 없음 / 만료 / 미승인 / 알 수 없는 조합
    d1 = S.can_cross_share("RENTAL>TELECOM", cs_record("RENTAL>TELECOM", decision="DENIED"), now_day, PERM)["code"]
    d2 = S.can_cross_share("RENTAL>TELECOM", cs_record("RENTAL>TELECOM", grantedAt="2024-12-01T10:00:00+09:00"), now_day, PERM)["code"]
    d3 = S.can_cross_share("NOPE>X", cs_record("RENTAL>TELECOM"), now_day, PERM)["code"]
    perm_copy = copy.deepcopy(PERM); perm_copy["marketing"]["approvedCombinations"] = []
    d4 = S.can_cross_share("RENTAL>TELECOM", cs_record("RENTAL>TELECOM"), now_day, perm_copy)["code"]
    rec("SE22e", "교차마케팅 게이트: 미동의 NO_CROSS_SHARE_CONSENT·2년 만료 CONSENT_EXPIRED·알 수 없는 조합 UNKNOWN_COMBINATION·조합 미승인 COMBINATION_NOT_APPROVED",
        d1 == "NO_CROSS_SHARE_CONSENT" and d2 == "CONSENT_EXPIRED" and d3 == "UNKNOWN_COMBINATION" and d4 == "COMBINATION_NOT_APPROVED",
        "%s/%s/%s/%s" % (d1, d2, d3, d4))

    # 휴대폰 API 게이트
    m1 = S.guard_mobile_sales({"pageId": "mobile"}, REG)
    m2 = S.guard_mobile_sales({"pageId": "landing-coway", "interest": "휴대폰"}, REG)
    m3 = S.guard_mobile_sales({"pageId": "landing-integrated", "product": "MOBILE"}, REG)
    m4 = S.guard_mobile_sales({"pageId": "landing-coway", "interest": "정수기"}, REG)
    rec("SE23", "휴대폰 판매·접수 API 게이트: mobile 페이지·휴대폰 관심항목·MOBILE 상품 모두 MOBILE_SALES_DISABLED, 일반 상담은 통과",
        m1 and m1["code"] == "MOBILE_SALES_DISABLED" and m2["code"] == "MOBILE_SALES_DISABLED" and m3["code"] == "MOBILE_SALES_DISABLED" and m4 is None,
        json.dumps([m1, m2, m3], ensure_ascii=False))


def test_retention():
    r = S.evaluate_retention({"retentionClass": "CONSULT_END_PLUS_90D", "closedAt": "2026-12-31T00:00:00+09:00"},
                             datetime(2027, 3, 30, 23, 59, 59, tzinfo=KST), REG)
    r2 = S.evaluate_retention({"retentionClass": "CONSULT_END_PLUS_90D", "closedAt": "2026-12-31T00:00:00+09:00"},
                              datetime(2027, 3, 31, 0, 0, 0, tzinfo=KST), REG)
    rec("SE24", "상담정보 90일: 상담 종료 2026-12-31 → 2027-03-30 23:59:59 미도래·2027-03-31 00:00 파기 도래(DISPOSE)",
        r["state"] == "CONSULT_OPEN_OR_WITHIN_90D" and r2["state"] == "CONSULT_90D_EXPIRED_DISPOSE" and r2["action"] == "DISPOSE" and r2["deletionDue"] == "2027-03-31T00:00:00+09:00",
        "%s / %s / %s" % (r["state"], r2["state"], r2.get("deletionDue")))

    rec_base = {"retentionClass": "CONSULT_END_PLUS_90D", "lastResponseRequestAt": "2026-12-01T00:00:00+09:00"}
    a = S.evaluate_retention(rec_base, datetime(2026, 12, 30, 23, 59, tzinfo=KST), REG)
    b = S.evaluate_retention(rec_base, datetime(2026, 12, 31, 0, 0, tzinfo=KST), REG)
    c = S.evaluate_retention(rec_base, datetime(2027, 3, 31, 0, 0, tzinfo=KST), REG)
    rec("SE25", "무응답 30일 종결: 마지막 회신 요청 2026-12-01 → 12-30 미종결·12-31 종결(파기 예정 2027-03-31)·2027-03-31 파기 도래",
        a["state"] == "ACTIVE_WITHIN_30D" and b["state"] == "NO_RESPONSE_30D_CLOSED_DISPOSAL_PENDING" and b["deletionDue"] == "2027-03-31T00:00:00+09:00"
        and c["state"] == "NO_RESPONSE_CLOSED_90D_EXPIRED_DISPOSE", "%s / %s / %s" % (a["state"], b["state"], c["state"]))

    mk = {"retentionClass": "MARKETING_MAX_2Y", "grantedAt": "2024-12-31T10:00:00+09:00"}
    m1 = S.evaluate_retention(mk, datetime(2026, 12, 31, 9, 59, 59, tzinfo=KST), REG)
    m2 = S.evaluate_retention(mk, datetime(2026, 12, 31, 10, 0, 0, tzinfo=KST), REG)
    rec("SE26", "마케팅 최대 2년: 2024-12-31 10:00 동의 → 2026-12-31 09:59:59 미도래·10:00 만료(EXPIRED_DISPOSE)",
        m1["state"] == "ACTIVE" and m2["state"] == "EXPIRED_DISPOSE" and m2["deletionDue"] == "2026-12-31T10:00:00+09:00",
        "%s / %s" % (m1["state"], m2["state"]))

    w = {"retentionClass": "MARKETING_MAX_2Y", "grantedAt": "2026-12-30T10:00:00+09:00", "withdrawnAt": "2026-12-31T09:00:00+09:00"}
    w1 = S.evaluate_retention(w, datetime(2027, 1, 13, 9, 0, tzinfo=KST), REG)
    w2 = S.evaluate_retention(w, datetime(2027, 1, 14, 9, 0, tzinfo=KST), REG)
    rec("SE27", "철회 즉시 파기 + 14일 통지: WITHDRAWN_DISPOSE_IMMEDIATE·noticeDue 2027-01-14 09:00·13일차 미도래/14일차 도래",
        w1["state"] == "WITHDRAWN_DISPOSE_IMMEDIATE" and w1["noticeDue"] == "2027-01-14T09:00:00+09:00"
        and w1["noticeOverdue"] is False and w2["noticeOverdue"] is True, "%s / %s" % (w1.get("noticeDue"), w2.get("noticeOverdue")))


def http_json(base, method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_http_api(artifacts_dir=None):
    lg, d = new_ledger()
    srv = S.make_server(lg, port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % port
    try:
        st, h = http_json(base, "GET", "/api/health")
        rec("SE28a", "HTTP GET /api/health: 200·격리 테스트 서버 표기", st == 200 and h.get("ok") and "isolated" in h.get("service", ""), json.dumps(h, ensure_ascii=False))

        p = mk_intake(idem="idem_http_0001")
        st, res = http_json(base, "POST", "/api/intake/validate", {"intake": p, "now": "2026-12-31T06:00:00Z"})
        ok1 = st == 201 and res.get("ok") and res.get("intakeId", "").startswith("IN-20261231-")
        st2, res2 = http_json(base, "POST", "/api/intake/validate", {"intake": p, "now": "2026-12-31T06:00:00Z"})
        rec("SE28b", "HTTP POST /api/intake/validate: 201·intakeId 발급 → 같은 요청(같은 idempotencyKey) 재전송 200 dedupe=true·원장 4건 유지",
            ok1 and st2 == 200 and res2.get("dedupe") is True and lg.count() == 4, "%s %s / %s %s" % (st, res.get("intakeId"), st2, res2.get("dedupe")))

        st, lst = http_json(base, "GET", "/api/consent-events?subjectRef=" + res["subjectRef"])
        rec("SE28c", "HTTP GET /api/consent-events: subjectRef 로 4건 조회(원문 전화번호 없음)", st == 200 and lst.get("count") == 4, "count=%s" % lst.get("count"))

        first_granted = next(r for r in lst["records"] if r["documentType"] == "PRIVACY_CONSENT_AD_RECEIPT")
        st, wd = http_json(base, "POST", "/api/consent-events/withdraw", {"priorEventId": first_granted["eventId"], "now": "2026-12-31T06:10:00Z"})
        st_w2, wd2 = http_json(base, "POST", "/api/consent-events/withdraw", {"priorEventId": first_granted["eventId"], "now": "2026-12-31T06:11:00Z"})
        st, lst2 = http_json(base, "GET", "/api/consent-events?subjectRef=" + res["subjectRef"])
        last = lst2["records"][-1]
        rec("SE28d", "HTTP POST /api/consent-events/withdraw: 201 WITHDRAWN append(원장 5건)·재요청 200 dedupe·최신 이벤트 WITHDRAWN",
            st == 200 and wd["record"]["decision"] == "WITHDRAWN" and st_w2 == 200 and wd2.get("dedupe") is True and lst2["count"] == 5 and last["decision"] == "WITHDRAWN",
            "wd=%s dedupe=%s count=%s" % (st, wd2.get("dedupe"), lst2.get("count")))

        st, v = http_json(base, "GET", "/api/ledger/verify")
        rec("SE28e", "HTTP GET /api/ledger/verify: 해시 체인 ok·5건", st == 200 and v.get("ok") is True and v.get("count") == 5, json.dumps(v))

        st, r405 = http_json(base, "DELETE", "/api/consent-events")
        st2, r405b = http_json(base, "PUT", "/api/consent-events", {"x": 1})
        rec("SE28f", "원장 append-only API: DELETE/PUT → 405 METHOD_NOT_ALLOWED(수정·삭제 경로 없음)", st == 405 and st2 == 405 and r405.get("code") == "METHOD_NOT_ALLOWED" and r405b.get("code") == "METHOD_NOT_ALLOWED", "%s/%s" % (st, st2))

        st, r = http_json(base, "POST", "/api/gate/ad", {"record": ad_record(), "now": "2026-12-31T14:00:00+09:00"})
        rec("SE28g", "HTTP POST /api/gate/ad: 기본 설정 ADS_DISABLED 차단 응답", st == 200 and r.get("code") == "ADS_DISABLED", json.dumps(r, ensure_ascii=False))

        st, r = http_json(base, "POST", "/api/gate/mobile-sales", {"payload": {"pageId": "mobile"}})
        rec("SE28h", "HTTP POST /api/gate/mobile-sales: mobile 페이지 422 MOBILE_SALES_DISABLED", st == 422 and r.get("code") == "MOBILE_SALES_DISABLED", "%s %s" % (st, r.get("code")))

        # HTTP 저장 실패 fail-closed
        lg.fail_next_append = True
        p2 = mk_intake(idem="idem_http_fail")
        st, r = http_json(base, "POST", "/api/intake/validate", {"intake": p2, "now": "2026-12-31T06:20:00Z"})
        rec("SE28i", "HTTP 저장 실패 fail-closed: 503 STORAGE_WRITE_FAILED·원장 무변경(5건 유지)", st == 503 and r.get("code") == "STORAGE_WRITE_FAILED" and lg.count() == 5, "%s %s" % (st, r.get("code")))

        st, r = http_json(base, "POST", "/api/gate/cross-share", {"comboId": "TELECOM>MOBILE", "record": cs_record("TELECOM>MOBILE"), "now": "2026-12-31T14:00:00+09:00"})
        rec("SE28j", "HTTP POST /api/gate/cross-share: 통신→휴대폰 조합 TARGET_PRODUCT_BLOCKED", st == 200 and r.get("code") == "TARGET_PRODUCT_BLOCKED", json.dumps(r, ensure_ascii=False))

        if artifacts_dir:
            ad = Path(artifacts_dir)
            ad.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(d) / "consent_events.jsonl", ad / "consent_events_sample.jsonl")
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(d, ignore_errors=True)


def test_registry_and_apps_script():
    # 레지스트리 드리프트: 지금 다시 내보낸 값과 커밋된 registry 가 동일해야 함
    tmp = Path(tempfile.mkdtemp(prefix="bpick_reg_"))
    try:
        out = tmp / "reg.json"
        subprocess.check_call([sys.executable, str(REPO / "tools" / "export_consent_registry.py"), str(out)], stdout=subprocess.DEVNULL)
        a = json.loads((REPO / "server" / "consent_registry.json").read_text(encoding="utf-8"))
        b = json.loads(out.read_text(encoding="utf-8"))
        rec("SE29a", "동의 문서 레지스트리 드리프트 없음: bpick-config.js·bpick-consent.js 에서 재내보내기 = 커밋된 consent_registry.json", a == b)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    import quickjs
    ctx = quickjs.Context()
    ctx.eval((REPO / "assets/bpick-config.js").read_text(encoding="utf-8"))
    ctx.eval((REPO / "assets/bpick-consent.js").read_text(encoding="utf-8"))
    bad = []
    for dt_name, d in DOCS.items():
        js_hash = ctx.eval("BPickConsent._util.fnv1a(%s)" % json.dumps(d["canonicalText"], ensure_ascii=False))
        if js_hash != d["fnv1a"]:
            bad.append(dt_name)
    rec("SE29b", "동의 원문 해시(FNV-1a UTF-16) 클라이언트 JS 계산 = 서버 레지스트리 값 (4종 문서)", not bad, str(bad))

    gs_path = REPO / "server" / "apps_script" / "ConsentEvents.gs"
    gs = gs_path.read_text(encoding="utf-8")
    ctx2 = quickjs.Context()
    parse_ok = True
    try:
        ctx2.eval(gs)
    except Exception as e:  # noqa
        parse_ok = False
        err = str(e)
    import re as _re
    code_nc = _re.sub(r"/\*.*?\*/", "", gs, flags=_re.S)
    code_nc = _re.sub(r"(^|\s)//[^\n]*", r"\1", code_nc)
    needed = ["function doPost", "appendRow", "LockService", "CE_COLLECTION = 'CONSENT_EVENTS'", "serverTimestamp",
              "idempotencyKey", "STORAGE_WRITE_FAILED", "MOBILE_SALES_DISABLED", "QUIET_HOURS", "WITHDRAWN",
              "prevHash", "recordHash", "REQUIRED_CONSENT_EVIDENCE_MISSING", "PRODUCT_CONSENT_LIST_MISSING",
              "ceServerNow_", "waitLock(30000)", "ceWithLock_", "ceRollbackRows_", "FAILED_ROLLED_BACK",
              "ceLedgerLatestConsent_", "MOBILE>RENTAL", "ceTestSetNowForIsolatedTest_", "ceCanSendAdsLedger_",
              "ceCanSendMarketingMessageLedger_", "ceCanCrossShareLedger_", "LOCK_TIMEOUT"]
    forbidden = ["setValues(", "clearContents", "SpreadsheetApp.openById('1", "script.google.com/macros",
                 "body.now)", "nowIso"]
    # deleteRows 는 실패한 트랜잭션의 롤백 함수(ceRollbackRows_) 안에서만 1회 허용 — 커밋된 원장 수정·삭제 API 없음
    rb_start = code_nc.find("function ceRollbackRows_")
    rb_end = code_nc.find("\nfunction ", rb_start + 10) if rb_start >= 0 else -1
    rb_block = code_nc[rb_start:rb_end] if rb_start >= 0 and rb_end > rb_start else ""
    del_ok = code_nc.count("deleteRows") == 1 and "deleteRows" in rb_block and "deleteRow(" not in code_nc
    body_now_ignored = "body.now" not in code_nc
    ok_gs = (parse_ok and all(x in gs for x in needed) and not any(x in code_nc for x in forbidden)
             and del_ok and body_now_ignored)
    rec("SE30", "Apps Script 후보 ConsentEvents.gs: 문법 파스 통과·append-only(appendRow 만, 롤백 deleteRows 는 ceRollbackRows_ 1곳만)·서버 시각(ceServerNow_, body.now 미사용)·LockService.waitLock 으로 중복검사~저장 원자화·부분실패 FAILED_ROLLED_BACK 롤백·원장 기반 게이트·조합 6방향·운영 시트 ID 하드코딩/배포 없음",
        ok_gs, "parse_ok=%s missing=%s forbidden=%s del_ok=%s body_now_ignored=%s" % (
            parse_ok, [x for x in needed if x not in gs], [x for x in forbidden if x in code_nc], del_ok, body_now_ignored))


# =====================================================================
#  V1.2 rev3 — 2차 검수 보완 항목 1·2·3·4·7 신규 검증
# =====================================================================
def subject_for(phone):
    return "sub_" + hashlib.sha256(("bpick-test-salt:" + phone).encode("utf-8")).hexdigest()[:16]


def mk_intake_full(idem, phone="01000000099", page_id="landing-integrated", business_id="RENTAL",
                   interest="정수기", ad="GRANTED", marketing="GRANTED", cross="GRANTED",
                   ad_products=("COWAY_RENTAL",), ad_channels=("SMS",), recipient="TELECOM"):
    evs = [
        mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED", businessId=business_id, pageId=page_id),
        mk_event("PRIVACY_CONSENT_MARKETING", marketing, businessId=business_id, pageId=page_id),
    ]
    ad_ev = mk_event("PRIVACY_CONSENT_AD_RECEIPT", ad, businessId=business_id, pageId=page_id)
    if ad == "GRANTED":
        ad_ev["products"] = list(ad_products)
        ad_ev["channels"] = list(ad_channels)
        ad_ev["channel"] = ad_channels[0]
    evs.append(ad_ev)
    evs.append(mk_event("PRIVACY_CONSENT_CROSS_SHARE", cross, businessId=business_id, pageId=page_id,
                        recipientId=(recipient if cross == "GRANTED" else None)))
    return {
        "name": "가상고객", "phone": phone, "interest": interest, "detail": "",
        "consent": True, "page": "integrated", "source": "http://127.0.0.1/landing/integrated/",
        "businessId": business_id, "businessName": "테스트 사업자", "pageId": page_id,
        "consentVersion": "V1.2", "idempotencyKey": idem, "requestId": "req_" + idem,
        "consents": {"requiredPrivacy": {"granted": True}, "marketingPrivacy": {"granted": marketing == "GRANTED"},
                     "adReceipt": {"granted": ad == "GRANTED"}, "crossShare": {"granted": cross == "GRANTED"}},
        "consentEvents": evs,
    }


def ad_claim(subject, **over):
    """클라이언트가 주장하는 동의 플래그(decision=GRANTED, marketingOptIn=true, 자가 증빙) — 서버는 이 값을 신뢰하면 안 된다."""
    r = {"subjectRef": subject, "businessId": "RENTAL", "senderBusinessId": "RENTAL",
         "product": "COWAY_RENTAL", "channel": "SMS", "documentType": "PRIVACY_CONSENT_AD_RECEIPT",
         "decision": "GRANTED", "marketingOptIn": True, "grantedAt": "2026-12-30T10:00:00+09:00",
         "withdrawnAt": None, "products": ["COWAY_RENTAL"], "channels": ["SMS"],
         "documentTextHash": DOCS["PRIVACY_CONSENT_AD_RECEIPT"]["fnv1a"], "consentVersion": "V1.2",
         "documentVersion": "V1.2", "evidenceRef": "client_forged", "intakeId": "IN-CLIENT-CLAIM",
         "requiredPrivacyGranted": True, "isSubcontractedData": False, "existingCustomer": False, "proofVerified": True}
    r.update(over)
    return r


def marketing_claim(subject, **over):
    mk = {"documentType": "PRIVACY_CONSENT_MARKETING", "decision": "GRANTED", "grantedAt": "2026-12-30T10:00:00+09:00",
          "withdrawnAt": None, "consentVersion": "V1.2", "documentVersion": "V1.2",
          "documentTextHash": DOCS["PRIVACY_CONSENT_MARKETING"]["fnv1a"], "evidenceRef": "client",
          "intakeId": "IN-CLIENT", "requiredPrivacyGranted": True}
    ad = {"documentType": "PRIVACY_CONSENT_AD_RECEIPT", "decision": "GRANTED", "grantedAt": "2026-12-30T10:00:00+09:00",
          "withdrawnAt": None, "consentVersion": "V1.2", "documentVersion": "V1.2",
          "documentTextHash": DOCS["PRIVACY_CONSENT_AD_RECEIPT"]["fnv1a"], "evidenceRef": "client",
          "intakeId": "IN-CLIENT", "requiredPrivacyGranted": True, "products": ["COWAY_RENTAL"], "channels": ["SMS"]}
    r = {"subjectRef": subject, "businessId": "RENTAL", "senderBusinessId": "RENTAL", "product": "COWAY_RENTAL",
         "channel": "SMS", "marketingConsent": mk, "adReceiptConsent": ad, "marketingOptIn": True,
         "isSubcontractedData": False, "existingCustomer": False, "proofVerified": True}
    r.update(over)
    return r


def cs_claim(subject, combo_id, **over):
    combo = next(c for c in REG["combinations"] if c["id"] == combo_id)
    r = {"subjectRef": subject, "businessId": combo["fromBusinessId"], "recipientId": combo["toBusinessId"],
         "product": combo["fromProduct"], "targetProduct": combo["toProduct"],
         "documentType": "PRIVACY_CONSENT_CROSS_SHARE", "decision": "GRANTED",
         "grantedAt": "2026-12-30T10:00:00+09:00", "withdrawnAt": None,
         "consentVersion": "V1.2", "documentVersion": "V1.2",
         "documentTextHash": DOCS["PRIVACY_CONSENT_CROSS_SHARE"]["fnv1a"], "evidenceRef": "client",
         "intakeId": "IN-CLIENT", "requiredPrivacyGranted": True}
    r.update(over)
    return r


def test_rev3_concurrency_and_partial_failure():
    # ---- SE31 동시 중복 요청: 멀티스레드 동일 idempotencyKey ----
    lg, d = new_ledger()
    try:
        p = mk_intake(idem="idem_concurrent_0001")
        n = 8
        barrier = threading.Barrier(n)
        results, errors = [], []

        def worker():
            try:
                barrier.wait(timeout=10)
                results.append(lg.record_intake(p))
            except Exception as e:  # noqa
                errors.append(repr(e))

        ts = [threading.Thread(target=worker) for _ in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(timeout=20)
        fresh = [r for r in results if r.get("dedupe") is False]
        dedup = [r for r in results if r.get("dedupe") is True]
        rec("SE31a", "동시 중복 요청(멀티스레드 8개 동일 idempotencyKey): 1건만 원장 저장(dedupe=false 1건·dedupe=true 7건)·원장 4건·충돌 0·해시 체인 정상",
            len(results) == 8 and not errors and len(fresh) == 1 and len(dedup) == 7 and lg.count() == 4
            and len({r["intakeId"] for r in results}) == 1 and lg.verify_chain()["ok"] is True,
            "fresh=%d dedupe=%d count=%d errors=%s" % (len(fresh), len(dedup), lg.count(), errors[:2]))

        # 서로 다른 원장 인스턴스 2개(같은 파일) 동시 요청 → 파일 락(fcntl.flock)으로 직렬화
        lg2 = S.ConsentLedger(Path(d) / "consent_events.jsonl", REG, now_fn=lambda: NOW)
        p2 = mk_intake(idem="idem_concurrent_0002")
        out2 = []
        b2 = threading.Barrier(2)
        err2 = []

        def w2(lx):
            try:
                b2.wait(timeout=10)
                out2.append(lx.record_intake(p2))
            except Exception as e:  # noqa
                err2.append(repr(e))

        t1 = threading.Thread(target=w2, args=(lg,))
        t2 = threading.Thread(target=w2, args=(lg2,))
        t1.start(); t2.start(); t1.join(timeout=20); t2.join(timeout=20)
        f2 = [r for r in out2 if r.get("dedupe") is False]
        d2 = [r for r in out2 if r.get("dedupe") is True]
        rec("SE31b", "동시 중복 요청(원장 인스턴스 2개·같은 파일 — threading.Lock + 파일 락 fcntl.flock): 1건만 저장·나머지 dedupe·원장 8건·체인 정상",
            len(out2) == 2 and not err2 and len(f2) == 1 and len(d2) == 1 and lg.count() == 8 and lg2.count() == 8
            and lg.verify_chain()["ok"] is True,
            "out=%d fresh=%d dedupe=%d errors=%s count=%d" % (len(out2), len(f2), len(d2), err2[:2], lg.count()))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---- SE32 부분 저장 실패: N개 중 K번째 강제 쓰기 실패 → 롤백/FAILED_ROLLED_BACK/재시도 ----
    lg, d = new_ledger()
    try:
        p = mk_intake(idem="idem_partial_fail_0001")
        lg.fail_write_at = 3  # 4개 배치 중 3번째 레코드 쓰기 실패 (앞 2건은 이미 파일에 기록된 상태)
        caught = None
        try:
            lg.record_intake(p)
        except S.StorageError as e:
            caught = e
        ok1 = (caught is not None and caught.code == "STORAGE_WRITE_FAILED" and caught.status == "FAILED_ROLLED_BACK"
               and caught.extra.get("rolledBack") is True and caught.extra.get("failedAt") == 3
               and caught.extra.get("batchSize") == 4 and caught.extra.get("idempotencyState") == "ROLLED_BACK"
               and caught.extra.get("retryable") is True)
        rec("SE32a", "부분 저장 실패(N=4 중 K=3번째 강제 쓰기 실패): STORAGE_WRITE_FAILED·status FAILED_ROLLED_BACK·부분 기록 롤백(원장 0건·파일 크기 0)·idempotencyKey ROLLED_BACK 상태 관리",
            ok1 and lg.count() == 0 and os.path.getsize(lg.path) == 0 and lg.verify_chain()["ok"] is True
            and lg.find_intake("idem_partial_fail_0001") is None and lg.intake_states.get("idem_partial_fail_0001") == "ROLLED_BACK",
            "%s count=%s size=%s states=%s" % (caught and (caught.code, caught.status), lg.count(), os.path.getsize(lg.path), lg.intake_states))

        res = lg.record_intake(p)
        rec("SE32b", "부분 저장 실패 후 같은 idempotencyKey 재시도: 실패 상태 원복으로 정상 기록(dedupe=false·이벤트 4건·이중 기록 0)·idempotencyState COMMITTED·체인 정상",
            res.get("ok") is True and res.get("dedupe") is False and res.get("events") == 4 and lg.count() == 4
            and res.get("idempotencyState") == "COMMITTED" and lg.intake_states.get("idem_partial_fail_0001") == "COMMITTED"
            and lg.verify_chain()["ok"] is True, json.dumps(res, ensure_ascii=False)[:200])

        p2 = mk_intake(idem="idem_partial_fail_0002")
        head_before = lg.records()[-1]["recordHash"]
        lg.fail_write_at = 2
        caught2 = None
        try:
            lg.record_intake(p2)
        except S.StorageError as e:
            caught2 = e
        rec("SE32c", "기존 원장 4건 존재 시 신규 배치 K=2 실패: 기존 4건·해시 헤드 불변·신규 0건·체인 정상(status FAILED_ROLLED_BACK)",
            caught2 is not None and caught2.status == "FAILED_ROLLED_BACK" and lg.count() == 4
            and lg.records()[-1]["recordHash"] == head_before and lg.verify_chain()["ok"] is True
            and lg.find_intake("idem_partial_fail_0002") is None,
            "%s count=%s" % (caught2 and caught2.status, lg.count()))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---- SE32d HTTP 부분 저장 실패: 503 STORAGE_WRITE_FAILED + status FAILED_ROLLED_BACK ----
    lg, d = new_ledger()
    srv = S.make_server(lg, port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % port
    try:
        p = mk_intake(idem="idem_http_partial_0001")
        lg.fail_write_at = 3
        st, r = http_json(base, "POST", "/api/intake/validate", {"intake": p, "now": "1999-01-01T00:00:00Z"})
        ok_http = (st == 503 and r.get("ok") is False and r.get("code") == "STORAGE_WRITE_FAILED"
                   and r.get("status") == "FAILED_ROLLED_BACK" and r.get("rolledBack") is True
                   and r.get("idempotencyState") == "ROLLED_BACK" and r.get("retryable") is True
                   and r.get("committed") is False and lg.count() == 0)
        st2, r2 = http_json(base, "POST", "/api/intake/validate", {"intake": p})
        rec("SE32d", "HTTP 부분 저장 실패: 503 STORAGE_WRITE_FAILED·status FAILED_ROLLED_BACK·idempotencyState ROLLED_BACK·retryable=true·원장 0건 → 같은 키 재시도 201 정상 기록(4건)",
            ok_http and st2 == 201 and r2.get("ok") is True and r2.get("dedupe") is False and lg.count() == 4,
            "%s %s / retry %s %s count=%s" % (st, r.get("status"), st2, r2.get("dedupe"), lg.count()))
    finally:
        srv.shutdown(); srv.server_close()
        shutil.rmtree(d, ignore_errors=True)


def test_rev3_time_manipulation():
    # ---- SE33a 기록 시각 조작: now_requested / clientTimestamp 무시 ----
    lg, d = new_ledger()
    try:
        ev = mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED",
                      clientTimestamp={"utc": "1999-01-01T00:00:00Z", "kst": "1999-01-01T09:00:00+09:00"},
                      serverTimestamp={"utc": "1999-01-01T00:00:00Z", "kst": "1999-01-01T09:00:00+09:00", "source": "CLIENT"})
        r1 = lg.append_event(ev, now_requested="1999-01-01T00:00:00Z")
        p = mk_intake(idem="idem_time_spoof_0001")
        res = lg.record_intake(p, now_requested="2099-12-31T00:00:00Z")
        ad_ev = next(r for r in lg.records() if r.get("documentType") == "PRIVACY_CONSENT_AD_RECEIPT")
        w, _dup = lg.withdraw({"priorEventId": ad_ev["eventId"], "now": "1999-01-01T00:00:00Z"})
        ok = (r1["serverTimestamp"]["utc"] == "2026-12-31T06:00:00Z" and r1["serverTimestamp"]["source"] == "SERVER"
              and r1["clientTimestamp"]["utc"] == "1999-01-01T00:00:00Z"
              and all(r["serverTimestamp"]["utc"] == "2026-12-31T06:00:00Z" for r in lg.records() if r.get("intakeId") == res["intakeId"])
              and w["serverTimestamp"]["utc"] == "2026-12-31T06:00:00Z" and w["recordedAt"] == "2026-12-31T15:00:00+09:00")
        rec("SE33a", "기록 시각 조작 차단: now_requested/body.now 1999·2099·clientTimestamp 1999·client serverTimestamp 주입해도 serverTimestamp/recordedAt 는 서버 시각(2026-12-31T06:00:00Z=15:00 KST) 고정·클라이언트 시각은 참고용만",
            ok, json.dumps({"r1": r1["serverTimestamp"], "w": w["serverTimestamp"]}, ensure_ascii=False)[:250])
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---- SE33b 테스트 시간 주입 제한: allow_test_now 기본 False + 명시적 테스트 환경 플래그 ----
    d2 = tempfile.mkdtemp(prefix="bpick_time_flag_")
    d3 = tempfile.mkdtemp(prefix="bpick_time_test_")
    try:
        default_lg = S.ConsentLedger(Path(d2) / "default.jsonl", REG)
        lg_flag = S.ConsentLedger(Path(d2) / "flag_only.jsonl", REG, now_fn=lambda: NOW, allow_test_now=True)
        r2 = lg_flag.append_event(mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED"), now_requested="1999-01-01T00:00:00Z")
        lg_test = S.ConsentLedger(Path(d3) / "l.jsonl", REG, now_fn=lambda: NOW, allow_test_now=True, test_env=True)
        r3 = lg_test.append_event(mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED"), now_requested="1999-01-01T00:00:00Z")
        rec("SE33b", "테스트 시각 주입 제한: allow_test_now 기본값 False·allow_test_now 만으로는 무시(서버 시각 고정)·allow_test_now+test_env 둘 다 명시한 격리 테스트 인스턴스에서만 요청 시각 허용",
            default_lg.allow_test_now is False and lg_flag.allow_test_now is False and lg_test.allow_test_now is True
            and r2["serverTimestamp"]["utc"] == "2026-12-31T06:00:00Z" and r3["serverTimestamp"]["utc"] == "1999-01-01T00:00:00Z",
            "default=%s flag_only=%s both=%s r2=%s r3=%s" % (default_lg.allow_test_now, lg_flag.allow_test_now, lg_test.allow_test_now,
                                                              r2["serverTimestamp"]["utc"], r3["serverTimestamp"]["utc"]))
    finally:
        shutil.rmtree(d2, ignore_errors=True)
        shutil.rmtree(d3, ignore_errors=True)

    # ---- SE33c 조용시간 판정은 서버 시각 기준 — body.now 로 우회/강제 불가 ----
    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}  # 15:00 KST (발송 가능 시간)
    d4 = tempfile.mkdtemp(prefix="bpick_ledger_clock_")
    lg4 = S.ConsentLedger(Path(d4) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
    srv = S.make_server(lg4, port=0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % port
    try:
        p = mk_intake_full("idem_gate_clock_0001", phone="01000000123")
        st, r = http_json(base, "POST", "/api/intake/validate", {"intake": p, "now": "2024-01-01T00:00:00Z"})
        subject = r.get("subjectRef")
        rec_t_ok = r.get("serverTimestamp", {}).get("utc") == "2026-12-31T06:00:00Z"
        st, g1 = http_json(base, "POST", "/api/gate/ad", {"record": ad_claim(subject), "now": "2026-12-31T23:30:00+09:00"})
        clock["t"] = datetime(2026, 12, 31, 23, 30, 0, tzinfo=KST)  # 서버 시각 23:30 KST (조용시간)
        st2, g2 = http_json(base, "POST", "/api/gate/ad", {"record": ad_claim(subject), "now": "2026-12-31T14:00:00+09:00"})
        rec("SE33c", "조용시간 판정은 서버 시각 기준: 서버 15:00 KST+클라 body.now 23:30 KST → OK(조작 무시), 서버 23:30 KST+클라 body.now 14:00 KST → QUIET_HOURS 차단(우회 불가)",
            rec_t_ok and st == 200 and g1.get("allowed") is True and st2 == 200
            and g2.get("allowed") is False and g2.get("code") == "QUIET_HOURS",
            "intake_ts=%s g1=%s g2=%s" % (r.get("serverTimestamp"), g1.get("code"), g2.get("code")))
    finally:
        srv.shutdown(); srv.server_close()
        shutil.rmtree(d4, ignore_errors=True)

    # ---- SE33d 동의 만료 판정은 원장 서버 기록 시각 기준 ----
    clock2 = {"t": datetime(2024, 12, 1, 15, 0, 0, tzinfo=KST)}  # 2024-12-01 15:00 KST 동의 기록
    d5 = tempfile.mkdtemp(prefix="bpick_ledger_expiry_")
    lg5 = S.ConsentLedger(Path(d5) / "consent_events.jsonl", PERM, now_fn=lambda: clock2["t"])
    try:
        res5 = lg5.record_intake(mk_intake_full("idem_exp_0001", phone="01000000456"))
        clock2["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)  # 2년 경과 서버 시각
        g_exp = S.can_send_ads_with_ledger(
            lg5, ad_claim(res5["subjectRef"], grantedAt="2026-12-30T10:00:00+09:00"), clock2["t"], PERM)
        rec("SE33d", "동의 만료도 서버 원장 기록 시각 기준: 2024-12-01 서버 기록 동의 → 2026-12-31 평가 시 클라 grantedAt 2026-12-30·now 2025-01-01 주장해도 CONSENT_EXPIRED 차단",
            g_exp.get("allowed") is False and g_exp.get("code") == "CONSENT_EXPIRED" and g_exp.get("source") == "SERVER_LEDGER",
            json.dumps(g_exp, ensure_ascii=False)[:250])
    finally:
        shutil.rmtree(d5, ignore_errors=True)


def test_rev3_ledger_gates_and_withdrawal():
    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}
    d = tempfile.mkdtemp(prefix="bpick_ledger_withdraw_")
    lg = S.ConsentLedger(Path(d) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
    try:
        p = mk_intake_full("idem_wd_0001", phone="01000000789")
        res = lg.record_intake(p)
        subject = res["subjectRef"]
        ev_by_type = {}
        for r in lg.records():
            ev_by_type[r["documentType"]] = r
        now = clock["t"]

        # (a) 원장에 동의 존재 → 클라 주장 GRANTED 를 원장 상태로 대조해 허용
        g_ok = S.can_send_ads_with_ledger(lg, ad_claim(subject), now, PERM)
        m_ok = S.can_send_marketing_message_with_ledger(lg, marketing_claim(subject), now, PERM)
        c_ok = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(subject, "RENTAL>TELECOM"), now, PERM)
        rec("SE34a", "원장 기반 게이트(동의 존재): gateAd·gateMarketingMessage·gateCrossShare 모두 원장 최신 GRANTED·증빙·버전을 원장 값으로 덮어 대조해 허용(source=SERVER_LEDGER·클라 증빙/intakeId 주장 무시)",
            g_ok.get("allowed") is True and m_ok.get("allowed") is True and c_ok.get("allowed") is True
            and g_ok.get("source") == "SERVER_LEDGER" and g_ok.get("ledgerConsentState") == "GRANTED"
            and m_ok.get("source") == "SERVER_LEDGER" and c_ok.get("source") == "SERVER_LEDGER",
            "%s/%s/%s" % (g_ok.get("code"), m_ok.get("code"), c_ok.get("code")))

        # (b) 원장에 이력 없음 + 클라 동의 값 true → 무조건 차단
        ghost = subject_for("01099999999")
        g_none = S.can_send_ads_with_ledger(lg, ad_claim(ghost), now, PERM)
        m_none = S.can_send_marketing_message_with_ledger(lg, marketing_claim(ghost), now, PERM)
        c_none = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(ghost, "RENTAL>TELECOM"), now, PERM)
        rec("SE34b", "원장 미동의(이력 없음)+클라 동의 값 true: gateAd LEDGER_CONSENT_MISSING·gateMarketingMessage MARKETING_CONSENT_MISSING·gateCrossShare NO_CROSS_SHARE_CONSENT — 모두 차단",
            g_none.get("code") == "LEDGER_CONSENT_MISSING" and m_none.get("code") == "MARKETING_CONSENT_MISSING"
            and c_none.get("code") == "NO_CROSS_SHARE_CONSENT" and not g_none.get("allowed") and not m_none.get("allowed") and not c_none.get("allowed"),
            "%s/%s/%s" % (g_none.get("code"), m_none.get("code"), c_none.get("code")))

        # (c) 원장 DENIED 이력 + 클라 GRANTED 주장 → 차단
        res_deny = lg.record_intake(mk_intake_full("idem_wd_0002", phone="01000000790", ad="DENIED", marketing="DENIED", cross="DENIED"))
        g_deny = S.can_send_ads_with_ledger(lg, ad_claim(res_deny["subjectRef"]), now, PERM)
        rec("SE34c", "원장 DENIED(거부 이력)+클라 GRANTED/marketingOptIn=true 주장 → NO_CONSENT 차단(클라이언트 플래그 무시)",
            g_deny.get("allowed") is False and g_deny.get("code") == "NO_CONSENT" and g_deny.get("ledgerConsentState") == "DENIED",
            json.dumps(g_deny, ensure_ascii=False)[:200])

        # (d) 철회 후 발송 시도: 광고 수신 동의 철회 → 클라 marketingOptIn=true 여전히 → 차단
        lg.withdraw({"priorEventId": ev_by_type["PRIVACY_CONSENT_AD_RECEIPT"]["eventId"], "evidenceRef": "WITHDRAW_REQUEST"})
        g_wd = S.can_send_ads_with_ledger(lg, ad_claim(subject), now, PERM)
        m_wd = S.can_send_marketing_message_with_ledger(lg, marketing_claim(subject), now, PERM)
        rec("SE34d", "철회 후 발송 시도: 광고 수신 동의 원장 철회 이벤트 기록 후 클라 marketingOptIn=true/decision=GRANTED 요청 → gateAd WITHDRAWN·gateMarketingMessage AD_RECEIPT_WITHDRAWN 무조건 차단",
            g_wd.get("allowed") is False and g_wd.get("code") == "WITHDRAWN" and g_wd.get("ledgerConsentState") == "WITHDRAWN"
            and m_wd.get("allowed") is False and m_wd.get("code") == "AD_RECEIPT_WITHDRAWN",
            "%s/%s" % (g_wd.get("code"), m_wd.get("code")))

        # (e) 마케팅 동의·교차마케팅 동의 철회 → 각각 차단
        lg.withdraw({"priorEventId": ev_by_type["PRIVACY_CONSENT_MARKETING"]["eventId"]})
        m_wd2 = S.can_send_marketing_message_with_ledger(lg, marketing_claim(subject), now, PERM)
        lg.withdraw({"priorEventId": ev_by_type["PRIVACY_CONSENT_CROSS_SHARE"]["eventId"]})
        c_wd = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(subject, "RENTAL>TELECOM"), now, PERM)
        rec("SE34e", "마케팅·교차마케팅 동의 철회 후 클라 GRANTED 요청 → MARKETING_WITHDRAWN·WITHDRAWN 차단",
            m_wd2.get("code") == "MARKETING_WITHDRAWN" and c_wd.get("code") == "WITHDRAWN"
            and not m_wd2.get("allowed") and not c_wd.get("allowed"), "%s/%s" % (m_wd2.get("code"), c_wd.get("code")))

        # (f) HTTP: /api/consent-state + 원장 기반 /api/gate/ad
        srv = S.make_server(lg, port=0)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        base = "http://127.0.0.1:%d" % port
        try:
            st, stt = http_json(base, "GET", "/api/consent-state?subjectRef=" + subject)
            states = stt.get("states", {})
            st2, hr = http_json(base, "POST", "/api/gate/ad", {"record": ad_claim(subject), "now": "2026-12-31T14:00:00+09:00"})
            rec("SE34f", "HTTP 원장 기반 게이트: GET /api/consent-state 원장 최신 상태 WITHDRAWN 조회·POST /api/gate/ad 클라 GRANTED 주장해도 200 allowed=false code WITHDRAWN",
                st == 200 and states.get("PRIVACY_CONSENT_AD_RECEIPT", {}).get("state") == "WITHDRAWN"
                and states.get("PRIVACY_CONSENT_MARKETING", {}).get("state") == "WITHDRAWN"
                and states.get("PRIVACY_CONSENT_CROSS_SHARE", {}).get("state") == "WITHDRAWN"
                and st2 == 200 and hr.get("allowed") is False and hr.get("code") == "WITHDRAWN"
                and hr.get("source") == "SERVER_LEDGER",
                "%s %s" % (stt.get("states"), hr.get("code")))
        finally:
            srv.shutdown(); srv.server_close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_rev3_mobile_rental_combo():
    combos = {c["id"]: c for c in REG["combinations"]}
    c = combos.get("MOBILE>RENTAL")
    rec("SE35a", "MOBILE>RENTAL 조합 레지스트리 반영(총 6조합): THIRD_PARTY_PROVISION·TELECOM(MOBILE)→RENTAL(COWAY_RENTAL)·approved=false·목적/항목/보유기간 포함",
        len(combos) == 6 and c is not None and c["transferType"] == "THIRD_PARTY_PROVISION"
        and c["fromBusinessId"] == "TELECOM" and c["toBusinessId"] == "RENTAL" and c["fromProduct"] == "MOBILE"
        and c["toProduct"] == "COWAY_RENTAL" and c["approved"] is False and c["purposeCode"] == "CROSS_MKT_MOBILE_TO_RENTAL"
        and c["items"] and c["retention"], json.dumps(c, ensure_ascii=False)[:250])
    now_day = datetime(2026, 12, 31, 14, 0, 0, tzinfo=KST)
    g_def = S.can_cross_share("MOBILE>RENTAL", cs_record("MOBILE>RENTAL"), now_day, REG)
    g_perm = S.can_cross_share("MOBILE>RENTAL", cs_record("MOBILE>RENTAL"), now_day, PERM)
    g_wd = S.can_cross_share("MOBILE>RENTAL", cs_record("MOBILE>RENTAL", withdrawnAt="2026-12-30T12:00:00+09:00"), now_day, PERM)
    rec("SE35b", "MOBILE>RENTAL 미승인 상품 차단: 기본 설정·permissive 모두 SOURCE_PRODUCT_BLOCKED(휴대폰 판매·접수 차단 유지)·철회 시 WITHDRAWN",
        g_def["code"] == "SOURCE_PRODUCT_BLOCKED" and g_perm["code"] == "SOURCE_PRODUCT_BLOCKED" and g_wd["code"] == "WITHDRAWN",
        "%s/%s/%s" % (g_def["code"], g_perm["code"], g_wd["code"]))

    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}
    d = tempfile.mkdtemp(prefix="bpick_ledger_m2r_")
    lg = S.ConsentLedger(Path(d) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
    try:
        p = mk_intake_full("idem_m2r_0001", phone="01000000111", page_id="landing-internet", business_id="TELECOM",
                           interest="인터넷·TV", ad_products=("TELECOM_INTERNET",), recipient="RENTAL")
        res = lg.record_intake(p)
        subject = res["subjectRef"]
        now = clock["t"]
        c_t2r = S.can_cross_share_with_ledger(lg, "TELECOM>RENTAL", cs_claim(subject, "TELECOM>RENTAL"), now, PERM)
        c_m2r = S.can_cross_share_with_ledger(lg, "MOBILE>RENTAL", cs_claim(subject, "MOBILE>RENTAL"), now, PERM)
        rec("SE35c", "원장 기반 MOBILE>RENTAL: 통신 상담 고객의 교차 동의(recipient RENTAL)가 원장에 있어도 휴대폰 상품 차단으로 SOURCE_PRODUCT_BLOCKED·같은 원장으로 TELECOM>RENTAL 은 permissive 허용",
            c_t2r.get("allowed") is True and c_m2r.get("allowed") is False and c_m2r.get("code") == "SOURCE_PRODUCT_BLOCKED",
            "%s/%s" % (c_t2r.get("code"), c_m2r.get("code")))
    finally:
        shutil.rmtree(d, ignore_errors=True)


# =====================================================================
#  V1.2 최종 안정화 — 최종 보완 3건 (SE36~SE38)
# =====================================================================
def _event_of(payload, doc_type):
    for e in payload.get("consentEvents") or []:
        if e.get("documentType") == doc_type:
            return e
    return None


def test_final_revision_scope_validation():
    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}
    d = tempfile.mkdtemp(prefix="bpick_scope_")
    lg = S.ConsentLedger(Path(d) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
    try:
        res = lg.record_intake(mk_intake_full("idem_scope_0001", phone="01000002001"))
        sub = res["subjectRef"]
        now = clock["t"]
        ok_ad = S.can_send_ads_with_ledger(lg, ad_claim(sub), now, PERM)
        ok_mk = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub), now, PERM)
        ok_cs = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(sub, "RENTAL>TELECOM"), now, PERM)
        rec("SE36a", "원장 범위 일치 기준선: 원장 기록 상품(COWAY_RENTAL)·채널(SMS)·사업자(RENTAL)에 맞는 요청은 gateAd·gateMarketingMessage·gateCrossShare 허용",
            ok_ad.get("allowed") is True and ok_mk.get("allowed") is True and ok_cs.get("allowed") is True,
            "%s/%s/%s" % (ok_ad.get("code"), ok_mk.get("code"), ok_cs.get("code")))

        # 상품 범위 이탈: TELECOM 사업자 원장이지만 기록된 동의 상품은 COWAY_RENTAL → 요청 TELECOM_INTERNET
        d2 = tempfile.mkdtemp(prefix="bpick_scope_prod_")
        lg2 = S.ConsentLedger(Path(d2) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
        d3 = tempfile.mkdtemp(prefix="bpick_scope_none_")
        lg3 = S.ConsentLedger(Path(d3) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
        try:
            p_prod = mk_intake_full("idem_scope_prod", phone="01000002002", page_id="landing-internet",
                                    business_id="TELECOM", interest="인터넷·TV", ad_products=("COWAY_RENTAL",), recipient="RENTAL")
            sub_p = lg2.record_intake(p_prod)["subjectRef"]
            g_prod = S.can_send_ads_with_ledger(lg2, ad_claim(sub_p, businessId="TELECOM", senderBusinessId="TELECOM",
                                                              product="TELECOM_INTERNET"), now, PERM)
            rec("SE36b", "원장 기준 상품 범위 검증: 원장 동의 상품 범위(COWAY_RENTAL) 밖 요청 상품(TELECOM_INTERNET) → PRODUCT_SCOPE_MISMATCH 차단(source=SERVER_LEDGER)",
                g_prod.get("allowed") is False and g_prod.get("code") == "PRODUCT_SCOPE_MISMATCH" and g_prod.get("source") == "SERVER_LEDGER",
                json.dumps(g_prod, ensure_ascii=False)[:220])

            p_none = mk_intake_full("idem_scope_none", phone="01000002003")
            _event_of(p_none, "PRIVACY_CONSENT_AD_RECEIPT").pop("products", None)
            sub_n = lg3.record_intake(p_none)["subjectRef"]
            g_none = S.can_send_ads_with_ledger(lg3, ad_claim(sub_n), now, PERM)
            g_m_none = S.can_send_marketing_message_with_ledger(lg3, marketing_claim(sub_n), now, PERM)
            rec("SE36c", "원장에 상품 범위 자체가 없음 → 클라이언트 상품 목록·마케팅 요청 주장과 무관하게 gateAd·gateMarketingMessage 모두 PRODUCT_SCOPE_MISMATCH 차단",
                g_none.get("code") == "PRODUCT_SCOPE_MISMATCH" and g_m_none.get("code") == "PRODUCT_SCOPE_MISMATCH",
                "%s/%s" % (g_none.get("code"), g_m_none.get("code")))
        finally:
            shutil.rmtree(d2, ignore_errors=True)
            shutil.rmtree(d3, ignore_errors=True)

        # 채널 범위 이탈 / 채널 범위 없음
        d4 = tempfile.mkdtemp(prefix="bpick_scope_chan_")
        lg4 = S.ConsentLedger(Path(d4) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
        try:
            p_ch = mk_intake_full("idem_scope_chan", phone="01000002004", ad_channels=("KAKAO",))
            sub_c = lg4.record_intake(p_ch)["subjectRef"]
            g_ch = S.can_send_ads_with_ledger(lg4, ad_claim(sub_c, channels=["SMS", "KAKAO"], channel="SMS"), now, PERM)
            g_ch_m = S.can_send_marketing_message_with_ledger(lg4, marketing_claim(sub_c), now, PERM)
            p_nc = mk_intake_full("idem_scope_nochan", phone="01000002005")
            _event_of(p_nc, "PRIVACY_CONSENT_AD_RECEIPT").pop("channels", None)
            sub_nc = lg4.record_intake(p_nc)["subjectRef"]
            g_nc = S.can_send_ads_with_ledger(lg4, ad_claim(sub_nc), now, PERM)
            rec("SE36d", "원장 기준 채널 범위 검증: 원장 채널(KAKAO) 밖 요청 SMS(클라 목록 확장 주장) → CHANNEL_SCOPE_MISMATCH·원장에 채널 범위 없음 → CHANNEL_SCOPE_MISMATCH",
                g_ch.get("code") == "CHANNEL_SCOPE_MISMATCH" and g_ch_m.get("code") == "CHANNEL_SCOPE_MISMATCH"
                and g_nc.get("code") == "CHANNEL_SCOPE_MISMATCH",
                "%s/%s/%s" % (g_ch.get("code"), g_ch_m.get("code"), g_nc.get("code")))
        finally:
            shutil.rmtree(d4, ignore_errors=True)

        # 사업자 범위 이탈(businessId·senderBusinessId·교차 수령 사업자) + 원장 사업자 범위 없음
        g_biz = S.can_send_ads_with_ledger(lg, ad_claim(sub, businessId="TELECOM", senderBusinessId="TELECOM", product="TELECOM_INTERNET"), now, PERM)
        g_sender = S.can_send_ads_with_ledger(lg, ad_claim(sub, senderBusinessId="TELECOM"), now, PERM)
        g_m_biz = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub, businessId="TELECOM", senderBusinessId="TELECOM", product="TELECOM_INTERNET"), now, PERM)
        g_cs_biz = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(sub, "RENTAL>TELECOM", businessId="TELECOM"), now, PERM)
        g_cs_rcpt = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(sub, "RENTAL>TELECOM", recipientId="RENTAL"), now, PERM)
        lg.append_event(mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED", businessId=None), subject_ref="sub_nobiz_scope", intake_id="IN-20261231-000001")
        lg.append_event(mk_event("PRIVACY_CONSENT_AD_RECEIPT", "GRANTED", businessId=None, products=["COWAY_RENTAL"], channels=["SMS"]),
                        subject_ref="sub_nobiz_scope", intake_id="IN-20261231-000001")
        g_nobiz = S.can_send_ads_with_ledger(lg, ad_claim("sub_nobiz_scope"), now, PERM)
        codes = {"ad_biz": g_biz.get("code"), "ad_sender": g_sender.get("code"), "mk_biz": g_m_biz.get("code"),
                 "cs_biz": g_cs_biz.get("code"), "cs_rcpt": g_cs_rcpt.get("code"), "nobiz": g_nobiz.get("code")}
        rec("SE36e", "원장 기준 사업자 범위 검증: businessId·senderBusinessId·교차 수령 사업자 불일치 및 원장 사업자 범위 없음 → 모두 BUSINESS_SCOPE_MISMATCH(6케이스)",
            all(v == "BUSINESS_SCOPE_MISMATCH" for v in codes.values()) and all(
                x.get("allowed") is False for x in (g_biz, g_sender, g_m_biz, g_cs_biz, g_cs_rcpt, g_nobiz)),
            json.dumps(codes, ensure_ascii=False))

        # 교차마케팅 원장에 상품 범위가 기록된 경우: 범위 안 허용 · 범위 밖 PRODUCT_SCOPE_MISMATCH
        d6 = tempfile.mkdtemp(prefix="bpick_scope_cs_")
        lg6 = S.ConsentLedger(Path(d6) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
        try:
            p_cs = mk_intake_full("idem_scope_cs", phone="01000002006")
            _event_of(p_cs, "PRIVACY_CONSENT_CROSS_SHARE")["products"] = ["COWAY_RENTAL"]
            sub6 = lg6.record_intake(p_cs)["subjectRef"]
            cs_ok = S.can_cross_share_with_ledger(lg6, "RENTAL>TELECOM", cs_claim(sub6, "RENTAL>TELECOM"), now, PERM)
            cs_bad = S.can_cross_share_with_ledger(lg6, "RENTAL>TELECOM", cs_claim(sub6, "RENTAL>TELECOM", product="TELECOM_INTERNET"), now, PERM)
            rec("SE36f", "교차마케팅 원장 상품 범위: 원장 상품 범위(COWAY_RENTAL) 안 요청은 허용·범위 밖 요청 상품(TELECOM_INTERNET)은 PRODUCT_SCOPE_MISMATCH",
                cs_ok.get("allowed") is True and cs_bad.get("code") == "PRODUCT_SCOPE_MISMATCH",
                "%s/%s" % (cs_ok.get("code"), cs_bad.get("code")))
        finally:
            shutil.rmtree(d6, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # GS 후보 동일 로직(범위 게이트·scope 컬럼) 정적/동작 확인
    import quickjs as _qjs
    gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    ctx = _qjs.Context()
    ctx.eval(gs)
    ctx.eval("var R1=ceScopeGateResult_({allowed:false,code:'PRODUCT_CONSENT_LIST_MISSING'},{businessId:'RENTAL',senderBusinessId:'RENTAL',product:'COWAY_RENTAL',channel:'SMS'},[{businessId:'RENTAL',products:[],channels:['SMS']}],true).code;"
             "var R2=ceScopeGateResult_({allowed:false,code:'CHANNEL_CONSENT_LIST_MISSING'},{businessId:'RENTAL',senderBusinessId:'RENTAL',product:'COWAY_RENTAL',channel:'SMS'},[{businessId:'RENTAL',products:['COWAY_RENTAL'],channels:[]}],true).code;"
             "var R3=ceScopeGateResult_({allowed:true,code:'OK'},{businessId:'TELECOM',senderBusinessId:'TELECOM',product:'TELECOM_INTERNET',channel:'SMS'},[{businessId:'RENTAL',products:['COWAY_RENTAL'],channels:['SMS']}],true).code;"
             "var C1=CE_COLUMNS.indexOf('scopeProducts')>=0 && CE_COLUMNS.indexOf('scopeChannels')>=0 && CE_COLUMNS.length===32;")
    gs_ok = (ctx.eval("R1") == "PRODUCT_SCOPE_MISMATCH" and ctx.eval("R2") == "CHANNEL_SCOPE_MISMATCH"
             and ctx.eval("R3") == "BUSINESS_SCOPE_MISMATCH" and ctx.eval("C1") is True
             and all(x in gs for x in ("ceScopeGateResult_", "ceCrossScopeGate_", "scopeProducts", "scopeChannels", "ceLedgerBusinessScopeOk_")))
    rec("SE36g", "ConsentEvents.gs 동일 반영: CE_COLUMNS 32열(scopeProducts·scopeChannels 추가)·ceScopeGateResult_/ceCrossScopeGate_ 동작(PRODUCT·CHANNEL·BUSINESS_SCOPE_MISMATCH)·원장 범위 정본 검증",
        gs_ok, "R1=%s R2=%s R3=%s C1=%s" % (ctx.eval("R1"), ctx.eval("R2"), ctx.eval("R3"), ctx.eval("C1")))


def test_final_revision_marketing_message_expiry():
    now_day = datetime(2026, 12, 31, 14, 0, 0, tzinfo=KST)
    r1 = ad_request(); r1["marketingConsent"]["grantedAt"] = "2024-12-01T10:00:00+09:00"
    b1 = S.can_send_marketing_message(r1, now_day, PERM)
    r2 = ad_request(); r2["adReceiptConsent"]["grantedAt"] = "2024-12-01T10:00:00+09:00"
    b2 = S.can_send_marketing_message(r2, now_day, PERM)
    rec("SE37a", "can_send_marketing_message 2년 만료: 마케팅 동의 2년 경과 → CONSENT_EXPIRED · 광고 수신동의 2년 경과 → CONSENT_EXPIRED",
        b1.get("code") == "CONSENT_EXPIRED" and b2.get("code") == "CONSENT_EXPIRED", "%s/%s" % (b1.get("code"), b2.get("code")))

    clock = {"t": datetime(2024, 12, 1, 15, 0, 0, tzinfo=KST)}
    d = tempfile.mkdtemp(prefix="bpick_mkexp_")
    lg = S.ConsentLedger(Path(d) / "consent_events.jsonl", PERM, now_fn=lambda: clock["t"])
    try:
        sub = lg.record_intake(mk_intake_full("idem_mkexp_0001", phone="01000002010"))["subjectRef"]
        clock["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)
        g = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub), clock["t"], PERM)
        rec("SE37b", "원장 기반 can_send_marketing_message_with_ledger: 2024-12-01 서버 기록 동의 → 2026-12-31 평가 시 클라 grantedAt 2026-12-30 주장해도 CONSENT_EXPIRED 차단(source=SERVER_LEDGER)",
            g.get("allowed") is False and g.get("code") == "CONSENT_EXPIRED" and g.get("source") == "SERVER_LEDGER",
            json.dumps(g, ensure_ascii=False)[:220])

        clock["t"] = datetime(2026, 12, 1, 14, 59, 59, tzinfo=KST)
        g_ok = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub), clock["t"], PERM)
        clock["t"] = datetime(2026, 12, 1, 15, 0, 0, tzinfo=KST)
        g_exp = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub), clock["t"], PERM)
        rec("SE37c", "원장 기반 통합 광고 발송 2년 경계: 2024-12-01 15:00 서버 기록 → 2026-12-01 14:59:59 허용·15:00:00 CONSENT_EXPIRED",
            g_ok.get("allowed") is True and g_exp.get("code") == "CONSENT_EXPIRED",
            "%s/%s" % (g_ok.get("code"), g_exp.get("code")))

        # 광고 수신동의만 2년 경과(마케팅 동의는 최신) → CONSENT_EXPIRED
        d2 = tempfile.mkdtemp(prefix="bpick_mkexp_ad_")
        clock2 = {"t": datetime(2024, 12, 1, 15, 0, 0, tzinfo=KST)}
        lg2 = S.ConsentLedger(Path(d2) / "consent_events.jsonl", PERM, now_fn=lambda: clock2["t"])
        try:
            lg2.append_event(mk_event("PRIVACY_CONSENT_INTAKE", "GRANTED"), subject_ref="sub_mkexp_ad", intake_id="IN-20261231-000002")
            lg2.append_event(mk_event("PRIVACY_CONSENT_AD_RECEIPT", "GRANTED", products=["COWAY_RENTAL"], channels=["SMS"]),
                             subject_ref="sub_mkexp_ad", intake_id="IN-20261231-000002")
            clock2["t"] = datetime(2026, 12, 30, 15, 0, 0, tzinfo=KST)
            lg2.append_event(mk_event("PRIVACY_CONSENT_MARKETING", "GRANTED"), subject_ref="sub_mkexp_ad", intake_id="IN-20261231-000002")
            clock2["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)
            g_ad_exp = S.can_send_marketing_message_with_ledger(lg2, marketing_claim("sub_mkexp_ad"), clock2["t"], PERM)
            rec("SE37d", "원장 기반 통합 광고 발송: 마케팅 동의는 2026-12-30 최신이나 광고 수신동의가 2024-12-01 기록(2년 경과) → CONSENT_EXPIRED 차단",
                g_ad_exp.get("allowed") is False and g_ad_exp.get("code") == "CONSENT_EXPIRED",
                json.dumps(g_ad_exp, ensure_ascii=False)[:200])
        finally:
            shutil.rmtree(d2, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # GS 후보 ceCanSendMarketingMessage_ 동일 동작(quickjs 실행)
    import quickjs as _qjs
    gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    ctx = _qjs.Context()
    ctx.eval(gs)
    ctx.eval("""
    CE_RULES.approvalStatus='APPROVED'; CE_RULES.metaApprovalStatus='APPROVED';
    CE_RULES.marketing.adSendEnabled=true; CE_RULES.marketing.crossShareEnabled=true; CE_RULES.marketing.crossProductEnabled=true;
    CE_RULES.marketing.approvedCombinations=CE_RULES.combinations.map(function(c){return c.id;});
    ['SMS','KAKAO'].forEach(function(k){ CE_RULES.marketing.channels[k].enabled=true; CE_RULES.marketing.channels[k].senderApproved=true; CE_RULES.marketing.channels[k].freeOptOut='080-000-0000'; });
    CE_RULES.combinations.forEach(function(c){c.approved=true;});
    var _mk={documentType:'PRIVACY_CONSENT_MARKETING',decision:'GRANTED',grantedAt:'2026-12-30T10:00:00+09:00',withdrawnAt:null,consentVersion:'V1.2',documentVersion:'V1.2',documentTextHash:'f86bd07e',evidenceRef:'landing-integrated',intakeId:'IN-1',requiredPrivacyGranted:true};
    var _ad={documentType:'PRIVACY_CONSENT_AD_RECEIPT',decision:'GRANTED',grantedAt:'2026-12-30T10:00:00+09:00',withdrawnAt:null,consentVersion:'V1.2',documentVersion:'V1.2',documentTextHash:'3e6ece46',evidenceRef:'landing-integrated',intakeId:'IN-1',requiredPrivacyGranted:true,products:['COWAY_RENTAL'],channels:['SMS']};
    var _req={businessId:'RENTAL',senderBusinessId:'RENTAL',product:'COWAY_RENTAL',channel:'SMS',marketingConsent:_mk,adReceiptConsent:_ad,isSubcontractedData:false,existingCustomer:false,proofVerified:true};
    var _NOW=new Date('2026-12-31T06:00:00Z');
    var GS_MK_OK=ceCanSendMarketingMessage_(_req,_NOW).code;
    _mk.grantedAt='2024-12-01T10:00:00+09:00';
    var GS_MK_EXP=ceCanSendMarketingMessage_(_req,_NOW).code;
    _mk.grantedAt='2026-12-30T10:00:00+09:00'; _ad.grantedAt='2024-12-01T10:00:00+09:00';
    var GS_AD_EXP=ceCanSendMarketingMessage_(_req,_NOW).code;
    """)
    gs_exp_ok = (ctx.eval("GS_MK_OK") == "OK" and ctx.eval("GS_MK_EXP") == "CONSENT_EXPIRED"
                 and ctx.eval("GS_AD_EXP") == "CONSENT_EXPIRED" and "마케팅 동의 최대 2년 만료" in gs and "광고 수신 동의 최대 2년 만료" in gs)
    rec("SE37e", "ConsentEvents.gs ceCanSendMarketingMessage_ 동일 반영(quickjs 실행): 마케팅 동의 2년 경과 CONSENT_EXPIRED·광고 수신동의 2년 경과 CONSENT_EXPIRED·정상 OK",
        gs_exp_ok, "%s/%s/%s" % (ctx.eval("GS_MK_OK"), ctx.eval("GS_MK_EXP"), ctx.eval("GS_AD_EXP")))


def test_final_revision_manual_review_lock():
    lg, d = new_ledger()
    try:
        sub = lg.record_intake(mk_intake_full("idem_lock_base", phone="01000002020"))["subjectRef"]
        p = mk_intake(idem="idem_lock_0001")
        lg.fail_write_at = 3
        lg.fail_rollback = True
        caught = None
        try:
            lg.record_intake(p)
        except S.StorageError as e:
            caught = e
        ok1 = (caught is not None and caught.code == "STORAGE_WRITE_FAILED" and caught.status == "ROLLBACK_FAILED"
               and caught.extra.get("idempotencyState") == "MANUAL_REVIEW_LOCKED"
               and caught.extra.get("retryable") is False and caught.extra.get("manualReviewRequired") is True
               and caught.extra.get("locked") is True and bool(caught.extra.get("warning"))
               and lg.intake_states.get("idem_lock_0001") == "MANUAL_REVIEW_LOCKED"
               and lg.is_manual_review_locked("idem_lock_0001") and os.path.exists(lg._locks_path))
        rec("SE38a", "저장 실패 + 롤백 실패(ROLLBACK_FAILED): STORAGE_WRITE_FAILED·status ROLLBACK_FAILED·idempotencyState MANUAL_REVIEW_LOCKED·retryable=false·manualReviewRequired=true·경고 반환·idempotencyKey 영속 잠금",
            ok1, "%s extra=%s" % (caught and (caught.code, caught.status), json.dumps(caught.extra if caught else {}, ensure_ascii=False)[:240]))

        lg._load()  # 롤백 실패로 남은 부분 행까지 포함한 현재 디스크 원장 상태
        count_before = lg.count()
        retry_err = None
        try:
            lg.record_intake(p)
        except S.LedgerError as e:
            retry_err = e
        rec("SE38b", "잠긴 idempotencyKey 재시도: 자동 재시도 없이 즉시 MANUAL_REVIEW_LOCKED(503) 차단·retryable=false·manualReviewRequired=true·warning 반환·추가 저장 0건",
            retry_err is not None and retry_err.code == "MANUAL_REVIEW_LOCKED" and retry_err.status == 503
            and retry_err.extra.get("retryable") is False and retry_err.extra.get("manualReviewRequired") is True
            and bool(retry_err.extra.get("warning")) and lg.count() == count_before,
            "%s status=%s before=%s after=%s" % (retry_err and retry_err.code, retry_err and retry_err.status, count_before, lg.count()))

        g_ad = S.can_send_ads_with_ledger(lg, ad_claim(sub, idempotencyKey="idem_lock_0001"), datetime(2026, 12, 31, 15, 0, tzinfo=KST), PERM)
        g_mk = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub, idempotencyKey="idem_lock_0001"), datetime(2026, 12, 31, 15, 0, tzinfo=KST), PERM)
        g_cs = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(sub, "RENTAL>TELECOM", idempotencyKey="idem_lock_0001"), datetime(2026, 12, 31, 15, 0, tzinfo=KST), PERM)
        rec("SE38c", "잠긴 키로 후속 광고·교차공유 판정 시도(gateAd·gateMarketingMessage·gateCrossShare): 동의 원장이 유효해도 통과 없이 즉시 MANUAL_REVIEW_LOCKED 차단 + 관리자 수동 점검 경고",
            all(x.get("allowed") is False and x.get("code") == "MANUAL_REVIEW_LOCKED" and x.get("manualReviewRequired") is True
                and x.get("retryable") is False and bool(x.get("warning")) and x.get("adminAlert") is True for x in (g_ad, g_mk, g_cs)),
            "%s/%s/%s" % (g_ad.get("code"), g_mk.get("code"), g_cs.get("code")))

        lg_reloaded = S.ConsentLedger(lg.path, REG, now_fn=lambda: NOW)
        retry2 = None
        try:
            lg_reloaded.record_intake(p)
        except S.LedgerError as e:
            retry2 = e
        rec("SE38d", "잠금 영속성: 원장 파일 재로딩(서버 재시작 상당) 후에도 잠긴 idempotencyKey 재시도 차단(MANUAL_REVIEW_LOCKED 유지)",
            lg_reloaded.is_manual_review_locked("idem_lock_0001") and retry2 is not None and retry2.code == "MANUAL_REVIEW_LOCKED",
            "locked=%s retry=%s" % (lg_reloaded.is_manual_review_locked("idem_lock_0001"), retry2 and retry2.code))

        # HTTP: 첫 롤백 실패 → 503 + MANUAL_REVIEW_LOCKED 상태, 재시도 503 MANUAL_REVIEW_LOCKED, 게이트 200 allowed=false MANUAL_REVIEW_LOCKED
        srv = S.make_server(lg, port=0)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        base = "http://127.0.0.1:%d" % port
        try:
            p_http = mk_intake(idem="idem_lock_http_0001", phone="01000002021")  # SE38a 잠금 고객(01000000000)과 다른 고객
            lg.fail_write_at = 2
            lg.fail_rollback = True
            st, r = http_json(base, "POST", "/api/intake/validate", {"intake": p_http})
            st2, r2 = http_json(base, "POST", "/api/intake/validate", {"intake": p_http})
            st3, g = http_json(base, "POST", "/api/gate/ad", {"record": ad_claim(sub, idempotencyKey="idem_lock_http_0001"), "now": "2026-12-31T14:00:00+09:00"})
            st4, gc = http_json(base, "POST", "/api/gate/cross-share", {"comboId": "RENTAL>TELECOM", "record": cs_claim(sub, "RENTAL>TELECOM", idempotencyKey="idem_lock_http_0001"), "now": "2026-12-31T14:00:00+09:00"})
            ok_http = (st == 503 and r.get("code") == "STORAGE_WRITE_FAILED" and r.get("status") == "ROLLBACK_FAILED"
                       and r.get("idempotencyState") == "MANUAL_REVIEW_LOCKED" and r.get("retryable") is False
                       and r.get("manualReviewRequired") is True and bool(r.get("warning"))
                       and st2 == 503 and r2.get("ok") is False and r2.get("code") == "MANUAL_REVIEW_LOCKED"
                       and r2.get("retryable") is False and r2.get("manualReviewRequired") is True
                       and st3 == 200 and g.get("allowed") is False and g.get("code") == "MANUAL_REVIEW_LOCKED" and g.get("manualReviewRequired") is True
                       and st4 == 200 and gc.get("allowed") is False and gc.get("code") == "MANUAL_REVIEW_LOCKED" and gc.get("manualReviewRequired") is True)
            rec("SE38e", "HTTP 롤백 실패 잠금: 첫 요청 503 STORAGE_WRITE_FAILED·status ROLLBACK_FAILED·idempotencyState MANUAL_REVIEW_LOCKED·retryable=false → 재시도 503 MANUAL_REVIEW_LOCKED → gate/ad·gate/cross-share 200 allowed=false MANUAL_REVIEW_LOCKED(경고 플래그)",
                ok_http, "%s %s / %s %s / %s %s / %s %s" % (st, r.get("status"), st2, r2.get("code"), st3, g.get("code"), st4, gc.get("code")))
        finally:
            srv.shutdown(); srv.server_close()
    finally:
        shutil.rmtree(d, ignore_errors=True)

    gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    gs_need = ["MANUAL_REVIEW_LOCKED", "ceLockManualReview_", "ceIsManualReviewLocked_", "ceManualReviewGate_",
               "ceTestFailRollbackForIsolatedTest_", "CE_TEST_FAIL_ROLLBACK_", "CONSENT_MANUAL_REVIEW_LOCKED_KEYS",
               "manualReviewRequired = true", "retryable = false", "원장 저장 실패·롤백 실패로 잠긴 idempotencyKey"]
    rec("SE38f", "ConsentEvents.gs 동일 반영: MANUAL_REVIEW_LOCKED 영속 잠금(ScriptProperties)·재시도/게이트 즉시 차단·retryable=false·롤백 실패 주입 테스트 함수·경고 문구",
        all(x in gs for x in gs_need), str([x for x in gs_need if x not in gs]))


def test_rc_lock_hardening():
    """V1.2 RC 최종 교차검증 보완 1: 동의 원장 잠금 보안 보완(손상 fail-closed·원장 상태 키 잠금·오염 인덱스 우회 차단·MANUAL_REVIEW_LOCKED 전면 차단)."""
    # ---------- SE39 잠금 저장소 손상: idempotencyKey 미전달 요청에서도 즉시 fail-closed ----------
    lg, d = new_ledger()
    try:
        sub = lg.record_intake(mk_intake_full("idem_rc_base", phone="01000003001"))["subjectRef"]
        Path(lg._locks_path).write_text("{broken-json", encoding="utf-8")
        lg2 = S.ConsentLedger(lg.path, REG, now_fn=lambda: NOW)
        p_nokey = mk_intake(phone="01000003002")
        p_nokey.pop("idempotencyKey"); p_nokey.pop("requestId")
        e1 = None
        try:
            lg2.record_intake(p_nokey)
        except S.LedgerError as e:
            e1 = e
        e2 = None
        try:
            lg2.record_intake(mk_intake(idem="idem_rc_corrupt", phone="01000003003"))
        except S.LedgerError as e:
            e2 = e
        ga = S.can_send_ads_with_ledger(lg2, ad_claim(sub), NOW, PERM)  # idempotencyKey 미전달
        gm = S.can_send_marketing_message_with_ledger(lg2, marketing_claim(sub), NOW, PERM)
        gc = S.can_cross_share_with_ledger(lg2, "RENTAL>TELECOM", cs_claim(sub, "RENTAL>TELECOM"), NOW, PERM)
        ok = (lg2.is_lock_store_corrupted() is True
              and e1 is not None and e1.code == "MANUAL_REVIEW_LOCKED" and e1.status == 503
              and e1.extra.get("lockStoreCorrupted") is True and e1.extra.get("retryable") is False
              and e1.extra.get("manualReviewRequired") is True and bool(e1.extra.get("warning"))
              and e2 is not None and e2.code == "MANUAL_REVIEW_LOCKED" and e2.extra.get("lockStoreCorrupted") is True
              and lg2.count() == 4
              and all(x.get("allowed") is False and x.get("code") == "MANUAL_REVIEW_LOCKED"
                      and x.get("lockStoreCorrupted") is True and x.get("retryable") is False
                      and x.get("manualReviewRequired") is True for x in (ga, gm, gc)))
        rec("SE39", "잠금 저장소 손상(fail-closed): idempotencyKey 미전달 접수도 IDEMPOTENCY_KEY_REQUIRED 이전에 즉시 MANUAL_REVIEW_LOCKED(503, lockStoreCorrupted)·키 있는 접수도 동일 차단·idempotencyKey 없는 gateAd/gateMarketingMessage/gateCrossShare 도 즉시 차단·원장 무변경",
            ok, "corr=%s e1=%s/%s e2=%s/%s gates=%s/%s/%s count=%s" % (
                lg2.is_lock_store_corrupted(), e1 and e1.code, e1 and e1.extra.get("lockStoreCorrupted"),
                e2 and e2.code, e2 and e2.extra.get("lockStoreCorrupted"), ga.get("code"), gm.get("code"), gc.get("code"), lg2.count()))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---------- SE40 원장 최신 동의 상태의 idempotencyKey 잠금 확인(요청 키 없이·다른 키로 우회 불가) ----------
    lg, d = new_ledger()
    try:
        sub = lg.record_intake(mk_intake_full("idem_rc_state_lock", phone="01000003011"))["subjectRef"]
        before_ok = S.can_send_ads_with_ledger(lg, ad_claim(sub), NOW, PERM)["allowed"] is True
        # 1차: 키만 잠긴 경우(요청에 idempotencyKey 없음·subjectRef 인덱스 없음) → 원장 상태의 idempotencyKey 로 차단
        lg.lock_manual_review("idem_rc_state_lock", reason="TEST_STATE_LOCK")
        r_ad = S.can_send_ads_with_ledger(lg, ad_claim(sub), NOW, PERM)  # idempotencyKey 없음
        r_ad_k = S.can_send_ads_with_ledger(lg, ad_claim(sub, idempotencyKey="idem_bypass_new"), NOW, PERM)
        r_mk = S.can_send_marketing_message_with_ledger(lg, marketing_claim(sub), NOW, PERM)
        r_cs = S.can_cross_share_with_ledger(lg, "RENTAL>TELECOM", cs_claim(sub, "RENTAL>TELECOM"), NOW, PERM)
        # 2차: 같은 키를 주체·requestId 인덱스까지 포함해 다시 잠금 → 새 키 우회 접수도 차단
        lg.lock_manual_review("idem_rc_state_lock", reason="TEST_STATE_LOCK", subject_ref=sub,
                              request_id="req_idem_rc_state_lock")
        e_intake = None
        try:
            lg.record_intake(mk_intake_full("idem_rc_bypass_key2", phone="01000003011"))
        except S.LedgerError as e:
            e_intake = e
        ok = (before_ok and all(x.get("allowed") is False and x.get("code") == "MANUAL_REVIEW_LOCKED"
                                 and x.get("retryable") is False and x.get("adminAlert") is True
                                 and x.get("matchedBy") == "ledger:idempotencyKey"
                                 for x in (r_ad, r_ad_k, r_mk, r_cs))
              and e_intake is not None and e_intake.code == "MANUAL_REVIEW_LOCKED"
              and e_intake.extra.get("matchedBy") == "subjectRef" and lg.count() == 4)
        rec("SE40", "원장 최신 동의 상태의 idempotencyKey 잠금: 잠금 전에는 정상 허용(통제군) → 원장 상태의 idempotencyKey 가 잠긴 뒤에는 idempotencyKey 없는 gateAd/gateMarketingMessage/gateCrossShare 와 새 idempotencyKey 로 우회한 요청 모두 MANUAL_REVIEW_LOCKED(matchedBy=ledger:idempotencyKey) 차단·새 키 접수도 subjectRef 인덱스로 차단",
            ok, "before=%s ad=%s/%s adK=%s/%s mk=%s/%s cs=%s/%s intake=%s/%s count=%s" % (
                before_ok, r_ad.get("code"), r_ad.get("matchedBy"), r_ad_k.get("code"), r_ad_k.get("matchedBy"),
                r_mk.get("code"), r_mk.get("matchedBy"), r_cs.get("code"), r_cs.get("matchedBy"),
                e_intake and e_intake.code, e_intake and e_intake.extra.get("matchedBy"), lg.count()))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---------- SE41 부분 저장/롤백 실패로 오염된 접수·고객의 다른 요청 키 우회 차단(주체·requestId 인덱스) ----------
    lg, d = new_ledger()
    try:
        p1 = mk_intake_full("idem_rc_contam_1", phone="01000003021")
        lg.fail_write_at = 3
        lg.fail_rollback = True
        caught = None
        try:
            lg.record_intake(p1)
        except S.StorageError as e:
            caught = e
        sub_contam = subject_for("01000003021")
        lg._load()  # 롤백 실패로 디스크에 남은 부분 행 포함
        contam_rows = lg.count()
        entry = lg.manual_review_locks.get("idem_rc_contam_1") or {}
        e2 = None
        try:
            lg.record_intake(mk_intake_full("idem_rc_contam_2", phone="01000003021"))  # 같은 고객·새 키·새 requestId
        except S.LedgerError as e:
            e2 = e
        p3 = mk_intake_full("idem_rc_contam_3", phone="01000003022")
        p3["requestId"] = "req_idem_rc_contam_1"  # 다른 고객·새 키·같은 requestId
        e3 = None
        try:
            lg.record_intake(p3)
        except S.LedgerError as e:
            e3 = e
        r4 = lg.record_intake(mk_intake_full("idem_rc_contam_4", phone="01000003023"))  # 정상 다른 고객
        g_newkey = S.can_send_ads_with_ledger(lg, ad_claim(sub_contam, idempotencyKey="idem_rc_contam_newkey"), NOW, PERM)
        g_nokey = S.can_send_ads_with_ledger(lg, ad_claim(sub_contam), NOW, PERM)
        ok = (caught is not None and caught.status == "ROLLBACK_FAILED" and contam_rows == 2
              and entry.get("subjectRef") == sub_contam and entry.get("requestId") == "req_idem_rc_contam_1"
              and entry.get("contaminatedRecords") == 2
              and e2 is not None and e2.code == "MANUAL_REVIEW_LOCKED" and e2.extra.get("matchedBy") == "subjectRef"
              and e3 is not None and e3.code == "MANUAL_REVIEW_LOCKED" and e3.extra.get("matchedBy") == "requestId"
              and r4.get("ok") is True and lg.count() == 6
              and g_newkey.get("code") == "MANUAL_REVIEW_LOCKED" and g_newkey.get("allowed") is False
              and g_nokey.get("code") == "MANUAL_REVIEW_LOCKED")
        rec("SE41", "부분 저장·롤백 실패로 오염된 접수·고객 우회 차단: 잠금 항목에 subjectRef·requestId·contaminatedRecords 저장 → 같은 고객을 새 idempotencyKey 로 재접수(subjectRef 차단)·같은 requestId 로 다른 키 접수(requestId 차단) 모두 MANUAL_REVIEW_LOCKED / 정상 다른 고객은 접수·게이트 우회 새 키도 오염 고객은 차단",
            ok, "caught=%s rows=%s entry=%s e2=%s/%s e3=%s/%s r4=%s count=%s g=%s/%s" % (
                caught and caught.status, contam_rows, {k: entry.get(k) for k in ("subjectRef", "requestId", "contaminatedRecords")},
                e2 and e2.code, e2 and e2.extra.get("matchedBy"), e3 and e3.code, e3 and e3.extra.get("matchedBy"),
                r4.get("ok"), lg.count(), g_newkey.get("code"), g_nokey.get("code")))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---------- SE42 customerId 수준 잠금 인덱스 ----------
    lg, d = new_ledger()
    try:
        p1 = mk_intake_full("idem_rc_cust_1", phone="01000003031"); p1["customerId"] = "cust_rc_001"
        lg.fail_write_at = 2
        lg.fail_rollback = True
        try:
            lg.record_intake(p1)
        except S.StorageError:
            pass
        p2 = mk_intake_full("idem_rc_cust_2", phone="01000003032"); p2["customerId"] = "cust_rc_001"
        e2 = None
        try:
            lg.record_intake(p2)
        except S.LedgerError as e:
            e2 = e
        p3 = mk_intake_full("idem_rc_cust_3", phone="01000003033"); p3["customerId"] = "cust_rc_002"
        r3 = lg.record_intake(p3)
        ok = (e2 is not None and e2.code == "MANUAL_REVIEW_LOCKED" and e2.extra.get("matchedBy") == "customerId"
              and r3.get("ok") is True and r3.get("dedupe") is False)
        rec("SE42", "customerId 수준 잠금 인덱스: 오염 잠금된 customerId(cust_rc_001)로 다른 전화번호·새 idempotencyKey 접수 시 MANUAL_REVIEW_LOCKED(matchedBy=customerId) 차단 · 다른 customerId(cust_rc_002)는 정상 접수",
            ok, "e2=%s/%s r3=%s" % (e2 and e2.code, e2 and e2.extra.get("matchedBy"), r3.get("ok")))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---------- SE43 MANUAL_REVIEW_LOCKED 상태: 광고·교차 제공·자동 재시도·단건 이벤트·철회 전면 금지(HTTP 종단 포함) ----------
    lg, d = new_ledger()
    try:
        sub = lg.record_intake(mk_intake_full("idem_rc_lock_all", phone="01000003041"))["subjectRef"]
        before = lg.count()
        lg.lock_manual_review("idem_rc_lock_all", reason="TEST_LOCK_ALL", subject_ref=sub)
        append_err = None
        try:
            lg.append_event(mk_event("PRIVACY_CONSENT_AD_RECEIPT", "GRANTED"), subject_ref=sub)
        except S.LedgerError as e:
            append_err = e
        ev0 = [r for r in lg.records() if r.get("subjectRef") == sub][0]
        wd_err = None
        try:
            lg.withdraw({"priorEventId": ev0["eventId"]})
        except S.LedgerError as e:
            wd_err = e
        srv = S.make_server(lg, port=0)
        th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            st1, g1 = http_json(base, "POST", "/api/gate/ad", {"record": ad_claim(sub)})
            st2, g2 = http_json(base, "POST", "/api/gate/marketing-message", {"request": marketing_claim(sub)})
            st3, g3 = http_json(base, "POST", "/api/gate/cross-share", {"comboId": "RENTAL>TELECOM", "record": cs_claim(sub, "RENTAL>TELECOM")})
            st4, r4 = http_json(base, "POST", "/api/intake/validate", {"intake": mk_intake_full("idem_rc_lock_all", phone="01000003041")})
            st5, r5 = http_json(base, "POST", "/api/intake/validate", {"intake": mk_intake_full("idem_rc_lock_newkey", phone="01000003041")})
            http_ok = (st1 == 200 and g1.get("code") == "MANUAL_REVIEW_LOCKED" and g1.get("retryable") is False
                       and st2 == 200 and g2.get("code") == "MANUAL_REVIEW_LOCKED" and g2.get("allowed") is False
                       and st3 == 200 and g3.get("code") == "MANUAL_REVIEW_LOCKED" and g3.get("allowed") is False
                       and st4 == 503 and r4.get("code") == "MANUAL_REVIEW_LOCKED" and r4.get("retryable") is False
                       and st5 == 503 and r5.get("code") == "MANUAL_REVIEW_LOCKED" and lg.count() == before)
        finally:
            srv.shutdown(); srv.server_close()
        ok = (append_err is not None and append_err.code == "MANUAL_REVIEW_LOCKED"
              and wd_err is not None and wd_err.code == "MANUAL_REVIEW_LOCKED" and http_ok)
        rec("SE43", "MANUAL_REVIEW_LOCKED 전면 차단: 광고 발송(gate/ad)·통합 광고(gate/marketing-message)·교차 제공(gate/cross-share)·자동 재시도(같은 키 503)·새 키 우회 접수(503) 모두 차단(HTTP 200 allowed=false / 503)·단건 이벤트 append·철회도 차단·원장 무변경",
            ok, "append=%s wd=%s http=%s count=%s" % (append_err and append_err.code, wd_err and wd_err.code, http_ok, lg.count()))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---------- SE44 ConsentEvents.gs 동일 반영(정적) + LockService.waitLock 실제 시그니처 회귀 + 잠금 로직 quickjs 실행 ----------
    import quickjs
    gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
    gs_need = ["ceLockStoreCorrupted_", "ceFindManualReviewLock_", "ceLockManualReview_", "ceLedgerLockGate_",
               "ceLedgerLockError_", "lockStoreCorrupted", "matchedBy", "relatedIdempotencyKeys", "ceCountRowsByIdempotency_"]
    gs_forbidden = ["!lock.waitLock"]
    rec("SE44a", "ConsentEvents.gs 동일 반영(정적): 잠금 저장소 손상 검사·잠금 인덱스(idempotencyKey/requestId/customerId/subjectRef/intakeId)·원장 상태 idempotencyKey(관련 키 포함) 잠금 게이트·`!lock.waitLock` 오판정 제거",
        all(x in gs for x in gs_need) and not any(x in gs for x in gs_forbidden),
        "missing=%s forbidden=%s" % ([x for x in gs_need if x not in gs], [x for x in gs_forbidden if x in gs]))

    ctx = quickjs.Context()
    ctx.eval("""
    var __props = { CONSENT_EVENTS_TOKEN: 'test-token' };
    var __lock = { wait: 0, release: 0, flush: 0, mode: 'ok' };
    var PropertiesService = { getScriptProperties: function(){
      return { getProperty: function(k){ return Object.prototype.hasOwnProperty.call(__props,k) ? __props[k] : null; },
        setProperty: function(k,v){ __props[k] = String(v); }, deleteProperty: function(k){ delete __props[k]; } };
    } };
    var SpreadsheetApp = { openById: function(){ return { getSheetByName: function(){ return null; } }; },
      flush: function(){ __lock.flush++; } };
    var ContentService = { MimeType: { JSON: 'json' }, createTextOutput: function(s){ return { _s: String(s), setMimeType: function(){ return this; }, getContent: function(){ return this._s; } }; } };
    var Utilities = { DigestAlgorithm: { SHA_256: 'SHA_256' }, Charset: { UTF_8: 'UTF_8' }, computeDigest: function(a, s){ var o = [], t = String(s||''); for (var i=0;i<t.length;i++) o.push((t.charCodeAt(i)*31+i)&0xff); return o.length ? o : [0]; } };
    var LockService = { getScriptLock: function(){ return {
      // 실제 Apps Script 시그니처: 성공 시 undefined 반환, 타임아웃 시 예외를 던진다.
      waitLock: function(ms){ __lock.wait++; if (__lock.mode === 'throw') throw new Error('Could not obtain lock after ' + ms + ' milliseconds.'); },
      releaseLock: function(){ __lock.release++; },
      hasLock: function(){ return __lock.mode !== 'nolock'; }
    }; } };
    function __post(body){ var out = doPost({ postData: { contents: JSON.stringify(body) } }); return JSON.parse(out.getContent()); }
    """)
    ctx.eval(gs)
    ok_wait = (ctx.eval("ceWithLock_(function(){ return 'OK'; })") == "OK"
               and ctx.eval("__lock.wait") == 1 and ctx.eval("__lock.release") == 1 and ctx.eval("__lock.flush") == 1
               and ctx.eval("(function(){ __lock.mode='throw'; try { ceWithLock_(function(){ return 'X'; }); return 'NO_ERROR'; } catch(e) { return e.code + '/' + e.status; } })()") == "LOCK_TIMEOUT/503"
               and ctx.eval("__lock.release") == 1)
    rec("SE44b", "LockService.waitLock 실제 시그니처 회귀(quickjs 실행): waitLock 이 성공 시 undefined 를 반환해도 ceWithLock_ 이 정상 실행(fn 반환·finally 에서 flush 후 releaseLock)·타임아웃 예외 시 LOCK_TIMEOUT(503)으로 차단(이전 `!lock.waitLock(30000)` 은 실제 환경에서 항상 LOCK_TIMEOUT)",
        ok_wait, "wait=%s release=%s flush=%s" % (ctx.eval("__lock.wait"), ctx.eval("__lock.release"), ctx.eval("__lock.flush")))
    ctx.eval("__lock.mode='ok'; __props.CONSENT_MANUAL_REVIEW_LOCKED_KEYS='{broken-json';")
    corr_intake = json.loads(ctx.eval("JSON.stringify(__post({action:'intake', token:'test-token', intake:{phone:'01000003051', name:'가상', interest:'정수기', businessId:'RENTAL', pageId:'landing-coway', consentVersion:'V1.2', consents:{requiredPrivacy:{granted:true}}, consentEvents:[]}}))"))
    corr_gate = json.loads(ctx.eval("JSON.stringify(__post({action:'gateAd', token:'test-token', record:{subjectRef:'sub_x'}}))"))
    corr_ok = (corr_intake.get("ok") is False and corr_intake.get("code") == "MANUAL_REVIEW_LOCKED"
               and corr_intake.get("lockStoreCorrupted") is True and corr_intake.get("status") == "LOCK_STORE_CORRUPTED"
               and corr_intake.get("retryable") is False and corr_intake.get("manualReviewRequired") is True
               and corr_gate.get("allowed") is False and corr_gate.get("code") == "MANUAL_REVIEW_LOCKED"
               and corr_gate.get("lockStoreCorrupted") is True)
    rec("SE44c", "ConsentEvents.gs 잠금 저장소 손상 fail-closed(quickjs 실행): idempotencyKey 없는 intake 요청도 즉시 MANUAL_REVIEW_LOCKED(status LOCK_STORE_CORRUPTED·lockStoreCorrupted)·idempotencyKey 없는 gateAd 도 즉시 차단",
        corr_ok, "intake=%s/%s/%s gate=%s/%s" % (corr_intake.get("code"), corr_intake.get("status"), corr_intake.get("lockStoreCorrupted"), corr_gate.get("code"), corr_gate.get("lockStoreCorrupted")))

    ctx.eval("""
    var __sub51 = 'sub_' + ceSha256_('bpick-test-salt:01000003051').slice(0, 16);
    __props.CONSENT_MANUAL_REVIEW_LOCKED_KEYS = JSON.stringify({ k1: { idempotencyKey: 'k1', subjectRef: __sub51, requestId: 'req_k1', customerId: 'cust_k1', status: 'MANUAL_REVIEW_LOCKED', lockedAt: '2026-12-31T15:00:00+09:00' } });
    """)
    g_state = json.loads(ctx.eval("JSON.stringify(ceLedgerLockGate_(null, [{ idempotencyKey: 'k1', subjectRef: 'other' }]))"))
    g_sub = json.loads(ctx.eval("JSON.stringify(ceLedgerLockGate_({ subjectRef: __sub51 }, null))"))
    g_cid = json.loads(ctx.eval("JSON.stringify(ceLedgerLockGate_({ customerId: 'cust_k1' }, null))"))
    g_rid = json.loads(ctx.eval("JSON.stringify(ceLedgerLockGate_({ requestId: 'req_k1' }, null))"))
    g_rel = json.loads(ctx.eval("JSON.stringify(ceLedgerLockGate_({ idempotencyKey: 'k_other' }, [{ idempotencyKey: 'k_other', relatedIdempotencyKeys: ['k1'] }]))"))
    g_none = ctx.eval("ceLedgerLockGate_({ idempotencyKey: 'k_free', subjectRef: 'sub_free' }, null)")
    g_intake = json.loads(ctx.eval("JSON.stringify(__post({action:'intake', token:'test-token', intake:{idempotencyKey:'k_new_bypass', requestId:'req_new', phone:'01000003051', name:'가상', interest:'정수기', businessId:'RENTAL', pageId:'landing-coway', consentVersion:'V1.2', consents:{requiredPrivacy:{granted:true}}, consentEvents:[]}}))"))
    idx_ok = (g_state.get("code") == "MANUAL_REVIEW_LOCKED" and g_state.get("matchedBy") == "ledger:idempotencyKey"
              and g_sub.get("matchedBy") == "subjectRef" and g_cid.get("matchedBy") == "customerId"
              and g_rid.get("matchedBy") == "requestId" and g_rel.get("matchedBy") == "ledger:idempotencyKey"
              and g_none is None
              and g_intake.get("ok") is False and g_intake.get("code") == "MANUAL_REVIEW_LOCKED"
              and g_intake.get("matchedBy") == "subjectRef" and g_intake.get("retryable") is False)
    rec("SE44d", "ConsentEvents.gs 잠금 인덱스·원장 상태 키 잠금(quickjs 실행): 원장 상태 idempotencyKey(관련 키 포함)·subjectRef·customerId·requestId 각 인덱스로 MANUAL_REVIEW_LOCKED(matchedBy) 차단·잠금 없는 요청은 통과·잠긴 고객을 새 idempotencyKey 로 우회 접수(subjectRef) 차단",
        idx_ok, "state=%s sub=%s cid=%s rid=%s rel=%s none=%s intake=%s/%s" % (
            g_state.get("matchedBy"), g_sub.get("matchedBy"), g_cid.get("matchedBy"), g_rid.get("matchedBy"), g_rel.get("matchedBy"), g_none,
            g_intake.get("code"), g_intake.get("matchedBy")))


def main():
    log_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    artifacts_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    log("CONSENT_EVENTS 격리 테스트 서버 검증 로그 — BPICK-PLATFORM-LEGAL-20261231 (테스트/격리 전용 · 운영 DB 무변경)")
    log("실행 시각: %s" % datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST"))
    log("대상: server/consent_events_server.py · server/apps_script/ConsentEvents.gs · server/consent_registry.json")
    log("원장 상태 경로: 임시 폴더(tempfile) + artifacts/consent_events/consent_events_sample.jsonl 증적 사본")
    log("=" * 100)

    test_ledger_core()
    test_intake_and_idempotency()
    test_withdraw_and_immutability()
    test_gates()
    test_retention()
    test_http_api(artifacts_dir)
    test_registry_and_apps_script()
    test_rev3_concurrency_and_partial_failure()
    test_rev3_time_manipulation()
    test_rev3_ledger_gates_and_withdrawal()
    test_rev3_mobile_rental_combo()
    test_final_revision_scope_validation()
    test_final_revision_marketing_message_expiry()
    test_final_revision_manual_review_lock()
    test_rc_lock_hardening()

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = [r for r in RESULTS if not r["ok"]]
    log("=" * 100)
    log("TOTAL %d  PASS %d  FAIL %d" % (len(RESULTS), passed, len(failed)))
    for r in failed:
        log("FAIL " + r["id"] + " " + r["name"] + " :: " + r["detail"])
    text = "\n".join(LOG_LINES) + "\n"
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(text, encoding="utf-8")
    print(text)
    if artifacts_dir:
        ad = Path(artifacts_dir)
        ad.mkdir(parents=True, exist_ok=True)
        (ad / "consent_events_server_test_results.json").write_text(
            json.dumps({"generatedAt": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST"), "total": len(RESULTS),
                        "passed": passed, "failed": len(failed), "results": RESULTS}, ensure_ascii=False, indent=2),
            encoding="utf-8")
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
