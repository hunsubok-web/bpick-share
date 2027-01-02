#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""생성된 mobile-guide/ 정적 페이지 검증 스크립트.

    python3 scripts/verify-mobile-guide.py \
        --out mobile-guide \
        --snapshot data/mobile-snapshot.json

검사 항목:
  1. 페이지 수 (전체 HTML / 인덱스 1 / 기종 허브 / 조합 페이지) 와 스냅샷 조합 일치
  2. 모든 페이지의 <meta name="robots"> 값 (기본 noindex, nofollow)
  3. 금지 문구 0건 — "1만 원 마진 정산서", "실시간 문의 숫자", "부가서비스 0개",
     개인 010- 전화번호 패턴, "바로개통"
  4. 내부 링크(href·src) 전수 검증 — 깨진 링크 0건
  5. 인덱스 → 기종 허브 → 조합 페이지 연결 누락 0건
  6. 조합 페이지 탭 구성 (있는 모드만 패널, 없는 모드는 '게시 정책 없음' 비활성 탭)
  7. 지난 7일 가격 기록 안내 문구 (이력 없을 때 "매일 가격 기록 수집 시작 전")

종료 코드: 문제 0건이면 0, 하나라도 있으면 1.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path
from urllib.parse import unquote, urlsplit

FORBIDDEN_TEXT = [
    "1만 원 마진 정산서",
    "실시간 문의 숫자",
    "부가서비스 0개",
    "바로개통",
]
PHONE_RE = re.compile(r"010-\d{3,4}-\d{4}")
ROBOTS_META_RE = re.compile(r'<meta\s+name="robots"\s+content="([^"]*)"', re.I)
HREF_RE = re.compile(r'(?:href|src)\s*=\s*"([^"]*)"', re.I)
TITLE_RE = re.compile(r"<title>([^<]*)</title>", re.I)
MODE_KEY = OrderedDict([("공시지원금", "gongsi"), ("선택약정", "select")])


def carrier_slug(c: str) -> str:
    return {"SKT": "skt", "KT": "kt", "LG U+": "lguplus"}.get(c, c.lower())


def gubun_slug(g: str) -> str:
    return {"번호이동": "number-move", "기기변경": "device-change"}.get(g, g.lower())


def load_devices(snapshot_path: str):
    raw = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    snap = raw["snapshot"] if isinstance(raw, dict) and isinstance(raw.get("snapshot"), dict) else raw
    items = snap["items"]
    combos = set()
    modes_by_combo = {}
    for it in items:
        key = (it["devId"], it["carrier"], it["gubun"])
        combos.add(key)
        modes_by_combo.setdefault(key, set()).add(it["mode"])
    devs = {it["devId"] for it in items}
    return devs, combos, modes_by_combo


