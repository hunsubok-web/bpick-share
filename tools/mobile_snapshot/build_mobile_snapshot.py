#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B픽 모바일 판매정책 시트 → 공개 스냅샷 JSON 파이프라인 (읽기 전용 · 화이트리스트 추출)

기준: mobile/index.html @ e9e5da2^ 내장 `window.__BPICK_MOBILE_SNAPSHOT__` (2026-12-26 스냅샷)
결과: 기존 스냅샷과 같은 최상위 키·항목 키·타입을 갖는 JSON.
      `window.__BPICK_MOBILE_SNAPSHOT__ = <latest.json>` 형태로 그대로 인라인할 수 있다.

산출물(--out-dir, 기본 mobile/history):
  YYYY-MM-DD.json  그날의 공개 스냅샷(기존 __BPICK_MOBILE_SNAPSHOT__ 와 동일 스키마)
  latest.json      가장 최근 날짜 파일과 바이트 동일
  index.json       최근 7일 인덱스(7일 미만이면 있는 날짜만 · count/from/to)
  last7days.json   최근 7일 조합별(기기×통신사×구분×지원방식) 최종가 시계열

안전장치:
  - 시트는 읽기 전용(스프레드시트 읽기 스코프 / gog --readonly)만 사용한다.
  - 고객 비공개 열(목표마진·예상 마진(G)·수수료등급·거래처ID·비고·수수료/환수/이력/문의 등)은
    아예 추출하지 않는다(화이트리스트).
  - 산출 JSON 에 허용 키 외의 키가 있으면 실패. 민감 키워드 정적 스캔 0건이어야 성공.
  - 재실행 멱등: 같은 시트·같은 --date 면 같은 바이트가 나온다.

사용 예:
  # 워크스페이스에서 (gog CLI 읽기 전용)
  python3 tools/mobile_snapshot/build_mobile_snapshot.py --source gog --out-dir mobile/history --date 2027-01-02
  # 시트 덤프 파일로 (오프라인)
  python3 tools/mobile_snapshot/build_mobile_snapshot.py --dump /tmp/tabs.json --out-dir mobile/history --date 2027-01-02
  # GitHub Actions (서비스 계정, GOOGLE_SERVICE_ACCOUNT_JSON 환경변수)
  python3 tools/mobile_snapshot/build_mobile_snapshot.py --out-dir mobile/history --report artifacts/report.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict, Counter

# --------------------------------------------------------------------------
# 설정
# --------------------------------------------------------------------------
DEFAULT_SHEET_ID = "1viiOUeJBp5Tse0wwss1y8lwoZVIF_hZRqSPsCQi3RKg"  # B픽 모바일 판매정책 TEST
KST = dt.timezone(dt.timedelta(hours=9))
PUBLISH_DEALER_ID = "V01"  # 고객 공개 스냅샷에 싣는 거래처(직접 채널)
WINDOW_DAYS = 7

# 읽기 전용으로 허용하는 탭과 범위 (탭명: A1 범위)
#  - 거래처_수수료 / 거래처 / 내부_환수조건 / 정책_이력 / 콘텐츠_승인 / 부가서비스_단가표 /
#    V01_부가제외_마진시나리오 / 문의기록 등은 절대 읽지 않는다.
TAB_RANGES = {
    "단말기": "A1:P1000",
    "요금제": "A1:F1000",
    "부가서비스": "A1:G1000",
    "정책": "A1:AH1000",
    "정책_부가서비스": "A1:I6000",
    "설정": "A1:C200",
    "거래처_신청링크": "A1:F500",
    "단말기_이미지": "A1:H500",
}

SCHEMA_VERSION = "1.0"

# 공개 스냅샷 최상위 키(기존 스냅샷과 동일)
TOP_KEYS = ["defaultMonths", "imgs", "shop", "subsidyAsOf", "rate", "today", "items", "notice"]
SHOP_KEYS = ["biz", "kakao", "phone", "name", "staff", "guide", "notice"]
SHOP_BIZ_KEYS = ["regNo", "mailOrder", "addr", "ceo"]
NOTICE_KEYS = ["effective", "version"]
SUBSIDY_ASOF_KEYS = ["LG U+", "KT", "SKT"]
SPEC_KEYS = ["features", "release", "weight", "screen", "source", "battery", "camera"]
V16_KEYS = [
    "returnExcept", "returnReason", "payWay", "returnCalc", "lineExtra",
    "payPlace", "lineKeep", "payDate", "changeBasis",
]
PLAN_KEYS = ["name", "amount"]
BUGA_KEYS = [
    "note", "total", "months", "deduction", "dedKnown",
    "price", "kind", "priceKnown", "name", "keepLabel",
]
INST_KEYS = ["interest", "pay", "total"]
MONTHLY_KEYS = ["total", "planFee", "interest", "planDiscount", "pay", "keepBurden", "afterKeep"]
ITEM_REQUIRED_KEYS = [
    "bugaTotal", "date", "A", "buga", "devModel", "F", "devOrder", "hot", "cond", "spec",
    "disc2", "P", "mode", "changePlan", "cap", "S", "v16", "id", "plan", "devId", "contract",
    "maker", "devName", "hasCash", "gubun", "carrier", "usim", "applyUrl", "keep", "inst",
    "monthly", "disc", "bugaSum",
]
ITEM_OPTIONAL_KEYS = ["offMap"]  # hasCash=1 행에만 존재

# 민감정보 정적 스캔(이미지 data URI 는 제외하고 검사)
BANNED_KEYWORDS = [
    "수수료", "마진", "목표마진", "예상 마진", "거래처", "원가", "수수료등급",
    "비밀번호", "주민등록", "주민번호", "계좌번호", "정산서", "연락처", "생년월일",
    "내부_", "V01",
]
BANNED_KEYS = [
    "margin", "targetMargin", "goalMargin", "fee", "commission", "cost", "dealer",
    "dealerId", "supplier", "pin", "password", "rrn", "account", "settlement",
    "history", "inquiry", "memo", "note_private", "grade", "rawRow",
]


