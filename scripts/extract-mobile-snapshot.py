#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B픽 휴대폰 조건표 스냅샷 추출기.

`hunsubok-web/bpick-share` 의 `mobile/index.html`(사전승낙서 차단 전 화면, 예:
`git show e9e5da2^:mobile/index.html`) 안에 내장된
`window.__BPICK_MOBILE_SNAPSHOT__` 객체와 `window.__BPICK_MOBILE_SNAPSHOT_ASOF__`
기준일을 읽어 표준 JSON 파일로 저장한다.

사용 예:
    python3 scripts/extract-mobile-snapshot.py \
        --input data/mobile-index-before-e9e5da2.html \
        --out data/mobile-snapshot.json

    # git 저장소에서 바로 읽기
    python3 scripts/extract-mobile-snapshot.py \
        --git-repo . --git-rev 'e9e5da2^' --git-path mobile/index.html \
        --out data/mobile-snapshot.json

출력 스키마 (`bpick-mobile-snapshot/1`):
    {
      "schema": "bpick-mobile-snapshot/1",
      "extractedAt": "2027-01-02T22:00:00+09:00",
      "source": "...",
      "asof": "2026-12-26",            # __BPICK_MOBILE_SNAPSHOT_ASOF__
      "counts": {"items": 203, "devices": 22, "images": 21},
      "warnings": [...],
      "snapshot": { ...window.__BPICK_MOBILE_SNAPSHOT__ 원문 그대로... }
    }

`scripts/build-mobile-pages.py --snapshot data/mobile-snapshot.json` 은 이 파일과
래퍼 없이 원문 스냅샷 객체만 담긴 JSON 둘 다 읽는다.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))

SNAPSHOT_VAR = "window.__BPICK_MOBILE_SNAPSHOT__"
ASOF_VAR = "window.__BPICK_MOBILE_SNAPSHOT_ASOF__"

# 정적 페이지 빌드에 반드시 있어야 하는 항목 필드
REQUIRED_ITEM_KEYS = (
    "id", "devId", "devModel", "devName", "cap", "maker",
    "carrier", "gubun", "mode", "keep", "contract",
    "P", "S", "A", "F", "plan", "changePlan", "buga",
    "usim", "date",
)
REQUIRED_TOP_KEYS = ("items", "imgs", "shop", "rate", "defaultMonths")


class SnapshotExtractError(Exception):
    pass


def extract_from_html(html_text: str) -> tuple[dict, str]:
    """HTML 문자열에서 (스냅샷 객체, 기준일) 을 뽑는다."""
    var_idx = html_text.find(SNAPSHOT_VAR)
    if var_idx < 0:
        raise SnapshotExtractError(
            f"{SNAPSHOT_VAR} 를 HTML 안에서 찾지 못했습니다. "
            "사전승낙서 차단(P0, e9e5da2) 이전의 mobile/index.html 인지 확인하세요."
        )
    eq_idx = html_text.find("=", var_idx + len(SNAPSHOT_VAR))
    brace_idx = html_text.find("{", eq_idx if eq_idx >= 0 else var_idx)
    if eq_idx < 0 or brace_idx < 0:
        raise SnapshotExtractError("스냅샷 할당식(= { ... })을 찾지 못했습니다.")

    decoder = json.JSONDecoder()
    try:
        snapshot, end_idx = decoder.raw_decode(html_text, brace_idx)
    except json.JSONDecodeError as exc:
        raise SnapshotExtractError(f"스냅샷 JSON 파싱 실패: {exc}") from exc

    # 기준일: 스냅샷 뒤쪽의 __BPICK_MOBILE_SNAPSHOT_ASOF__ = "YYYY-MM-DD"
    tail = html_text[end_idx:end_idx + 600]
    m = re.search(re.escape(ASOF_VAR) + r'\s*=\s*"(\d{4}-\d{2}-\d{2})"', tail)
    asof = m.group(1) if m else str(snapshot.get("today") or "")
    return snapshot, asof


