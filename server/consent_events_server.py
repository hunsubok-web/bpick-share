#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BPICK-PLATFORM-LEGAL-20261231 — CONSENT_EVENTS 동의 이력 원장 격리 테스트 서버 (시뮬레이터)
==========================================================================================
■ 중요: 테스트/격리 환경 전용이다. 운영 Apps Script · 운영 Google Sheets · 운영 DB에
  절대 연결하지 않으며, 로컬 JSONL 파일(append-only)에만 기록한다. (기본 상태 경로도
  작업공간 밖 임시 폴더가 아니라 명시적으로 넘긴 --state-dir 만 사용)
■ 구현 내용 (지시 5 + ChatGPT 1차 검수 P0 1~4)
  1. CONSENT_EVENTS 원장 저장 구조(JSONL append-only + hash chain) · API 스펙 동봉
  2. 서버 검증: 필수 동의 여부, 동의 문구 버전/원문 해시(레지스트리 대조),
     serverTimestamp 서버 부여(클라이언트 값 무시), 고객 접수 ID(intakeId) 서버 부여,
     중복 접수 방지(idempotencyKey/requestId), 저장 실패 시 fail-closed(저장 확인 전 성공 응답 금지)
  3. 철회 이벤트 append-only(WITHDRAWN, priorEventId 연결) — 기존 레코드 수정/삭제 없음
  4. 보유기간: 상담 종료 후 90일 / 무응답 30일 종결 / 마케팅 최대 2년 / 철회 통지 14일
  5. 광고 발송 게이트: 조용시간 21~08시(KST) 차단 + canSendAds 강화(빈 상품/채널 목록·증빙 누락 차단)
     + 광고 발송 통합 검증(마케팅 동의 + 광고 수신동의 + 상품 + 채널 + 발신 사업자 + 교차 제공 동의)
  6. 교차마케팅 조합별 게이트(철회 시 즉시 차단) / 휴대폰 판매·접수 API 게이트(MOBILE_SALES_DISABLED)

■ 실행 (격리 테스트):
    python3 server/consent_events_server.py --state-dir /workspace/work_platform_legal_v12/artifacts/consent_events --port 0
  또는 테스트에서 make_server(ledger) 를 직접 사용.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

KST = timezone(timedelta(hours=9), "Asia/Seoul")
HERE = Path(__file__).resolve().parent
DEFAULT_REGISTRY = HERE / "consent_registry.json"
HASH_RE = re.compile(r"^[0-9a-f]{8,}$", re.I)


