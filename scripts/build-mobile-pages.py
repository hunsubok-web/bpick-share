#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B픽 휴대폰 기종별 조건 가이드 정적 페이지 빌더 (꽁폰 벤치마킹 3번).

`data/mobile-snapshot.json` (window.__BPICK_MOBILE_SNAPSHOT__ 추출본)을 읽어
`mobile-guide/` 아래에 정적 HTML 을 생성한다.

    python3 scripts/build-mobile-pages.py \
        --snapshot data/mobile-snapshot.json \
        --out mobile-guide \
        --history data/last7days.json \
        --noindex

생성 구성:
    mobile-guide/index.html                          인덱스(허브 목록) 1개
    mobile-guide/{device-slug}/index.html            기종 허브 (스냅샷의 devId 수 = 22종)
    mobile-guide/{device-slug}/{carrier}/{gubun}/index.html
                                                     실제 스냅샷에 존재하는 조합만
    mobile-guide/assets/guide.css · guide.js         공용 스타일·스크립트
    mobile-guide/assets/devices/{device-slug}.webp   기종 이미지 (스냅샷 imgs)

CLI:
    --snapshot PATH   스냅샷 JSON (extract-mobile-snapshot.py 출력 또는 원문 스냅샷 JSON)
    --out DIR         출력 디렉터리 (기본: mobile-guide)
    --history PATH    선택. 지난 7일 가격 기록 JSON.
                      든든22 일별 스냅샷 산출물 last7days.json(kind: bpick-mobile-last7days,
                      key "devId|carrier|gubun|mode", prices{날짜: 최종 구매가})을 직접 읽고,
                      기존 bpick-mobile-price-history/1 도 읽는다.
                      없거나 비어 있으면 "매일 가격 기록 수집 시작 전"
    --noindex         모든 페이지에 <meta name="robots" content="noindex, nofollow"> (기본값은 DEFAULT_NOINDEX)
    --indexable       모든 페이지에 <meta name="robots" content="index, follow"> (noindex 해제)
    --report PATH     선택. 빌드 결과 요약 JSON 저장 (자동 갱신 작업 기록용)
    --force           출력 디렉터리가 이 빌더의 결과물이 아니어도 비우고 다시 만든다

자주 바꾸는 값은 아래 상수 블록에 모아 두었다.
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import math
import re
import shutil
import sys
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

# ════════════════════════════════════════════════════════════════════════
# 자주 바꾸는 상수 (여기만 고치면 됩니다)
# ════════════════════════════════════════════════════════════════════════

# 자급제+알뜰폰 24개월 총비용 비교에 쓰는 알뜰폰 월 요금 가정값 (원/월)
MVNO_MONTHLY_COST = 20000

# 24개월 총비용 비교의 요금제 기간 가정 (2027-01-02 rev2):
#   처음 PLAN_KEEP_MONTHS 개월(D+185)은 스냅샷의 plan.amount 요금제를 유지하고,
#   나머지 PLAN_LOWER_MONTHS 개월은 changePlan.amount(하향선: 변경 가능 최저 요금제)로 내린다고 가정한다.
#   하향선(changePlan.amount)이 없는 항목은 숫자를 지어내지 않고 24개월 유지 기준으로 계산한다.
PLAN_KEEP_MONTHS = 6
PLAN_LOWER_MONTHS = 24 - PLAN_KEEP_MONTHS

# 최저 조건과 다음 조건의 24개월 총비용 차이가 이 값(원)보다 작으면
# '가장 저렴' 노란 강조(배지·테두리·진한 결론 상자)를 하지 않고 차액만 부드럽게 표시한다.
BEST_MARGIN_THRESHOLD = 30000

# True → 모든 생성 페이지에 noindex, nofollow. False → 검색 허용(index, follow).
# CLI 의 --noindex / --indexable 로 이 값보다 우선 지정할 수 있다.
DEFAULT_NOINDEX = True

ROBOTS_NOINDEX = "noindex, nofollow"
ROBOTS_INDEXABLE = "index, follow"

# ════════════════════════════════════════════════════════════════════════
# 고정 값
# ════════════════════════════════════════════════════════════════════════

GUIDE_DIR_NAME = "mobile-guide"
BRAND_NAME = "다쏜다 B픽통신점"
GUIDE_TITLE = "휴대폰 기종별 조건 가이드"
DEFAULT_KAKAO_URL = "https://pf.kakao.com/_TxfqQn"
SITE_BASE_URL = "https://bpickmall.co.kr"  # 참고용 (canonical 미사용)

KST = timezone(timedelta(hours=9))

CARRIER_ORDER = ["SKT", "KT", "LG U+"]
GUBUN_ORDER = ["번호이동", "기기변경"]
MODE_ORDER = ["공시지원금", "선택약정"]
MODE_KEY = {"공시지원금": "gongsi", "선택약정": "select"}
MODE_LABEL = {"공시지원금": "공시지원금", "선택약정": "선택약정 25%"}
MODE_TAB_SUB = {"공시지원금": "단말기 지원금", "선택약정": "요금제 25% 할인"}
MODE_PARTICLE = {"공시지원금": "이", "선택약정 25%": "가", "자급제+알뜰폰(가정)": "이"}
CARRIER_SLUG = {"SKT": "skt", "KT": "kt", "LG U+": "lguplus"}
CARRIER_CSS = {"SKT": "cb-skt", "KT": "cb-kt", "LG U+": "cb-lgu"}
GUBUN_SLUG = {"번호이동": "number-move", "기기변경": "device-change"}

# 기종 이름(한글) → URL 슬러그용 영문 토큰. 새 기종이 들어오면 여기에 토큰을 추가한다.
DEVICE_TOKEN_MAP = {
    "갤럭시": "galaxy",
    "아이폰": "iphone",
    "울트라": "ultra",
    "플러스": "plus",
    "프로": "pro",
    "맥스": "max",
    "플립": "flip",
    "폴드": "fold",
    "엣지": "edge",
    "에어": "air",
    "듀오": "duo",
}

GENERATED_MARKER = "<!-- BPICK-MOBILE-GUIDE:generated -->"
FAVICON_URI = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Crect width='64' height='64' rx='14' fill='%230B1B33'/%3E"
    "%3Ctext x='32' y='45' font-size='38' font-weight='800' text-anchor='middle' "
    "fill='%23FFFFFF' font-family='Arial,Helvetica,sans-serif'%3EB%3C/text%3E%3C/svg%3E"
)
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]


# ════════════════════════════════════════════════════════════════════════
# 작은 도우미
# ════════════════════════════════════════════════════════════════════════

def esc(value) -> str:
    return html_lib.escape("" if value is None else str(value), quote=True)