def validate(snapshot: dict) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    if not isinstance(snapshot, dict):
        raise SnapshotExtractError("스냅샷 최상위가 객체(dict)가 아닙니다.")

    for key in REQUIRED_TOP_KEYS:
        if key not in snapshot:
            warnings.append(f"최상위 키 누락: {key}")

    items = snapshot.get("items")
    if not isinstance(items, list) or not items:
        raise SnapshotExtractError("snapshot.items 가 비어 있습니다.")

    seen_ids: set[str] = set()
    for i, item in enumerate(items):
        for key in REQUIRED_ITEM_KEYS:
            if key not in item:
                warnings.append(f"items[{i}] ({item.get('id', '?')}) 필드 누락: {key}")
        item_id = item.get("id")
        if item_id in seen_ids:
            warnings.append(f"중복 정책 id: {item_id}")
        seen_ids.add(item_id)
        for key in ("P", "S", "A", "F"):
            if key in item and not isinstance(item[key], (int, float)):
                warnings.append(f"{item_id}: {key} 가 숫자가 아닙니다 ({type(item[key]).__name__})")
        # 최종 구매가 공식 검산 — 공시: P−S−A, 선택약정: P−A
        if all(isinstance(item.get(k), (int, float)) for k in ("P", "S", "A", "F")):
            expect = (item["P"] - item["S"] - item["A"]) if item.get("mode") == "공시지원금" else (item["P"] - item["A"])
            if expect != item["F"]:
                warnings.append(
                    f"{item_id}: 최종 구매가 F={item['F']} 가 공식값 {expect} 와 다릅니다"
                )
        plan = item.get("plan")
        if not isinstance(plan, dict) or "amount" not in plan:
            warnings.append(f"{item_id}: plan.amount 없음")
        if not isinstance(item.get("buga"), list):
            warnings.append(f"{item_id}: buga 가 목록이 아닙니다")
        if item.get("hasCash") and not isinstance(item.get("offMap"), dict):
            warnings.append(f"{item_id}: hasCash 인데 offMap 이 없습니다")

    devices = sorted({it.get("devId") for it in items if it.get("devId")})
    counts = {
        "items": len(items),
        "devices": len(devices),
        "images": len(snapshot.get("imgs") or {}),
    }
    return counts, warnings


def read_git_file(repo: str, rev: str, path: str) -> str:
    proc = subprocess.run(
        ["git", "-C", repo, "show", f"{rev}:{path}"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise SnapshotExtractError(
            "git show 실패: " + proc.stderr.decode("utf-8", "replace").strip()
        )
    return proc.stdout.decode("utf-8", "replace")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="window.__BPICK_MOBILE_SNAPSHOT__ 추출 → JSON")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--input", help="스냅샷이 든 HTML 파일 경로 (예: data/mobile-index-before-e9e5da2.html)")
    src.add_argument("--git-repo", help="git 저장소 경로 (--git-rev/--git-path 와 함께)")
    ap.add_argument("--git-rev", default="e9e5da2^", help="git 리비전 (기본: e9e5da2^)")
    ap.add_argument("--git-path", default="mobile/index.html", help="git 경로 (기본: mobile/index.html)")
    ap.add_argument("--out", default="data/mobile-snapshot.json", help="출력 JSON 경로")
    ap.add_argument("--source", default="", help="source 라벨(보고용)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.input:
        input_path = Path(args.input)
        if not input_path.is_file():
            print(f"[extract] 입력 HTML 없음: {input_path}", file=sys.stderr)
            return 1
        html_text = input_path.read_text(encoding="utf-8", errors="replace")
        source = args.source or f"file:{input_path.as_posix()}"
    else:
        html_text = read_git_file(args.git_repo, args.git_rev, args.git_path)
        source = args.source or f"git:{args.git_rev.replace('^', '^')}:{args.git_path}"

    snapshot, asof = extract_from_html(html_text)
    counts, warnings = validate(snapshot)

    out_obj = {
        "schema": "bpick-mobile-snapshot/1",
        "extractedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "source": source,
        "asof": asof,
        "snapshotToday": snapshot.get("today"),
        "counts": counts,
        "warnings": warnings,
        "snapshot": snapshot,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=1), encoding="utf-8")

    if not args.quiet:
        print(f"[extract] 저장: {out_path} ({out_path.stat().st_size:,} bytes)")
        print(f"[extract] asof={asof} / 정책 {counts['items']}건 / 기기 {counts['devices']}종 / 이미지 {counts['images']}개")
        if warnings:
            print(f"[extract] 경고 {len(warnings)}건:")
            for w in warnings[:30]:
                print("  -", w)
        else:
            print("[extract] 검증 경고 0건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