def resolve_internal(base_dir: Path, href: str, repo_root: Path):
    """내부 링크면 실제 파일 경로를 돌려준다. 외부/특수 링크면 None."""
    h = href.strip()
    if not h or h.startswith("#"):
        return None
    low = h.lower()
    if low.startswith(("http://", "https://", "//", "mailto:", "tel:", "javascript:", "data:")):
        return None
    path_part = unquote(urlsplit(h).path)
    if not path_part:
        return None
    target = (base_dir / path_part).resolve() if not path_part.startswith("/") else (repo_root / path_part.lstrip("/")).resolve()
    if path_part.endswith("/") or target.is_dir():
        target = target / "index.html"
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="mobile-guide 정적 페이지 검증")
    ap.add_argument("--out", default="mobile-guide", help="생성 디렉터리")
    ap.add_argument("--snapshot", default="data/mobile-snapshot.json", help="스냅샷 JSON")
    ap.add_argument("--history", default=None, help="가격 이력 JSON (있으면 안내 문구 대신 기록 표시 확인)")
    ap.add_argument("--json", default=None, help="결과 JSON 저장 경로 (선택)")
    args = ap.parse_args(argv)

    out_dir = Path(args.out).resolve()
    repo_root = out_dir.parent
    if not out_dir.is_dir():
        print(f"[verify] 출력 디렉터리 없음: {out_dir}", file=sys.stderr)
        return 1

    html_files = sorted(out_dir.rglob("*.html"))
    failures: list[str] = []
    warns: list[str] = []

    # ── 1. 페이지 분류 ──────────────────────────────────────────────
    index_files, hub_files, combo_files = [], [], []
    for f in html_files:
        rel = f.relative_to(out_dir)
        depth = len(rel.parts) - 1  # index.html 제외 깊이
        if depth == 0:
            index_files.append(f)
        elif depth == 1:
            hub_files.append(f)
        elif depth == 3:
            combo_files.append(f)
        else:
            failures.append(f"예상 밖 경로의 HTML: {rel.as_posix()}")

    if [p.name for p in index_files] != ["index.html"]:
        failures.append(f"인덱스 페이지가 정확히 1개가 아닙니다: {[p.name for p in index_files]}")

    snap_devs, snap_combos, modes_by_combo = load_devices(args.snapshot)
    expected_hubs = len(snap_devs)
    expected_combos = len(snap_combos)
    expected_total = 1 + expected_hubs + expected_combos

    if len(hub_files) != expected_hubs:
        failures.append(f"기종 허브 수 불일치: 생성 {len(hub_files)} vs 스냅샷 {expected_hubs}")
    if len(combo_files) != expected_combos:
        failures.append(f"조합 페이지 수 불일치: 생성 {len(combo_files)} vs 스냅샷 {expected_combos}")
    if len(html_files) != expected_total:
        failures.append(f"전체 HTML 수 불일치: 생성 {len(html_files)} vs 기대 {expected_total}")

    # ── 2·3·4. 페이지별 검사 ────────────────────────────────────────
    robots_counter = Counter()
    forbidden_hits = []
    broken_links = []
    empty_titles = []
    href_total = 0
    external_total = 0
    internal_links = set()

    for f in html_files:
        text = f.read_text(encoding="utf-8", errors="replace")
        m = ROBOTS_META_RE.search(text)
        robots_counter[m.group(1).strip() if m else "(없음)"] += 1
        t = TITLE_RE.search(text)
        if not t or not t.group(1).strip():
            empty_titles.append(f.relative_to(out_dir).as_posix())

        for bad in FORBIDDEN_TEXT:
            if bad in text:
                forbidden_hits.append((f.relative_to(out_dir).as_posix(), bad))
        for pm in PHONE_RE.finditer(text):
            forbidden_hits.append((f.relative_to(out_dir).as_posix(), pm.group(0)))

        for href in HREF_RE.findall(text):
            href_total += 1
            resolved = resolve_internal(f.parent, href, repo_root)
            if resolved is None:
                external_total += 1
                continue
            if not resolved.is_file():
                broken_links.append((f.relative_to(out_dir).as_posix(), href))
            else:
                internal_links.add((f.relative_to(out_dir).as_posix(), resolved.relative_to(repo_root).as_posix()))

    # robots meta: 모두 같은 값(빌드 플래그)이어야 한다
    if len(robots_counter) != 1:
        failures.append(f"robots meta 값이 페이지마다 다릅니다: {dict(robots_counter)}")
    elif "(없음)" in robots_counter:
        failures.append("robots meta 가 없는 페이지가 있습니다")
    else:
        robots_val = next(iter(robots_counter))
        if robots_val not in ("noindex, nofollow", "index, follow"):
            warns.append(f"예상 밖 robots 값: {robots_val}")

    if forbidden_hits:
        failures.append(f"금지 문구 발견 {len(forbidden_hits)}건: {forbidden_hits[:10]}")
    if empty_titles:
        failures.append(f"title 없는 페이지 {len(empty_titles)}건: {empty_titles[:5]}")
    if broken_links:
        failures.append(f"깨진 내부 링크 {len(broken_links)}건: {broken_links[:10]}")

    # ── 5. 인덱스·허브 링크 연결 확인 ───────────────────────────────
    index_links = {dst for src, dst in internal_links if src == "index.html"}
    linked_hubs = [p for p in hub_files if p.relative_to(repo_root).as_posix() in index_links]
    if len(linked_hubs) != len(hub_files):
        missing = [p.relative_to(out_dir).as_posix() for p in hub_files if p.relative_to(repo_root).as_posix() not in index_links]
        failures.append(f"인덱스에서 연결되지 않은 기종 허브 {len(missing)}개: {missing[:5]}")

    # 각 허브에서 조합 페이지로 연결되는지
    for p in combo_files:
        hub_src_out = p.parent.parent.parent.relative_to(out_dir).as_posix() + "/index.html"
        dst_repo_rel = p.relative_to(repo_root).as_posix()
        parent_combo_link = (hub_src_out, dst_repo_rel) in internal_links
        if not parent_combo_link:
            failures.append(f"허브에서 연결되지 않은 조합 페이지: {p.relative_to(out_dir).as_posix()}")

    # ── 6. 조합 페이지 탭·데이터 확인 ──────────────────────────────
    raw_snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    snap_items = raw_snap["snapshot"]["items"] if isinstance(raw_snap.get("snapshot"), dict) else raw_snap["items"]
    by_id = {it["id"]: it for it in snap_items}
    combo_meta_issues = []
    for p in combo_files:
        rel = p.relative_to(out_dir).as_posix()  # {dev}/{carrier}/{gubun}/index.html
        text = p.read_text(encoding="utf-8", errors="replace")
        panels = re.findall(r'data-panel="([a-z]+)"', text)
        active_tabs = re.findall(r'class="tab[^"]*"[^>]*data-tab="([a-z]+)"', text)
        disabled_tabs = re.findall(r'class="tab"[^>]*disabled[^>]*>(공시지원금|선택약정 25%)<small>게시 정책 없음', text)

        policy_ids = re.findall(r"정책번호\s+([A-Z]\d+)", text)
        if not policy_ids:
            combo_meta_issues.append(f"{rel}: 정책번호 없음")
            continue
        ids = [pid for pid in policy_ids if pid in by_id]
        if len(ids) != len(policy_ids):
            combo_meta_issues.append(f"{rel}: 알 수 없는 정책번호 {set(policy_ids) - set(ids)}")
            continue
        combo_keys = {(by_id[i]["devId"], by_id[i]["carrier"], by_id[i]["gubun"]) for i in ids}
        if len(combo_keys) != 1:
            combo_meta_issues.append(f"{rel}: 서로 다른 조합의 정책번호가 섞임 {combo_keys}")
            continue
        ck = next(iter(combo_keys))
        modes = modes_by_combo[ck]
        expected_panels = [MODE_KEY[m] for m in MODE_KEY if m in modes]
        if sorted(panels) != sorted(expected_panels):
            combo_meta_issues.append(f"{rel}: 패널 {panels} != 기대 {expected_panels}")
        if sorted(active_tabs) != sorted(expected_panels):
            combo_meta_issues.append(f"{rel}: 탭 {active_tabs} != 기대 {expected_panels}")
        missing_modes = [MODE_KEY[m] for m in MODE_KEY if m not in modes]
        if len(disabled_tabs) != len(missing_modes):
            combo_meta_issues.append(f"{rel}: 비활성 '게시 정책 없음' 탭 {len(disabled_tabs)} != 기대 {len(missing_modes)}")
        # 필수 요소들
        for token in [
            "하루 약 ",
            "할부이자·결합할인·데이터량 차이 제외 가정치",
            "6개월(D+185) 유지 후 하향선 요금제 기준 가정",
            "실제로 하향하지 않으면 더 낼 수 있음",
            "B픽 추가지원금",
            "통신사지원금",
            "출고가",
            "제휴카드 없음",
            "단말기 반납 없음",
            "지난 7일 가격 기록",
        ]:
            if token not in text:
                combo_meta_issues.append(f"{rel}: 필수 문구 누락 '{token}'")
        # 옛 24개월 유지 일률 가정 문구가 남아 있으면 실패
        if "요금제 24개월 유지 가정" in text:
            combo_meta_issues.append(f"{rel}: 옛 가정 문구 남음 '요금제 24개월 유지 가정'")
    if combo_meta_issues:
        failures.append(f"조합 페이지 내용 문제 {len(combo_meta_issues)}건: {combo_meta_issues[:10]}")

    # ── 7. 지난 7일 가격 기록 안내 ─────────────────────────────────
    empty_hist_pages = 0
    hist_row_pages = 0
    for p in combo_files:
        t = p.read_text(encoding="utf-8", errors="replace")
        if "매일 가격 기록 수집 시작 전" in t:
            empty_hist_pages += 1
        if 'class="hist-row"' in t:
            hist_row_pages += 1

    # ── 결과 ───────────────────────────────────────────────────────
    summary = {
        "out": str(out_dir),
        "counts": {
            "totalHtml": len(html_files),
            "index": len(index_files),
            "deviceHubs": len(hub_files),
            "comboPages": len(combo_files),
            "expected": {"totalHtml": expected_total, "deviceHubs": expected_hubs, "comboPages": expected_combos},
        },
        "robots": dict(robots_counter),
        "forbiddenHits": len(forbidden_hits),
        "brokenInternalLinks": len(broken_links),
        "internalLinkChecks": len(internal_links),
        "hrefTotal": href_total,
        "externalLinks": external_total,
        "historyEmptyPages": empty_hist_pages,
        "historyRowPages": hist_row_pages,
        "warnings": warns,
        "failures": failures,
        "ok": not failures,
    }
    if args.json:
        Path(args.json).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"[verify] HTML {len(html_files)}개 = 인덱스 {len(index_files)} + 기종 허브 {len(hub_files)} + 조합 {len(combo_files)}")
    print(f"[verify] robots: {dict(robots_counter)}")
    print(f"[verify] 금지 문구: {len(forbidden_hits)}건 · 깨진 내부 링크: {len(broken_links)}건 · 내부 링크 {len(internal_links):,}건 확인 (href/src 전체 {href_total:,}, 외부 {external_total})")
    print(f"[verify] 7일 기록: 빈 자리 안내 {empty_hist_pages}페이지 · 기록 표시 {hist_row_pages}페이지")
    for w in warns:
        print("[verify] 경고:", w)
    if failures:
        print(f"[verify] FAIL — 문제 {len(failures)}건")
        for x in failures:
            print("  -", x)
        return 1
    print("[verify] PASS — 문제 0건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
