#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_mobile_snapshot.py 단위 테스트 (합성 데이터만 사용 — 실제 시트 값 없음)."""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import build_mobile_snapshot as bm  # noqa: E402


def synthetic_tabs():
    """작은 가짜 판매정책 시트 덤프."""
    return {
        "설정": [
            ["항목", "값", "설명"],
            ["매장명", "테스트매장", ""],
            ["상담사", "테스트상담", ""],
            ["전화번호", "010-0000-0000", ""],
            ["카카오톡 채널 URL", "http://example.invalid/kakao", ""],
            ["사전승낙 표시 문구", "사전승낙서 발급 진행 중", ""],
            ["할부수수료율", "0.059", ""],
            ["기본 할부개월", "24", ""],
            ["안내문구", "안내문구", ""],
            ["대표자", "홍길동", ""],
            ["사업자등록번호", "000-00-00000", ""],
            ["사업장 소재지", "테스트 주소", ""],
            ["통신판매업신고번호", "제 0000-0000 호", ""],
            ["가입안내 고지문 버전", "TEST-V1", ""],
            ["가입안내 시행일", "2026-12-23", ""],
            ["추가지원금 지급처 기본값", "", ""],
            ["추가지원금 지급일 기본값", "", ""],
            ["추가지원금 지급방식 기본값", "", ""],
            ["통신사지원금 기준일_SKT", "2026-12-18", ""],
            ["통신사지원금 기준일_KT", "2026-12-18", ""],
            ["통신사지원금 기준일_LG U+", "2026-12-23", ""],
        ],
        "요금제": [
            ["요금제ID", "통신사", "구간(A~G)", "요금제명", "월정액", "비고"],
            ["R1", "KT", "", "플랜A", "110000", ""],
            ["R2", "KT", "", "플랜B", "50000", ""],
        ],
        "부가서비스": [
            ["부가서비스ID", "통신사", "서비스명", "월이용료", "기본유지기간", "유형(필수/선택)", "비고"],
            ["B1", "KT", "필수팩 L", "9900", "4", "선택", "내부 메모 수수료 언급 금지"],
            ["B2", "KT", "구독팩", "", "4", "선택", "가격 미확인"],
        ],
        "단말기": [
            ["단말기ID", "제조사", "모델명(펫네임)", "모델코드", "용량", "출고가", "출시일", "노출(Y/N)", "순서", "메모",
             "화면", "무게", "배터리", "카메라", "주요 특징", "스펙 출처(확인일)"],
            ["D1", "제조사A", "가짜폰 1", "M1", "256GB", "1000000", "2026-01-01", "Y", "1",
             "태그: 최신|베스트 (복사)", "6.5형", "180g", "4000mAh", "후면 50MP", "특징", "공식 2026-12-22"],
            ["D2", "제조사B", "가짜폰 2", "M2", "128GB", "500000", "", "Y", "2", "태그: 최신", "6.1형", "170g", "3800mAh", "후면 48MP", "특징2", ""],
        ],
        "정책_부가서비스": [
            ["정책ID", "부가서비스ID", "월이용료", "유지기간(개월)", "필수여부", "비고", "유지표기(M+n/D+n)", "미유치 차감액(원)", "차감 메모"],
            ["P1", "B1", "9900", "4", "선택", "필수팩L · 내부", "M+3", "50000", "미유치 -5만원"],
            ["P1", "B2", "", "4", "선택", "구독팩 · 내부", "M+3", "20000", "미유치 -2만원"],
            ["P2", "B1", "9900", "4", "선택", "필수팩L", "M+3", "50000", "미유치 -5만원"],
            ["P3", "B1", "9900", "4", "선택", "필수팩L", "M+3", "50000", "미유치 -5만원"],
        ],
        "단말기_이미지": [
            ["모델명(펫네임)", "이미지(data URI)", "출처 URL", "확인일", "비고"],
            ["가짜폰 1", "data:image/webp;base64,AAAA", "", "", ""],
            ["가짜폰 2", "data:image/webp;base64,BBBB", "", "", ""],
        ],
        "거래처_신청링크": [
            ["거래처ID", "통신사", "가입유형", "공식신청_URL", "확인일", "비고"],
            ["V01", "KT", "", "https://example.invalid/apply", "", ""],
            ["V02", "KT", "", "https://example.invalid/other", "", ""],
        ],
        "정책": [
            ["정책ID", "적용일", "게시(Y/N)", "단말기ID", "통신사", "가입유형(번호이동/기기변경/신규가입)",
             "지원방식(공시지원금/선택약정)", "수수료등급", "통신사지원금", "약정기간", "최초요금제ID",
             "요금제유지기간(개월)", "유지후_변경가능요금제ID", "유심비", "기타가입조건", "거래처ID",
             "비고", "목표마진", "B픽 추가지원금(A)", "최종 단말기 구매가격(F)", "예상 마진(G)",
             "유지후 변경 기준(공식·2026-12-22)", "부가서비스 사용기간 총요금", "미유치 차감 합계(원)",
             "고가요금제 차이 × 6개월(원)", "회선유지_기간", "회선유지_추가조건", "추가지원금_지급처",
             "추가지원금_지급일", "추가지원금_지급방식", "변경가능_최저요금제_기준",
             "반환_사유_및_기간", "반환_금액_산정기준", "반환_예외"],
            # P1: 공시, 초과지원(현금 +@) — A_sheet 900000 > P-S=400000
            ["P1", "2026-12-24", "Y", "D1", "KT", "기기변경", "공시지원금", "등급비밀", "600000", "24", "R1",
             "6", "R2", "8800",
             "요금제 010 183일·MNP·기변 123일 유지 · 회선 183일 유지 · 추가지원금 활성화(37K이상): 5G 전모델 20만 적용시 선약 +5만원 · 24개월 개통만 가능 · 제휴카드 3만원 추가",
             "V01", "내부 비고 마진", "100000", "900000", "0", "107272", "", "21500", "20000", "384000",
             "", "", "", "", "", "", "", "", "", ""],
            # P2: 선택약정 (S 는 0 으로) — D1
            ["P2", "2026-12-21", "Y", "D1", "KT", "번호이동", "선택약정", "등급비밀", "600000", "24", "R1",
             "6", "R2", "8800", "요금제 유지: 선약 M+3 · 회선 유지 M+6~M+8 · 추가지원금 '선약' 20만원 이상 미등록시 -10만 차감 · 24개월 개통만 가능",
             "V01", "내부 비고", "100000", "300000", "700000", "100000", "", "", "", "", "", "", "", "", "", "", "", "", ""],
            # P3: 게시 N → 제외
            ["P3", "2026-12-21", "N", "D1", "KT", "번호이동", "공시지원금", "등급비밀", "600000", "24", "R1",
             "6", "R2", "8800", "", "V01", "", "", "300000", "100000", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
            # P4: 다른 거래처 V02 → 제외
            ["P4", "2026-12-21", "Y", "D2", "KT", "번호이동", "공시지원금", "등급비밀", "100000", "24", "R1",
             "6", "R2", "8800", "", "V02", "", "", "100000", "300000", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
            # P5: D2 공시 (동일 조합 아님: 번호이동 공시) — 핫 아님(devOrder 2)
            ["P5", "2026-12-24", "Y", "D2", "KT", "번호이동", "공시지원금", "등급비밀", "100000", "24", "R1",
             "6", "R2", "8800", "24개월 개통만 가능", "V01", "", "", "100000", "300000", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
        ],
    }


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tabs = synthetic_tabs()
        self.snap, self.stats, self.warnings = bm.build_snapshot(self.tabs, "2027-01-02")

    def test_counts_and_filters(self):
        ids = [x["id"] for x in self.snap["items"]]
        self.assertEqual(ids, ["P1", "P2", "P5"])  # P3(게시N)·P4(V02) 제외, hot 먼저(D1 hot → devOrder 1) → D2
        self.assertEqual(self.stats["publishedV01Rows"], 3)
        self.assertEqual(self.stats["devices"], 2)
        self.assertEqual(self.stats["images"], 2)
        self.assertEqual(self.snap["today"], "2027-01-02")

    def test_cash_cap_and_offmap(self):
        p1 = next(x for x in self.snap["items"] if x["id"] == "P1")
        # P=1000000, S=600000 → base 400000, A_sheet 900000 → F=0, A=400000, hasCash=1
        self.assertEqual((p1["F"], p1["A"], p1["S"], p1["P"]), (0, 400000, 600000, 1000000))
        self.assertEqual(p1["hasCash"], 1)
        # deductions 50000, 20000 → 부분합 0,20000,50000,70000. cash_amt=500000 → 모두 현금 남음 [0,1]
        self.assertEqual(sorted(p1["offMap"].keys(), key=int), ["0", "20000", "50000", "70000"])
        self.assertEqual(p1["offMap"]["0"], [0, 1])

    def test_select_plan_zero_subsidy_and_discount(self):
        p2 = next(x for x in self.snap["items"] if x["id"] == "P2")
        self.assertEqual(p2["S"], 0)
        self.assertEqual(p2["F"], 700000)
        self.assertEqual(p2["disc"], 27500)
        self.assertEqual(p2["disc2"], 12500)
        self.assertEqual(p2["monthly"]["24"]["planDiscount"], 27500)
        self.assertEqual(p2["monthly"]["24"]["total"], p2["inst"]["24"]["pay"] + 110000 - 27500)
        self.assertNotIn("offMap", p2)

    def test_cond_and_v16_and_applyurl(self):
        p1 = next(x for x in self.snap["items"] if x["id"] == "P1")
        self.assertEqual(p1["cond"], "요금제 010 D+185·MNP·기변 123일 유지 · 회선 D+185 유지 · 24개월 개통만 가능")
        self.assertEqual(p1["applyUrl"], "https://example.invalid/apply")
        self.assertEqual(set(p1["v16"].keys()), set(bm.V16_KEYS))
        self.assertTrue(all(v == "" for v in p1["v16"].values()))

    def test_buga_mapping(self):
        p1 = next(x for x in self.snap["items"] if x["id"] == "P1")
        self.assertEqual(len(p1["buga"]), 2)
        b1, b2 = p1["buga"]
        self.assertEqual((b1["name"], b1["price"], b1["priceKnown"], b1["total"], b1["deduction"], b1["dedKnown"], b1["keepLabel"]),
                         ("필수팩 L", 9900, True, 39600, 50000, True, "M+3"))
        self.assertEqual((b2["name"], b2["price"], b2["priceKnown"], b2["total"]), ("구독팩", 0, False, 0))
        self.assertEqual(p1["bugaSum"], 9900)
        self.assertEqual(p1["bugaTotal"], 39600)

    def test_hot_and_spec(self):
        p1 = next(x for x in self.snap["items"] if x["id"] == "P1")
        self.assertEqual(p1["hot"], 1)
        self.assertEqual(p1["devName"], "가짜폰 1 256GB")
        self.assertEqual(p1["spec"]["screen"], "6.5형")

    def test_validate_passes_and_banned_keyword_caught(self):
        checks, problems = bm.validate_snapshot(self.snap, self.stats, self.warnings)
        self.assertEqual(problems, [])
        bad = copy.deepcopy(self.tabs)
        for r in bad["설정"]:
            if r[0] == "안내문구":
                r[1] = "여기 수수료 가 들어감"
        snap2, stats2, warn2 = bm.build_snapshot(bad, "2027-01-02")
        checks2, problems2 = bm.validate_snapshot(snap2, stats2, warn2)
        self.assertTrue(any(p.startswith("banned_keywords_0") for p in problems2))

    def test_whitelist_rejects_unexpected_item_key(self):
        snap_bad = copy.deepcopy(self.snap)
        snap_bad["items"][0]["margin"] = 100000
        checks, problems = bm.validate_snapshot(snap_bad, self.stats, self.warnings)
        self.assertTrue(any(p.startswith("item_keys_whitelist") or p.startswith("banned_keys_0") for p in problems))

    def test_write_outputs_idempotent_and_window(self):
        with tempfile.TemporaryDirectory() as td:
            s1, _, _ = bm.build_snapshot(self.tabs, "2027-01-02")
            o1 = bm.write_outputs(td, "2027-01-02", s1)
            with open(os.path.join(td, "2027-01-02.json"), "rb") as f:
                raw1 = f.read()
            o2 = bm.write_outputs(td, "2027-01-02", s1)
            with open(os.path.join(td, "2027-01-02.json"), "rb") as f:
                raw2 = f.read()
            self.assertEqual(raw1, raw2)
            self.assertEqual(o1["dateSha256"], o2["dateSha256"])
            with open(os.path.join(td, "latest.json"), "rb") as f:
                self.assertEqual(f.read(), raw2)

            # 8일치를 만들되 하루(01-05)는 비워 둔 8일 창 시뮬레이션
            for d in ["2027-01-03", "2027-01-04", "2027-01-06", "2027-01-07", "2027-01-08", "2027-01-09", "2027-01-10"]:
                sd, _, _ = bm.build_snapshot(self.tabs, d)
                bm.write_outputs(td, d, sd)
            with open(os.path.join(td, "index.json"), encoding="utf-8") as f:
                idx = json.load(f)
            self.assertEqual(idx["windowDays"], 7)
            self.assertEqual(idx["to"], "2027-01-10")
            self.assertEqual(idx["from"], "2027-01-04")  # 01-10 기준 7일 창(01-04~01-10), 없는 01-05 생략
            self.assertEqual(idx["count"], 6)  # 01-04,06,07,08,09,10
            self.assertNotIn("2027-01-05", idx["dates"])
            self.assertNotIn("2027-01-03", idx["dates"])  # 창 밖
            with open(os.path.join(td, "last7days.json"), encoding="utf-8") as f:
                l7 = json.load(f)
            self.assertEqual(l7["dates"], ["2027-01-04", "2027-01-06", "2027-01-07", "2027-01-08", "2027-01-09", "2027-01-10"])
            e = next(x for x in l7["entries"] if x["devId"] == "D1" and x["mode"] == "공시지원금")
            self.assertEqual(sorted(e["prices"].keys()), l7["dates"])  # 창 밖(01-02)은 빠짐
            self.assertEqual(e["prices"]["2027-01-04"], 0)
            self.assertEqual(e["latest"], 0)
            self.assertEqual(e["change"], 0)  # 직전 기록일(01-04)도 0원 → 변동 0

            # 한 파일만 남은 경우(오늘 1회분)
        with tempfile.TemporaryDirectory() as td:
            bm.write_outputs(td, "2027-01-02", self.snap)
            with open(os.path.join(td, "index.json"), encoding="utf-8") as f:
                idx = json.load(f)
            self.assertEqual((idx["count"], idx["from"], idx["to"], idx["dates"]), (1, "2027-01-02", "2027-01-02", ["2027-01-02"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