def num(value, default=0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def won(value) -> str:
    return f"{num(value):,}"


def short_date(value) -> str:
    """'2026-12-18' → '26.12.18' (라이브 앱의 shortDate 와 같은 표기)."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(value or "").strip())
    return f"{m.group(1)[2:]}.{m.group(2)}.{m.group(3)}" if m else ""


def per_day(final_price) -> int:
    """최종가 ÷ 24 ÷ 30, 반올림."""
    f = num(final_price)
    return int((Decimal(f) / Decimal(720)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def slugify_device(model: str) -> str:
    s = str(model or "")
    s = s.replace("+", " plus ")
    for k in sorted(DEVICE_TOKEN_MAP, key=len, reverse=True):
        # 원본에 이미 단어 사이 공백이 있으므로 토큰은 공백 없이 치환한다 (예: 폴드8 → fold8)
        s = s.replace(k, DEVICE_TOKEN_MAP[k])
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "device"


def carrier_slug(carrier: str) -> str:
    return CARRIER_SLUG.get(carrier) or re.sub(r"[^a-z0-9]+", "-", str(carrier).lower()).strip("-") or "carrier"


def gubun_slug(gubun: str) -> str:
    return GUBUN_SLUG.get(gubun) or re.sub(r"[^a-z0-9]+", "-", str(gubun).lower()).strip("-") or "gubun"


def has_cash(item) -> bool:
    return num(item.get("hasCash")) > 0


def l0_of(item) -> int:
    """기기값 기준액: 공시는 출고가−통신사지원금, 선택약정은 출고가."""
    if item.get("mode") == "선택약정":
        return num(item.get("P"))
    return max(0, num(item.get("P")) - num(item.get("S")))


def cash_state_at(item, off: int):
    """부가서비스 미가입 추가금 합(off)에 따른 (기기값, +@ 여부).

    라이브 앱(V1.15.2) offStateAt 과 같은 규칙:
      · hasCash 가 아니면 F + off
      · hasCash 면 offMap[off] = [F2, cash2], 없으면 off 이하 가장 큰 키의 값
    """
    if not has_cash(item):
        return num(item.get("F")) + num(off), False
    off_map = item.get("offMap") or {}
    rec = off_map.get(str(off))
    if rec is None:
        best_key, best_val = -1, None
        for k, v in off_map.items():
            try:
                kn = int(k)
            except (TypeError, ValueError):
                continue
            if kn <= off and kn > best_key:
                best_key, best_val = kn, v
        rec = best_val if best_val is not None else [0, 1]
    return num(rec[0]), num(rec[1]) > 0


def bpick_support_shown(item, f_state: int) -> int:
    """가격 분해에 표시할 B픽 추가지원금 (현금 +@ 상품은 라이브 앱 dispA 와 동일하게 L0−기기값)."""
    if has_cash(item):
        return max(0, l0_of(item) - num(f_state))
    return num(item.get("A"))


def buga24_of(item) -> int:
    total = 0
    for b in item.get("buga") or []:
        if not b.get("priceKnown"):
            continue
        months = num(b.get("months"))
        if months > 0:
            total += num(b.get("price")) * min(months, 24)
    return total


def plan_amount_of(item) -> int:
    plan = item.get("plan") or {}
    return num(plan.get("amount"))


def plan_discount_of(item) -> int:
    return num(item.get("disc")) if item.get("mode") == "선택약정" else 0


def change_plan_amount_of(item) -> int:
    c = item.get("changePlan") or {}
    return num(c.get("amount"))


def change_plan_name_of(item) -> str:
    c = item.get("changePlan") or {}
    return str(c.get("name") or "").strip()


def has_change_plan(item) -> bool:
    """하향선(변경 가능 최저 요금제) 금액이 스냅샷에 있는지."""
    return change_plan_amount_of(item) > 0


def quarter_discount(amount: int) -> int:
    """선택약정 25% 요금할인(원금의 25%, 원 단위 반올림 half-up)."""
    return int((Decimal(num(amount)) * Decimal("0.25")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def plan_total_24(item) -> dict:
    """24개월 요금제 비용을 '6개월(D+185) 유지 + 하향선 요금제 18개월' 가정으로 계산.

    · 공시지원금: plan.amount × 6 + changePlan.amount × 18
    · 선택약정 25%: (plan.amount − disc) × 6 + (changePlan.amount − disc2) × 18
      스냅샷 disc/disc2 는 각각 plan.amount·changePlan.amount 의 25%(원 단위)이며
      round(amount × 0.75) 와 같은 값이다(현재 스냅샷 98/98 일치, 빌드 리포트에 기록).
      disc/disc2 가 없으면 같은 25% 규칙으로 계산한다.
    · 하향선(changePlan.amount)이 없으면 24개월 유지 기준(같은 요금제 24개월)으로 계산하고,
      표에는 '하향선 정보 없음 — 24개월 유지 기준' 이라고 명시한다.
    """
    mode = item.get("mode")
    pa = plan_amount_of(item)
    ca = change_plan_amount_of(item)
    has_change = ca > 0
    if mode == "선택약정":
        pd = num(item.get("disc"))
        if pd <= 0:
            pd = quarter_discount(pa)
        first_monthly = max(0, pa - pd)
        if has_change:
            cd = num(item.get("disc2"))
            if cd <= 0:
                cd = quarter_discount(ca)
            rest_monthly = max(0, ca - cd)
        else:
            rest_monthly = first_monthly
    else:
        first_monthly = pa
        rest_monthly = ca if has_change else pa
    first6 = first_monthly * PLAN_KEEP_MONTHS
    rest18 = rest_monthly * PLAN_LOWER_MONTHS
    return {
        "mode": mode,
        "has_change": has_change,
        "change_name": change_plan_name_of(item) if has_change else "",
        "first_monthly": first_monthly,
        "rest_monthly": rest_monthly,
        "first6": first6,
        "rest18": rest18,
        "total": first6 + rest18,
        "keep_months": PLAN_KEEP_MONTHS,
        "lower_months": PLAN_LOWER_MONTHS,
    }


def total24_cash(item, f_state=None, buga24=None) -> int:
    """24개월 총비용 비교(일시불 기준·할부이자 제외 가정치 · 6개월 유지 + 하향선 18개월)."""
    if f_state is None:
        f_state = num(item.get("F"))
    if buga24 is None:
        buga24 = buga24_of(item)
    return num(f_state) + plan_total_24(item)["total"] + num(buga24)


def mvno_total24(device_price) -> int:
    return num(device_price) + MVNO_MONTHLY_COST * 24


def keep_text(item) -> str | None:
    k = num(item.get("keep"))
    if not k:
        return None
    if k == 6:
        return "6개월 (D+185)"
    return f"{k}개월"


def change_plan_text(item) -> str | None:
    c = item.get("changePlan") or {}
    name = str(c.get("name") or "").strip()
    amount = c.get("amount")
    if not name and not amount:
        return None
    if name and amount:
        return f"<b>{esc(name)}</b> 월 {won(amount)}원 이상"
    if name:
        return f"<b>{esc(name)}</b> 이상"
    return f"월 {won(amount)}원 이상"


def tax_phone_ok(kakao: str) -> str:
    k = str(kakao or DEFAULT_KAKAO_URL).strip()
    if k.startswith("http://"):
        k = "https://" + k[len("http://"):]
    return k or DEFAULT_KAKAO_URL


# ════════════════════════════════════════════════════════════════════════
# 스냅샷·이력 불러오기
# ════════════════════════════════════════════════════════════════════════

def load_snapshot(path: str):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("snapshot"), dict):
        snap = raw["snapshot"]
        asof = str(raw.get("asof") or snap.get("today") or "")
        source = str(raw.get("source") or path)
        extracted_at = str(raw.get("extractedAt") or "")
    else:
        snap = raw
        asof = str(snap.get("today") or "")
        source = path
        extracted_at = ""
    if not isinstance(snap, dict) or not isinstance(snap.get("items"), list):
        raise SystemExit(f"[build] 스냅샷 형식이 아닙니다: {path}")
    return snap, {"asof": asof, "source": source, "extractedAt": extracted_at, "path": str(path)}


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HISTORY_KIND_LAST7DAYS = "bpick-mobile-last7days"
HISTORY_KIND_LEGACY = "bpick-mobile-price-history/1"


def _hist_rec(date: str, price, has_cash, note: str = ""):
    """날짜 1개 기록. has_cash=None 이면 모르는 값(나중에 스냅샷 상품의 hasCash로 채움)."""
    date = str(date or "").strip()
    if not DATE_RE.match(date):
        return None
    if isinstance(price, dict):
        price = price.get("finalPrice", price.get("F", price.get("final")))
    if price is None or price == "":
        return None
    try:
        value = num(price)
    except (TypeError, ValueError):
        return None
    return {
        "date": date,
        "price": value,
        "hasCash": None if has_cash is None else bool(has_cash),
        "note": str(note or ""),
    }


def load_history(path: str | None):
    hist = {
        "loaded": False, "kind": "", "by_key": {}, "by_id": {}, "entries": 0, "series": 0,
        "dates": [], "from": "", "to": "", "windowDays": 7, "generatedAt": "", "updatedAt": "",
        "warning": "",
    }
    if not path:
        return hist
    p = Path(path)
    if not p.is_file():
        hist["warning"] = f"history 파일 없음: {path} (빈 이력으로 처리)"
        return hist
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        hist["warning"] = f"history JSON 파싱 실패: {exc} (빈 이력으로 처리)"
        return hist

    # ── 1) 든든22 일별 스냅샷 산출물 last7days.json (kind: bpick-mobile-last7days) ──
    #    entries[] 각각이 한 조합의 시계열: key "devId|carrier|gubun|mode", prices{"YYYY-MM-DD": 원}
    #    구버전(bpick-mobile-price-history/1) 처럼 날짜 1개가 한 항목(prices 있음)인 모양도 같은 어댑터로 읽는다.
    kind = str(raw.get("kind") or (raw.get("schema") if isinstance(raw, dict) else "") or "")
    raw_entries = raw.get("entries") if isinstance(raw, dict) else None
    is_prices_map = (
        isinstance(raw_entries, list)
        and any(isinstance(x, dict) and isinstance(x.get("prices"), dict) for x in raw_entries[:10])
    )
    if kind == HISTORY_KIND_LAST7DAYS or is_prices_map:
        if not isinstance(raw_entries, list):
            hist["warning"] = "last7days entries 가 목록이 아닙니다 (빈 이력으로 처리)"
            return hist
        hist["loaded"] = True
        hist["kind"] = kind or HISTORY_KIND_LAST7DAYS
        hist["generatedAt"] = str(raw.get("generatedAt") or "")
        hist["updatedAt"] = str(raw.get("updatedAt") or hist["generatedAt"] or "")
        hist["windowDays"] = num(raw.get("windowDays"), 7) or 7
        hist["from"] = str(raw.get("from") or "")
        hist["to"] = str(raw.get("to") or "")
        seen_dates = set()
        for d in raw.get("dates") or []:
            if DATE_RE.match(str(d or "").strip()):
                seen_dates.add(str(d).strip())
        for e in raw_entries:
            if not isinstance(e, dict):
                continue
            prices = e.get("prices")
            if not isinstance(prices, dict):
                continue
            key_str = str(e.get("key") or "")
            parts = key_str.split("|")
            dev_id = str(e.get("devId") or (parts[0] if len(parts) == 4 else "")).strip()
            carrier = str(e.get("carrier") or (parts[1] if len(parts) == 4 else "")).strip()
            gubun = str(e.get("gubun") or (parts[2] if len(parts) == 4 else "")).strip()
            mode = str(e.get("mode") or (parts[3] if len(parts) == 4 else "")).strip()
            if not (dev_id and carrier and gubun and mode):
                continue
            recs = []
            for d, price in prices.items():
                rec = _hist_rec(d, price, None, e.get("note") or "")
                if rec is None:
                    continue
                recs.append(rec)
                seen_dates.add(rec["date"])
            if not recs:
                continue
            hist["series"] += 1
            hist["entries"] += len(recs)
            hist["by_key"].setdefault((dev_id, carrier, gubun, mode), []).extend(recs)
        hist["dates"] = sorted(seen_dates)
        return hist

    # ── 2) 기존 bpick-mobile-price-history/1 어댑터 (날짜 1개 = 항목 1개) ──
    if isinstance(raw, list):
        entries = raw
        hist["kind"] = "list"
        hist["updatedAt"] = ""
    elif isinstance(raw, dict):
        entries = raw.get("entries") or raw.get("records") or raw.get("days") or []
        hist["kind"] = kind or HISTORY_KIND_LEGACY
        hist["updatedAt"] = str(raw.get("updatedAt") or "")
    else:
        entries = []
    if not isinstance(entries, list):
        hist["warning"] = "history entries 가 목록이 아닙니다 (빈 이력으로 처리)"
        return hist

    hist["loaded"] = True
    seen_dates = set()
    for e in entries:
        if not isinstance(e, dict):
            continue
        date = str(e.get("date") or "").strip()
        price = e.get("finalPrice", e.get("F", e.get("final")))
        rec = _hist_rec(date, price, bool(e.get("hasCash") or e.get("cash")), e.get("note") or "")
        if rec is None:
            continue
        hist["entries"] += 1
        seen_dates.add(rec["date"])
        if e.get("id"):
            hist["by_id"].setdefault(str(e["id"]), []).append(rec)
        if e.get("devId") and e.get("carrier") and e.get("gubun") and e.get("mode"):
            key = (str(e["devId"]), str(e["carrier"]), str(e["gubun"]), str(e["mode"]))
            hist["by_key"].setdefault(key, []).append(rec)
            hist["series"] += 1
        elif e.get("devModel") and e.get("carrier") and e.get("gubun") and e.get("mode"):
            key = ("~", str(e["devModel"]), str(e.get("cap") or ""), str(e["carrier"]), str(e["gubun"]), str(e["mode"]))
            hist["by_key"].setdefault(key, []).append(rec)
            hist["series"] += 1
    hist["dates"] = sorted(seen_dates)
    return hist


def history_records_for(item, hist):
    if not hist or not hist["entries"]:
        return []
    key = (str(item.get("devId")), str(item.get("carrier")), str(item.get("gubun")), str(item.get("mode")))
    recs = hist["by_key"].get(key)
    if not recs:
        mkey = ("~", str(item.get("devModel")), str(item.get("cap") or ""), str(item.get("carrier")), str(item.get("gubun")), str(item.get("mode")))
        recs = hist["by_key"].get(mkey)
    if not recs:
        recs = hist["by_id"].get(str(item.get("id")))
    if not recs:
        return []
    by_date = {}
    for r in recs:
        by_date[r["date"]] = r  # 같은 날짜는 마지막 기록 우선
    dates = sorted(by_date.keys())[-7:]
    out = []
    for d in dates:
        r = by_date[d]
        if r.get("hasCash") is None:  # last7days.json 에는 hasCash 가 없으니 스냅샷 상품 기준으로 채운다
            r = dict(r)
            r["hasCash"] = has_cash(item)
        out.append(r)
    return out


# ════════════════════════════════════════════════════════════════════════
# 모델 만들기 (기기 · 조합)
# ════════════════════════════════════════════════════════════════════════

def build_model(snap: dict, meta: dict, hist: dict, warnings: list[str]):
    items = snap.get("items") or []
    shop = snap.get("shop") or {}
    imgs = snap.get("imgs") or {}
    subsidy_as_of = snap.get("subsidyAsOf") or {}
    rate = snap.get("rate")

    devices: "OrderedDict[str, dict]" = OrderedDict()
    for idx, it in enumerate(items):
        did = str(it.get("devId") or "")
        if not did:
            continue
        d = devices.get(did)
        if d is None:
            d = devices[did] = {
                "devId": did,
                "devModel": str(it.get("devModel") or it.get("devName") or did),
                "cap": str(it.get("cap") or ""),
                "maker": str(it.get("maker") or ""),
                "spec": {},
                "firstIndex": idx,
                "devOrder": 9999,
                "items": [],
            }
        for k, v in (it.get("spec") or {}).items():
            if v and not d["spec"].get(k):
                d["spec"][k] = v
        if isinstance(it.get("devOrder"), (int, float)):
            d["devOrder"] = min(d["devOrder"], int(it["devOrder"]))
        d["items"].append(it)

    # devOrder 순(같으면 스냅샷 등장 순)
    devices_sorted = OrderedDict(
        sorted(devices.items(), key=lambda kv: (kv[1]["devOrder"], kv[1]["firstIndex"]))
    )
    devices = devices_sorted

    used_slugs: dict[str, str] = {}
    for did, d in devices.items():
        base = slugify_device(d["devModel"])
        cap_slug = re.sub(r"[^a-z0-9]+", "", d["cap"].lower())
        slug = f"{base}-{cap_slug}" if cap_slug else base
        if slug in used_slugs:
            slug = f"{slug}-{did.lower()}"
        used_slugs[slug] = did
        d["slug"] = slug
        d["imgKey"] = d["devModel"]
        d["imgUri"] = imgs.get(d["devModel"]) or ""
        if not d["imgUri"]:
            warnings.append(f"{did} ({d['devModel']}): imgs 에 기종 이미지 없음")

        combos: "OrderedDict[tuple, dict]" = OrderedDict()
        for it in d["items"]:
            carrier = str(it.get("carrier") or "")
            gubun = str(it.get("gubun") or "")
            ckey = (carrier, gubun)
            c = combos.get(ckey)
            if c is None:
                c = combos[ckey] = {
                    "devId": did,
                    "carrier": carrier,
                    "gubun": gubun,
                    "carrierSlug": carrier_slug(carrier),
                    "gubunSlug": gubun_slug(gubun),
                    "modes": OrderedDict(),
                    "items": [],
                }
            if it.get("mode") in c["modes"]:
                warnings.append(f"{did} {carrier} {gubun}: {it.get('mode')} 정책이 중복({it.get('id')}) — 뒤 항목 우선")
            c["modes"][str(it.get("mode"))] = it
            c["items"].append(it)
        combo_list = sorted(
            combos.values(),
            key=lambda c: (
                CARRIER_ORDER.index(c["carrier"]) if c["carrier"] in CARRIER_ORDER else 99,
                GUBUN_ORDER.index(c["gubun"]) if c["gubun"] in GUBUN_ORDER else 99,
                c["carrier"],
                c["gubun"],
            ),
        )
        for c in combo_list:
            c["url"] = f"{d['slug']}/{c['carrierSlug']}/{c['gubunSlug']}/"
            # 정렬된 modes (공시지원금 → 선택약정)
            c["modes"] = OrderedDict(sorted(
                c["modes"].items(),
                key=lambda kv: MODE_ORDER.index(kv[0]) if kv[0] in MODE_ORDER else 99,
            ))
            c["prices"] = [num(it.get("F")) for it in c["modes"].values()]
            c["hasCash"] = any(has_cash(it) for it in c["modes"].values())
        d["combos"] = combo_list
        d["carriers"] = sorted(
            {c["carrier"] for c in combo_list},
            key=lambda x: CARRIER_ORDER.index(x) if x in CARRIER_ORDER else 99,
        )
        d["gubuns"] = sorted(
            {c["gubun"] for c in combo_list},
            key=lambda x: GUBUN_ORDER.index(x) if x in GUBUN_ORDER else 99,
        )
        # 최저 최종 구매가 (기종 카드용)
        cheapest = None
        for c in combo_list:
            for it in c["modes"].values():
                f = num(it.get("F"))
                cash = has_cash(it)
                rank = (f if not (cash and f <= 0) else -1, f)
                if cheapest is None or rank < cheapest[0]:
                    cheapest = (rank, f, cash)
        d["cheapest"] = cheapest
        d["latestDate"] = max([str(it.get("date") or "") for it in d["items"]] or [""])

    combo_count = sum(len(d["combos"]) for d in devices.values())

    # 24개월 비교 계산 근거(빌드 리포트용): 하향선 유무·선택약정 disc 25% 일치 여부
    with_change = 0
    without_change_ids = []
    sel_total = 0
    sel_disc_match = 0
    sel_disc2_total = 0
    sel_disc2_match = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        if has_change_plan(it):
            with_change += 1
        else:
            without_change_ids.append(str(it.get("id") or ""))
        if it.get("mode") == "선택약정":
            sel_total += 1
            pa = plan_amount_of(it)
            if num(it.get("disc")) == quarter_discount(pa) and (plan_amount_of(it) - num(it.get("disc"))) == int((Decimal(pa) * Decimal("0.75")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)):
                sel_disc_match += 1
            ca = change_plan_amount_of(it)
            if ca > 0:
                sel_disc2_total += 1
                if num(it.get("disc2")) == quarter_discount(ca) and (ca - num(it.get("disc2"))) == int((Decimal(ca) * Decimal("0.75")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)):
                    sel_disc2_match += 1

    ctx = {
        "snap": snap,
        "asof": meta.get("asof") or "",
        "source": meta.get("source") or "",
        "shop": shop,
        "kakao": tax_phone_ok(shop.get("kakao") or DEFAULT_KAKAO_URL),
        "subsidyAsOf": subsidy_as_of,
        "rate": rate,
        "devices": list(devices.values()),
        "hist": hist,
        "warnings": warnings,
        "counts": {
            "items": len(items),
            "devices": len(devices),
            "combos": combo_count,
        },
        "compareStats": {
            "keepMonths": PLAN_KEEP_MONTHS,
            "lowerMonths": PLAN_LOWER_MONTHS,
            "bestMarginThreshold": BEST_MARGIN_THRESHOLD,
            "itemsWithChangePlan": with_change,
            "itemsWithoutChangePlan": len(without_change_ids),
            "itemsWithoutChangePlanIds": without_change_ids[:20],
            "selectDiscount25Match": f"{sel_disc_match}/{sel_total}",
            "selectChangeDiscount25Match": f"{sel_disc2_match}/{sel_disc2_total}",
        },
    }
    return ctx


# ════════════════════════════════════════════════════════════════════════
# 공용 HTML 조각
# ════════════════════════════════════════════════════════════════════════

def robots_content(noindex: bool) -> str:
    return ROBOTS_NOINDEX if noindex else ROBOTS_INDEXABLE


def page_shell(*, title: str, description: str, body: str, rel_assets: str, noindex: bool) -> str:
    robots = robots_content(noindex)
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="only light">
<meta name="robots" content="{robots}">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="theme-color" content="#0B1B33">
<link rel="icon" href="{FAVICON_URI}">
<link rel="stylesheet" href="{rel_assets}guide.css">
<script src="{rel_assets}guide.js" defer></script>
</head>
<body>
{GENERATED_MARKER}
<div class="gd-app">
{body}
</div>
</body>
</html>
"""


def top_bar(home_href: str, home_label: str = "") -> str:
    return f"""<header class="gd-top"><div class="gd-top-in">
<a class="gd-brand" href="{home_href}"><span class="gd-mark" aria-hidden="true">B</span><span class="gd-brand-txt"><b>{esc(BRAND_NAME)}</b><small>{esc(GUIDE_TITLE)}</small></span></a>
</div></header>"""


def breadcrumb(crumbs: list[tuple[str | None, str]]) -> str:
    parts = []
    for i, (href, label) in enumerate(crumbs):
        if i:
            parts.append('<span aria-hidden="true">›</span>')
        if href:
            parts.append(f'<a href="{href}">{esc(label)}</a>')
        else:
            parts.append(f'<span aria-current="page">{esc(label)}</span>')
    return '<nav class="crumb" aria-label="위치">' + "".join(parts) + "</nav>"


def carrier_badge(carrier: str) -> str:
    cls = CARRIER_CSS.get(carrier, "cb-g")
    return f'<span class="cb {cls}">{esc(carrier)}</span>'


def gubun_badge(gubun: str) -> str:
    return f'<span class="cb cb-g">{esc(gubun)}</span>'


def footer_block(rel_root: str, ctx: dict) -> str:
    shop = ctx["shop"]
    biz = shop.get("biz") or {}
    name = str(shop.get("name") or BRAND_NAME)
    ceo = str(biz.get("ceo") or "")
    reg_no = str(biz.get("regNo") or "")
    mail_order = str(biz.get("mailOrder") or "")
    addr = str(biz.get("addr") or "")
    notice = str(shop.get("notice") or "").strip()
    asof = ctx["asof"]
    counts = ctx["counts"]

    biz_lines = []
    line1 = f"<b>{esc(name)}</b>"
    if ceo:
        line1 += f" · 대표 {esc(ceo)}"
    if reg_no:
        line1 += f" · 사업자등록번호 {esc(reg_no)}"
    biz_lines.append(f"<p>{line1}</p>")
    if mail_order:
        biz_lines.append(f"<p>통신판매업 신고 {esc(mail_order)}</p>")
    if addr:
        biz_lines.append(f"<p>{esc(addr)}</p>")

    notice_html = f'<p class="gd-foot-note">{esc(notice)}</p>' if notice else ""
    return f"""<footer class="gd-foot">
<nav class="gd-foot-nav" aria-label="안내 페이지"><a href="{rel_root}policy/terms.html">이용약관</a><a href="{rel_root}policy/privacy.html">개인정보처리방침</a><a href="{rel_root}policy/contract-guide.html">가입 및 계약 안내</a><a href="{rel_root}policy/subsidy-refund.html">가입지원금 및 반환 안내</a><a href="{rel_root}policy/support-faq.html">고객지원 및 FAQ</a><a href="{rel_root}policy/business-info.html">사업자정보확인</a></nav>
<div class="gd-biz">{''.join(biz_lines)}</div>
{notice_html}
<p class="gd-foot-copy">이 페이지는 상담 전 참고용 조건표입니다. 실제 가입 조건·금액은 상담 시 최신 기준으로 안내드립니다. 스냅샷 기준일 {esc(asof)} · 정책 {counts['items']}건 · 기종 {counts['devices']}종</p>
<p class="gd-foot-kakao"><a href="{esc(ctx['kakao'])}" target="_blank" rel="noopener noreferrer">카카오톡 상담</a></p>
</footer>"""


# ════════════════════════════════════════════════════════════════════════
# 인덱스 페이지
# ════════════════════════════════════════════════════════════════════════

def price_short_html(f: int, cash: bool) -> str:
    if f <= 0 and cash:
        return '<span class="plus">0원 +@</span>'
    return f"<b>{won(f)}원</b>"


def render_index(ctx: dict, noindex: bool) -> str:
    devices = ctx["devices"]
    counts = ctx["counts"]
    cards = []
    for d in devices:
        carriers_html = "".join(carrier_badge(c) for c in d["carriers"])
        gubuns_html = "".join(gubun_badge(g) for g in d["gubuns"])
        _, f, cash = d["cheapest"]
        if f <= 0 and cash:
            price_html = '최저 <b class="plus">0원 +@</b>'
        else:
            price_html = f"최저 <b>{won(f)}원</b>부터"
        thumb = ""
        if d["imgUri"]:
            thumb = f'<img src="assets/devices/{esc(d["slug"])}.webp" alt="{esc(d["devModel"])} {esc(d["cap"])}" loading="lazy" width="68" height="68">'
        else:
            thumb = f'<span class="thumb-fallback" aria-hidden="true">{esc(d["maker"][:1] or "B")}</span>'
        search = (
            f"{d['devModel']}{d['cap']}{d['maker']}{d['slug'].replace('-', '')}"
        ).lower().replace(" ", "")
        carriers_attr = " ".join(carrier_slug(c) for c in d["carriers"])
        gubuns_attr = " ".join(gubun_slug(g) for g in d["gubuns"])
        cards.append(
            f"""<article class="dev-card" data-name="{esc(d['devModel'])}" data-carriers="{esc(carriers_attr)}" data-gubuns="{esc(gubuns_attr)}" data-search="{esc(search)}">
<a class="dev-link" href="{esc(d['slug'])}/">
<span class="dev-thumb">{thumb}</span>
<span class="dev-info">
<span class="dev-maker">{esc(d['maker'])}</span>
<span class="dev-name">{esc(d['devModel'])} <span class="cap">{esc(d['cap'])}</span></span>
<span class="dev-badges">{carriers_html}{gubuns_html}</span>
<span class="dev-price">{price_html} <small>· 최종 구매가 · 조합 {len(d['combos'])}개</small></span>
</span>
</a>
</article>"""
        )

    asof = ctx["asof"]
    carrier_chips = ['<button type="button" class="chip is-on" data-filter-group="carrier" data-filter-value="all">전체</button>']
    for c in CARRIER_ORDER:
        carrier_chips.append(
            f'<button type="button" class="chip" data-filter-group="carrier" data-filter-value="{esc(carrier_slug(c))}">{esc(c)}</button>'
        )
    gubun_chips = ['<button type="button" class="chip is-on" data-filter-group="gubun" data-filter-value="all">전체</button>']
    for g in GUBUN_ORDER:
        gubun_chips.append(
            f'<button type="button" class="chip" data-filter-group="gubun" data-filter-value="{esc(gubun_slug(g))}">{esc(g)}</button>'
        )

    body = f"""{top_bar('./', '기종별 조건 가이드')}
<main class="wrap">
<section class="intro">
<p class="kicker">휴대폰 기종별 조건 가이드</p>
<h1>기종별 · 통신사별<br>최종 구매가 한눈에</h1>
<p class="lead">공시지원금 · 선택약정 25% · 자급제+알뜰폰 가정 비교까지 한 페이지에서 확인하세요.</p>
<p class="asof-chip">기준일 {esc(asof)} · 정책 {counts['items']}건 · 기종 {counts['devices']}종</p>
</section>

<section class="filters" aria-label="기종 검색과 필터">
<input class="search-input" id="dev-search" type="search" placeholder="기종 검색 (예: 갤럭시, 아이폰, S26)" autocomplete="off" aria-label="기종 검색">
<div class="chip-row"><span class="lbl">통신사</span>{''.join(carrier_chips)}</div>
<div class="chip-row"><span class="lbl">유형</span>{''.join(gubun_chips)}</div>
</section>

<p class="result-count" id="result-count">기종 {len(devices)}종 표시</p>
<section class="dev-grid" id="dev-grid" aria-label="기종 목록">
{chr(10).join(cards)}
</section>
<p class="empty-filter" id="empty-filter" hidden>조건에 맞는 기종이 없습니다. 검색어나 필터를 바꿔 보세요.</p>
</main>
{footer_block('../', ctx)}"""

    return page_shell(
        title=f"{GUIDE_TITLE} · {BRAND_NAME}",
        description="휴대폰 기종별·통신사별·번호이동/기기변경 조건과 공시지원금·선택약정·자급제+알뜰폰 24개월 총비용을 한눈에 비교합니다.",
        body=body,
        rel_assets="assets/",
        noindex=noindex,
    )


# ════════════════════════════════════════════════════════════════════════
# 기종 허브 페이지
# ════════════════════════════════════════════════════════════════════════

def render_device_hub(d: dict, ctx: dict, noindex: bool) -> str:
    spec = d.get("spec") or {}
    spec_rows = [
        ("화면", spec.get("screen") or "상담 시 안내"),
        ("배터리", spec.get("battery") or "상담 시 안내"),
        ("카메라", spec.get("camera") or "상담 시 안내"),
        ("무게", spec.get("weight") or "상담 시 안내"),
        ("출시", spec.get("release") or "상담 시 안내"),
    ]
    spec_html = "".join(
        f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in spec_rows
    )
    feat = str(spec.get("features") or "").strip()
    feat_html = f'<p class="spec-feat">{esc(feat)}</p>' if feat else ""
    src = str(spec.get("source") or "").strip()
    src_html = f'<p class="spec-src">{esc(src)}</p>' if src else ""

    thumb = (
        f'<img src="../assets/devices/{esc(d["slug"])}.webp" alt="{esc(d["devModel"])} {esc(d["cap"])}" width="92" height="92">'
        if d["imgUri"]
        else f'<span class="thumb-fallback" aria-hidden="true">{esc(d["maker"][:1] or "B")}</span>'
    )

    # 통신사 · 가입유형별 조합 카드
    blocks = []
    for carrier in d["carriers"]:
        combos = [c for c in d["combos"] if c["carrier"] == carrier]
        cards = []
        for c in combos:
            modes_html = []
            for mode, it in c["modes"].items():
                f = num(it.get("F"))
                cash = has_cash(it)
                if f <= 0 and cash:
                    price_html = '<span class="plus">0원 +@</span>'
                else:
                    price_html = f"{won(f)}원"
                if mode == "선택약정":
                    sub = f"월 {won(it.get('disc'))}원 요금할인" if it.get("disc") else "요금할인 상담 시 안내"
                else:
                    s = num(it.get("S"))
                    sub = f"통신사지원금 {won(s)}원 반영" if s > 0 else "통신사 지원금 확인 필요"
                modes_html.append(
                    f"""<span class="combo-mode"><span class="cm-name">{esc(MODE_LABEL.get(mode, mode))}</span><span class="cm-price">{price_html}</span><span class="cm-sub">{esc(sub)}</span></span>"""
                )
            missing = [m for m in MODE_ORDER if m not in c["modes"]]
            note = ""
            if missing:
                note = '<p class="combo-note">' + esc(" · ".join(f"{MODE_LABEL[m]} 게시 정책 없음" for m in missing)) + "</p>"
            cards.append(
                f"""<div class="combo-card">
<div class="combo-top"><b>{esc(c['gubun'])}</b><a class="combo-link" href="{esc(c['carrierSlug'])}/{esc(c['gubunSlug'])}/">조건 자세히 보기 →</a></div>
<div class="combo-modes">{''.join(modes_html)}</div>{note}
</div>"""
            )
        blocks.append(
            f"""<h3 class="carrier-h">{carrier_badge(carrier)} 조건</h3>
{''.join(cards)}"""
        )

    latest = short_date(d.get("latestDate"))
    meta_txt = f"최근 조건 확인일 {latest} · 통신사 {len(d['carriers'])}곳 · 조합 {len(d['combos'])}개"
    body = f"""{top_bar('../', '가이드 홈')}
<main class="wrap">
{breadcrumb([('../', '가이드 홈'), (None, f"{d['devModel']} {d['cap']}")])}
<section class="dev-hero">
<div class="dev-hero-img">{thumb}</div>
<div class="dev-hero-body">
<p class="dev-maker">{esc(d['maker'])}</p>
<h1>{esc(d['devModel'])} <span class="cap">{esc(d['cap'])}</span></h1>
<p class="dev-hero-meta">{esc(meta_txt)}</p>
</div>
</section>

<section class="card">
<h2 class="sec-t">기본 스펙</h2>
<dl class="spec">{spec_html}</dl>
{feat_html}
{src_html}
</section>

<section class="card">
<h2 class="sec-t">통신사 · 가입유형별 조건 <span class="sec-r">최종 구매가는 할부원금 기준 · 선택약정은 요금할인 별도</span></h2>
{''.join(blocks) if blocks else '<p class="hint">등록된 조건이 없습니다. 카카오톡으로 문의해 주세요.</p>'}
<p class="combo-footnote">※ 최종 구매가·조건은 스냅샷 기준이며 당일 변동될 수 있습니다.</p>
</section>

<section class="cta-card">
<p class="cta-t">기종 조건을 상담으로 확정해 보세요</p>
<p class="cta-s">통신사·가입유형·원하는 요금제를 알려주시면 최신 조건으로 안내드립니다.</p>
<a class="btn-kakao" href="{esc(ctx['kakao'])}" target="_blank" rel="noopener noreferrer">카카오톡 상담</a>
<a class="btn-ghost" href="../">전체 기종 보기</a>
</section>
</main>
{footer_block('../../', ctx)}"""

    return page_shell(
        title=f"{d['devModel']} {d['cap']} 조건 비교 · {BRAND_NAME}",
        description=f"{d['devModel']} {d['cap']} 통신사별 번호이동·기기변경 조건과 공시지원금·선택약정·자급제+알뜰폰 24개월 총비용 비교.",
        body=body,
        rel_assets="../assets/",
        noindex=noindex,
    )


# ════════════════════════════════════════════════════════════════════════
# 조합 페이지 (기종 × 통신사 × 번호이동/기기변경)
# ════════════════════════════════════════════════════════════════════════

def compare_outcome(rows: list[dict]) -> dict:
    """24개월 총비용 비교 결론·강조 여부를 정한다.

    rows: [{'key','name','particle','total'}...] (숫자 있는 행만)
    반환: {'highlight': bool, 'best_key': str|None, 'margin': int|None, 'concl': str}

    · 최저 조건이 하나이고 다음 조건과의 차이가 BEST_MARGIN_THRESHOLD 이상이면 '가장 저렴' 강조(노란 배지·테두리).
    · 차이가 그보다 작으면 과장 강조 없이 차액만 부드럽게 안내하고(강조 없음), 동률이면 동률 문구만 쓴다.
    """
    if not rows:
        return {"highlight": False, "best_key": None, "margin": None, "concl": ""}
    totals = [r["total"] for r in rows]
    mn = min(totals)
    winners = [r for r in rows if r["total"] == mn]
    if len(winners) > 1:
        return {"highlight": False, "best_key": None, "margin": 0, "concl": "24개월 총비용이 같은 조건이 있어요."}
    w = winners[0]
    others = [r["total"] for r in rows if r is not w]
    if not others:
        return {
            "highlight": True,
            "best_key": w.get("key"),
            "margin": None,
            "concl": f"{w['name']}{w['particle']} 24개월 총비용 기준 가장 저렴해요.",
        }
    nxt = min(others)
    margin = nxt - w["total"]
    if margin >= BEST_MARGIN_THRESHOLD:
        return {
            "highlight": True,
            "best_key": w.get("key"),
            "margin": margin,
            "concl": f"{w['name']}{w['particle']} 24개월 총비용 기준 가장 저렴해요. 다음 조건보다 {won(margin)}원 적어요.",
        }
    return {
        "highlight": False,
        "best_key": None,
        "margin": margin,
        "concl": f"{w['name']}{w['particle']} {won(margin)}원 낮아요. 차이가 {won(BEST_MARGIN_THRESHOLD)}원 이내라 조건을 함께 비교해 보세요.",
    }


def compare_conclusion(rows: list[dict]) -> str:
    """(하위 호환) compare_outcome 결론 문구만 반환."""
    return compare_outcome(rows)["concl"]


def mode_total_sub(item: dict, F: int, buga24: int) -> str:
    """비교 행 부제: 6개월(D+185) 유지 + 하향선 요금제 18개월 기준을 그대로 풀어 쓴다. (guide.js 와 같은 문구)"""
    pp = plan_total_24(item)
    mode = item.get("mode")
    if mode == "선택약정":
        first_label = "요금제(25% 할인) 6개월"
        no_change_label = "요금제(25% 할인) 18개월"
        rest_extra = ", 25% 할인"
    else:
        first_label = "요금제 6개월"
        no_change_label = "요금제 18개월"
        rest_extra = ""
    if pp["has_change"]:
        cname = pp["change_name"]
        if cname:
            name_txt = f"({cname}{rest_extra})"
        elif rest_extra:
            name_txt = f"({rest_extra.lstrip(', ')})"
        else:
            name_txt = ""
        rest_txt = f"하향선{name_txt} 18개월 {won(pp['rest18'])}원"
    else:
        rest_txt = f"{no_change_label} {won(pp['rest18'])}원 (하향선 정보 없음 — 24개월 유지 기준)"
    return (
        f"최종 구매가 {won(F)}원 + {first_label} {won(pp['first6'])}원 + "
        f"{rest_txt} + 부가서비스 {won(buga24)}원"
    )


def render_history(records: list[dict]) -> str:
    if not records:
        return """<div class="hist-empty"><p class="hist-empty-t">매일 가격 기록 수집 시작 전</p><p class="hist-empty-d">매일 아침 자동 수집이 시작되면 최근 7일 최종 구매가가 여기에 표시됩니다.</p></div>"""
    rows = []
    prev = None
    for r in records:
        dt = r["date"]
        try:
            wd = WEEKDAYS[datetime.strptime(dt, "%Y-%m-%d").weekday()]
            label = f"{dt[5:7]}.{dt[8:10]} ({wd})"
        except ValueError:
            label = dt
        if r["hasCash"] and r["price"] <= 0:
            price_html = '0원 <span class="plus">+@</span>'
        else:
            price_html = f"{won(r['price'])}원"
        if prev is None:
            diff_html = '<span class="hist-diff">–</span>'
        else:
            diff = r["price"] - prev
            if diff > 0:
                diff_html = f'<span class="hist-diff up">▲ {won(diff)}원</span>'
            elif diff < 0:
                diff_html = f'<span class="hist-diff down">▼ {won(-diff)}원</span>'
            else:
                diff_html = '<span class="hist-diff">변동 없음</span>'
        rows.append(
            f'<div class="hist-row"><span class="hist-date">{esc(label)}</span><span class="hist-price">{price_html}</span>{diff_html}</div>'
        )
        prev = r["price"]
    n = len(records)
    note = f"매일 아침 수집 기준 · 최근 {n}일 · 최종 구매가(부가서비스 가입 기준)"
    start_note = ""
    if n < 7:
        # 7일치가 덜 찼을 때는 있는 날짜만 정직하게 보여 주고, 쌓이는 중임을 알린다.
        start_note = (
            f'<p class="hint hist-start">기록 수집 시작 {esc(records[0]["date"])} · 현재 {n}일치 '
            f'(최대 최근 7일까지 매일 쌓이며, 둘째 날부터 전일 대비 ▲/▼/변동 없음이 표시됩니다)</p>'
        )
    return (
        start_note
        + '<div class="hist-list">' + "".join(rows) + "</div>"
        + f'<p class="hint hist-note">{esc(note)}</p>'
    )


def render_panel(item: dict, combo: dict, d: dict, ctx: dict, panel_key: str, active: bool) -> str:
    mode = item["mode"]
    P = num(item.get("P"))
    S = num(item.get("S"))
    A = num(item.get("A"))
    F = num(item.get("F"))
    F0, cash0 = cash_state_at(item, 0)
    if F0 != F:
        ctx["warnings"].append(f"{item.get('id')}: offMap[0]={F0} 가 F={F} 와 달라 F를 사용합니다")
        F0 = F
    cash0 = has_cash(item) and F0 <= 0
    disc = num(item.get("disc"))
    plan = item.get("plan") or {}
    plan_name = str(plan.get("name") or "").strip()
    plan_amount = plan_amount_of(item)
    plan_discount = plan_discount_of(item)

    # ── 최상단: 최종 구매가 + 하루 약 N원 ────────────────────────────
    if F0 <= 0 and cash0:
        final_wrap = '<b>0원</b> <span class="ph-plus">+@</span>'
        final_break = '0원 <span class="plus">+@</span>'
    else:
        final_wrap = f"<b>{won(F0)}</b><small>원</small>"
        final_break = f"{won(F0)}원"
    day_txt = f"하루 약 {won(per_day(F0))}원"

    # 할부금 (스냅샷 inst.24.pay) — 있으면 표시
    inst_pay = None
    if isinstance(item.get("inst"), dict) and isinstance(item["inst"].get("24"), dict):
        inst_pay = num(item["inst"]["24"].get("pay"))
    rate_txt = ""
    if ctx.get("rate"):
        rate_txt = f" · 연 {float(ctx['rate']) * 100:.1f}% 원리금 균등"
    sub_parts = [f"{combo['carrier']} {combo['gubun']} · {num(item.get('contract')) or 24}개월 할부 기준"]
    if F0 <= 0 and cash0:
        sub_parts.append("기계값 전액 지원 +@")
    elif inst_pay is not None:
        sub_parts.append(f"단말기 할부금 월 {won(inst_pay)}원{rate_txt}")
    hero_sub = " · ".join(sub_parts)

    # ── 한 줄 요약 ───────────────────────────────────────────────────
    if plan_name and plan_amount:
        plan_txt = f"<b>{esc(plan_name)}</b> 월 {won(plan_amount)}원"
    elif plan_name:
        plan_txt = f"<b>{esc(plan_name)}</b>"
    elif plan_amount:
        plan_txt = f"월 {won(plan_amount)}원"
    else:
        plan_txt = "요금제 상담 시 안내"
    keep_txt = keep_text(item)
    change_txt = change_plan_text(item)
    contract = num(item.get("contract"))
    contract_txt = f"<b>{contract}개월</b> 할부 기준" if contract else "약정기간 상담 시 안내"
    summary_items = [
        f"요금제 {plan_txt}",
        f"<b>{esc(keep_txt)}</b> 유지" if keep_txt else "유지기간 <b>상담 시 안내</b>",
        f"변경 가능 요금제 {change_txt}" if change_txt else "변경 가능 요금제 <b>상담 시 안내</b>",
        contract_txt,
    ]
    summary_html = '<span class="dot">·</span>'.join(f"<span>{t}</span>" for t in summary_items)

    # ── 3단 가격 분해 ────────────────────────────────────────────────
    if mode == "공시지원금":
        if S > 0:
            asof = short_date((ctx.get("subsidyAsOf") or {}).get(combo["carrier"]))
            asof_html = f' <span class="asof">· {esc(asof)} 기준</span>' if asof else ""
            tel_html = f"−<b>{won(S)}원</b>{asof_html}"
        else:
            tel_html = '<span class="pend">통신사 지원금 확인 필요</span>'
    else:
        if disc > 0:
            tel_html = f'해당 없음 <span class="hint-inline">· 선택약정 25% 요금할인 월 {won(disc)}원 (단말기 지원금 아님)</span>'
        else:
            tel_html = '해당 없음 <span class="hint-inline">· 선택약정 요금할인 상담 시 안내</span>'

    a_shown = bpick_support_shown(item, F0)
    if a_shown > 0:
        sup_html = f"−<b>{won(a_shown)}원</b>" + (
            ' <span class="hint-inline">· 기계값 전액 지원 +@</span>' if cash0 else ""
        )
    else:
        sup_html = "0원"
    discount_total = max(0, P - F0)

    # ── 부가서비스 ───────────────────────────────────────────────────
    buga_list = item.get("buga") or []
    buga_rows = []
    unknown_price_count = 0
    for b in buga_list:
        price_known = bool(b.get("priceKnown"))
        ded_known = b.get("dedKnown", True) is not False
        price = num(b.get("price"))
        months = num(b.get("months"))
        ded = num(b.get("deduction"))
        total = num(b.get("total"))
        if not price_known:
            unknown_price_count += 1
        price_txt = f"월 {won(price)}원" if price_known else "월 요금 상담 시 안내"
        keep_label = str(b.get("keepLabel") or "").strip()
        keep_txt_b = keep_label or (f"{months}개월" if months > 0 else "상담 시 안내")
        ded_txt = f"미가입 시 +{won(ded)}원" if ded_known else "미가입 시 상담 시 안내"
        total_attr = total if price_known else 0
        buga_rows.append(
            f"""<label class="buga-item"><input type="checkbox" class="buga-cb" checked data-ded="{ded if ded_known else 0}" data-price="{price}" data-months="{months}" data-price-known="{1 if price_known else 0}" data-total="{total_attr}"><span class="buga-main"><span class="buga-name">{esc(b.get('name') or '부가서비스')}</span><span class="buga-tags">{esc(price_txt)} · 유지 {esc(keep_txt_b)} · {esc(ded_txt)}</span></span></label>"""
        )
    buga_sum = num(item.get("bugaSum"))
    buga_total = num(item.get("bugaTotal"))
    unknown_note = ""
    if unknown_price_count:
        unknown_note = (
            f'<p class="bunknown">월 요금이 ‘상담 시 안내’인 부가서비스 {unknown_price_count}개는 합계·24개월 총비용 비교에 포함하지 않았어요.</p>'
        )
    on_count = len(buga_list)
    join_txt = f"부가서비스 {on_count}/{len(buga_list)}개 가입" if on_count else "부가서비스 전체 미가입"
    state_price = "0원 +@" if (F0 <= 0 and cash0) else f"{won(F0)}원"
    state_line = f"현재 선택: {join_txt} · 기기값 <b>{state_price}</b>"

    # ── 24개월 총비용 비교 (공시 / 선택약정 / 자급제+알뜰폰 가정) ────
    #    요금제 비용은 '6개월(D+185) 유지 + 하향선 요금제 18개월' 가정(plan_total_24).
    cmp_rows_data = []
    for m in MODE_ORDER:
        it = combo["modes"].get(m)
        if it is None:
            continue
        f_m = num(it.get("F"))
        cash_m = has_cash(it) and f_m <= 0
        total_m = total24_cash(it)
        cmp_rows_data.append({
            "kind": "mode",
            "key": MODE_KEY.get(m, m),
            "name": MODE_LABEL.get(m, m),
            "particle": MODE_PARTICLE.get(MODE_LABEL.get(m, m), "이"),
            "total": total_m,
            "F": f_m,
            "plus": cash_m,
            "sub": mode_total_sub(it, f_m, buga24_of(it)),
        })
    mvno_total = mvno_total24(P)
    cmp_rows_data.append({
        "kind": "mvno",
        "key": "mvno",
        "name": "자급제+알뜰폰(가정)",
        "particle": "이",
        "total": mvno_total,
        "plus": False,
        "sub": f"출고가 {won(P)}원 + 알뜰폰 월 {won(MVNO_MONTHLY_COST)}원 × 24개월",
    })

    max_total = max([r["total"] for r in cmp_rows_data] + [1])
    outcome = compare_outcome(cmp_rows_data)
    cmp_html_rows = []
    for m in MODE_ORDER:
        it = combo["modes"].get(m)
        if it is None:
            cmp_html_rows.append(
                f"""<div class="cmp-row cmp-na" data-cmp-kind="na">
<div class="cmp-head"><span class="cmp-name">{esc(MODE_LABEL[m])}</span><span class="cmp-amt">게시 정책 없음</span></div>
<p class="cmp-sub">이 조합은 {esc(MODE_LABEL[m])} 게시 정책이 없어 비교에서 제외했어요.</p>
</div>"""
            )
    for r in cmp_rows_data:
        is_best = bool(outcome["highlight"]) and r.get("key") == outcome.get("best_key")
        w = max(8, round(r["total"] / max_total * 100))
        plus = ' <span class="cmp-plus">+@</span>' if r.get("plus") else ""
        best_html = '<span class="cmp-best"' + ("" if is_best else " hidden") + ">가장 저렴</span>"
        if r["kind"] == "mode":
            cmp_html_rows.append(
                f"""<div class="cmp-row{' is-best' if is_best else ''}" data-cmp-kind="mode" data-cmp-mode="{esc(r['key'])}" data-cmp-name="{esc(r['name'])}" data-cmp-particle="{esc(r['particle'])}" data-total="{r['total']}">
<div class="cmp-head"><span class="cmp-name">{esc(r['name'])}{best_html}</span><span class="cmp-amt"><b>{won(r['total'])}</b>원{plus}</span></div>
<div class="cmp-track"><div class="cmp-fill" data-cmp-fill style="width:{w}%"></div></div>
<p class="cmp-sub" data-cmp-sub>{esc(r['sub'])}</p>
</div>"""
            )
        else:
            cmp_html_rows.append(
                f"""<div class="cmp-row{' is-best' if is_best else ''}" data-cmp-kind="mvno" data-cmp-name="{esc(r['name'])}" data-cmp-particle="{esc(r['particle'])}" data-total="{r['total']}">
<div class="cmp-head"><span class="cmp-name">{esc(r['name'])}{best_html}</span><span class="cmp-amt"><b>{won(r['total'])}</b>원</span></div>
<div class="cmp-track"><div class="cmp-fill" data-cmp-fill style="width:{w}%"></div></div>
<p class="cmp-sub" data-cmp-sub>{esc(r['sub'])}</p>
</div>"""
            )
    # 정렬: 공시 → 선택 → 자급제 (MODE_ORDER 뒤에 mvno)
    concl_txt = outcome["concl"]
    concl_cls = "cmp-concl" + ("" if outcome["highlight"] else " is-soft")
    any_cash = any(has_cash(it) and num(it.get("F")) <= 0 for it in combo["modes"].values())
    cash_cmp_note = (
        '<p class="hint">기기값 0원 +@ 조건의 추가 혜택(+)은 비교 금액에 포함하지 않았어요.</p>' if any_cash else ""
    )

    # ── 지난 7일 가격 기록 ───────────────────────────────────────────
    hist_records = history_records_for(item, ctx["hist"])
    hist_html = render_history(hist_records)

    # ── 안내 ─────────────────────────────────────────────────────────
    date_txt = short_date(item.get("date"))
    asof_bits = []
    if date_txt:
        asof_bits.append(f"조건 확인일 {date_txt}")
    if ctx["asof"]:
        asof_bits.append(f"스냅샷 기준일 {ctx['asof']}")
    if item.get("id"):
        asof_bits.append(f"정책번호 {item.get('id')}")
    asof_line = " · ".join(asof_bits)

    # JS 계산용 데이터
    pp = plan_total_24(item)
    panel_data = {
        "key": panel_key,
        "mode": mode,
        "P": P,
        "S": S,
        "A": A,
        "F": F0,
        "hasCash": 1 if has_cash(item) else 0,
        "offMap": item.get("offMap") if has_cash(item) else None,
        "planAmount": plan_amount,
        "planDiscount": plan_discount,
        # 24개월 비교: 6개월 유지 + 하향선 18개월(또는 하향선 정보 없음 → 24개월 유지)
        "planFirst6": pp["first6"],
        "planRest18": pp["rest18"],
        "planHasChange": 1 if pp["has_change"] else 0,
        "changePlanName": pp["change_name"],
        "bestMarginThreshold": BEST_MARGIN_THRESHOLD,
    }
    panel_json = json.dumps(panel_data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    return f"""<section class="panel" id="panel-{esc(panel_key)}" role="tabpanel" aria-labelledby="tab-{esc(panel_key)}" data-panel="{esc(panel_key)}"{'' if active else ' hidden'}>
<script type="application/json" class="panel-data">{panel_json}</script>

<section class="price-hero" data-sec="hero">
<p class="ph-eyebrow">최종 구매가 <span class="ph-tag">{esc(MODE_LABEL.get(mode, mode))}</span></p>
<p class="ph-price" data-f="final-wrap">{final_wrap}</p>
<p class="ph-day" data-f="per-day">{esc(day_txt)}</p>
<p class="ph-sub">{esc(hero_sub)}</p>
<p class="ph-cash" data-f="cash-note"{'' if cash0 else ' hidden'}>+@ 추가 혜택은 카카오톡 상담으로 안내해 드려요.</p>
</section>

<p class="summary-strip" aria-label="한 줄 요약">{summary_html}</p>

<section class="card" data-sec="breakdown">
<h2 class="sec-t">가격 분해 <span class="sec-r">단말기 가격</span></h2>
<div class="vrow"><span class="k">출고가</span><span class="v">{won(P)}원</span></div>
<div class="vrow"><span class="k">통신사지원금</span><span class="v">{tel_html}</span></div>
<div class="vrow"><span class="k">B픽 추가지원금</span><span class="v" data-f="bpick-support">{sup_html}</span></div>
<div class="vrow off" data-f="off-row" hidden><span class="k">부가서비스 미가입</span><span class="v">+<b data-f="off-amount">0원</b></span></div>
<div class="vrow final"><span class="k">최종 구매가 (할부원금)</span><span class="v" data-f="final-break">{final_break}</span></div>
<p class="discsum">기기값 총 <b data-f="discount-total">{won(discount_total)}원</b> 할인<span data-f="discount-cash"{'' if cash0 else ' hidden'}> +@</span></p>
<p class="cashnote" data-f="cash-hint"{'' if cash0 else ' hidden'}>+@ 추가 혜택은 카카오톡 상담으로 안내해 드려요.</p>
</section>

<section class="card" data-sec="buga">
<h2 class="sec-t">부가서비스 <span class="sec-r">선택 가입 · 체크 해제 시 기기값 변동</span></h2>
<p class="hint">기본 금액은 부가서비스 가입 기준입니다. 가입하지 않을 항목은 체크를 해제해 미가입 추가금을 확인하세요.</p>
<div class="buga-list">{''.join(buga_rows)}</div>
<div class="buga-foot"><span>부가서비스 유지기간 총 납부금액 <b data-f="buga-total">{won(buga_total)}원</b></span><span class="buga-sub">월 합계 {won(buga_sum)}원 × 유지기간 기준{(' · 월 요금 상담 시 안내 ' + str(unknown_price_count) + '개 제외') if unknown_price_count else ''}</span></div>
{unknown_note}
<p class="bstate" data-f="state-line">{state_line}</p>
<ul class="assure"><li>부가서비스는 선택 가입이며, 가입을 강제하지 않습니다.</li><li>제휴카드 없음 · 단말기 반납 없음</li></ul>
</section>

<section class="card" data-sec="compare">
<h2 class="sec-t">24개월 총비용 비교 <span class="sec-r">일시불 기준 가정</span></h2>
<p class="cmp-caveat">할부이자·결합할인·데이터량 차이 제외 가정치 · 유심비 등 1회성 비용 제외 · 6개월(D+185) 유지 후 하향선 요금제 기준 가정(18개월) · 실제로 하향하지 않으면 더 낼 수 있음</p>
<div class="cmp-list">{''.join(cmp_html_rows)}</div>
<p class="{concl_cls}" data-cmp-concl>{esc(concl_txt)}</p>
{cash_cmp_note}
<p class="hint">자급제+알뜰폰은 출고가 일시불 구매 + 알뜰폰 월 {won(MVNO_MONTHLY_COST)}원 가정으로 계산했어요.</p>
</section>

<section class="card" data-sec="history">
<h2 class="sec-t">지난 7일 가격 기록</h2>
{hist_html}
</section>

<section class="card" data-sec="notice">
<h2 class="sec-t">꼭 확인하세요</h2>
<ul class="clist">
<li>최종 구매가는 부가서비스 가입·24개월 할부 기준이며, 부가서비스 선택과 요금제 변경 등에 따라 달라질 수 있습니다.</li>
<li>요금제는 6개월 (D+185) 유지 조건이며, 기간 내 해지·하향 변경 시 지원금 반환이 발생할 수 있습니다.</li>
<li>정책·단가·재고는 당일 변동될 수 있으며, 가입 조건은 상담 시 최신 기준으로 안내드립니다.</li>
<li>만 14세 미만·만 60세 이상·법인 명의, 알뜰통신사 번호이동은 가입 금액이 달라질 수 있습니다.</li>
<li>LG U+는 개통 13개월 미만 기기변경 시 가입 금액이 다를 수 있습니다.</li>
</ul>
<p class="asof-line">{esc(asof_line)}</p>
</section>
</section>"""


def render_combo_page(d: dict, combo: dict, ctx: dict, noindex: bool) -> str:
    # 탭 버튼
    tabs = []
    active_key = None
    for m in MODE_ORDER:
        if m in combo["modes"]:
            k = MODE_KEY.get(m, m)
            if active_key is None:
                active_key = k
            on = active_key == k
            tabs.append(
                f'<button type="button" class="tab{" is-on" if on else ""}" role="tab" id="tab-{esc(k)}" aria-selected="{"true" if on else "false"}" aria-controls="panel-{esc(k)}" tabindex="{"0" if on else "-1"}" data-tab="{esc(k)}">{esc(MODE_LABEL.get(m, m))}<small>{esc(MODE_TAB_SUB.get(m, ""))}</small></button>'
            )
        else:
            tabs.append(
                f'<button type="button" class="tab" role="tab" disabled aria-disabled="true" aria-selected="false">{esc(MODE_LABEL.get(m, m))}<small>게시 정책 없음</small></button>'
            )

    panels = []
    for m, it in combo["modes"].items():
        k = MODE_KEY.get(m, m)
        panels.append(render_panel(it, combo, d, ctx, k, k == active_key))

    title_mode = " · ".join(MODE_LABEL.get(m, m) for m in combo["modes"])
    prices = []
    for m, it in combo["modes"].items():
        f = num(it.get("F"))
        if f <= 0 and has_cash(it):
            prices.append(f"{MODE_LABEL.get(m, m)} 0원 +@")
        else:
            prices.append(f"{MODE_LABEL.get(m, m)} 최종 구매가 {won(f)}원")
    desc = f"{d['devModel']} {d['cap']} {combo['carrier']} {combo['gubun']} 조건. " + " / ".join(prices) + ". 공시지원금·선택약정·자급제+알뜰폰 24개월 총비용 비교."

    body = f"""{top_bar('../../../', '가이드 홈')}
<main class="wrap">
{breadcrumb([('../../../', '가이드 홈'), ('../../', f"{d['devModel']} {d['cap']}"), (None, f"{combo['carrier']} {combo['gubun']}")])}
<header class="combo-head">
<p class="kicker">{esc(combo['carrier'])} · {esc(combo['gubun'])}</p>
<h1>{esc(d['devModel'])} <span class="cap">{esc(d['cap'])}</span></h1>
<p class="meta">{esc(d['maker'])} · {esc(title_mode)} · 조건 확인일 {esc(short_date(max(str(it.get('date') or '') for it in combo['modes'].values())))}</p>
</header>

<div class="tabs" role="tablist" aria-label="할인방식 선택" data-tabs>{''.join(tabs)}</div>
{''.join(panels)}

<section class="cta-card" data-sec="cta">
<p class="cta-t">조건이 맞는지 카카오톡으로 확인해 보세요</p>
<p class="cta-s">기종·통신사·가입유형을 알려주시면 최신 조건으로 안내드립니다.</p>
<a class="btn-kakao" href="{esc(ctx['kakao'])}" target="_blank" rel="noopener noreferrer">카카오톡 상담</a>
<a class="btn-ghost" href="../../">같은 기종 다른 조건 보기</a>
</section>
</main>
{footer_block('../../../../', ctx)}"""

    return page_shell(
        title=f"{d['devModel']} {d['cap']} {combo['carrier']} {combo['gubun']} 조건 · {BRAND_NAME}",
        description=desc,
        body=body,
        rel_assets="../../../assets/",
        noindex=noindex,
    )


# ════════════════════════════════════════════════════════════════════════
# 빌드 실행
# ════════════════════════════════════════════════════════════════════════

def write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def is_our_output(out_dir: Path) -> bool:
    idx = out_dir / "index.html"
    if not idx.is_file():
        return False
    try:
        head = idx.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return False
    return GENERATED_MARKER in head


def save_dev_images(devices: list[dict], assets_dir: Path, warnings: list[str]) -> int:
    import base64
    saved = 0
    dev_dir = assets_dir / "devices"
    dev_dir.mkdir(parents=True, exist_ok=True)
    for d in devices:
        uri = d.get("imgUri") or ""
        if not uri:
            continue
        m = re.match(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", uri, re.S)
        if not m:
            warnings.append(f"{d['devId']}: 이미지 data URI 형식이 아닙니다")
            continue
        try:
            blob = base64.b64decode(m.group(2))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{d['devId']}: 이미지 디코딩 실패 ({exc})")
            continue
        (dev_dir / f"{d['slug']}.webp").write_bytes(blob)
        saved += 1
    return saved


def main(argv: list[str] | None = None) -> int:
    script_dir = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="B픽 휴대폰 기종별 조건 가이드 정적 페이지 빌더")
    ap.add_argument("--snapshot", required=True, help="스냅샷 JSON 경로 (extract-mobile-snapshot.py 출력 또는 원문 스냅샷 JSON)")
    ap.add_argument("--out", default=GUIDE_DIR_NAME, help="출력 디렉터리 (기본: mobile-guide)")
    ap.add_argument("--history", default=None, help="지난 7일 가격 기록 JSON 경로 (선택)")
    ap.add_argument("--report", default=None, help="빌드 요약 JSON 저장 경로 (선택)")
    ap.add_argument("--force", action="store_true", help="출력 디렉터리가 이 빌더 결과물이 아니어도 비우고 다시 만든다")
    idx_group = ap.add_mutually_exclusive_group()
    idx_group.add_argument("--noindex", dest="noindex_flag", action="store_true", default=None,
                           help="모든 페이지에 noindex, nofollow 적용")
    idx_group.add_argument("--indexable", dest="noindex_flag", action="store_false", default=None,
                           help="noindex, nofollow 해제 (index, follow)")
    args = ap.parse_args(argv)

    noindex = DEFAULT_NOINDEX if args.noindex_flag is None else bool(args.noindex_flag)

    snapshot_path = Path(args.snapshot)
    if not snapshot_path.is_file():
        print(f"[build] 스냅샷 파일이 없습니다: {snapshot_path}", file=sys.stderr)
        return 1

    warnings: list[str] = []
    snap, meta = load_snapshot(str(snapshot_path))
    hist = load_history(args.history)
    if hist.get("warning"):
        warnings.append(hist["warning"])

    ctx = build_model(snap, meta, hist, warnings)
    devices = ctx["devices"]

    out_dir = Path(args.out)
    tmp_dir = out_dir.parent / (out_dir.name + ".build-tmp")
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)

    try:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        assets_dir = tmp_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)

        # 공용 CSS/JS 템플릿 복사
        template_dir = script_dir / "mobile-guide-assets"
        for name in ("guide.css", "guide.js"):
            src = template_dir / name
            if not src.is_file():
                raise SystemExit(f"[build] 템플릿이 없습니다: {src}")
            (assets_dir / name).write_bytes(src.read_bytes())

        img_saved = save_dev_images(devices, assets_dir, warnings)

        # 인덱스
        write_text(tmp_dir / "index.html", render_index(ctx, noindex))

        combo_pages = 0
        device_pages = 0
        for d in devices:
            hub_path = tmp_dir / d["slug"] / "index.html"
            write_text(hub_path, render_device_hub(d, ctx, noindex))
            device_pages += 1
            for c in d["combos"]:
                combo_path = tmp_dir / d["slug"] / c["carrierSlug"] / c["gubunSlug"] / "index.html"
                write_text(combo_path, render_combo_page(d, c, ctx, noindex))
                combo_pages += 1

        total_pages = 1 + device_pages + combo_pages

        # 기존 출력 교체 (안전 확인)
        if out_dir.exists():
            if not out_dir.is_dir():
                raise SystemExit(f"[build] 출력 경로가 디렉터리가 아닙니다: {out_dir}")
            non_empty = any(out_dir.iterdir())
            if non_empty and not args.force and not is_our_output(out_dir):
                raise SystemExit(
                    f"[build] {out_dir} 가 이 빌더의 결과물이 아니어서 덮어쓰지 않습니다 "
                    "(강제로 비우려면 --force)."
                )
            shutil.rmtree(out_dir)
        tmp_dir.replace(out_dir)
    except BaseException:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    report = {
        "schema": "bpick-mobile-guide-build/1",
        "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "snapshot": str(snapshot_path),
        "snapshotSource": meta.get("source") or "",
        "snapshotAsOf": meta.get("asof") or "",
        "out": str(out_dir),
        "noindex": noindex,
        "robots": robots_content(noindex),
        "mvnoMonthlyCost": MVNO_MONTHLY_COST,
        "counts": {
            "indexPages": 1,
            "deviceHubs": device_pages,
            "comboPages": combo_pages,
            "totalHtmlPages": total_pages,
            "deviceImages": img_saved,
        },
        "devices": [
            {
                "devId": d["devId"],
                "slug": d["slug"],
                "devModel": d["devModel"],
                "cap": d["cap"],
                "combos": len(d["combos"]),
            }
            for d in devices
        ],
        "history": {
            "path": str(args.history) if args.history else "",
            "loaded": hist["loaded"],
            "kind": hist.get("kind") or "",
            "entries": hist["entries"],
            "series": hist.get("series") or 0,
            "dates": hist.get("dates") or [],
            "from": hist.get("from") or "",
            "to": hist.get("to") or "",
            "windowDays": hist.get("windowDays") or 7,
            "generatedAt": hist.get("generatedAt") or "",
            "updatedAt": hist["updatedAt"],
        },
        "compare": ctx.get("compareStats") or {},
        "warnings": warnings,
    }
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"[build] 완료: {out_dir}")
    print(f"[build] HTML {total_pages}개 = 인덱스 1 + 기종 허브 {device_pages} + 조합 {combo_pages}")
    print(f"[build] noindex={noindex} ({robots_content(noindex)}) · MVNO_MONTHLY_COST={MVNO_MONTHLY_COST} · 이미지 {img_saved}")
    print(f"[build] 24개월 비교: 요금제 {PLAN_KEEP_MONTHS}개월 유지 + 하향선 {PLAN_LOWER_MONTHS}개월 · 최저 강조 임계값 {won(BEST_MARGIN_THRESHOLD)}원")
    if args.history:
        print(f"[build] 기록: kind={hist.get('kind') or '-'} · {hist['entries']}건 · 기간 {len(hist.get('dates') or [])}일")
    if warnings:
        print(f"[build] 경고 {len(warnings)}건:")
        for w in warnings[:30]:
            print("  -", w)
    else:
        print("[build] 경고 0건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