# ---------------------------------------------------------------------
#  시간 도우미 (Asia/Seoul 고정 오프셋 — 한국은 DST 없음)
# ---------------------------------------------------------------------
def parse_dt(value):
    """ISO 문자열(오프셋/ Z) 또는 datetime 을 aware datetime 으로."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=KST)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def iso_utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_kst(dt):
    return dt.astimezone(KST).isoformat(timespec="seconds")


def server_timestamp(dt):
    """서버가 부여하는 타임스탬프(UTC·KST 동시 표기)."""
    return {"utc": iso_utc(dt), "kst": iso_kst(dt), "source": "SERVER"}


def add_years_kst(dt, years):
    """Asia/Seoul 달력 연도 가산(2/29 → 평년 2/28)."""
    k = dt.astimezone(KST)
    try:
        shifted = k.replace(year=k.year + years)
    except ValueError:  # 2/29
        shifted = k.replace(year=k.year + years, day=28)
    return shifted


def kst_hour(dt):
    return dt.astimezone(KST).hour


def load_registry(path=None):
    p = Path(path) if path else DEFAULT_REGISTRY
    return json.loads(p.read_text(encoding="utf-8"))


def permissive_rules(registry):
    """테스트 전용: 모든 요건을 충족시켰을 때만 게이트 로직이 허용되는지 확인하기 위한 설정 사본.
    (운영/기본 레지스트리는 절대 수정하지 않는다 — deep copy)"""
    r = copy.deepcopy(registry)
    r["approvalStatus"] = "APPROVED"
    r["metaApprovalStatus"] = "APPROVED"
    r["marketing"]["adSendEnabled"] = True
    r["marketing"]["crossShareEnabled"] = True
    r["marketing"]["crossProductEnabled"] = True
    r["marketing"]["approvedCombinations"] = [c["id"] for c in r["combinations"]]
    for ch in r["marketing"]["channels"].values():
        ch["enabled"] = True
        ch["senderApproved"] = True
        ch["freeOptOut"] = ch.get("freeOptOut") or "080-000-0000"
    for c in r["combinations"]:
        c["approved"] = True
    return r


def gate(code, reason):
    return {"allowed": False, "code": code, "reason": reason}


def evidence_gate(ev, rules):
    e = ev or {}
    if e.get("requiredPrivacyGranted") is not True:
        return gate("REQUIRED_CONSENT_EVIDENCE_MISSING", "필수 상담 동의 증빙 누락")
    if not e.get("intakeId"):
        return gate("INTAKE_ID_MISSING", "고객 접수 ID 누락")
    if not e.get("evidenceRef"):
        return gate("EVIDENCE_REF_MISSING", "동의 증빙 참조 누락")
    if not e.get("documentTextHash") or not HASH_RE.match(str(e.get("documentTextHash"))):
        return gate("CONSENT_TEXT_HASH_MISSING", "동의 원문 해시 누락")
    v = e.get("consentVersion") or e.get("documentVersion")
    if not v:
        return gate("CONSENT_VERSION_MISSING", "동의 문구 버전 누락")
    if v != rules["consentVersion"]:
        return gate("STALE_VERSION", "동의 문구 버전 불일치")
    if e.get("consentVersion") and e.get("documentVersion") and e["consentVersion"] != e["documentVersion"]:
        return gate("STALE_VERSION", "동의 문구 버전 불일치")
    return None


# ---------------------------------------------------------------------
#  게이트 (JS bpick-consent.js 와 동일 규칙 · 서버측 독립 구현)
# ---------------------------------------------------------------------
def can_send_ads(record, now, rules):
    M = rules["marketing"]
    r = record or {}
    if M.get("adSendEnabled") is not True:
        return gate("ADS_DISABLED", "실제 광고 발송 비활성(대표 별도 승인 전)")
    svc = rules["services"].get(r.get("product"))
    if not svc or svc.get("public") is not True or svc.get("marketing") is not True:
        return gate("PRODUCT_NOT_ALLOWED", "공개·마케팅 허용 상품 아님")
    if svc.get("businessId") != r.get("businessId"):
        return gate("BUSINESS_PRODUCT_MISMATCH", "상품과 사업자 불일치")
    if not r.get("senderBusinessId") or r.get("senderBusinessId") != r.get("businessId"):
        return gate("SENDER_MISMATCH", "발신 사업자 불일치")
    ch = M["channels"].get(r.get("channel")) if r.get("channel") else None
    if not ch or ch.get("enabled") is not True:
        return gate("CHANNEL_DISABLED", "채널 발송 요건 미확정·비활성")
    if r.get("channel") == "SMS" and not ch.get("freeOptOut"):
        return gate("FREE_OPT_OUT_NOT_READY", "무료 수신거부 수단(080 등) 미확정")
    if ch.get("senderApproved") is not True:
        return gate("SENDER_NOT_APPROVED", "발신자 승인 전")
    if r.get("documentType") != "PRIVACY_CONSENT_AD_RECEIPT" or r.get("decision") != "GRANTED":
        return gate("NO_CONSENT", "광고 수신 동의 없음")
    if r.get("withdrawnAt"):
        return gate("WITHDRAWN", "수신 철회")
    products = r.get("products")
    channels = r.get("channels")
    if not isinstance(products, list) or len(products) == 0:
        return gate("PRODUCT_CONSENT_LIST_MISSING", "동의한 상품 목록이 비어 있음([]·null·undefined) — 발송 차단")
    if not isinstance(channels, list) or len(channels) == 0:
        return gate("CHANNEL_CONSENT_LIST_MISSING", "동의한 채널 목록이 비어 있음([]·null·undefined) — 발송 차단")
    evg = evidence_gate(r, rules)
    if evg:
        return evg
    if rules["approvalStatus"] != "APPROVED" or rules.get("metaApprovalStatus") != "APPROVED":
        return gate("VERSION_NOT_APPROVED", "동의 문구 버전 미승인(초안)")
    if r.get("isSubcontractedData") is True:
        return gate("SUBCONTRACTED_DATA", "수탁 목적 데이터는 자체 광고에 사용 불가")
    if r.get("existingCustomer") is True and r.get("proofVerified") is not True:
        return gate("EXISTING_CUSTOMER_UNVERIFIED", "기존 고객 동의 이력 미입증")
    granted = parse_dt(r.get("grantedAt")) if r.get("grantedAt") else None
    if not granted:
        return gate("NO_GRANT_TIME", "유효한 동의 시각 없음")
    t = parse_dt(now)
    if t < granted:
        return gate("INVALID_TIME", "동의 시각 이전")
    if t >= add_years_kst(granted, M.get("marketingMaxYears", 2)):
        return gate("CONSENT_EXPIRED", "마케팅 동의 최대 2년 만료")
    if r.get("reconfirmDueAt"):
        rc = parse_dt(r["reconfirmDueAt"])
        if rc and t >= rc:
            return gate("RECONFIRM_DUE", "2년 수신동의 확인 기한 도과")
    hr = kst_hour(t)
    qh = rules["quietHours"]
    if hr >= qh["startHour"] or hr < qh["endHour"]:
        return gate("QUIET_HOURS", "21시~08시 발송 차단(내부 기준)")
    if r["product"] not in products:
        return gate("PRODUCT_NOT_CONSENTED", "동의한 상품 아님")
    if r["channel"] not in channels:
        return gate("CHANNEL_NOT_CONSENTED", "동의한 채널 아님")
    return {"allowed": True, "code": "OK", "reason": ""}


def _find_combo(combo_id, rules):
    for c in rules["combinations"]:
        if c["id"] == combo_id:
            return c
    return None


def can_cross_share(combo_id, record, now, rules):
    M = rules["marketing"]
    r = record or {}
    combo = _find_combo(combo_id, rules)
    if not combo:
        return gate("UNKNOWN_COMBINATION", "알 수 없는 교차마케팅 조합")
    if r.get("withdrawnAt"):
        return gate("WITHDRAWN", "교차마케팅 동의 철회 — 즉시 차단")
    to_svc = rules["services"].get(combo["toProduct"])
    if not to_svc or to_svc.get("public") is not True:
        return gate("TARGET_PRODUCT_BLOCKED", "대상 상품 판매·공개 승인 전 차단(휴대폰 등)")
    from_svc = rules["services"].get(combo["fromProduct"])
    if not from_svc or from_svc.get("businessId") != combo["fromBusinessId"]:
        return gate("INVALID_COMBINATION", "조합 정의 오류")
    if from_svc.get("public") is not True:
        return gate("SOURCE_PRODUCT_BLOCKED", "송신 상품이 공개·승인 전")
    if combo["transferType"] == "THIRD_PARTY_PROVISION":
        if M.get("crossShareEnabled") is not True:
            return gate("CROSS_SHARE_DISABLED", "교차 사업자 공유 비활성(실제 처리관계 확인 전 차단)")
    else:
        if M.get("crossProductEnabled") is not True:
            return gate("CROSS_PRODUCT_DISABLED", "동일 사업자 내 상품 간 교차마케팅 비활성")
    if r.get("documentType") and r.get("documentType") != "PRIVACY_CONSENT_CROSS_SHARE":
        return gate("NO_CROSS_SHARE_CONSENT", "교차마케팅 별도 동의 아님")
    if r.get("decision") != "GRANTED":
        return gate("NO_CROSS_SHARE_CONSENT", "교차마케팅 별도 동의 없음")
    if combo["transferType"] == "THIRD_PARTY_PROVISION":
        if r.get("recipientId") != combo["toBusinessId"]:
            return gate("RECIPIENT_MISMATCH", "수령 사업자 불일치")
        if r.get("businessId") and r.get("businessId") != combo["fromBusinessId"]:
            return gate("WRONG_SOURCE_BUSINESS", "송신 사업자 불일치")
    if combo.get("approved") is not True:
        return gate("COMBINATION_NOT_APPROVED", "조합별 처리관계·계약 미승인(기본 차단)")
    if combo["id"] not in (M.get("approvedCombinations") or []):
        return gate("COMBINATION_NOT_APPROVED", "조합별 처리관계·계약 미승인")
    if rules["approvalStatus"] != "APPROVED" or rules.get("metaApprovalStatus") != "APPROVED":
        return gate("VERSION_NOT_APPROVED", "동의 문구 버전 미승인(초안)")
    evg = evidence_gate(r, rules)
    if evg:
        return evg
    granted = parse_dt(r.get("grantedAt")) if r.get("grantedAt") else None
    if not granted:
        return gate("NO_GRANT_TIME", "유효한 동의 시각 없음")
    t = parse_dt(now)
    if t < granted:
        return gate("INVALID_TIME", "동의 시각 이전")
    if t >= add_years_kst(granted, M.get("marketingMaxYears", 2)):
        return gate("CONSENT_EXPIRED", "교차마케팅 동의 최대 2년 만료")
    return {"allowed": True, "code": "OK", "reason": ""}


def can_send_marketing_message(request, now, rules):
    """광고 발송 통합 검증 (P0-4): 마케팅 동의 + 광고 수신동의 + 상품 + 채널 + 발신 사업자
    + 필요한 교차 제공 동의를 전부 함께 검증한다."""
    M = rules["marketing"]
    r = request or {}
    if M.get("adSendEnabled") is not True:
        return gate("ADS_DISABLED", "실제 광고 발송 비활성(대표 별도 승인 전)")
    svc = rules["services"].get(r.get("product"))
    if not svc or svc.get("public") is not True or svc.get("marketing") is not True:
        return gate("PRODUCT_NOT_ALLOWED", "공개·마케팅 허용 상품 아님")
    if svc.get("businessId") != r.get("businessId"):
        return gate("BUSINESS_PRODUCT_MISMATCH", "상품과 사업자 불일치")
    if not r.get("senderBusinessId") or r.get("senderBusinessId") != r.get("businessId"):
        return gate("SENDER_MISMATCH", "발신 사업자 불일치")
    ch = M["channels"].get(r.get("channel")) if r.get("channel") else None
    if not ch or ch.get("enabled") is not True:
        return gate("CHANNEL_DISABLED", "채널 발송 요건 미확정·비활성")
    if r.get("channel") == "SMS" and not ch.get("freeOptOut"):
        return gate("FREE_OPT_OUT_NOT_READY", "무료 수신거부 수단(080 등) 미확정")
    if ch.get("senderApproved") is not True:
        return gate("SENDER_NOT_APPROVED", "발신자 승인 전")
    if rules["approvalStatus"] != "APPROVED" or rules.get("metaApprovalStatus") != "APPROVED":
        return gate("VERSION_NOT_APPROVED", "동의 문구 버전 미승인(초안)")
    if r.get("isSubcontractedData") is True:
        return gate("SUBCONTRACTED_DATA", "수탁 목적 데이터는 자체 광고에 사용 불가")
    if r.get("existingCustomer") is True and r.get("proofVerified") is not True:
        return gate("EXISTING_CUSTOMER_UNVERIFIED", "기존 고객 동의 이력 미입증")
    t = parse_dt(now)

    mk = r.get("marketingConsent") or {}
    if mk.get("documentType") != "PRIVACY_CONSENT_MARKETING" or mk.get("decision") != "GRANTED":
        return gate("MARKETING_CONSENT_MISSING", "마케팅용 개인정보 처리 동의 없음")
    if mk.get("withdrawnAt"):
        return gate("MARKETING_WITHDRAWN", "마케팅 개인정보 동의 철회")
    ev = evidence_gate(mk, rules)
    if ev:
        return ev
    mk_g = parse_dt(mk.get("grantedAt")) if mk.get("grantedAt") else None
    if not mk_g:
        return gate("NO_GRANT_TIME", "마케팅 동의 시각 없음")
    if t < mk_g:
        return gate("INVALID_TIME", "마케팅 동의 시각 이전")
    if t >= add_years_kst(mk_g, M.get("marketingMaxYears", 2)):
        return gate("CONSENT_EXPIRED", "마케팅 동의 최대 2년 만료")
    if mk.get("reconfirmDueAt") and t >= parse_dt(mk["reconfirmDueAt"]):
        return gate("RECONFIRM_DUE", "2년 수신동의 확인 기한 도과")

    ad = r.get("adReceiptConsent") or {}
    if ad.get("documentType") != "PRIVACY_CONSENT_AD_RECEIPT" or ad.get("decision") != "GRANTED":
        return gate("AD_RECEIPT_CONSENT_MISSING", "광고성 정보 수신 동의 없음")
    if ad.get("withdrawnAt"):
        return gate("AD_RECEIPT_WITHDRAWN", "광고 수신 동의 철회")
    ev = evidence_gate(ad, rules)
    if ev:
        return ev
    if not isinstance(ad.get("products"), list) or len(ad["products"]) == 0:
        return gate("PRODUCT_CONSENT_LIST_MISSING", "동의한 상품 목록이 비어 있음 — 발송 차단")
    if not isinstance(ad.get("channels"), list) or len(ad["channels"]) == 0:
        return gate("CHANNEL_CONSENT_LIST_MISSING", "동의한 채널 목록이 비어 있음 — 발송 차단")
    if r["product"] not in ad["products"]:
        return gate("PRODUCT_NOT_CONSENTED", "해당 상품 수신 동의 없음")
    if r["channel"] not in ad["channels"]:
        return gate("CHANNEL_NOT_CONSENTED", "해당 채널 수신 동의 없음")
    ad_g = parse_dt(ad.get("grantedAt")) if ad.get("grantedAt") else None
    if not ad_g:
        return gate("NO_GRANT_TIME", "광고 수신 동의 시각 없음")
    if t < ad_g:
        return gate("INVALID_TIME", "광고 수신 동의 시각 이전")
    if t >= add_years_kst(ad_g, M.get("marketingMaxYears", 2)):
        return gate("CONSENT_EXPIRED", "광고 수신 동의 최대 2년 만료")
    if ad.get("reconfirmDueAt") and t >= parse_dt(ad["reconfirmDueAt"]):
        return gate("RECONFIRM_DUE", "2년 수신동의 확인 기한 도과")

    if r.get("sourceBusinessId") and r["sourceBusinessId"] != r.get("businessId"):
        combo_id = r["sourceBusinessId"] + ">" + r["businessId"]
        cs = can_cross_share(combo_id, r.get("crossShareConsent") or {}, now, rules)
        if not cs["allowed"]:
            return gate(cs["code"], "교차 제공 동의 검증 실패: " + cs.get("reason", ""))
    elif r.get("crossSharedConsentRequired") is True and not r.get("crossShareConsent"):
        return gate("CROSS_SHARE_CONSENT_REQUIRED", "교차 제공 동의 필요")

    hr = kst_hour(t)
    qh = rules["quietHours"]
    if hr >= qh["startHour"] or hr < qh["endHour"]:
        return gate("QUIET_HOURS", "21시~08시 발송 차단(내부 기준)")
    return {"allowed": True, "code": "OK", "reason": ""}


def guard_mobile_sales(payload, rules):
    """휴대폰 판매·접수·API 게이트 (P1-8) — 페이지·상품 어느 쪽이든 휴대폰이면 차단."""
    p = payload or {}
    mobile = rules["services"].get("MOBILE") or {}
    page = rules["pages"].get(p.get("pageId") or "")
    is_mobile_page = bool(page and "MOBILE" in (page.get("serviceTypes") or []))
    interest = str(p.get("interest") or "")
    wants_mobile = bool(re.search(r"휴대폰|알뜰폰", interest)) or p.get("product") == "MOBILE" or p.get("serviceCode") == "MOBILE"
    if is_mobile_page or wants_mobile:
        if not (mobile.get("public") is True and mobile.get("intake") is True and mobile.get("marketing") is True):
            return {"ok": False, "code": "MOBILE_SALES_DISABLED",
                    "message": "휴대폰 판매·접수·공개는 사전승낙서 발급 및 재개 승인 전까지 차단됩니다."}
    return None


def evaluate_retention(record, now, rules):
    """보유기간 평가: 90일 파기 / 30일 무응답 종결 / 마케팅 최대 2년 / 철회 즉시 파기·14일 통지."""
    r = record or {}
    t = parse_dt(now)
    R = rules["retention"]
    kind = r.get("retentionClass") or "CONSULT_END_PLUS_90D"
    out = {"state": "NOT_DUE", "action": None, "deletionDue": None, "noticeDue": None}
    if r.get("withdrawnAt"):
        w = parse_dt(r["withdrawnAt"])
        out.update(state="WITHDRAWN_DISPOSE_IMMEDIATE", action="DISPOSE_IMMEDIATELY",
                   deletionDue=iso_kst(w), noticeDue=iso_kst(w + timedelta(days=R["withdrawalNoticeDays"])))
        out["noticeOverdue"] = t >= (w + timedelta(days=R["withdrawalNoticeDays"]))
        return out
    if kind == "MARKETING_MAX_2Y":
        g = parse_dt(r["grantedAt"]) if r.get("grantedAt") else None
        if not g:
            out.update(state="NO_GRANT_TIME")
            return out
        expiry = add_years_kst(g, R["marketingMaxYears"])
        out["deletionDue"] = iso_kst(expiry)
        if r.get("lastReconfirmedAt"):
            rc = add_years_kst(parse_dt(r["lastReconfirmedAt"]), R["reconfirmYears"])
            out["reconfirmDue"] = iso_kst(rc)
        if t >= expiry:
            out.update(state="EXPIRED_DISPOSE", action="DISPOSE")
        elif out.get("reconfirmDue") and t >= parse_dt(out["reconfirmDue"]):
            out.update(state="RECONFIRM_DUE", action="RECONFIRM")
        else:
            out["state"] = "ACTIVE"
        return out
    # 상담 정보: 종료 후 90일 / 마지막 회신 요청 후 30일 무응답 종결
    if r.get("closedAt"):
        closed = parse_dt(r["closedAt"])
        due = closed + timedelta(days=R["consultationDays"])
        out["deletionDue"] = iso_kst(due)
        if t >= due:
            out.update(state="CONSULT_90D_EXPIRED_DISPOSE", action="DISPOSE")
        else:
            out["state"] = "CONSULT_OPEN_OR_WITHIN_90D"
        return out
    if r.get("lastResponseRequestAt"):
        lr = parse_dt(r["lastResponseRequestAt"])
        close_at = lr + timedelta(days=R["noResponseCloseDays"])
        if t >= close_at:
            due = close_at + timedelta(days=R["consultationDays"])
            out["deletionDue"] = iso_kst(due)
            if t >= due:
                out.update(state="NO_RESPONSE_CLOSED_90D_EXPIRED_DISPOSE", action="DISPOSE")
            else:
                out.update(state="NO_RESPONSE_30D_CLOSED_DISPOSAL_PENDING", action="CLOSE_AND_SCHEDULE_DISPOSE")
        else:
            out["state"] = "ACTIVE_WITHIN_30D"
            out["closeDue"] = iso_kst(close_at)
        return out
    out["state"] = "ACTIVE"
    return out


# ---------------------------------------------------------------------
#  CONSENT_EVENTS 원장 (append-only JSONL + hash chain)
# ---------------------------------------------------------------------
class StorageError(Exception):
    def __init__(self, message, code="STORAGE_WRITE_FAILED"):
        super().__init__(message)
        self.code = code


class LedgerError(Exception):
    def __init__(self, code, message, status=422, extra=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.extra = extra or {}


def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def record_hash(record_without_hash):
    return hashlib.sha256(canonical_json(record_without_hash).encode("utf-8")).hexdigest()


GENESIS_HASH = "GENESIS"


class ConsentLedger:
    """테스트/격리 전용 CONSENT_EVENTS 원장. 파일에는 append 만 하며 수정·삭제 API 가 없다."""

    def __init__(self, ledger_path, registry=None, now_fn=None, allow_test_now=True):
        self.path = Path(ledger_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.registry = registry or load_registry()
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self.allow_test_now = allow_test_now
        self.lock = threading.RLock()
        self.fail_next_append = False  # 테스트: 저장 실패 시뮬레이션(fail-closed 검증)
        self._records = []
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")
        self._load()

    # ---------- 조회 ----------
    def _load(self):
        self._records = []
        if not self.path.exists():
            return
        for i, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            rec["_line"] = i
            self._records.append(rec)

    def now(self, requested=None):
        if requested is not None and self.allow_test_now:
            return parse_dt(requested)
        return self.now_fn()

    def records(self):
        return [dict(r) for r in self._records]

    def count(self):
        return len(self._records)

    def find_event(self, event_id):
        for r in self._records:
            if r.get("eventId") == event_id:
                return r
        return None

    def find_intake(self, idempotency_key):
        for r in self._records:
            if r.get("idempotencyKey") == idempotency_key and r.get("ledgerRole") == "INTAKE_EVENT":
                return r
        return None

    def events_for_subject(self, subject_ref=None, document_type=None):
        out = []
        for r in self._records:
            if subject_ref and r.get("subjectRef") != subject_ref:
                continue
            if document_type and r.get("documentType") != document_type:
                continue
            out.append(r)
        return out

    def latest_state(self, subject_ref, document_type):
        """해당 문서 유형의 최신 이벤트(GRANTED/DENIED/WITHDRAWN) — 철회가 뒤에 오면 WITHDRAWN."""
        evs = self.events_for_subject(subject_ref, document_type)
        return evs[-1] if evs else None

    # ---------- 검증 ----------
    def validate_event(self, ev, intake_id=None):
        docs = self.registry["documentIndex"]
        doc_type = ev.get("documentType")
        doc = docs.get(doc_type)
        if not doc:
            raise LedgerError("UNKNOWN_DOCUMENT", "알 수 없는 동의 문서 유형: %r" % doc_type)
        if not ev.get("documentVersion"):
            raise LedgerError("CONSENT_VERSION_MISSING", "동의 문서 버전 누락")
        if ev["documentVersion"] != doc["version"] or ev["documentVersion"] != self.registry["consentVersion"]:
            raise LedgerError("STALE_VERSION", "동의 문서 버전 불일치(현재 %s)" % self.registry["consentVersion"], 409)
        if ev.get("purposeCode") and ev["purposeCode"] != doc["purposeCode"]:
            raise LedgerError("PURPOSE_MISMATCH", "동의 목적 코드가 문서와 불일치")
        shown = str(ev.get("displayedTextHash") or "").lower()
        if not shown or shown != doc["fnv1a"]:
            raise LedgerError("HASH_MISMATCH", "동의 원문 해시가 서버 레지스트리와 불일치", 422)
        decision = ev.get("decision")
        if decision not in ("GRANTED", "DENIED", "WITHDRAWN"):
            raise LedgerError("INVALID_DECISION", "허용되지 않은 동의 결정: %r" % decision)
        if ev.get("businessId") and ev["businessId"] not in self.registry["businesses"]:
            raise LedgerError("INVALID_BUSINESS", "허용되지 않은 사업자")
        if ev.get("eventId") and self.find_event(ev["eventId"]):
            raise LedgerError("DUPLICATE_EVENT", "이미 기록된 eventId", 409)
        if decision == "WITHDRAWN":
            prior = self.find_event(ev.get("priorEventId") or "")
            if not prior:
                raise LedgerError("PRIOR_EVENT_NOT_FOUND", "철회 대상 이전 이벤트를 찾을 수 없음", 404)
            if prior.get("documentType") != doc_type:
                raise LedgerError("PRIOR_DOCUMENT_MISMATCH", "이전 이벤트 문서 유형 불일치")
            if prior.get("decision") == "WITHDRAWN":
                raise LedgerError("ALREADY_WITHDRAWN", "이미 철회된 이벤트", 409)
        return doc

    # ---------- append (단일 트랜잭션 · 실패 시 fail-closed 롤백) ----------
    def _write_records(self, new_records):
        """여러 레코드를 한 번에 append + fsync + read-back 확인. 실패 시 원래 크기로 되돌리고 StorageError."""
        with self.lock:
            if self.fail_next_append:
                self.fail_next_append = False
                raise StorageError("저장 실패 시뮬레이션(테스트) — fail-closed")
            prev_size = os.path.getsize(self.path)
            prev_hash = self._records[-1]["recordHash"] if self._records else GENESIS_HASH
            seq = self._records[-1]["ledgerSeq"] if self._records else 0
            built = []
            for rec in new_records:
                seq += 1
                r = dict(rec)
                r["ledgerSeq"] = seq
                r["prevHash"] = prev_hash
                rh = record_hash(r)
                r["recordHash"] = rh
                built.append(r)
                prev_hash = rh
            blob = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in built)
            try:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(blob)
                    f.flush()
                    os.fsync(f.fileno())
                # read-back 검증: 마지막 레코드 해시가 일치해야 성공으로 본다
                lines = self.path.read_text(encoding="utf-8").splitlines()
                if len(lines) < len(self._records) + len(built):
                    raise StorageError("read-back 줄 수 불일치")
                last = json.loads(lines[-1])
                if last.get("recordHash") != built[-1]["recordHash"]:
                    raise StorageError("read-back 해시 불일치")
            except Exception as e:
                try:
                    with open(self.path, "r+", encoding="utf-8") as f:
                        f.truncate(prev_size)
                        f.flush()
                        os.fsync(f.fileno())
                except Exception:
                    pass
                raise StorageError("저장 실패(fail-closed): %s" % e)
            for i, r in enumerate(built):
                r["_line"] = len(self._records) + i + 1
            self._records.extend(built)
            return built

    def append_event(self, event, now_requested=None, intake_id=None, idempotency_key=None, subject_ref=None,
                     ledger_role="CONSENT_EVENT", payload_hash=None):
        with self.lock:
            now = self.now(now_requested)
            doc = self.validate_event(event, intake_id)
            rec = {
                "collection": "CONSENT_EVENTS",
                "ledgerRole": ledger_role,
                "eventId": event.get("eventId") or ("evt_" + secrets.token_hex(6)),
                "intakeId": intake_id or event.get("intakeId"),
                "subjectRef": subject_ref or event.get("subjectRef") or "anonymous",
                "businessId": event.get("businessId"),
                "recipientId": event.get("recipientId"),
                "pageId": event.get("pageId"),
                "purposeCode": event.get("purposeCode") or doc["purposeCode"],
                "legalBasisCode": event.get("legalBasisCode") or "CONSENT",
                "documentType": event.get("documentType"),
                "documentVersion": doc["version"],
                "displayedTextHash": doc["fnv1a"],
                "documentTextSha256": doc["sha256"],
                "decision": event.get("decision"),
                "channel": event.get("channel"),
                "method": event.get("method") or "WEB",
                "evidenceRef": event.get("evidenceRef") or "",
                "actorRole": event.get("actorRole") or "DATA_SUBJECT",
                "priorEventId": event.get("priorEventId"),
                "retentionClass": event.get("retentionClass") or ("MARKETING_MAX_2Y" if event.get("documentType") in
                                                                  ("PRIVACY_CONSENT_MARKETING", "PRIVACY_CONSENT_AD_RECEIPT",
                                                                   "PRIVACY_CONSENT_CROSS_SHARE") else "CONSULT_END_PLUS_90D"),
                "approvalStatus": self.registry["approvalStatus"],
                "idempotencyKey": idempotency_key or event.get("idempotencyKey"),
                "intakePayloadHash": payload_hash,
                # 클라이언트 시각은 참고용으로만 보관하고, 서버 시각을 별도로 서버가 부여한다
                "clientTimestamp": event.get("clientTimestamp"),
                "serverTimestamp": server_timestamp(now),
                "recordedAt": iso_kst(now),
            }
            return self._write_records([rec])[0]

    def withdraw(self, body):
        with self.lock:
            prior_id = body.get("priorEventId")
            prior = self.find_event(prior_id or "")
            if not prior:
                raise LedgerError("PRIOR_EVENT_NOT_FOUND", "철회 대상 이전 이벤트를 찾을 수 없음", 404)
            if prior.get("decision") == "WITHDRAWN":
                raise LedgerError("ALREADY_WITHDRAWN", "이미 철회된 이벤트", 409)
            # 동일 priorEventId 로 이미 철회 기록이 있으면 중복 append 없이 기존 철회 레코드 반환(idempotent)
            for r in self._records:
                if r.get("decision") == "WITHDRAWN" and r.get("priorEventId") == prior_id:
                    return r, True
            doc = self.registry["documentIndex"][prior["documentType"]]
            ev = {
                "eventId": body.get("eventId") or ("evt_wd_" + secrets.token_hex(6)),
                "documentType": prior["documentType"],
                "documentVersion": prior["documentVersion"],
                "purposeCode": prior["purposeCode"],
                "displayedTextHash": doc["fnv1a"],
                "decision": "WITHDRAWN",
                "businessId": prior["businessId"],
                "recipientId": prior.get("recipientId"),
                "pageId": body.get("pageId") or prior.get("pageId"),
                "evidenceRef": body.get("evidenceRef") or "WITHDRAW_REQUEST",
                "priorEventId": prior_id,
                "method": body.get("method") or "WEB",
                "actorRole": "DATA_SUBJECT",
                "clientTimestamp": body.get("clientTimestamp"),
            }
            rec = self.append_event(ev, now_requested=body.get("now"), subject_ref=prior.get("subjectRef"),
                                    intake_id=prior.get("intakeId"))
            return rec, False

    def record_intake(self, payload, now_requested=None):
        """접수 검증 + CONSENT_EVENTS 일괄 append. idempotencyKey 로 중복 접수 방지."""
        with self.lock:
            p = payload or {}
            idem = p.get("idempotencyKey") or p.get("requestId")
            if not idem:
                raise LedgerError("IDEMPOTENCY_KEY_REQUIRED", "idempotencyKey(또는 requestId)가 필요합니다", 400)
            payload_hash = hashlib.sha256(canonical_json({
                "name": p.get("name"), "phone": p.get("phone"), "interest": p.get("interest"),
                "detail": p.get("detail"), "businessId": p.get("businessId"), "pageId": p.get("pageId"),
                "consentVersion": p.get("consentVersion"), "consents": p.get("consents"),
                "events": [e.get("documentType") for e in (p.get("consentEvents") or [])],
            }).encode("utf-8")).hexdigest()
            existing = self.find_intake(idem)
            if existing:
                if existing.get("intakePayloadHash") == payload_hash:
                    return {"ok": True, "dedupe": True, "intakeId": existing["intakeId"],
                            "events": len([r for r in self._records if r.get("intakeId") == existing["intakeId"]])}
                raise LedgerError("IDEMPOTENCY_CONFLICT", "같은 idempotencyKey 로 다른 내용의 접수가 이미 처리되었습니다", 409)

            now = self.now(now_requested)
            # --- 서버 검증 ---
            mg = guard_mobile_sales(p, self.registry)
            if mg and mg.get("ok") is False:
                raise LedgerError(mg["code"], mg["message"], 422)
            page = self.registry["pages"].get(p.get("pageId") or "")
            if not page:
                raise LedgerError("UNKNOWN_PAGE", "알 수 없는 페이지", 422)
            if not page.get("canIntake"):
                raise LedgerError("PAGE_NO_INTAKE", "접수 불가 페이지", 422)
            if not p.get("businessId"):
                raise LedgerError("BUSINESS_NOT_SELECTED", "담당 사업자를 선택해 주세요", 422)
            biz = self.registry["businesses"].get(p["businessId"])
            if not biz:
                raise LedgerError("INVALID_BUSINESS", "허용되지 않은 사업자", 422)
            if p["businessId"] not in page.get("businessIds", []):
                raise LedgerError("WRONG_BUSINESS_FOR_PAGE", "페이지 담당 사업자와 불일치", 422)
            svc = next((s for s in self.registry["services"].values() if s.get("businessId") == p["businessId"]), None)
            if not svc or not (svc.get("intake") and svc.get("public")):
                raise LedgerError("SERVICE_BLOCKED", "해당 사업·상품은 접수 차단 상태", 422)
            if not p.get("interest") or p["interest"] not in biz.get("intakeOptions", []):
                raise LedgerError("INTEREST_NOT_ALLOWED", "해당 사업자 상담 항목이 아님", 422)
            if p.get("consentVersion") != self.registry["consentVersion"]:
                raise LedgerError("STALE_VERSION", "최신 동의 문구 재표시 필요", 409)
            req = (p.get("consents") or {}).get("requiredPrivacy") or {}
            if req.get("granted") is not True:
                raise LedgerError("REQUIRED_CONSENT_MISSING", "필수 상담 동의 필요", 422)
            events = p.get("consentEvents") or []
            if not events:
                raise LedgerError("CONSENT_EVENTS_MISSING", "동의 이력 이벤트가 없습니다", 422)
            if not any(e.get("documentType") == "PRIVACY_CONSENT_INTAKE" and e.get("decision") == "GRANTED" for e in events):
                raise LedgerError("REQUIRED_CONSENT_MISSING", "필수 상담 동의(GRANTED) 이벤트가 없습니다", 422)

            intake_id = "IN-%s-%s" % (now.astimezone(KST).strftime("%Y%m%d"), secrets.token_hex(3).upper())
            phone = str(p.get("phone") or "")
            subject_ref = "sub_" + hashlib.sha256(("bpick-test-salt:" + phone).encode("utf-8")).hexdigest()[:16]
            recs = []
            for e in events:
                doc = self.validate_event(e)
                recs.append({
                    "collection": "CONSENT_EVENTS",
                    "ledgerRole": "INTAKE_EVENT",
                    "eventId": e.get("eventId") or ("evt_" + secrets.token_hex(6)),
                    "intakeId": intake_id,
                    "subjectRef": subject_ref,
                    "businessId": p["businessId"],
                    "recipientId": e.get("recipientId"),
                    "pageId": p.get("pageId"),
                    "purposeCode": e.get("purposeCode") or doc["purposeCode"],
                    "legalBasisCode": e.get("legalBasisCode") or "CONSENT",
                    "documentType": e.get("documentType"),
                    "documentVersion": doc["version"],
                    "displayedTextHash": doc["fnv1a"],
                    "documentTextSha256": doc["sha256"],
                    "decision": e.get("decision"),
                    "channel": e.get("channel"),
                    "method": e.get("method") or "WEB",
                    "evidenceRef": e.get("evidenceRef") or p.get("pageId") or "",
                    "actorRole": e.get("actorRole") or "DATA_SUBJECT",
                    "priorEventId": e.get("priorEventId"),
                    "retentionClass": ("MARKETING_MAX_2Y" if e.get("documentType") in
                                       ("PRIVACY_CONSENT_MARKETING", "PRIVACY_CONSENT_AD_RECEIPT", "PRIVACY_CONSENT_CROSS_SHARE")
                                       else "CONSULT_END_PLUS_90D"),
                    "approvalStatus": self.registry["approvalStatus"],
                    "idempotencyKey": idem,
                    "requestId": p.get("requestId"),
                    "intakePayloadHash": payload_hash,
                    "clientTimestamp": e.get("clientTimestamp"),
                    "serverTimestamp": server_timestamp(now),
                    "recordedAt": iso_kst(now),
                })
            built = self._write_records(recs)
            return {"ok": True, "dedupe": False, "intakeId": intake_id, "events": len(built),
                    "subjectRef": subject_ref, "eventIds": [b["eventId"] for b in built],
                    "serverTimestamp": built[0]["serverTimestamp"]}

    # ---------- 무결성 ----------
    def verify_chain(self):
        prev = GENESIS_HASH
        for i, r in enumerate(self._records, 1):
            rr = {k: v for k, v in r.items() if k not in ("recordHash", "_line")}
            if r.get("ledgerSeq") != i:
                return {"ok": False, "at": i, "reason": "ledgerSeq 불일치"}
            if r.get("prevHash") != prev:
                return {"ok": False, "at": i, "reason": "prevHash 불일치"}
            if record_hash(rr) != r.get("recordHash"):
                return {"ok": False, "at": i, "reason": "recordHash 불일치(변조 감지)"}
            prev = r["recordHash"]
        return {"ok": True, "count": len(self._records), "headHash": prev}


# ---------------------------------------------------------------------
#  HTTP API (격리 로컬 서버 · loopback)
# ---------------------------------------------------------------------
def make_handler(ledger):
    class Handler(BaseHTTPRequestHandler):
        server_version = "BpickConsentEventsTest/1.0"

        def log_message(self, *a):
            pass

        def _send(self, status, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))

        def _forbidden(self):
            self._send(405, {"ok": False, "code": "METHOD_NOT_ALLOWED",
                             "message": "CONSENT_EVENTS 원장은 append-only 입니다. 수정·삭제 API가 없습니다."})

        def do_PUT(self):
            self._forbidden()

        def do_DELETE(self):
            self._forbidden()

        def do_PATCH(self):
            self._forbidden()

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/api/health":
                return self._send(200, {"ok": True, "service": "consent_events_isolated_test_server",
                                        "collection": "CONSENT_EVENTS", "records": ledger.count(),
                                        "note": "테스트/격리 전용 — 운영 DB/Apps Script 아님"})
            if u.path == "/api/consent-events":
                recs = ledger.events_for_subject(
                    (q.get("subjectRef") or [None])[0], (q.get("documentType") or [None])[0])
                return self._send(200, {"ok": True, "count": len(recs), "records": recs})
            if u.path == "/api/ledger/verify":
                v = ledger.verify_chain()
                return self._send(200 if v["ok"] else 409, v)
            return self._send(404, {"ok": False, "code": "NOT_FOUND"})

        def do_POST(self):
            u = urlparse(self.path)
            try:
                body = self._read_json()
            except Exception as e:
                return self._send(400, {"ok": False, "code": "INVALID_JSON", "message": str(e)})
            try:
                if u.path == "/api/consent-events":
                    ev = body.get("event") or body
                    rec = ledger.append_event(ev, now_requested=body.get("now"),
                                              subject_ref=body.get("subjectRef"))
                    return self._send(201, {"ok": True, "record": rec})
                if u.path == "/api/consent-events/withdraw":
                    rec, dup = ledger.withdraw(body)
                    return self._send(200 if dup else 201, {"ok": True, "record": rec, "dedupe": dup})
                if u.path == "/api/intake/validate":
                    res = ledger.record_intake(body.get("intake") or body, now_requested=body.get("now"))
                    return self._send(200 if res.get("dedupe") else 201, res)
                if u.path == "/api/gate/ad":
                    res = can_send_ads(body.get("record") or {}, ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=res["allowed"]))
                if u.path == "/api/gate/marketing-message":
                    res = can_send_marketing_message(body.get("request") or {}, ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=res["allowed"]))
                if u.path == "/api/gate/cross-share":
                    res = can_cross_share(body.get("comboId"), body.get("record") or {},
                                          ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=res["allowed"]))
                if u.path == "/api/gate/mobile-sales":
                    res = guard_mobile_sales(body.get("payload") or {}, ledger.registry)
                    if res:
                        return self._send(422, res)
                    return self._send(200, {"ok": True})
                if u.path == "/api/retention/evaluate":
                    res = evaluate_retention(body.get("record") or {}, ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=True))
                return self._send(404, {"ok": False, "code": "NOT_FOUND"})
            except LedgerError as e:
                return self._send(e.status, dict({"ok": False, "code": e.code, "message": e.message}, **e.extra))
            except StorageError as e:
                return self._send(503, {"ok": False, "code": e.code,
                                        "message": "동의 이력 저장 실패 — 접수/발송을 성공으로 처리하지 않습니다(fail-closed)"})
            except Exception as e:  # fail-closed: 예상 밖 오류도 성공 응답 금지
                return self._send(500, {"ok": False, "code": "INTERNAL_ERROR_FAIL_CLOSED", "message": str(e)})

    return Handler


def make_server(ledger, host="127.0.0.1", port=0):
    srv = ThreadingHTTPServer((host, port), make_handler(ledger))
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description="CONSENT_EVENTS 격리 테스트 서버 (운영 DB/Apps Script 미연결)")
    ap.add_argument("--state-dir", required=True, help="테스트 원장 JSONL 저장 폴더(작업공간 artifacts 권장)")
    ap.add_argument("--port", type=int, default=0, help="loopback 포트 (0=임시 포트)")
    ap.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    args = ap.parse_args(argv)
    reg = load_registry(args.registry)
    ledger = ConsentLedger(Path(args.state_dir) / "consent_events.jsonl", reg)
    srv = make_server(ledger, port=args.port)
    print("CONSENT_EVENTS isolated test server on http://127.0.0.1:%d (state=%s)" % (srv.server_address[1], args.state_dir))
    print("※ 테스트/격리 환경 전용 — 운영 Apps Script·운영 Sheets·운영 DB에 연결하지 않습니다.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
