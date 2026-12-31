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
  7. V1.2 final 최종 보완 3건: ① 원장 스코프(상품·채널·사업자) 정본 검증(PRODUCT/CHANNEL/BUSINESS_SCOPE_MISMATCH)
     ② 통합 광고 발송 마케팅 동의·광고 수신동의 2년 만료(CONSENT_EXPIRED) ③ 저장 실패+롤백 실패 시
     idempotencyKey MANUAL_REVIEW_LOCKED 영속 잠금(재시도·후속 광고/교차공유 판정 즉시 차단, retryable=false)
  8. V1.2 RC 최종 교차검증 보완 1: ① idempotencyKey 미전달 요청에서도 잠금 저장소 손상 여부 확인(손상 시 즉시 fail-closed)
     ② 원장에서 조회한 최신 동의 상태의 idempotencyKey(관련 키 포함) 잠금 여부 확인
     ③ 부분 저장·복구 실패로 오염된 접수·고객을 idempotencyKey·requestId·customerId·subjectRef·intakeId
        잠금 인덱스로 다른 요청 키 우회 차단 ④ MANUAL_REVIEW_LOCKED 상태에서는 광고 발송·교차 제공·자동 재시도·단건 이벤트·철회 전면 금지

■ 실행 (격리 테스트):
    python3 server/consent_events_server.py --state-dir /workspace/work_platform_legal_v12/artifacts/consent_events --port 0
  또는 테스트에서 make_server(ledger) 를 직접 사용.