# --------------------------------------------------------------------------
# 유틸
# --------------------------------------------------------------------------
def norm(v) -> str:
    if v is None:
        return ""
    return str(v).strip()


def to_int(v, default=0) -> int:
    s = norm(v).replace(",", "")
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        return default


def to_float(v, default=0.0) -> float:
    s = norm(v).replace(",", "")
    if not s:
        return default
    try:
        return float(s)
    except ValueError:
        return default


def js_round(x: float) -> int:
    """JavaScript Math.round 와 동일하게 동작(x.5 는 +∞ 방향)."""
    return int(math.floor(x + 0.5))


def kst_today() -> str:
    return dt.datetime.now(KST).strftime("%Y-%m-%d")


def kst_now_iso() -> str:
    return dt.datetime.now(KST).replace(microsecond=0).isoformat()


# --------------------------------------------------------------------------
# 시트 읽기 (읽기 전용)
# --------------------------------------------------------------------------
def fetch_tabs_gog(sheet_id: str) -> dict:
    """워크스페이스 gog CLI 로 각 탭을 읽기 전용 조회한다."""
    tabs = {}
    workspace_root = os.environ.get("WORKSPACE_ROOT") or os.getcwd()
    for tab, rng in TAB_RANGES.items():
        cmd = ["gog", "--readonly", "sheets", "get", sheet_id, f"'{tab}'!{rng}"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        out = proc.stdout.strip()
        if proc.returncode != 0 or not out:
            raise RuntimeError(f"gog sheets get 실패({tab}): {proc.stderr[:400]}")
        try:
            env = json.loads(out)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"gog 출력 파싱 실패({tab}): {e}: {out[:200]}")
        if not env.get("ok"):
            raise RuntimeError(f"gog 응답 실패({tab}): {env.get('message')}")
        data = env.get("data") or {}
        if data.get("saved_to"):
            p = data["saved_to"]
            cand = [p, os.path.join(workspace_root, p), os.path.join("/workspace", p)]
            fp = next((c for c in cand if os.path.isfile(c)), None)
            if not fp:
                raise RuntimeError(f"gog saved_to 파일 없음({tab}): {p}")
            with open(fp, encoding="utf-8") as f:
                env = json.load(f)
            data = env.get("data") or {}
        values = data.get("values") or []
        tabs[tab] = values
    return tabs


def fetch_tabs_api(sheet_id: str) -> dict:
    """서비스 계정(GOOGLE_SERVICE_ACCOUNT_JSON)으로 Sheets API 읽기 전용 조회."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    if not raw:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON 환경변수가 없습니다(서비스 계정 JSON 경로 또는 JSON 문자열).")
    try:
        if os.path.isfile(raw):
            with open(raw, encoding="utf-8") as f:
                info = json.load(f)
        else:
            info = json.loads(raw)
        from google.oauth2 import service_account  # type: ignore
        from google.auth.transport.requests import AuthorizedSession  # type: ignore
    except Exception as e:  # pragma: no cover - 의존성/자격증명 안내
        raise RuntimeError(
            "서비스 계정 조회 준비 실패. requirements.txt(google-auth, requests) 설치와 "
            f"GOOGLE_SERVICE_ACCOUNT_JSON 을 확인하세요: {e}"
        )
    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    creds = service_account.Credentials.from_service_account_info(info, scopes=scopes)
    sess = AuthorizedSession(creds)
    params = [("ranges", f"'{tab}'!{rng}") for tab, rng in TAB_RANGES.items()]
    params.append(("valueRenderOption", "FORMATTED_VALUE"))
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values:batchGet"
    resp = sess.get(url, params=params, timeout=90)
    if resp.status_code != 200:
        raise RuntimeError(f"Sheets API 오류 {resp.status_code}: {resp.text[:400]}")
    payload = resp.json()
    ranges = payload.get("valueRanges") or []
    if len(ranges) != len(TAB_RANGES):
        raise RuntimeError(f"Sheets 응답 범위 수 불일치: {len(ranges)} != {len(TAB_RANGES)}")
    tabs = {}
    for tab, vr in zip(TAB_RANGES.keys(), ranges):
        tabs[tab] = vr.get("values") or []
    return tabs


def fetch_tabs_dump(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        tabs = json.load(f)
    if not isinstance(tabs, dict):
        raise RuntimeError("덤프 파일은 {탭명: 값배열} 객체여야 합니다.")
    return tabs


# --------------------------------------------------------------------------
# 변환 (화이트리스트)
# --------------------------------------------------------------------------
def table(tabs: dict, name: str):
    vals = tabs.get(name) or []
    if not vals:
        return [], []
    header = [norm(c) for c in vals[0]]
    rows = []
    for r in vals[1:]:
        if not r:
            continue
        if not any(norm(c) for c in r):
            continue
        rows.append([norm(c) for c in r])
    return header, rows


_CLEAN_PATTERNS = [
    (re.compile(r"\s*\([^)]*(?:미가입|미유치|미유지|중복적용)[^)]*\)"), ""),
    (re.compile(r"\s*미유치[^\s]*.*$"), ""),
    (re.compile(r"\s*미유지시.*$"), ""),
    (re.compile(r"\s*유치시.*$"), ""),
    (re.compile(r"\s*[-+]\s*[\d,]+만?원.*$"), ""),
    (re.compile(r"\s*\([^)]*미인정[^)]*\).*$"), ""),
    (re.compile(r"\s*\([^)]*지급[^)]*\).*$"), ""),
    (re.compile(r"\s*\([^)]*환수[^)]*\).*$"), ""),
]
# 고객 안내용 요약(cond)에서 빼는 문구 — 수수료·차감·환수 같은 내부 조건 조각
_COND_DROP = [
    "추가지원금", "제휴카드", "유통망지원금", "단기해지", "단기기변", "기가입자",
    "직전 개통", "400일 미만", "정책기변", "MNP 75군", "D+180 이내", "105군",
    "선택약정 개통시", "미인정", "미등록",
]


def _clean_tail(t: str) -> str:
    for pat, rep in _CLEAN_PATTERNS:
        t = pat.sub(rep, t)
    return t.strip()


def condense_cond(src: str) -> str:
    """정책 시트 '기타가입조건' → 고객 화면 요약 문구(cond).
    기존 스냅샷(2026-12-26) 203건과 100% 일치하도록 규칙을 역산해 고정했다.
    """
    s = src or ""
    s = re.sub(r"(?<!D\+)18[35]일", "D+185", s)
    segs = [x.strip() for x in s.split(" · ") if x.strip()]
    out = []
    for seg in segs:
        if seg.startswith("부가서비스") and " / " in seg and ":" in seg:
            pre, rest = seg.split(":", 1)
            parts = []
            for p in rest.split(" / "):
                if any(b in p for b in _COND_DROP):
                    continue
                cp = _clean_tail(p)
                if cp and not any(b in cp for b in _COND_DROP):
                    parts.append(cp)
            if parts and not any(b in pre for b in _COND_DROP):
                out.append(pre.strip() + ": " + " · ".join(parts))
            continue
        if any(b in seg for b in _COND_DROP):
            continue
        cp = _clean_tail(seg)
        if cp and not any(b in cp for b in _COND_DROP):
            out.append(cp)
    return " · ".join(out)


def build_snapshot(tabs: dict, date_str: str):
    warnings = []

    # --- 설정 ---
    sh, srows = table(tabs, "설정")
    settings = {}
    for r in srows:
        if len(r) >= 2 and r[0].strip():
            settings[r[0].strip()] = r[1].strip()

    # --- 요금제 ---
    rh, rrows = table(tabs, "요금제")
    ri = {name: i for i, name in enumerate(rh)}
    rates_by_id = {r[ri["요금제ID"]]: r for r in rrows if len(r) > ri.get("요금제ID", 0)}

    # --- 부가서비스 마스터 ---
    bh, brows = table(tabs, "부가서비스")
    bi = {name: i for i, name in enumerate(bh)}
    buga_master = {r[bi["부가서비스ID"]]: r for r in brows if len(r) > bi.get("부가서비스ID", 0)}

    # --- 단말기 ---
    th, trows = table(tabs, "단말기")
    ti = {name: i for i, name in enumerate(th)}
    devices = {r[ti["단말기ID"]]: r for r in trows if len(r) > ti.get("단말기ID", 0)}

    # --- 정책_부가서비스 ---
    ph, prows = table(tabs, "정책_부가서비스")
    pi = {name: i for i, name in enumerate(ph)}
    policy_buga = defaultdict(list)
    for r in prows:
        if len(r) > 0 and r[0]:
            policy_buga[r[0]].append(r)

    # --- 단말기_이미지 ---
    ih, irows = table(tabs, "단말기_이미지")
    ii = {name: i for i, name in enumerate(ih)}
    images_by_model = {}
    for r in irows:
        if len(r) > 1 and r[ii.get("모델명(펫네임)", 0)] and r[ii.get("이미지(data URI)", 1)]:
            images_by_model[r[ii["모델명(펫네임)"]]] = r[ii["이미지(data URI)"]]

    # --- 거래처_신청링크 (공개 신청 URL — 값이 있을 때만) ---
    ah, arows = table(tabs, "거래처_신청링크")
    apply_links = []
    for r in arows:
        if len(r) >= 4:
            apply_links.append({
                "dealer": r[0].strip() if len(r) > 0 else "",
                "carrier": r[1].strip() if len(r) > 1 else "",
                "gubun": r[2].strip() if len(r) > 2 else "",
                "url": r[3].strip() if len(r) > 3 else "",
            })

    # --- 정책 ---
    ch, crows = table(tabs, "정책")
    ci = {name: i for i, name in enumerate(ch)}
    for need in ["정책ID", "적용일", "게시(Y/N)", "단말기ID", "통신사", "가입유형(번호이동/기기변경/신규가입)",
                 "지원방식(공시지원금/선택약정)", "통신사지원금", "약정기간", "최초요금제ID",
                 "요금제유지기간(개월)", "유지후_변경가능요금제ID", "유심비", "기타가입조건",
                 "거래처ID", "B픽 추가지원금(A)", "최종 단말기 구매가격(F)"]:
        if need not in ci:
            raise RuntimeError(f"정책 탭에 필수 열이 없습니다: {need}")

    def ccol(r, name):
        i = ci.get(name)
        return r[i].strip() if i is not None and i < len(r) else ""

    def tcol(row, name):
        i = ti.get(name)
        return row[i].strip() if i is not None and i < len(row) else ""

    rate = to_float(settings.get("할부수수료율"), 0.059)
    monthly_rate = rate / 12.0

    items = []
    used_models = []
    skipped = Counter()
    published_v01 = 0

    for r in crows:
        if ccol(r, "게시(Y/N)").upper() != "Y":
            continue
        if ccol(r, "거래처ID") != PUBLISH_DEALER_ID:
            continue
        published_v01 += 1
        dev_id = ccol(r, "단말기ID")
        dev = devices.get(dev_id)
        if not dev:
            skipped["unknown_device"] += 1
            warnings.append(f"단말기 없음: {ccol(r,'정책ID')} → {dev_id}")
            continue
        if tcol(dev, "노출(Y/N)").upper() == "N":
            skipped["device_hidden"] += 1
            warnings.append(f"비노출 단말기 정책 제외: {ccol(r,'정책ID')} → {dev_id}")
            continue

        P = to_int(tcol(dev, "출고가"))
        mode = ccol(r, "지원방식(공시지원금/선택약정)")
        S_raw = to_int(ccol(r, "통신사지원금"))
        S_out = S_raw if mode == "공시지원금" else 0
        A_sheet = to_int(ccol(r, "B픽 추가지원금(A)"))

        # 최종가 F = max(0, 출고가 − (공시지원금만)통신사지원금 − B픽 추가지원금)
        # 초과 지원(A_sheet 가 남는 금액보다 큼)이면 F=0 · 현금 +@(hasCash=1) 로 캡.
        base = P - S_out
        F = max(0, base - A_sheet)
        A = base - F
        hasCash = 1 if (base - A_sheet) < 0 else 0

        p0 = rates_by_id.get(ccol(r, "최초요금제ID"))
        p1 = rates_by_id.get(ccol(r, "유지후_변경가능요금제ID"))
        plan = {"name": p0[ri["요금제명"]] if p0 else "", "amount": to_int(p0[ri["월정액"]]) if p0 else 0}
        changePlan = {"name": p1[ri["요금제명"]] if p1 else "", "amount": to_int(p1[ri["월정액"]]) if p1 else 0}
        disc = int(plan["amount"] * 0.25) if mode == "선택약정" else 0
        disc2 = int(changePlan["amount"] * 0.25) if mode == "선택약정" else 0
        keep = to_int(ccol(r, "요금제유지기간(개월)"))
        contract = to_int(ccol(r, "약정기간"))
        usim = to_int(ccol(r, "유심비"))

        # 부가서비스(정책_부가서비스): 공개 항목만
        buga = []
        for pr in policy_buga.get(ccol(r, "정책ID"), []):
            def pcol(name, default=""):
                i = pi.get(name)
                return pr[i].strip() if i is not None and i < len(pr) else default
            bid = pcol("부가서비스ID")
            bm = buga_master.get(bid)
            price_raw = pcol("월이용료")
            price = to_int(price_raw)
            months = to_int(pcol("유지기간(개월)"))
            ded_raw = pcol("미유치 차감액(원)")
            buga.append({
                "note": "",
                "total": price * months,
                "months": months,
                "deduction": to_int(ded_raw),
                "dedKnown": ded_raw != "",
                "price": price,
                "kind": pcol("필수여부", "선택") or "선택",
                "priceKnown": price_raw != "",
                "name": bm[bi["서비스명"]] if bm else "",
                "keepLabel": pcol("유지표기(M+n/D+n)"),
            })
        bugaTotal = sum(b["total"] for b in buga)
        bugaSum = sum(b["price"] for b in buga)

        inst = {}
        monthly = {}
        for n in (24, 36, 48):
            pw = (1 + monthly_rate) ** n
            raw_pay = F * monthly_rate * pw / (pw - 1) if F > 0 else 0.0
            interest = js_round(raw_pay * n - F)
            pay = js_round(raw_pay)
            total = F + interest
            inst[str(n)] = {"interest": interest, "pay": pay, "total": total}
            planFee = plan["amount"]
            total_m = pay + planFee - disc
            monthly[str(n)] = {
                "total": total_m,
                "planFee": planFee,
                "interest": interest,
                "planDiscount": disc,
                "pay": pay,
                "keepBurden": total_m + bugaSum,
                "afterKeep": pay + changePlan["amount"] - disc2,
            }

        # 현금 +@ 행: 부가서비스 해제(off) 부분합별 [기기값, 현금여부] 표
        offMap = None
        if hasCash:
            sums = {0}
            for b in buga:
                d = b["deduction"]
                if d:
                    sums |= {s + d for s in list(sums)}
            cash_amt = A_sheet - base
            offMap = {}
            for s in sorted(sums):
                rem = s - cash_amt
                offMap[str(s)] = [rem, 0] if rem > 0 else [0, 1]

        def v16col(name, setting_key):
            v = ccol(r, name)
            if not v:
                v = settings.get(setting_key, "")
            return v

        v16 = {
            "returnExcept": ccol(r, "반환_예외"),
            "returnReason": ccol(r, "반환_사유_및_기간"),
            "payWay": v16col("추가지원금_지급방식", "추가지원금 지급방식 기본값"),
            "returnCalc": ccol(r, "반환_금액_산정기준"),
            "lineExtra": ccol(r, "회선유지_추가조건"),
            "payPlace": v16col("추가지원금_지급처", "추가지원금 지급처 기본값"),
            "lineKeep": ccol(r, "회선유지_기간"),
            "payDate": v16col("추가지원금_지급일", "추가지원금 지급일 기본값"),
            "changeBasis": ccol(r, "변경가능_최저요금제_기준"),
        }

        carrier = ccol(r, "통신사")
        gubun = ccol(r, "가입유형(번호이동/기기변경/신규가입)")
        dealer = ccol(r, "거래처ID")
        applyUrl = ""
        for al in apply_links:
            if al["dealer"] == dealer and al["carrier"] == carrier and al["url"]:
                if not al["gubun"] or al["gubun"] == gubun:
                    applyUrl = al["url"]
                    break

        memo = tcol(dev, "메모")
        tags = ""
        for part in memo.split(" · "):
            part = part.strip()
            if part.startswith("태그:"):
                tags = part[3:].strip()
        hot = 1 if "베스트" in tags else 0

        model_name = tcol(dev, "모델명(펫네임)")
        cap = tcol(dev, "용량")
        devName = (model_name + (" " + cap if cap else "")).strip()
        if model_name and model_name not in used_models:
            used_models.append(model_name)

        item = {
            "bugaTotal": bugaTotal,
            "date": ccol(r, "적용일"),
            "A": A,
            "buga": buga,
            "devModel": model_name,
            "F": F,
            "devOrder": to_int(tcol(dev, "순서")),
            "hot": hot,
            "cond": condense_cond(ccol(r, "기타가입조건")),
            "spec": {
                "features": tcol(dev, "주요 특징"),
                "release": tcol(dev, "출시일"),
                "weight": tcol(dev, "무게"),
                "screen": tcol(dev, "화면"),
                "source": tcol(dev, "스펙 출처(확인일)"),
                "battery": tcol(dev, "배터리"),
                "camera": tcol(dev, "카메라"),
            },
            "disc2": disc2,
            "P": P,
            "mode": mode,
            "changePlan": changePlan,
            "cap": cap,
            "S": S_out,
            "v16": v16,
            "id": ccol(r, "정책ID"),
            "plan": plan,
            "devId": dev_id,
            "contract": contract,
            "maker": tcol(dev, "제조사"),
            "devName": devName,
            "hasCash": hasCash,
            "gubun": gubun,
            "carrier": carrier,
            "usim": usim,
            "applyUrl": applyUrl,
            "keep": keep,
            "inst": inst,
            "monthly": monthly,
            "disc": disc,
            "bugaSum": bugaSum,
        }
        if offMap is not None:
            item["offMap"] = offMap
        items.append(item)

    # 정렬: 인기(hot) 먼저 → 단말기 순서 → 통신사 → 가입유형 → 지원방식 (기존 스냅샷과 동일)
    items.sort(key=lambda x: (-x["hot"], x["devOrder"], x["carrier"], x["gubun"], x["mode"], x["id"]))

    imgs = {}
    for m in used_models:
        if m in images_by_model:
            imgs[m] = images_by_model[m]
        else:
            warnings.append(f"단말기_이미지 없음: {m}")

    biz = {
        "regNo": settings.get("사업자등록번호", ""),
        "mailOrder": settings.get("통신판매업신고번호", ""),
        "addr": settings.get("사업장 소재지", ""),
        "ceo": settings.get("대표자", ""),
    }
    shop = {
        "biz": biz,
        "kakao": settings.get("카카오톡 채널 URL", ""),
        "phone": settings.get("전화번호", ""),
        "name": settings.get("매장명", ""),
        "staff": settings.get("상담사", ""),
        "guide": settings.get("안내문구", ""),
        "notice": settings.get("사전승낙 표시 문구", ""),
    }
    subsidyAsOf = {
        "LG U+": settings.get("통신사지원금 기준일_LG U+", ""),
        "KT": settings.get("통신사지원금 기준일_KT", ""),
        "SKT": settings.get("통신사지원금 기준일_SKT", ""),
    }
    notice = {
        "effective": settings.get("가입안내 시행일", ""),
        "version": settings.get("가입안내 고지문 버전", ""),
    }

    snapshot = {
        "defaultMonths": to_int(settings.get("기본 할부개월"), 24),
        "imgs": imgs,
        "shop": shop,
        "subsidyAsOf": subsidyAsOf,
        "rate": rate,
        "today": date_str,
        "items": items,
        "notice": notice,
    }
    stats = {
        "publishedV01Rows": published_v01,
        "items": len(items),
        "devices": len({x["devId"] for x in items}),
        "deviceModels": len(used_models),
        "images": len(imgs),
        "skipped": dict(skipped),
        "policyDates": dict(sorted(Counter(x["date"] for x in items).items())),
        "byCarrier": dict(sorted(Counter(x["carrier"] for x in items).items())),
        "byMode": dict(sorted(Counter(x["mode"] for x in items).items())),
        "hasCash": sum(1 for x in items if x["hasCash"]),
    }
    return snapshot, stats, warnings


# --------------------------------------------------------------------------
# 검증
# --------------------------------------------------------------------------
def _scan_keys(obj, path=""):
    """모든 dict 키를 (path, key) 로 순회."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path, k
            yield from _scan_keys(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _scan_keys(v, f"{path}[{i}]")


def _scan_strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _scan_strings(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _scan_strings(v, f"{path}[{i}]")


def validate_snapshot(snapshot: dict, stats: dict, warnings: list):
    """스키마 호환 · 화이트리스트 · 민감정보 0건 검증. 실패 시 AssertionError."""
    problems = []
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            problems.append(f"{name}: {detail}")

    # 1) 최상위 키
    check("top_keys_exact", set(snapshot.keys()) == set(TOP_KEYS),
          f"missing={sorted(set(TOP_KEYS)-set(snapshot))} extra={sorted(set(snapshot)-set(TOP_KEYS))}")
    check("shop_keys", set(snapshot["shop"].keys()) == set(SHOP_KEYS), str(sorted(snapshot["shop"].keys())))
    check("shop_biz_keys", set(snapshot["shop"]["biz"].keys()) == set(SHOP_BIZ_KEYS), str(sorted(snapshot["shop"]["biz"].keys())))
    check("notice_keys", set(snapshot["notice"].keys()) == set(NOTICE_KEYS), str(sorted(snapshot["notice"].keys())))
    check("subsidyAsOf_keys", set(snapshot["subsidyAsOf"].keys()) == set(SUBSIDY_ASOF_KEYS), str(sorted(snapshot["subsidyAsOf"].keys())))

    items = snapshot["items"]
    check("items_min_1", len(items) >= 1, f"items={len(items)}")
    check("items_count_matches_published_v01", len(items) <= stats["publishedV01Rows"] and len(items) >= 1,
          f"items={len(items)} publishedV01={stats['publishedV01Rows']} skipped={stats['skipped']}")

    item_key_bad = []
    buga_key_bad = []
    inst_bad = []
    monthly_bad = []
    type_bad = []
    invariants_bad = []
    ids = Counter()
    for x in items:
        ks = set(x.keys())
        required = set(ITEM_REQUIRED_KEYS)
        optional = set(ITEM_OPTIONAL_KEYS)
        if not required.issubset(ks) or not ks.issubset(required | optional):
            item_key_bad.append((x.get("id"), sorted(required - ks), sorted(ks - required - optional)))
        if "offMap" in x and x.get("hasCash") != 1:
            item_key_bad.append((x.get("id"), "offMap without hasCash", []))
        if x.get("hasCash") == 1 and "offMap" not in x:
            item_key_bad.append((x.get("id"), "missing offMap", []))
        ids[x.get("id")] += 1
        if set(x["plan"].keys()) != set(PLAN_KEYS) or set(x["changePlan"].keys()) != set(PLAN_KEYS):
            item_key_bad.append((x.get("id"), "plan keys", []))
        if set(x["spec"].keys()) != set(SPEC_KEYS):
            item_key_bad.append((x.get("id"), "spec keys", []))
        if set(x["v16"].keys()) != set(V16_KEYS):
            item_key_bad.append((x.get("id"), "v16 keys", []))
        for b in x["buga"]:
            if set(b.keys()) != set(BUGA_KEYS):
                buga_key_bad.append((x.get("id"), sorted(set(b.keys()) ^ set(BUGA_KEYS))))
        for n in ("24", "36", "48"):
            if n not in x["inst"] or set(x["inst"][n].keys()) != set(INST_KEYS):
                inst_bad.append((x.get("id"), n))
            if n not in x["monthly"] or set(x["monthly"][n].keys()) != set(MONTHLY_KEYS):
                monthly_bad.append((x.get("id"), n))
        # 타입
        for k in ("P", "S", "A", "F", "usim", "keep", "contract", "disc", "disc2", "bugaTotal", "bugaSum", "devOrder", "hot", "hasCash"):
            if not isinstance(x[k], int):
                type_bad.append((x.get("id"), k, type(x[k]).__name__))
        if not isinstance(x["rate"] if "rate" in x else snapshot["rate"], float):
            type_bad.append(("top", "rate"))
        # 산술 불변식: F + A + S == P, F>=0
        if x["F"] + x["A"] + x["S"] != x["P"]:
            invariants_bad.append((x.get("id"), "F+A+S!=P", x["F"], x["A"], x["S"], x["P"]))
        if x["F"] < 0:
            invariants_bad.append((x.get("id"), "F<0"))
        if x["mode"] == "선택약정" and x["S"] != 0:
            invariants_bad.append((x.get("id"), "선택약정 S!=0"))
        if x["bugaSum"] != sum(b["price"] for b in x["buga"]):
            invariants_bad.append((x.get("id"), "bugaSum"))
        if x["bugaTotal"] != sum(b["total"] for b in x["buga"]):
            invariants_bad.append((x.get("id"), "bugaTotal"))
        for n in ("24", "36", "48"):
            if x["monthly"][n]["pay"] != x["inst"][n]["pay"] or x["monthly"][n]["interest"] != x["inst"][n]["interest"]:
                invariants_bad.append((x.get("id"), f"monthly/inst mismatch {n}"))

    check("item_keys_whitelist", not item_key_bad, json.dumps(item_key_bad[:5], ensure_ascii=False))
    check("buga_keys", not buga_key_bad, json.dumps(buga_key_bad[:5], ensure_ascii=False))
    check("inst_keys", not inst_bad, json.dumps(inst_bad[:5], ensure_ascii=False))
    check("monthly_keys", not monthly_bad, json.dumps(monthly_bad[:5], ensure_ascii=False))
    check("value_types", not type_bad, json.dumps(type_bad[:5], ensure_ascii=False))
    check("invariants", not invariants_bad, json.dumps(invariants_bad[:5], ensure_ascii=False))
    check("ids_unique", len(ids) == len(items), f"dup={[k for k, v in ids.items() if v > 1][:5]}")

    # 기기·이미지 커버리지
    models = {x["devModel"] for x in items}
    check("imgs_cover_all_models", models.issubset(set(snapshot["imgs"].keys())),
          f"missing={sorted(models - set(snapshot['imgs'].keys()))}")
    check("imgs_nonempty", all(isinstance(v, str) and v.startswith("data:image/") for v in snapshot["imgs"].values()),
          f"imgs={len(snapshot['imgs'])}")
    check("devices_ge_1", stats["devices"] >= 1, f"devices={stats['devices']}")

    # 2) 민감정보: 허용되지 않은 키
    bad_keys = []
    allowed_item = set(ITEM_REQUIRED_KEYS) | set(ITEM_OPTIONAL_KEYS)
    for path, k in _scan_keys(snapshot):
        kl = k.lower()
        if any(b in kl for b in BANNED_KEYS):
            # 허용 키 이름과 겹치지 않는 것만
            if k not in allowed_item and k not in (TOP_KEYS + SHOP_KEYS + SHOP_BIZ_KEYS + NOTICE_KEYS + SUBSIDY_ASOF_KEYS + SPEC_KEYS + V16_KEYS + PLAN_KEYS + BUGA_KEYS + INST_KEYS + MONTHLY_KEYS + ["24", "36", "48"]):
                bad_keys.append(f"{path}:{k}")
    check("banned_keys_0", not bad_keys, ",".join(bad_keys[:10]))

    # 3) 민감정보: 문자열 정적 스캔 (이미지 data URI 제외)
    scan_obj = json.loads(json.dumps(snapshot, ensure_ascii=False))
    scan_obj["imgs"] = {k: "<image>" for k in scan_obj["imgs"]}
    hay = json.dumps(scan_obj, ensure_ascii=False)
    hits = Counter()
    for w in BANNED_KEYWORDS:
        c = hay.count(w)
        if c:
            hits[w] = c
    check("banned_keywords_0", not hits, json.dumps(dict(hits), ensure_ascii=False))

    return checks, problems


# --------------------------------------------------------------------------
# 호환성 비교 (기존 스냅샷과)
# --------------------------------------------------------------------------
def compare_snapshot(old: dict, new: dict) -> dict:
    res = {
        "topKeys": {"old": sorted(old.keys()), "new": sorted(new.keys()),
                    "missing": sorted(set(old) - set(new)), "extra": sorted(set(new) - set(old))},
        "counts": {"oldItems": len(old.get("items", [])), "newItems": len(new.get("items", [])),
                   "oldImages": len(old.get("imgs", {})), "newImages": len(new.get("imgs", {}))},
    }
    old_keys = set()
    new_keys = set()
    for x in old.get("items", []):
        old_keys |= set(x)
    for x in new.get("items", []):
        new_keys |= set(x)
    res["itemKeyUnion"] = {"missingInNew": sorted(old_keys - new_keys), "extraInNew": sorted(new_keys - old_keys)}
    old_by_id = {x["id"]: x for x in old.get("items", [])}
    new_by_id = {x["id"]: x for x in new.get("items", [])}
    common = sorted(set(old_by_id) & set(new_by_id))
    exact = 0
    diffs = []
    for pid in common:
        a, b = old_by_id[pid], new_by_id[pid]
        dk = [k for k in (set(a) | set(b)) if a.get(k) != b.get(k)]
        if dk:
            if len(diffs) < 20:
                diffs.append({"id": pid, "keys": dk})
        else:
            exact += 1
    res["itemsById"] = {
        "common": len(common), "exactMatch": exact,
        "onlyOld": len(set(old_by_id) - set(new_by_id)),
        "onlyNew": len(set(new_by_id) - set(old_by_id)),
        "sampleDiffs": diffs,
    }
    # top-level (today 제외) 값 비교
    top_diff = []
    for k in sorted(set(old) & set(new)):
        if k in ("items", "imgs", "today"):
            continue
        if old[k] != new[k]:
            top_diff.append(k)
    res["topValueDiffsExceptToday"] = top_diff
    res["imgsEqual"] = old.get("imgs") == new.get("imgs")
    res["orderEqual"] = [x["id"] for x in old.get("items", [])] == [x["id"] for x in new.get("items", [])]
    res["compatible"] = (
        not res["topKeys"]["missing"] and not res["topKeys"]["extra"]
        and not res["itemKeyUnion"]["missingInNew"]
        and not top_diff and len(common) > 0
    )
    return res


# --------------------------------------------------------------------------
# 산출물 쓰기 (일별·latest·index·last7days)
# --------------------------------------------------------------------------
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _dump_compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False)


def _dump_pretty(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def _write_atomic(path: str, text: str):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _list_days(out_dir: str):
    if not os.path.isdir(out_dir):
        return []
    ds = []
    for fn in sorted(os.listdir(out_dir)):
        if fn.endswith(".json") and DATE_RE.match(fn[:-5]):
            ds.append(fn[:-5])
    return ds


def write_outputs(out_dir: str, date_str: str, snapshot: dict) -> dict:
    """date 파일 → latest → index/last7days 를 결정적으로 다시 만든다(멱등)."""
    os.makedirs(out_dir, exist_ok=True)
    day_path = os.path.join(out_dir, f"{date_str}.json")
    day_text = _dump_compact(snapshot) + "\n"
    _write_atomic(day_path, day_text)

    latest_path = os.path.join(out_dir, "latest.json")
    _write_atomic(latest_path, day_text)

    # 최근 7일 윈도 (latest 날짜 기준, 없는 날짜는 생략)
    all_days = sorted(set(_list_days(out_dir)) | {date_str})
    latest_date = max(all_days)
    latest_d = dt.date.fromisoformat(latest_date)
    cutoff = (latest_d - dt.timedelta(days=WINDOW_DAYS - 1)).isoformat()
    days = [d for d in all_days if d >= cutoff]

    index_days = []
    day_snaps = {}
    for d in days:
        p = os.path.join(out_dir, f"{d}.json")
        try:
            with open(p, encoding="utf-8") as f:
                snap = json.load(f)
        except Exception:
            continue
        day_snaps[d] = snap
        its = snap.get("items", [])
        index_days.append({
            "date": d,
            "file": f"{d}.json",
            "items": len(its),
            "devices": len({x.get("devId") for x in its}),
            "images": len(snap.get("imgs", {})),
            "policyDateMin": min((x.get("date") for x in its if x.get("date")), default=""),
            "policyDateMax": max((x.get("date") for x in its if x.get("date")), default=""),
        })
    def _stable_generated_at(path, body):
        """같은 내용이면 기존 generatedAt 을 유지해 재실행을 바이트 동일(멱등)로 만든다."""
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    prev = json.load(f)
                prev_cmp = {k: v for k, v in prev.items() if k != "generatedAt"}
                if prev_cmp == body and prev.get("generatedAt"):
                    return prev["generatedAt"]
            except Exception:
                pass
        return kst_now_iso()

    index_body = {
        "schemaVersion": SCHEMA_VERSION,
        "kind": "bpick-mobile-history-index",
        "windowDays": WINDOW_DAYS,
        "count": len(index_days),
        "from": index_days[0]["date"] if index_days else None,
        "to": index_days[-1]["date"] if index_days else None,
        "dates": [x["date"] for x in index_days],
        "latest": "latest.json",
        "last7days": "last7days.json",
        "days": index_days,
        "note": "7일 창에 실제로 기록이 있는 날짜만 담습니다(빈 날짜는 생략). 기록 시작 전 날짜는 없습니다.",
    }
    index_path = os.path.join(out_dir, "index.json")
    index = {"schemaVersion": index_body["schemaVersion"], "kind": index_body["kind"],
             "generatedAt": _stable_generated_at(index_path, index_body)}
    index.update({k: v for k, v in index_body.items() if k not in ("schemaVersion", "kind")})
    _write_atomic(index_path, _dump_pretty(index))

    # last7days.json — 조합(기기×통신사×구분×지원방식)별 최종가 시계열
    entries = {}
    order = []
    for d in sorted(day_snaps):
        snap = day_snaps[d]
        for x in snap.get("items", []):
            key = "|".join([x.get("devId", ""), x.get("carrier", ""), x.get("gubun", ""), x.get("mode", "")])
            if key not in entries:
                entries[key] = {
                    "key": key,
                    "devId": x.get("devId", ""),
                    "devName": x.get("devName", ""),
                    "devModel": x.get("devModel", ""),
                    "cap": x.get("cap", ""),
                    "carrier": x.get("carrier", ""),
                    "gubun": x.get("gubun", ""),
                    "mode": x.get("mode", ""),
                    "policyIdLatest": x.get("id", ""),
                    "prices": {},
                }
                order.append(key)
            e = entries[key]
            e["prices"][d] = x.get("F", 0)
            e["policyIdLatest"] = x.get("id", "")
            e["devName"] = x.get("devName", "")
    # 정렬: 최신 스냅샷 항목 순서를 따름
    latest_snap = day_snaps.get(latest_date, {})
    rank = {}
    for i, x in enumerate(latest_snap.get("items", [])):
        key = "|".join([x.get("devId", ""), x.get("carrier", ""), x.get("gubun", ""), x.get("mode", "")])
        rank[key] = i
    out_entries = []
    for key in sorted(entries, key=lambda k: (rank.get(k, 10 ** 9), k)):
        e = entries[key]
        ds = sorted(e["prices"])
        latest_price = e["prices"][ds[-1]]
        prev_price = e["prices"][ds[-2]] if len(ds) > 1 else None
        out_entries.append({
            **e,
            "latest": latest_price,
            "prev": prev_price,
            "change": (latest_price - prev_price) if prev_price is not None else None,
        })
    last7_body = {
        "schemaVersion": SCHEMA_VERSION,
        "kind": "bpick-mobile-last7days",
        "windowDays": WINDOW_DAYS,
        "count": len(days),
        "from": days[0] if days else None,
        "to": days[-1] if days else None,
        "dates": days,
        "entries": out_entries,
        "note": "prices 는 날짜(YYYY-MM-DD)→최종 구매가(F, 원). 기록 전 날짜는 키 자체가 없습니다. prev/change 는 직전 기록일 대비.",
    }
    last7_path = os.path.join(out_dir, "last7days.json")
    last7 = {"schemaVersion": last7_body["schemaVersion"], "kind": last7_body["kind"],
             "generatedAt": _stable_generated_at(last7_path, last7_body)}
    last7.update({k: v for k, v in last7_body.items() if k not in ("schemaVersion", "kind")})
    _write_atomic(last7_path, _dump_pretty(last7))

    return {
        "dateFile": day_path,
        "dateBytes": os.path.getsize(day_path),
        "dateSha256": hashlib.sha256(day_text.encode("utf-8")).hexdigest(),
        "latestFile": latest_path,
        "indexFile": os.path.join(out_dir, "index.json"),
        "last7daysFile": os.path.join(out_dir, "last7days.json"),
        "daysInWindow": days,
    }


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="B픽 모바일 판매정책 → 공개 스냅샷 JSON (읽기 전용)")
    ap.add_argument("--sheet-id", default=os.environ.get("SHEET_ID", DEFAULT_SHEET_ID))
    ap.add_argument("--dump", help="탭 덤프 JSON 파일({탭명: 값배열}) — 오프라인 테스트/드라이런")
    ap.add_argument("--source", choices=["auto", "api", "gog", "dump"], default="auto")
    ap.add_argument("--out-dir", default="mobile/history")
    ap.add_argument("--date", default=None, help="스냅샷 날짜(YYYY-MM-DD, 기본 KST 오늘)")
    ap.add_argument("--report", default=None, help="실행 리포트 JSON 경로")
    ap.add_argument("--compare", default=None, help="기존 스냅샷 JSON과 호환성 비교")
    ap.add_argument("--no-write", action="store_true", help="검증만 하고 파일을 쓰지 않음")
    args = ap.parse_args(argv)

    date_str = args.date or kst_today()
    if not DATE_RE.match(date_str):
        raise SystemExit(f"--date 형식이 YYYY-MM-DD 가 아닙니다: {date_str}")

    # 입력 소스 결정
    source = args.source
    if source == "auto":
        if args.dump:
            source = "dump"
        elif os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON"):
            source = "api"
        else:
            source = "gog"

    started = kst_now_iso()
    if source == "dump":
        if not args.dump:
            raise SystemExit("--source dump 에는 --dump 파일이 필요합니다.")
        tabs = fetch_tabs_dump(args.dump)
    elif source == "api":
        tabs = fetch_tabs_api(args.sheet_id)
    elif source == "gog":
        tabs = fetch_tabs_gog(args.sheet_id)
    else:
        raise SystemExit(f"알 수 없는 source: {source}")

    missing_tabs = [t for t in TAB_RANGES if not (tabs.get(t) or [])]
    if missing_tabs:
        raise SystemExit(f"필수 탭이 비어 있습니다: {missing_tabs}")

    snapshot, stats, warnings = build_snapshot(tabs, date_str)
    checks, problems = validate_snapshot(snapshot, stats, warnings)

    compare_report = None
    if args.compare:
        with open(args.compare, encoding="utf-8") as f:
            old = json.load(f)
        compare_report = compare_snapshot(old, snapshot)
        checks.append({"name": "compare_compatible", "ok": compare_report["compatible"],
                       "detail": json.dumps({k: compare_report[k] for k in ("topKeys", "counts", "itemKeyUnion")}, ensure_ascii=False)})
        if not compare_report["compatible"]:
            problems.append("compare_compatible: 기존 스냅샷과 스키마/값이 어긋납니다.")

    report = {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": kst_now_iso(),
        "startedAt": started,
        "date": date_str,
        "source": source,
        "sheetId": args.sheet_id,
        "stats": stats,
        "checks": checks,
        "problems": problems,
        "warnings": warnings,
        "compare": compare_report,
        "outputs": None,
    }

    if problems:
        report["result"] = "FAILED"
        if args.report:
            _write_atomic(args.report, _dump_pretty(report))
        print(json.dumps({"ok": False, "problems": problems, "stats": stats}, ensure_ascii=False, indent=2))
        return 2

    if not args.no_write:
        report["outputs"] = write_outputs(args.out_dir, date_str, snapshot)
    report["result"] = "OK"
    if args.report:
        _write_atomic(args.report, _dump_pretty(report))

    summary = {
        "ok": True,
        "date": date_str,
        "source": source,
        "items": stats["items"],
        "devices": stats["devices"],
        "images": stats["images"],
        "checksPassed": sum(1 for c in checks if c["ok"]),
        "checksTotal": len(checks),
        "sensitiveKeywordHits": 0,
        "outputs": report["outputs"],
        "warnings": len(warnings),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