"""
from __future__ import annotations

import argparse
import contextlib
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

try:  # POSIX 파일 락(다중 프로세스/다중 인스턴스 동시 접근 직렬화). 미지원 환경은 threading.Lock 만 사용.
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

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


# ---------------------------------------------------------------------
#  서버 원장(CONSENT_EVENTS) 기반 최신 상태 판정 (2차 검수 항목 3)
#  클라이언트가 보낸 동의 플래그(decision=GRANTED, marketingOptIn=true 등)는 신뢰하지 않고
#  권한 있는 서버가 실제 원장의 최신 동의·철회·만료 상태를 조회해 판정한다.
# ---------------------------------------------------------------------
_CONFIG_BLOCK_CODES = (
    "ADS_DISABLED", "PRODUCT_NOT_ALLOWED", "BUSINESS_PRODUCT_MISMATCH", "SENDER_MISMATCH",
    "CHANNEL_DISABLED", "FREE_OPT_OUT_NOT_READY", "SENDER_NOT_APPROVED", "SUBCONTRACTED_DATA",
    "EXISTING_CUSTOMER_UNVERIFIED", "UNKNOWN_COMBINATION", "TARGET_PRODUCT_BLOCKED", "INVALID_COMBINATION",
    "SOURCE_PRODUCT_BLOCKED", "CROSS_SHARE_DISABLED", "CROSS_PRODUCT_DISABLED", "COMBINATION_NOT_APPROVED",
    "VERSION_NOT_APPROVED",
)
# 동의 상태·철회·만료·증빙 등 '동의 여부' 자체에 대한 차단 코드(설정 차단 다음 우선순위).
_CONSENT_STATE_CODES = (
    "NO_CONSENT", "WITHDRAWN", "NO_CROSS_SHARE_CONSENT", "MARKETING_CONSENT_MISSING",
    "MARKETING_WITHDRAWN", "AD_RECEIPT_CONSENT_MISSING", "AD_RECEIPT_WITHDRAWN",
    "NO_GRANT_TIME", "INVALID_TIME", "CONSENT_EXPIRED", "RECONFIRM_DUE", "QUIET_HOURS",
    "REQUIRED_CONSENT_EVIDENCE_MISSING", "INTAKE_ID_MISSING", "EVIDENCE_REF_MISSING",
    "CONSENT_TEXT_HASH_MISSING", "CONSENT_VERSION_MISSING", "STALE_VERSION",
    "CROSS_SHARE_CONSENT_REQUIRED",
)
_PRODUCT_SCOPE_CODES = ("PRODUCT_CONSENT_LIST_MISSING", "PRODUCT_NOT_CONSENTED")
_CHANNEL_SCOPE_CODES = ("CHANNEL_CONSENT_LIST_MISSING", "CHANNEL_NOT_CONSENTED")

MANUAL_REVIEW_LOCKED = "MANUAL_REVIEW_LOCKED"
MANUAL_REVIEW_WARNING = (
    "관리자 수동 점검 필요: 원장 저장 실패 후 롤백까지 실패하여 해당 접수·고객이 "
    "MANUAL_REVIEW_LOCKED 상태로 잠겼습니다. 자동 재시도·후속 광고/교차공유 판정은 차단됩니다."
)


def _manual_review_gate(key=None, matched_by=None, entry=None, corrupted=False):
    """MANUAL_REVIEW_LOCKED 잠긴 접수·고객(또는 손상된 잠금 저장소)에 대한 공통 차단 응답."""
    g = {
        "allowed": False, "code": MANUAL_REVIEW_LOCKED,
        "reason": ("잠금 저장소가 손상되어 fail-closed 차단 중입니다(MANUAL_REVIEW_LOCKED) — 관리자 수동 점검 전까지 모든 접수·재시도·후속 판정 차단"
                   if corrupted else
                   "원장 저장 실패·롤백 실패로 잠긴 접수·고객(MANUAL_REVIEW_LOCKED) — 관리자 수동 점검 전까지 자동 재시도·후속 판정 차단"),
        "source": "SERVER_LEDGER", "manualReviewRequired": True, "retryable": False,
        "warning": MANUAL_REVIEW_WARNING, "adminAlert": True, "idempotencyKey": key,
    }
    if corrupted:
        g["lockStoreCorrupted"] = True
    if matched_by:
        g["matchedBy"] = matched_by
    e = entry if isinstance(entry, dict) else {}
    if e.get("idempotencyKey"):
        g["lockedIdempotencyKey"] = e.get("idempotencyKey")
    if e.get("lockedAt"):
        g["lockedAt"] = e.get("lockedAt")
    if e.get("reason"):
        g["lockReason"] = e.get("reason")
    return g


def _ledger_lock_gate(ledger, request=None, states=()):
    """MANUAL_REVIEW_LOCKED fail-closed 확인 (V1.2 최종 교차검증 보완 1).
    - idempotencyKey 미전달 요청에서도 잠금 저장소 손상 여부를 먼저 확인한다(손상 시 즉시 차단).
    - 요청의 idempotencyKey·requestId·customerId·subjectRef·intakeId 인덱스로 잠금을 확인한다.
    - 원장에서 조회한 최신 동의 상태(레코드)의 idempotencyKey·requestId·subjectRef 와 그 이력의
      관련 키도 확인한다 — 오염된 접수·고객의 동의 이력이 다른 요청 키(idempotencyKey)로 우회되지 않도록 차단.
    반환: 잠금이면 차단 gate dict, 아니면 None.
    """
    if ledger.is_lock_store_corrupted():
        return _manual_review_gate(corrupted=True)
    r = request or {}
    entry, by = ledger.find_manual_review_lock(
        idempotency_key=r.get("idempotencyKey"), request_id=r.get("requestId"),
        customer_id=r.get("customerId"), subject_ref=r.get("subjectRef"), intake_id=r.get("intakeId"))
    if entry is not None:
        return _manual_review_gate(r.get("idempotencyKey") or (entry.get("idempotencyKey") if isinstance(entry, dict) else None),
                                   matched_by=by, entry=entry)
    for st in states or ():
        if not st:
            continue
        entry, by = ledger.find_manual_review_lock(
            idempotency_key=st.get("idempotencyKey"), request_id=st.get("requestId"),
            subject_ref=st.get("subjectRef"), intake_id=st.get("intakeId"))
        if entry is not None:
            return _manual_review_gate(entry.get("idempotencyKey") if isinstance(entry, dict) else st.get("idempotencyKey"),
                                       matched_by="ledger:" + by, entry=entry)
        for k in (st.get("relatedIdempotencyKeys") or []):
            entry, by = ledger.find_manual_review_lock(idempotency_key=k)
            if entry is not None:
                return _manual_review_gate(k, matched_by="ledger:" + by, entry=entry)
        for rq in (st.get("relatedRequestIds") or []):
            entry, by = ledger.find_manual_review_lock(request_id=rq)
            if entry is not None:
                return _manual_review_gate(entry.get("idempotencyKey") if isinstance(entry, dict) else None,
                                           matched_by="ledger:" + by, entry=entry)
    return None


def _ledger_business_scope_ok(request, states):
    """요청 businessId/senderBusinessId 가 원장 동의 사업자 범위(정본)와 일치하는지 검증한다."""
    rb = request.get("businessId")
    rs = request.get("senderBusinessId")
    ledger_ids = [s.get("businessId") for s in states if s]
    if not rb or not ledger_ids or any(not x for x in ledger_ids):
        return False
    if any(rb != x for x in ledger_ids):
        return False
    if rs is not None and any(rs != x for x in ledger_ids):
        return False
    return True


def _scope_gate_result(res, request, states, check_product=True, check_channel=True):
    """원장 기반 게이트 결과에 원장 동의 범위(사업자·상품·채널) 검증을 적용한다(최종 보완 1).
    - 설정 차단(_CONFIG_BLOCK_CODES)·동의 상태/철회/만료(_CONSENT_STATE_CODES)는 기존 차단 코드 유지
    - 요청 사업자가 원장 사업자 범위를 벗어나거나 원장에 사업자 범위가 없으면 BUSINESS_SCOPE_MISMATCH
    - 요청 상품/채널이 원장 동의 범위를 벗어나거나 원장에 해당 범위가 없으면
      PRODUCT_SCOPE_MISMATCH / CHANNEL_SCOPE_MISMATCH
    """
    code = res.get("code")
    if res.get("allowed") is not True and code in _CONSENT_STATE_CODES:
        return None
    if not _ledger_business_scope_ok(request, states):
        return gate("BUSINESS_SCOPE_MISMATCH", "요청 사업자가 원장 동의 사업자 범위와 불일치(또는 원장 사업자 범위 없음)")
    if res.get("allowed") is True or code in _CONFIG_BLOCK_CODES:
        return None
    if check_product and code in _PRODUCT_SCOPE_CODES:
        return gate("PRODUCT_SCOPE_MISMATCH", "요청 상품이 원장 동의 상품 범위를 벗어났거나 원장에 상품 범위가 없음")
    if check_channel and code in _CHANNEL_SCOPE_CODES:
        return gate("CHANNEL_SCOPE_MISMATCH", "요청 채널이 원장 동의 채널 범위를 벗어났거나 원장에 채널 범위가 없음")
    return None


def _cross_scope_gate(res, request, state, combo_id, rules):
    """교차마케팅 원장 게이트에 사업자(송신·수령)·상품 범위 검증을 적용한다."""
    code = res.get("code")
    if res.get("allowed") is not True and (code in _CONFIG_BLOCK_CODES or code in _CONSENT_STATE_CODES):
        return None
    b = state.get("businessId")
    if not b or request.get("businessId") != b:
        return gate("BUSINESS_SCOPE_MISMATCH", "요청 사업자가 원장 교차마케팅 동의 사업자 범위와 불일치(또는 원장 사업자 범위 없음)")
    combo = _find_combo(combo_id, rules)
    sr = state.get("recipientId")
    rr = request.get("recipientId")
    if combo and combo["transferType"] == "THIRD_PARTY_PROVISION":
        if not sr or sr != combo["toBusinessId"] or rr != sr:
            return gate("BUSINESS_SCOPE_MISMATCH", "수령 사업자가 원장 동의 범위(수령 사업자)와 불일치")
    elif sr and rr is not None and rr != sr:
        return gate("BUSINESS_SCOPE_MISMATCH", "수령 사업자가 원장 동의 범위(수령 사업자)와 불일치")
    prods = state.get("products")
    if isinstance(prods, list):
        if not prods:
            return gate("PRODUCT_SCOPE_MISMATCH", "원장에 교차마케팅 동의 상품 범위가 없음")
        if request.get("product") and request["product"] not in prods:
            return gate("PRODUCT_SCOPE_MISMATCH", "요청 상품이 원장 동의 상품 범위를 벗어남")
    if res.get("allowed") is True:
        return None
    return None


def _ledger_consent_fields(state, doc_type):
    """원장 최신 상태를 기존 게이트 레코드 형식으로 변환한다. 클라이언트 값은 일절 섞지 않는다."""
    rec = {
        "documentType": doc_type,
        "documentVersion": state.get("documentVersion"),
        "consentVersion": state.get("consentVersion"),
        "documentTextHash": state.get("documentTextHash"),
        "evidenceRef": state.get("evidenceRef"),
        "intakeId": state.get("intakeId"),
        "requiredPrivacyGranted": state.get("requiredPrivacyGranted"),
    }
    decision = state.get("decision")
    if decision == "GRANTED":
        rec.update({"decision": "GRANTED", "grantedAt": state.get("grantedAt"), "withdrawnAt": None})
    elif decision == "WITHDRAWN":
        # 원장 최신 이벤트가 철회 → 이전 동의에 withdrawnAt 을 붙여 어떤 게이트든 WITHDRAWN 으로 차단
        rec.update({"decision": "GRANTED", "grantedAt": state.get("grantedAt"), "withdrawnAt": state.get("withdrawnAt")})
    else:
        rec.update({"decision": "DENIED" if decision == "DENIED" else "NONE", "grantedAt": None, "withdrawnAt": None})
    return rec


def can_send_ads_with_ledger(ledger, request, now, rules):
    """원장 기반 canSendAds. 요청의 decision/withdrawnAt/grantedAt/증빙/마케팅 플래그는 전부 무시하고
    subjectRef 로 원장의 최신 광고 수신 동의 상태를 조회해 판정한다. 원장이 미동의/철회/만료면 무조건 차단."""
    r = dict(request or {})
    lock_gate = _ledger_lock_gate(ledger, r)
    if lock_gate is not None:
        return lock_gate
    subject = r.get("subjectRef")
    state = ledger.latest_consent(subject, "PRIVACY_CONSENT_AD_RECEIPT") if subject else None
    r["clientClaimedConsent"] = {"decision": r.get("decision"), "marketingOptIn": r.get("marketingOptIn")}
    if state is None:
        probe = dict(r, decision="NONE", grantedAt=None, withdrawnAt=None, documentTextHash=None,
                     consentVersion=None, documentVersion=None, evidenceRef=None, intakeId=None,
                     requiredPrivacyGranted=False)
        base = can_send_ads(probe, now, rules)
        if base.get("code") in _CONFIG_BLOCK_CODES:
            return dict(base, source="SERVER_LEDGER", ledgerConsentState="NONE")
        return dict(gate("LEDGER_CONSENT_MISSING", "원장에 광고 수신 동의 이력 없음 — 클라이언트 동의 값(marketingOptIn/decision=true)은 신뢰하지 않고 발송 차단"),
                    source="SERVER_LEDGER", ledgerConsentState="NONE", ledgerEventId=None)
    lock_gate = _ledger_lock_gate(ledger, None, (state,))
    if lock_gate is not None:
        return lock_gate
    auth = dict(r)
    auth.update(_ledger_consent_fields(state, "PRIVACY_CONSENT_AD_RECEIPT"))
    # 원장 정본 범위만 사용한다 — 원장에 범위가 없으면 빈 목록으로 두어 스코프 위반으로 차단(최종 보완 1)
    auth["products"] = list(state["products"]) if isinstance(state.get("products"), list) else []
    auth["channels"] = list(state["channels"]) if isinstance(state.get("channels"), list) else []
    res = dict(can_send_ads(auth, now, rules))
    scope = _scope_gate_result(res, r, (state,))
    if scope is not None:
        res = dict(scope)
    res.update(source="SERVER_LEDGER", ledgerConsentState=state.get("decision"), ledgerEventId=state.get("eventId"),
               ledgerGrantedAt=state.get("grantedAt"), ledgerWithdrawnAt=state.get("withdrawnAt"))
    return res


def can_cross_share_with_ledger(ledger, combo_id, request, now, rules):
    """원장 기반 교차마케팅 조합 게이트. 클라이언트 동의 플래그를 무시하고 원장 최신 상태로만 판정한다."""
    r = dict(request or {})
    lock_gate = _ledger_lock_gate(ledger, r)
    if lock_gate is not None:
        return lock_gate
    subject = r.get("subjectRef")
    state = ledger.latest_consent(subject, "PRIVACY_CONSENT_CROSS_SHARE") if subject else None
    if state is None:
        probe = dict(r, decision="NONE", grantedAt=None, withdrawnAt=None, documentTextHash=None,
                     consentVersion=None, documentVersion=None, evidenceRef=None, intakeId=None,
                     requiredPrivacyGranted=False)
        base = can_cross_share(combo_id, probe, now, rules)
        if base.get("code") in _CONFIG_BLOCK_CODES:
            return dict(base, source="SERVER_LEDGER", ledgerConsentState="NONE")
        return dict(gate("NO_CROSS_SHARE_CONSENT", "원장에 교차마케팅 동의 이력 없음 — 클라이언트 동의 값은 신뢰하지 않고 차단"),
                    source="SERVER_LEDGER", ledgerConsentState="NONE", ledgerEventId=None)
    lock_gate = _ledger_lock_gate(ledger, None, (state,))
    if lock_gate is not None:
        return lock_gate
    auth = dict(r)
    auth.update(_ledger_consent_fields(state, "PRIVACY_CONSENT_CROSS_SHARE"))
    # 사업자·수령 사업자는 원장 기록을 정본으로 사용 (클라이언트가 바꿔 보낼 수 없음)
    auth["businessId"] = state.get("businessId")
    auth["recipientId"] = state.get("recipientId")
    res = dict(can_cross_share(combo_id, auth, now, rules))
    scope = _cross_scope_gate(res, r, state, combo_id, rules)
    if scope is not None:
        res = dict(scope)
    res.update(source="SERVER_LEDGER", ledgerConsentState=state.get("decision"), ledgerEventId=state.get("eventId"),
               ledgerGrantedAt=state.get("grantedAt"), ledgerWithdrawnAt=state.get("withdrawnAt"))
    return res


def can_send_marketing_message_with_ledger(ledger, request, now, rules):
    """원장 기반 광고 발송 통합 검증: 마케팅 동의·광고 수신동의·교차 제공 동의를 원장 최신 상태로만 판정한다."""
    r = dict(request or {})
    lock_gate = _ledger_lock_gate(ledger, r)
    if lock_gate is not None:
        return lock_gate
    subject = r.get("subjectRef")
    mk_state = ledger.latest_consent(subject, "PRIVACY_CONSENT_MARKETING") if subject else None
    ad_state = ledger.latest_consent(subject, "PRIVACY_CONSENT_AD_RECEIPT") if subject else None
    if mk_state is None or ad_state is None:
        probe = dict(
            r,
            marketingConsent=dict(r.get("marketingConsent") or {}, decision="NONE", grantedAt=None, withdrawnAt=None,
                                  documentTextHash=None, consentVersion=None, documentVersion=None,
                                  evidenceRef=None, intakeId=None, requiredPrivacyGranted=False),
            adReceiptConsent=dict(r.get("adReceiptConsent") or {}, decision="NONE", grantedAt=None, withdrawnAt=None,
                                  documentTextHash=None, consentVersion=None, documentVersion=None,
                                  evidenceRef=None, intakeId=None, requiredPrivacyGranted=False))
        base = can_send_marketing_message(probe, now, rules)
        if base.get("code") in _CONFIG_BLOCK_CODES:
            return dict(base, source="SERVER_LEDGER", ledgerConsentState="NONE")
        if mk_state is None:
            return dict(gate("MARKETING_CONSENT_MISSING", "원장에 마케팅 동의 이력 없음 — 클라이언트 동의 값은 신뢰하지 않고 차단"),
                        source="SERVER_LEDGER", ledgerConsentState="NONE", ledgerEventId=None)
        return dict(gate("AD_RECEIPT_CONSENT_MISSING", "원장에 광고 수신 동의 이력 없음 — 클라이언트 동의 값은 신뢰하지 않고 차단"),
                    source="SERVER_LEDGER", ledgerConsentState="NONE", ledgerEventId=None)
    lock_gate = _ledger_lock_gate(ledger, None, (mk_state, ad_state))
    if lock_gate is not None:
        return lock_gate
    auth = dict(r)
    mk = dict(r.get("marketingConsent") or {})
    mk.update(_ledger_consent_fields(mk_state, "PRIVACY_CONSENT_MARKETING"))
    auth["marketingConsent"] = mk
    ad = dict(r.get("adReceiptConsent") or {})
    ad.update(_ledger_consent_fields(ad_state, "PRIVACY_CONSENT_AD_RECEIPT"))
    # 원장 정본 범위만 사용한다(원장에 없으면 빈 목록 → 스코프 위반 차단)
    ad["products"] = list(ad_state["products"]) if isinstance(ad_state.get("products"), list) else []
    ad["channels"] = list(ad_state["channels"]) if isinstance(ad_state.get("channels"), list) else []
    auth["adReceiptConsent"] = ad
    cs_state = None
    if r.get("sourceBusinessId") and r.get("sourceBusinessId") != r.get("businessId"):
        cs_state = ledger.latest_consent(subject, "PRIVACY_CONSENT_CROSS_SHARE") if subject else None
        if cs_state is not None:
            lock_gate = _ledger_lock_gate(ledger, None, (cs_state,))
            if lock_gate is not None:
                return lock_gate
        cs_auth = dict(r.get("crossShareConsent") or {})
        if cs_state is None:
            cs_auth.update(decision="NONE", grantedAt=None, withdrawnAt=None, documentTextHash=None,
                           consentVersion=None, documentVersion=None, evidenceRef=None, intakeId=None,
                           requiredPrivacyGranted=False, businessId=None, recipientId=None)
        else:
            cs_auth.update(_ledger_consent_fields(cs_state, "PRIVACY_CONSENT_CROSS_SHARE"))
            cs_auth["businessId"] = cs_state.get("businessId")
            cs_auth["recipientId"] = cs_state.get("recipientId")
        auth["crossShareConsent"] = cs_auth
        auth["crossSharedConsentRequired"] = True
    res = dict(can_send_marketing_message(auth, now, rules))
    scope = _scope_gate_result(res, r, (mk_state, ad_state))
    if scope is not None:
        res = dict(scope)
    elif cs_state is not None and res.get("allowed") is not True and res.get("code") in ("RECIPIENT_MISMATCH", "WRONG_SOURCE_BUSINESS"):
        res = dict(gate("BUSINESS_SCOPE_MISMATCH", "요청 교차 제공 사업자 범위가 원장 동의 범위와 불일치"))
    res.update(source="SERVER_LEDGER",
               ledgerConsentState={"marketing": mk_state.get("decision"), "adReceipt": ad_state.get("decision")},
               ledgerEventId={"marketing": mk_state.get("eventId"), "adReceipt": ad_state.get("eventId")})
    return res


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
    def __init__(self, message, code="STORAGE_WRITE_FAILED", status="FAILED_ROLLED_BACK", extra=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra or {}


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
    """테스트/격리 전용 CONSENT_EVENTS 원장. 파일에는 append 만 하며 수정·삭제 API 가 없다.

    ■ 시간 규칙: 서버 기록 시각은 항상 서버 시계(now_fn, 기본 datetime.now(timezone.utc))만 사용한다.
      클라이언트가 보낸 body.now / now_requested / clientTimestamp 등은 기록 시각·만료·조용시간
      판정에 절대 사용하지 않는다. 테스트 시간 주입은 생성자에 allow_test_now=True 와
      test_env=True 를 모두 명시한 격리 테스트 인스턴스에서만 허용된다.
    ■ 동시성: 중복 접수 검사(idempotencyKey) → 검증 → 저장(append+fsync+read-back) 전체를
      같은 잠금(threading.RLock + 파일 락 fcntl.flock) 안에서 한 번에 수행한다.
    ■ 부분 저장 실패: 배치(N개) 중 K번째 레코드 쓰기가 실패하면 이번 트랜잭션에서 쓴 레코드를
      원래 크기로 되돌리고(truncate) 해시 체인을 재확인한다. 실패한 접수는 성공으로 처리하지
      않고 StorageError(status='FAILED_ROLLED_BACK') 를 던지며, idempotencyKey 실패 상태는
      ROLLED_BACK 으로 관리 후 원복되어 같은 키로 재시도할 수 있다.
    """

    def __init__(self, ledger_path, registry=None, now_fn=None, allow_test_now=False, test_env=False):
        self.path = Path(ledger_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.registry = registry or load_registry()
        self.now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        # 테스트 시간 주입은 격리 테스트 환경 플래그(둘 다 명시)에서만 허용 — 기본값은 서버 시각만 사용
        self.allow_test_now = bool(allow_test_now) and bool(test_env)
        self.test_env = bool(test_env)
        self.lock = threading.RLock()
        self._tls = threading.local()
        self._lock_path = str(self.path) + ".lock"
        self.fail_next_append = False  # 테스트: 저장 실패 시뮬레이션(fail-closed 검증)
        self.fail_write_at = None      # 테스트: 배치 내 K번째(1-based) 레코드 쓰기 강제 실패(부분 저장 실패 검증)
        self.fail_rollback = False     # 테스트: 롤백마저 실패하는 상황 시뮬레이션(MANUAL_REVIEW_LOCKED 검증)
        self.intake_states = {}        # idempotencyKey → IN_PROGRESS / COMMITTED / ROLLED_BACK / MANUAL_REVIEW_LOCKED
        # 원장 저장 실패 + 롤백 실패로 잠긴 idempotencyKey (영속 저장 — 서버 재시작 후에도 유지, 자동 재시도·후속 판정 차단)
        self._locks_path = str(self.path) + ".manual_review_locks.json"
        self.manual_review_locks = {}
        self._records = []
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")
        self._load()
        self._load_locks()

    # ---------- 잠금 ----------
    @contextlib.contextmanager
    def _critical(self):
        """threading.RLock + 파일 락을 함께 잡는 임계구역. 진입 시 디스크에서 최신 원장을 다시 읽는다."""
        with self.lock:
            depth = getattr(self._tls, "depth", 0)
            if depth > 0:
                self._tls.depth = depth + 1
                try:
                    yield
                finally:
                    self._tls.depth = depth
                return
            lockf = None
            try:
                if fcntl is not None:
                    lockf = open(self._lock_path, "a+")
                    fcntl.flock(lockf.fileno(), fcntl.LOCK_EX)
                self._load()
                self._load_locks()
                self._tls.depth = 1
                yield
            finally:
                self._tls.depth = 0
                if lockf is not None:
                    try:
                        fcntl.flock(lockf.fileno(), fcntl.LOCK_UN)
                    finally:
                        lockf.close()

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

    # ---------- MANUAL_REVIEW_LOCKED (저장 실패 + 롤백 실패 시 fail-closed 잠금) ----------
    def _load_locks(self):
        self.manual_review_locks = {}
        p = Path(self._locks_path)
        if not p.exists():
            return
        try:
            raw = p.read_text(encoding="utf-8")
            if not raw.strip():
                raise ValueError("empty lock store")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("lock store is not an object")
            self.manual_review_locks = data
            for k in data:
                self.intake_states[k] = MANUAL_REVIEW_LOCKED
        except Exception:
            # 잠금 파일이 손상된 경우(빈 파일·JSON 오류·형식 불일치)에도 fail-closed:
            # 잠금을 무시하고 통과시키지 않는다.
            self.manual_review_locks = {"__CORRUPTED__": {"status": MANUAL_REVIEW_LOCKED, "reason": "LOCK_FILE_CORRUPTED"}}

    def _save_locks(self):
        tmp = Path(self._locks_path + ".tmp")
        try:
            tmp.write_text(json.dumps(self.manual_review_locks, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
            os.replace(str(tmp), self._locks_path)
        except Exception:
            # 잠금 저장 자체가 실패하면 이 프로세스에서도 전면 fail-closed(손상 표시)로 전환한다.
            self.manual_review_locks["__CORRUPTED__"] = {"status": MANUAL_REVIEW_LOCKED, "reason": "LOCK_FILE_SAVE_FAILED"}
            raise

    def is_lock_store_corrupted(self):
        """잠금 저장소가 손상(또는 저장 실패) 상태인지. idempotencyKey 유무와 무관하게 확인한다."""
        return "__CORRUPTED__" in (self.manual_review_locks or {})

    def is_manual_review_locked(self, idempotency_key):
        locks = self.manual_review_locks or {}
        return self.is_lock_store_corrupted() or (bool(idempotency_key) and idempotency_key in locks)

    def find_manual_review_lock(self, idempotency_key=None, request_id=None, customer_id=None,
                                subject_ref=None, intake_id=None):
        """잠금 저장소 손상 여부와 잠금 인덱스(idempotencyKey·requestId·customerId·subjectRef·intakeId)에서
        잠금 항목을 찾는다. 반환: (entry, matched_by) 또는 (None, None)."""
        locks = self.manual_review_locks or {}
        if "__CORRUPTED__" in locks:
            return locks["__CORRUPTED__"], "LOCK_STORE_CORRUPTED"
        if idempotency_key and idempotency_key in locks:
            return locks[idempotency_key], "idempotencyKey"
        idx = {}
        if request_id:
            idx["requestId"] = request_id
        if customer_id:
            idx["customerId"] = customer_id
        if subject_ref:
            idx["subjectRef"] = subject_ref
        if intake_id:
            idx["intakeId"] = intake_id
        if not idx:
            return None, None
        for _, entry in locks.items():
            if not isinstance(entry, dict):
                continue
            for field, val in idx.items():
                if entry.get(field) and str(entry.get(field)) == str(val):
                    return entry, field
        return None, None

    def lock_manual_review(self, idempotency_key, reason="", request_id=None, customer_id=None,
                           subject_ref=None, intake_id=None, contaminated_records=None):
        """접수·고객을 MANUAL_REVIEW_LOCKED 로 영속 잠금(자동 재시도·후속 처리 전면 차단).
        idempotencyKey 뿐 아니라 requestId·customerId·subjectRef·intakeId 인덱스도 함께 저장해
        다른 idempotencyKey 로 우회하는 재시도를 차단한다."""
        with self._critical():
            entry = {
                "idempotencyKey": idempotency_key, "requestId": request_id or None,
                "customerId": customer_id or None, "subjectRef": subject_ref or None,
                "intakeId": intake_id or None, "status": MANUAL_REVIEW_LOCKED,
                "retryable": False, "manualReviewRequired": True, "adminAlert": True,
                "reason": reason, "lockedAt": iso_kst(self.now()), "warning": MANUAL_REVIEW_WARNING,
                "contaminatedRecords": int(contaminated_records or 0),
            }
            self.manual_review_locks[idempotency_key] = entry
            self.intake_states[idempotency_key] = MANUAL_REVIEW_LOCKED
            self._save_locks()
            return entry

    def _count_contaminated(self, idem):
        """디스크 원장에서 해당 idempotencyKey 로 남아 있는(롤백 실패로 오염된) 레코드 수."""
        n = 0
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip() and json.loads(line).get("idempotencyKey") == idem:
                    n += 1
        except Exception:
            return n
        return n

    def _manual_review_ledger_error(self, idem, matched_by=None, entry=None, corrupted=False):
        """MANUAL_REVIEW_LOCKED 차단 시 LedgerError(503) 생성 + 관리자 경고/corrupted 플래그."""
        extra = {"status": "ROLLBACK_FAILED", "idempotencyState": MANUAL_REVIEW_LOCKED,
                 "retryable": False, "manualReviewRequired": True, "adminAlert": True,
                 "locked": True, "warning": MANUAL_REVIEW_WARNING, "idempotencyKey": idem}
        if corrupted:
            extra["lockStoreCorrupted"] = True
            extra["status"] = "LOCK_STORE_CORRUPTED"
        if matched_by:
            extra["matchedBy"] = matched_by
        e = entry if isinstance(entry, dict) else {}
        if e.get("idempotencyKey"):
            extra["lockedIdempotencyKey"] = e.get("idempotencyKey")
        if e.get("lockedAt"):
            extra["lockedAt"] = e.get("lockedAt")
        msg = ("잠금 저장소가 손상되어 fail-closed 차단 중입니다. 관리자 수동 점검 전까지 자동 재시도·후속 처리가 차단됩니다."
               if corrupted else
               "원장 저장 실패·롤백 실패로 잠긴 접수·고객(idempotencyKey·requestId·subjectRef 인덱스)입니다. 관리자 수동 점검 전까지 자동 재시도·후속 처리가 차단됩니다.")
        return LedgerError(MANUAL_REVIEW_LOCKED, msg, 503, extra=extra)

    def now(self, requested=None):
        """서버 시각 반환. 클라이언트가 보낸 requested(body.now)는 격리 테스트 플래그가 있을 때만 사용한다."""
        if requested is not None and self.allow_test_now:
            return parse_dt(requested)
        return self.now_fn()

    def time_source(self):
        return "TEST_OVERRIDE" if self.allow_test_now else "SERVER"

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

    def latest_consent(self, subject_ref, document_type):
        """서버 원장 기반 최신 동의 상태(정본). 클라이언트가 보낸 동의 플래그는 참조하지 않는다.
        반환: None(이력 없음) 또는 {decision, state, grantedAt(서버 기록 시각), withdrawnAt(서버 기록 시각),
        consentVersion, documentVersion, documentTextHash, evidenceRef, intakeId, businessId, recipientId,
        channel, products, channels, requiredPrivacyGranted, eventId, ledgerSeq, serverTimestamp}."""
        if not subject_ref:
            return None
        evs = [r for r in self._records
               if r.get("subjectRef") == subject_ref and r.get("documentType") == document_type]
        evs.sort(key=lambda r: r.get("ledgerSeq", 0))
        if not evs:
            return None
        last = evs[-1]
        decision = last.get("decision")
        ts = last.get("serverTimestamp") or {}
        out = {
            "documentType": document_type,
            "decision": decision,
            "state": decision,
            "eventId": last.get("eventId"),
            "ledgerSeq": last.get("ledgerSeq"),
            "intakeId": last.get("intakeId"),
            "businessId": last.get("businessId"),
            "recipientId": last.get("recipientId"),
            "channel": last.get("channel"),
            "documentVersion": last.get("documentVersion"),
            "consentVersion": last.get("documentVersion"),
            "documentTextHash": last.get("displayedTextHash"),
            "evidenceRef": last.get("evidenceRef"),
            "products": last.get("scopeProducts"),
            "channels": last.get("scopeChannels"),
            "grantedAt": None,
            "withdrawnAt": None,
            "serverTimestamp": ts,
            "idempotencyKey": last.get("idempotencyKey"),
            "requestId": last.get("requestId"),
            "subjectRef": last.get("subjectRef"),
            "relatedIdempotencyKeys": sorted({x.get("idempotencyKey") for x in evs if x.get("idempotencyKey")}),
            "relatedRequestIds": sorted({x.get("requestId") for x in evs if x.get("requestId")}),
        }
        if decision == "GRANTED":
            out["grantedAt"] = ts.get("kst") or last.get("recordedAt")
        elif decision == "WITHDRAWN":
            out["withdrawnAt"] = ts.get("kst") or last.get("recordedAt")
            grants = [r for r in evs if r.get("decision") == "GRANTED"]
            if grants:
                out["grantedAt"] = (grants[-1].get("serverTimestamp") or {}).get("kst") or grants[-1].get("recordedAt")
                # 철회 이벤트에는 범위가 없을 수 있으므로 직전 GRANTED 이벤트의 동의 범위를 보존한다(범위 검증용).
                if not isinstance(last.get("scopeProducts"), list) and isinstance(grants[-1].get("scopeProducts"), list):
                    out["products"] = list(grants[-1]["scopeProducts"])
                if not isinstance(last.get("scopeChannels"), list) and isinstance(grants[-1].get("scopeChannels"), list):
                    out["channels"] = list(grants[-1]["scopeChannels"])
        intake_state = None
        for r in self._records:
            if r.get("subjectRef") == subject_ref and r.get("documentType") == "PRIVACY_CONSENT_INTAKE":
                intake_state = r
        out["requiredPrivacyGranted"] = bool(intake_state and intake_state.get("decision") == "GRANTED")
        return out

    def latest_states(self, subject_ref):
        """원장 기반 문서 유형 4종의 최신 상태 요약(조회 API용)."""
        out = {}
        for dt in ("PRIVACY_CONSENT_INTAKE", "PRIVACY_CONSENT_MARKETING", "PRIVACY_CONSENT_AD_RECEIPT",
                   "PRIVACY_CONSENT_CROSS_SHARE"):
            st = self.latest_consent(subject_ref, dt)
            if st is None:
                out[dt] = {"state": "NONE"}
            else:
                out[dt] = {k: st.get(k) for k in ("state", "decision", "grantedAt", "withdrawnAt", "intakeId",
                                                   "businessId", "recipientId", "eventId", "ledgerSeq")}
        return out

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

    # ---------- append (단일 트랜잭션 · 부분 실패 시 롤백) ----------
    def _write_records(self, new_records):
        """N개 레코드를 순서대로 append + fsync + read-back 확인. K번째에서 실패하면
        이번 트랜잭션에서 쓴 부분을 원래 크기로 되돌리고(truncate+fsync) 해시 체인을 재확인한다.
        호출자가 _critical() 잠금을 보유한 상태에서만 호출한다."""
        if self.fail_next_append:
            self.fail_next_append = False
            raise StorageError("저장 실패 시뮬레이션(테스트) — fail-closed")
        prev_size = os.path.getsize(self.path)
        prev_count = len(self._records)
        prev_head = self._records[-1]["recordHash"] if self._records else GENESIS_HASH
        seq = self._records[-1]["ledgerSeq"] if self._records else 0
        prev_hash = prev_head
        built = []
        for idx, rec in enumerate(new_records, 1):
            try:
                if self.fail_write_at is not None and idx == self.fail_write_at:
                    self.fail_write_at = None
                    raise StorageError("부분 저장 실패 시뮬레이션(테스트): %d/%d번째 레코드 쓰기 실패" % (idx, len(new_records)))
                seq += 1
                r = dict(rec)
                r["ledgerSeq"] = seq
                r["prevHash"] = prev_hash
                rh = record_hash(r)
                r["recordHash"] = rh
                line = json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
                    os.fsync(f.fileno())
                # read-back 검증: 방금 쓴 레코드의 해시가 디스크에서 일치해야 성공
                lines = self.path.read_text(encoding="utf-8").splitlines()
                if len(lines) != prev_count + idx:
                    raise StorageError("read-back 줄 수 불일치(%d != %d)" % (len(lines), prev_count + idx))
                last = json.loads(lines[-1])
                if last.get("recordHash") != rh or last.get("ledgerSeq") != seq:
                    raise StorageError("read-back 해시 불일치")
                built.append(r)
                prev_hash = rh
            except Exception as e:
                rb_ok = self._rollback_to(prev_size, prev_count, prev_head)
                raise StorageError(
                    "저장 실패 — 불완전 접수 롤백(%s): %s" % ("FAILED_ROLLED_BACK" if rb_ok else "ROLLBACK_FAILED", e),
                    status="FAILED_ROLLED_BACK" if rb_ok else "ROLLBACK_FAILED",
                    extra={"rolledBack": rb_ok, "failedAt": idx, "batchSize": len(new_records),
                           "committedRecords": len(self._records)})
        for i, r in enumerate(built):
            r["_line"] = prev_count + i + 1
        self._records.extend(built)
        return built

    def _rollback_to(self, prev_size, prev_count, prev_head):
        """이번 트랜잭션에서 부분 기록된 내용을 원래 크기로 되돌리고 해시 체인을 재확인한다."""
        if self.fail_rollback:
            self.fail_rollback = False
            return False
        try:
            with open(self.path, "r+", encoding="utf-8") as f:
                f.truncate(prev_size)
                f.flush()
                os.fsync(f.fileno())
            self._load()
            ok = len(self._records) == prev_count and (
                (self._records[-1]["recordHash"] if self._records else GENESIS_HASH) == prev_head)
            return ok
        except Exception:
            return False

    def append_event(self, event, now_requested=None, intake_id=None, idempotency_key=None, subject_ref=None,
                     ledger_role="CONSENT_EVENT", payload_hash=None):
        with self._critical():
            # 잠금 저장소 손상·잠긴 접수/고객(다른 요청 키 우회 포함)은 이벤트 append 도 fail-closed 차단
            lock_gate = _ledger_lock_gate(self, {
                "idempotencyKey": idempotency_key or event.get("idempotencyKey"),
                "requestId": event.get("requestId"), "customerId": event.get("customerId"),
                "subjectRef": (None if subject_ref in (None, "", "anonymous") else subject_ref) or
                              (None if event.get("subjectRef") in (None, "", "anonymous") else event.get("subjectRef")),
                "intakeId": intake_id or event.get("intakeId"),
            })
            if lock_gate is not None:
                raise self._manual_review_ledger_error(
                    lock_gate.get("idempotencyKey"), matched_by=lock_gate.get("matchedBy"),
                    corrupted=bool(lock_gate.get("lockStoreCorrupted")))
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
                # 동의 범위(상품·채널 목록)는 이벤트에 포함된 경우에만 서버 원장에 함께 보관
                "scopeProducts": list(event["products"]) if isinstance(event.get("products"), list) else None,
                "scopeChannels": list(event["channels"]) if isinstance(event.get("channels"), list) else None,
                # 클라이언트 시각은 참고용으로만 보관하고, 서버 시각을 별도로 서버가 부여한다
                "clientTimestamp": event.get("clientTimestamp"),
                "serverTimestamp": server_timestamp(now),
                "recordedAt": iso_kst(now),
            }
            return self._write_records([rec])[0]

    def withdraw(self, body):
        with self._critical():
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
        """접수 검증 + CONSENT_EVENTS 일괄 append. idempotencyKey 로 중복 접수 방지.
        중복 접수 검사 → 검증 → 저장 전체가 같은 잠금(_critical: threading.RLock + 파일 락) 안에서
        원자적으로 수행된다. 배치 중 일부 저장 실패 시 전체 롤백하고 성공 응답을 보내지 않는다."""
        with self._critical():
            p = payload or {}
            # 1) idempotencyKey 미전달 요청에서도 잠금 저장소 손상 여부를 먼저 확인한다(손상 시 즉시 fail-closed).
            if self.is_lock_store_corrupted():
                raise self._manual_review_ledger_error(None, matched_by="LOCK_STORE_CORRUPTED", corrupted=True)
            idem = p.get("idempotencyKey") or p.get("requestId")
            if not idem:
                raise LedgerError("IDEMPOTENCY_KEY_REQUIRED", "idempotencyKey(또는 requestId)가 필요합니다", 400)
            phone = str(p.get("phone") or "")
            subject_ref = "sub_" + hashlib.sha256(("bpick-test-salt:" + phone).encode("utf-8")).hexdigest()[:16]
            # 2) idempotencyKey 뿐 아니라 requestId·customerId·subjectRef(고객)·intakeId 인덱스로도 잠금을 확인해
            #    부분 저장·복구 실패로 오염된 접수·고객이 다른 요청 키로 우회 접수하지 못하게 차단한다.
            entry, matched_by = self.find_manual_review_lock(
                idempotency_key=idem, request_id=p.get("requestId"), customer_id=p.get("customerId"),
                subject_ref=subject_ref)
            if entry is not None:
                raise self._manual_review_ledger_error(idem, matched_by=matched_by, entry=entry)
            payload_hash = hashlib.sha256(canonical_json({
                "name": p.get("name"), "phone": p.get("phone"), "interest": p.get("interest"),
                "detail": p.get("detail"), "businessId": p.get("businessId"), "pageId": p.get("pageId"),
                "consentVersion": p.get("consentVersion"), "consents": p.get("consents"),
                "events": [e.get("documentType") for e in (p.get("consentEvents") or [])],
            }).encode("utf-8")).hexdigest()
            existing = self.find_intake(idem)
            if existing:
                if existing.get("intakePayloadHash") == payload_hash:
                    self.intake_states[idem] = "COMMITTED"
                    return {"ok": True, "dedupe": True, "intakeId": existing["intakeId"],
                            "events": len([r for r in self._records if r.get("intakeId") == existing["intakeId"]]),
                            "idempotencyState": "COMMITTED"}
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
            svc = next((s for s in self.registry["services"].values()
                        if s.get("businessId") == p["businessId"] and s.get("intake") and s.get("public")), None)
            if not svc:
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
                    "scopeProducts": list(e["products"]) if isinstance(e.get("products"), list) else None,
                    "scopeChannels": list(e["channels"]) if isinstance(e.get("channels"), list) else None,
                    "clientTimestamp": e.get("clientTimestamp"),
                    "serverTimestamp": server_timestamp(now),
                    "recordedAt": iso_kst(now),
                })
            self.intake_states[idem] = "IN_PROGRESS"
            try:
                built = self._write_records(recs)
            except StorageError as e:
                if e.status == "ROLLBACK_FAILED":
                    # 롤백마저 실패 → idempotencyKey 를 MANUAL_REVIEW_LOCKED 로 영속 잠금(자동 재시도·후속 판정 전면 차단)
                    entry = self.lock_manual_review(
                        idem, reason="STORAGE_WRITE_FAILED_ROLLBACK_FAILED",
                        request_id=p.get("requestId"), customer_id=p.get("customerId"),
                        subject_ref=subject_ref,
                        contaminated_records=self._count_contaminated(idem))
                    e.extra = dict(e.extra or {}, idempotencyKey=idem, idempotencyState=MANUAL_REVIEW_LOCKED,
                                   retryable=False, manualReviewRequired=True, adminAlert=True, locked=True,
                                   committed=False, httpStatus=503, warning=MANUAL_REVIEW_WARNING,
                                   lockedAt=entry.get("lockedAt"))
                else:
                    # 실패 상태 관리: idempotencyKey 를 ROLLED_BACK 으로 기록하고 원복(같은 키로 재시도 가능 — 중복 접수로 막지 않음)
                    self.intake_states[idem] = "ROLLED_BACK"
                    e.extra = dict(e.extra or {}, idempotencyKey=idem, idempotencyState="ROLLED_BACK",
                                   retryable=True, manualReviewRequired=False, committed=False)
                raise
            self.intake_states[idem] = "COMMITTED"
            return {"ok": True, "dedupe": False, "intakeId": intake_id, "events": len(built),
                    "subjectRef": subject_ref, "eventIds": [b["eventId"] for b in built],
                    "idempotencyState": "COMMITTED",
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
                                        "timeSource": ledger.time_source(),
                                        "serverClockOnly": True,
                                        "note": "테스트/격리 전용 — 운영 DB/Apps Script 아님"})
            if u.path == "/api/consent-events":
                recs = ledger.events_for_subject(
                    (q.get("subjectRef") or [None])[0], (q.get("documentType") or [None])[0])
                return self._send(200, {"ok": True, "count": len(recs), "records": recs})
            if u.path == "/api/consent-state":
                subject = (q.get("subjectRef") or [""])[0]
                if not subject:
                    return self._send(400, {"ok": False, "code": "SUBJECT_REF_REQUIRED"})
                return self._send(200, {"ok": True, "subjectRef": subject, "source": "SERVER_LEDGER",
                                        "states": ledger.latest_states(subject)})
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
                    # 원장 기반 판정: 클라이언트 동의 플래그 무시, subjectRef 로 원장 최신 상태 조회
                    rec = dict(body.get("record") or {})
                    if body.get("subjectRef") and not rec.get("subjectRef"):
                        rec["subjectRef"] = body.get("subjectRef")
                    res = can_send_ads_with_ledger(ledger, rec, ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=res["allowed"], serverTime=server_timestamp(ledger.now())))
                if u.path == "/api/gate/marketing-message":
                    req = dict(body.get("request") or {})
                    if body.get("subjectRef") and not req.get("subjectRef"):
                        req["subjectRef"] = body.get("subjectRef")
                    res = can_send_marketing_message_with_ledger(ledger, req, ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=res["allowed"], serverTime=server_timestamp(ledger.now())))
                if u.path == "/api/gate/cross-share":
                    rec = dict(body.get("record") or {})
                    if body.get("subjectRef") and not rec.get("subjectRef"):
                        rec["subjectRef"] = body.get("subjectRef")
                    res = can_cross_share_with_ledger(ledger, body.get("comboId"), rec,
                                                      ledger.now(body.get("now")), ledger.registry)
                    return self._send(200, dict(res, ok=res["allowed"], serverTime=server_timestamp(ledger.now())))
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
                payload = {"ok": False, "code": e.code, "status": e.status,
                           "message": "동의 이력 저장 실패 — 접수/발송을 성공으로 처리하지 않습니다(fail-closed)",
                           "committed": False}
                payload.update(e.extra or {})
                return self._send(503, payload)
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
    # 기본 서버는 서버 시각만 사용(allow_test_now/test_env 미지정 → False)
    ledger = ConsentLedger(Path(args.state_dir) / "consent_events.jsonl", reg)
    srv = make_server(ledger, port=args.port)
    print("CONSENT_EVENTS isolated test server on http://127.0.0.1:%d (state=%s)" % (srv.server_address[1], args.state_dir))
    print("※ 테스트/격리 환경 전용 — 운영 Apps Script·운영 Sheets·운영 DB에 연결하지 않습니다.")
    print("※ 기록 시각은 서버 시각만 사용합니다(클라이언트 body.now/clientTimestamp 무시).")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
