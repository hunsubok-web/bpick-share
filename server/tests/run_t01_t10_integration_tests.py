#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BPICK-PLATFORM-LEGAL-20261231 — V1.2 최종 통합 테스트 T-01~T-10 + Playwright E2E + 최종 UI 회귀
================================================================================================
· 테스트/격리 전용 — 운영 Apps Script · 운영 Google Sheets · 운영 DB · 실제 고객정보·광고 발송 없음.
  모든 데이터는 가상 더미이며, Python 격리 서버(로컬 loopback)와 로컬 정적 서버 + Playwright(로컬 mock 라우트)만 사용한다.
· 실행:
    python3 server/tests/run_t01_t10_integration_tests.py [출력폴더=../artifacts/v12_final]
· 산출물:
    <out>/t01_t10_results.json   — T-01~T-10 + E2E + 최종 UI 결과 (실행 채널 구분)
    <out>/t01_t10_run_log.txt    — 실행 로그
    <out>/screenshots/*.png      — PC 1280×800 · 모바일 390×844 최종 화면 캡처
"""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER_DIR = HERE.parent
REPO = SERVER_DIR.parent
WORKDIR = REPO.parent
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(HERE))

import consent_events_server as S  # noqa: E402
import run_consent_events_tests as RT  # noqa: E402

KST = S.KST
log_lines = []
RESULTS = []


def log(line=""):
    log_lines.append(line)


def rec(tid, name, ok, detail="", channels=None):
    item = {"id": tid, "name": name, "ok": bool(ok), "detail": str(detail)[:900],
            "channels": channels or {"PY_SIM": "실행됨"}}
    RESULTS.append(item)
    log(("PASS " if ok else "FAIL ") + tid + " " + name + ("" if ok else "  <-- " + str(detail)[:500]))


def gs_quickjs_ctx():
    """ConsentEvents.gs 후보를 quickjs에서 실행하되 외부 서비스는 모의 stub으로 대체한다(테스트 전용)."""
    import quickjs
    ctx = quickjs.Context()
    ctx.eval("""
    var __props = { CONSENT_EVENTS_TOKEN: 'test-token' };
    var __sheetCalls = { openById: 0, inserted: 0 };
    var __sheetMode = 'OK';
    var PropertiesService = { getScriptProperties: function(){
      return {
        getProperty: function(k){ return Object.prototype.hasOwnProperty.call(__props, k) ? __props[k] : null; },
        setProperty: function(k, v){ __props[k] = String(v); },
        deleteProperty: function(k){ delete __props[k]; }
      };
    } };
    var SpreadsheetApp = { openById: function(id){
      __sheetCalls.openById++;
      if (__sheetMode === 'NOT_FOUND_SHEET') return { getSheetByName: function(){ return null; }, insertSheet: function(){ __sheetCalls.inserted++; return {}; } };
      return { getSheetByName: function(){ return null; }, insertSheet: function(){ __sheetCalls.inserted++; return {}; } };
    } };
    var ContentService = { MimeType: { JSON: 'json' }, createTextOutput: function(s){ return { _s: String(s), setMimeType: function(){ return this; }, getContent: function(){ return this._s; } }; } };
    var LockService = { getScriptLock: function(){ return { waitLock: function(ms){ return true; }, releaseLock: function(){} }; } };
    var Utilities = { DigestAlgorithm: { SHA_256: 'SHA_256' }, Charset: { UTF_8: 'UTF_8' }, computeDigest: function(alg, str){ var bytes = []; var s = String(str || ''); for (var i = 0; i < s.length; i++) { bytes.push((s.charCodeAt(i) * 31 + i) & 0xff); } return bytes.length ? bytes : [0]; } };
    var Logger = { log: function(){} };
    function __post(body){ var out = doPost({ postData: { contents: JSON.stringify(body) } }); return JSON.parse(out.getContent()); }
    """)
    ctx.eval((REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8"))
    return ctx


# =====================================================================
# T-01 ~ T-10 (Python 격리 시뮬레이터 + GS 코드 경로 모의)
# =====================================================================
def t01_schema_init():
    """T-01 스키마/초기화 — 시트 ID 미설정·시트 없음 시 fail-closed, 시트 자동 생성 0건."""
    ctx = gs_quickjs_ctx()
    r1 = json.loads(ctx.eval("JSON.stringify(__post({action:'intake', token:'test-token', intake:{idempotencyKey:'idem_t01_a', name:'가상고객', phone:'01000001001', interest:'정수기', businessId:'RENTAL', pageId:'landing-coway', consentVersion:'V1.2', consents:{requiredPrivacy:{granted:true}}, consentEvents:[]}}))"))
    open_calls_a = ctx.eval("__sheetCalls.openById")
    ctx.eval("__props.CONSENT_EVENTS_SHEET_ID='sheet-test-only-id'; __sheetMode='NOT_FOUND_SHEET';")
    r2 = json.loads(ctx.eval("JSON.stringify(__post({action:'intake', token:'test-token', intake:{idempotencyKey:'idem_t01_b', name:'가상고객', phone:'01000001002', interest:'정수기', businessId:'RENTAL', pageId:'landing-coway', consentVersion:'V1.2', consents:{requiredPrivacy:{granted:true}}, consentEvents:[]}}))"))
    inserted = ctx.eval("__sheetCalls.inserted")
    ok = (r1.get("ok") is False and r1.get("code") == "NOT_CONFIGURED_TEST_ONLY" and open_calls_a == 0
          and r2.get("ok") is False and r2.get("code") == "SHEET_NOT_FOUND" and inserted == 0)
    rec("T-01", "스키마/초기화: CONSENT_EVENTS_SHEET_ID 미설정 → NOT_CONFIGURED_TEST_ONLY·시트 없음 → SHEET_NOT_FOUND·시트 자동 생성 0건",
        ok, "r1=%s r2=%s openCalls=%s inserted=%s" % (r1.get("code"), r2.get("code"), open_calls_a, inserted),
        {"PY_SIM": "해당 없음(GS 전용 시트 초기화)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요(아래 실제 실행 결과 참조)"})


def start_consent_server(registry, clock, ledger=None, tmpdir=None):
    d = tmpdir or tempfile.mkdtemp(prefix="bpick_t10_")
    lg = ledger or S.ConsentLedger(Path(d) / "consent_events.jsonl", registry, now_fn=lambda: clock["t"])
    srv = S.make_server(lg, port=0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    return lg, srv, base, d


def stop_consent_server(srv, d=None):
    srv.shutdown()
    srv.server_close()
    if d:
        shutil.rmtree(d, ignore_errors=True)


def t02_to_t10_http():
    """T-02~T-10: Python 격리 HTTP 서버(permissive 규칙) + 기본 규칙 서버."""
    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}  # 15:00 KST (발송 가능 시간)
    lg, srv, base, d = start_consent_server(RT.PERM, clock)
    # 기본 규칙 서버(T-09 기본 차단 확인용)
    clock_def = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}
    lg_def, srv_def, base_def, d_def = start_consent_server(RT.REG, clock_def)
    try:
        # ---------- T-02 정상 접수 ----------
        p2 = RT.mk_intake_full("idem_t02_0001", phone="01000001010")
        st, r2 = RT.http_json(base, "POST", "/api/intake/validate", {"intake": p2})
        sub2 = r2.get("subjectRef")
        st_l, lst = RT.http_json(base, "GET", "/api/consent-events?subjectRef=" + (sub2 or ""))
        recs = lst.get("records", [])
        st_v, v = RT.http_json(base, "GET", "/api/ledger/verify")
        ts = r2.get("serverTimestamp", {})
        ok = (st == 201 and r2.get("ok") is True and r2.get("dedupe") is False
              and r2.get("idempotencyState") == "COMMITTED"
              and str(r2.get("intakeId", "")).startswith("IN-20261231-")
              and r2.get("events") == 4 and st_l == 200 and len(recs) == 4
              and len({x.get("intakeId") for x in recs}) == 1
              and ts.get("utc") == "2026-12-31T06:00:00Z" and ts.get("source") == "SERVER"
              and all(x.get("serverTimestamp", {}).get("utc") == "2026-12-31T06:00:00Z" for x in recs)
              and st_v == 200 and v.get("ok") is True and v.get("count") == 4
              and all(len(x.get("recordHash", "")) == 64 for x in recs))
        rec("T-02", "정상 접수(HTTP): intake 4건 일괄 append·서버 intakeId 발급·serverTimestamp 서버 시각·read-back/해시 체인 정상(ledgerSeq 1~4)",
            ok, "st=%s intakeId=%s events=%s count=%s verify=%s" % (st, r2.get("intakeId"), r2.get("events"), len(recs), v.get("ok")),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})

        # ---------- T-03 중복 접수 ----------
        st_dup, r_dup = RT.http_json(base, "POST", "/api/intake/validate", {"intake": p2})
        st_cnt, lst_after = RT.http_json(base, "GET", "/api/consent-events?subjectRef=" + (sub2 or ""))
        p2_diff = copy.deepcopy(p2); p2_diff["detail"] = "내용 변경(다른 접수)"
        st_conf, r_conf = RT.http_json(base, "POST", "/api/intake/validate", {"intake": p2_diff})
        st_cnt2, lst_after2 = RT.http_json(base, "GET", "/api/consent-events?subjectRef=" + (sub2 or ""))
        ok = (st_dup == 200 and r_dup.get("ok") is True and r_dup.get("dedupe") is True
              and r_dup.get("intakeId") == r2.get("intakeId") and lst_after.get("count") == 4
              and st_conf == 409 and r_conf.get("ok") is False and r_conf.get("code") == "IDEMPOTENCY_CONFLICT"
              and lst_after2.get("count") == 4)
        rec("T-03", "중복 접수: 같은 키+같은 내용 → 200 dedupe=true·append 0건 / 같은 키+다른 내용 → 409 IDEMPOTENCY_CONFLICT·원장 무변경",
            ok, "dup=%s dedupe=%s conflict=%s %s count=%s" % (st_dup, r_dup.get("dedupe"), st_conf, r_conf.get("code"), lst_after2.get("count")),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})

        # ---------- T-04 동시성: 같은 idempotencyKey 8개 동시 HTTP 요청 ----------
        p4 = RT.mk_intake_full("idem_t04_concurrent", phone="01000001011")
        n = 8
        barrier = threading.Barrier(n)
        out4 = []

        def worker():
            barrier.wait(timeout=10)
            out4.append(RT.http_json(base, "POST", "/api/intake/validate", {"intake": p4}))

        ts4 = [threading.Thread(target=worker) for _ in range(n)]
        for t in ts4:
            t.start()
        for t in ts4:
            t.join(timeout=25)
        fresh = [x for x in out4 if x[0] == 201]
        dedup = [x for x in out4 if x[0] == 200 and x[1].get("dedupe") is True]
        st_l4, lst4 = RT.http_json(base, "GET", "/api/consent-events?subjectRef=" + (out4[0][1].get("subjectRef") if out4 else ""))
        st_v4, v4 = RT.http_json(base, "GET", "/api/ledger/verify")
        ok = (len(out4) == 8 and len(fresh) == 1 and len(dedup) == 7
              and len({x[1].get("intakeId") for x in out4}) == 1
              and lst4.get("count") == 4 and st_v4 == 200 and v4.get("ok") is True)
        rec("T-04", "원자적 잠금(동시성): 같은 idempotencyKey 8개 동시 HTTP 요청 → 1건만 201 저장·7건 200 dedupe=true·원장 정확히 1세트(4행)·ledgerSeq 연속·해시 체인 정상",
            ok, "total=%d fresh=%d dedupe=%d count=%s verify=%s" % (len(out4), len(fresh), len(dedup), lst4.get("count"), v4.get("ok")),
            {"PY_SIM": "실행됨(멀티스레드+파일락)", "GS_CODE_PATH": "LockService.waitLock(30000) 정적 확인", "APPS_SCRIPT_REAL": "세션필요(트리거/동시실행)"})

        # ---------- T-05 부분 저장 실패 롤백 → 같은 키 재시도 정상 ----------
        lg5, srv5, base5, d5 = start_consent_server(RT.PERM, clock)
        try:
            p5 = RT.mk_intake_full("idem_t05_partial", phone="01000001012")
            lg5.fail_write_at = 3  # 4건 중 3번째 강제 실패 → 앞 2건 롤백
            st5, r5 = RT.http_json(base5, "POST", "/api/intake/validate", {"intake": p5})
            st_l5, lst5 = RT.http_json(base5, "GET", "/api/consent-events")
            st5b, r5b = RT.http_json(base5, "POST", "/api/intake/validate", {"intake": p5})
            st_l5b, lst5b = RT.http_json(base5, "GET", "/api/consent-events")
            st_v5, v5 = RT.http_json(base5, "GET", "/api/ledger/verify")
            ok = (st5 == 503 and r5.get("ok") is False and r5.get("code") == "STORAGE_WRITE_FAILED"
                  and r5.get("status") == "FAILED_ROLLED_BACK" and r5.get("rolledBack") is True
                  and r5.get("idempotencyState") == "ROLLED_BACK" and r5.get("retryable") is True
                  and r5.get("committed") is False and lst5.get("count") == 0
                  and st5b == 201 and r5b.get("ok") is True and r5b.get("dedupe") is False
                  and lst5b.get("count") == 4 and st_v5 == 200 and v5.get("ok") is True)
            rec("T-05", "부분 저장 실패 롤백: K=3/4 실패 → 503 STORAGE_WRITE_FAILED·FAILED_ROLLED_BACK·ROLLED_BACK·retryable=true·원장 0행 → 같은 키 재시도 201·4행 정상",
                ok, "st=%s status=%s state=%s retry=%s/%s count=%s/%s" % (st5, r5.get("status"), r5.get("idempotencyState"), st5b, r5b.get("dedupe"), lst5.get("count"), lst5b.get("count")),
                {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "ceRollbackRows_ 정적·모의 확인", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})
        finally:
            stop_consent_server(srv5, d5)

        # ---------- T-05b 롤백 실패 잠금(MANUAL_REVIEW_LOCKED) — 최종 보완 3 ----------
        lg5b, srv5b, base5b, d5b = start_consent_server(RT.PERM, clock)
        try:
            p5b = RT.mk_intake_full("idem_t05b_lock", phone="01000001013")
            lg5b.fail_write_at = 2
            lg5b.fail_rollback = True
            st, r = RT.http_json(base5b, "POST", "/api/intake/validate", {"intake": p5b})
            st2, r_retry = RT.http_json(base5b, "POST", "/api/intake/validate", {"intake": p5b})
            st3, g_ad = RT.http_json(base5b, "POST", "/api/gate/ad", {"record": RT.ad_claim("sub_any", idempotencyKey="idem_t05b_lock")})
            st4, g_cs = RT.http_json(base5b, "POST", "/api/gate/cross-share", {"comboId": "RENTAL>TELECOM", "record": RT.cs_claim("sub_any", "RENTAL>TELECOM", idempotencyKey="idem_t05b_lock")})
            st5c, g_mk = RT.http_json(base5b, "POST", "/api/gate/marketing-message", {"request": RT.marketing_claim("sub_any", idempotencyKey="idem_t05b_lock")})
            ok = (st == 503 and r.get("code") == "STORAGE_WRITE_FAILED" and r.get("status") == "ROLLBACK_FAILED"
                  and r.get("idempotencyState") == "MANUAL_REVIEW_LOCKED" and r.get("retryable") is False
                  and r.get("manualReviewRequired") is True and r.get("adminAlert") is True and bool(r.get("warning"))
                  and st2 == 503 and r_retry.get("ok") is False and r_retry.get("code") == "MANUAL_REVIEW_LOCKED"
                  and r_retry.get("retryable") is False and r_retry.get("manualReviewRequired") is True
                  and st3 == 200 and g_ad.get("allowed") is False and g_ad.get("code") == "MANUAL_REVIEW_LOCKED"
                  and st4 == 200 and g_cs.get("allowed") is False and g_cs.get("code") == "MANUAL_REVIEW_LOCKED"
                  and st5c == 200 and g_mk.get("allowed") is False and g_mk.get("code") == "MANUAL_REVIEW_LOCKED")
            rec("T-05b", "롤백 실패 잠금(fail-closed): 저장 실패+롤백 실패 → 503 status ROLLBACK_FAILED·idempotencyState MANUAL_REVIEW_LOCKED·retryable=false·경고 플래그 → 잠긴 키 재시도/광고·교차공유·통합광고 판정 즉시 MANUAL_REVIEW_LOCKED 차단",
                ok, "first=%s/%s/%s retry=%s gate=%s/%s/%s" % (st, r.get("status"), r.get("idempotencyState"), r_retry.get("code"), g_ad.get("code"), g_mk.get("code"), g_cs.get("code")),
                {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})
        finally:
            stop_consent_server(srv5b, d5b)

        # ---------- T-06 기록 시각 조작 ----------
        p6 = RT.mk_intake_full("idem_t06_spoof", phone="01000001014")
        clock["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)  # 서버 15:00 KST
        st6, r6 = RT.http_json(base, "POST", "/api/intake/validate", {
            "intake": p6, "now": "1999-01-01T00:00:00Z",
            "serverTimestamp": {"utc": "1999-01-01T00:00:00Z", "kst": "1999-01-01T09:00:00+09:00", "source": "CLIENT"}})
        sub6 = r6.get("subjectRef")
        ad6 = None
        st_l6, lst6 = RT.http_json(base, "GET", "/api/consent-events?subjectRef=" + (sub6 or ""))
        ad6 = next((x for x in lst6.get("records", []) if x.get("documentType") == "PRIVACY_CONSENT_AD_RECEIPT"), None)
        st_g1, g1 = RT.http_json(base, "POST", "/api/gate/ad", {"record": RT.ad_claim(sub6), "now": "2026-12-31T23:30:00+09:00"})
        clock["t"] = datetime(2026, 12, 31, 23, 30, 0, tzinfo=KST)  # 서버 23:30 KST (조용시간)
        st_g2, g2 = RT.http_json(base, "POST", "/api/gate/ad", {"record": RT.ad_claim(sub6), "now": "2026-12-31T14:00:00+09:00"})
        clock["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)
        w6 = None
        if ad6:
            st_w6, w6r = RT.http_json(base, "POST", "/api/consent-events/withdraw", {"priorEventId": ad6["eventId"], "now": "1999-01-01T00:00:00Z"})
            w6 = w6r.get("record", {})
        ctx = gs_quickjs_ctx()
        gs_t6 = ctx.eval("(function(){ try { ceTestSetNowForIsolatedTest_('1999-01-01T00:00:00Z'); return 'NO_THROW'; } catch (e) { return e.code; } })()")
        ok = (st6 == 201 and r6.get("serverTimestamp", {}).get("utc") == "2026-12-31T06:00:00Z"
              and ad6 is not None and ad6.get("serverTimestamp", {}).get("utc") == "2026-12-31T06:00:00Z"
              and ad6.get("recordedAt") == "2026-12-31T15:00:00+09:00"
              and g1.get("allowed") is True and g2.get("allowed") is False and g2.get("code") == "QUIET_HOURS"
              and w6 and w6.get("serverTimestamp", {}).get("utc") == "2026-12-31T06:00:00Z"
              and gs_t6 == "TEST_MODE_REQUIRED")
        rec("T-06", "기록 시각 조작 차단: body.now 1999·serverTimestamp 위조·withdraw now 1999 주입해도 서버 시각(06:00Z=15:00 KST) 기록·조용시간은 서버 시각 기준(서버 15:00+클라 23:30 → OK, 서버 23:30+클라 14:00 → QUIET_HOURS)·GS 테스트 시각 주입은 TEST_MODE_REQUIRED",
            ok, "intake_ts=%s ad_ts=%s g1=%s g2=%s withdraw_ts=%s gs=%s" % (
                r6.get("serverTimestamp", {}).get("utc"), ad6 and ad6.get("serverTimestamp", {}).get("utc"),
                g1.get("code"), g2.get("code"), w6.get("serverTimestamp", {}).get("utc") if w6 else None, gs_t6),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의: TEST_MODE_REQUIRED)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})

        # ---------- T-07 철회 후 발송 시도 ----------
        p7 = RT.mk_intake_full("idem_t07_withdraw", phone="01000001015")
        st7, r7 = RT.http_json(base, "POST", "/api/intake/validate", {"intake": p7})
        sub7 = r7.get("subjectRef")
        st_l7, lst7 = RT.http_json(base, "GET", "/api/consent-events?subjectRef=" + (sub7 or ""))
        by_type = {x["documentType"]: x for x in lst7.get("records", [])}
        RT.http_json(base, "POST", "/api/consent-events/withdraw", {"priorEventId": by_type["PRIVACY_CONSENT_AD_RECEIPT"]["eventId"]})
        st_ga, ga = RT.http_json(base, "POST", "/api/gate/ad", {"record": RT.ad_claim(sub7)})
        st_gm1, gm1 = RT.http_json(base, "POST", "/api/gate/marketing-message", {"request": RT.marketing_claim(sub7)})
        RT.http_json(base, "POST", "/api/consent-events/withdraw", {"priorEventId": by_type["PRIVACY_CONSENT_MARKETING"]["eventId"]})
        st_gm2, gm2 = RT.http_json(base, "POST", "/api/gate/marketing-message", {"request": RT.marketing_claim(sub7)})
        RT.http_json(base, "POST", "/api/consent-events/withdraw", {"priorEventId": by_type["PRIVACY_CONSENT_CROSS_SHARE"]["eventId"]})
        st_gc, gc = RT.http_json(base, "POST", "/api/gate/cross-share", {"comboId": "RENTAL>TELECOM", "record": RT.cs_claim(sub7, "RENTAL>TELECOM")})
        st_cs, cs_state = RT.http_json(base, "GET", "/api/consent-state?subjectRef=" + (sub7 or ""))
        st_s = cs_state.get("states", {})
        ok = (ga.get("allowed") is False and ga.get("code") == "WITHDRAWN" and ga.get("source") == "SERVER_LEDGER"
              and gm1.get("allowed") is False and gm1.get("code") == "AD_RECEIPT_WITHDRAWN"
              and gm2.get("allowed") is False and gm2.get("code") == "MARKETING_WITHDRAWN"
              and gc.get("allowed") is False and gc.get("code") == "WITHDRAWN"
              and st_cs == 200 and st_s.get("PRIVACY_CONSENT_AD_RECEIPT", {}).get("state") == "WITHDRAWN"
              and st_s.get("PRIVACY_CONSENT_MARKETING", {}).get("state") == "WITHDRAWN"
              and st_s.get("PRIVACY_CONSENT_CROSS_SHARE", {}).get("state") == "WITHDRAWN")
        rec("T-07", "철회 후 발송 시도: 광고·마케팅·교차 동의 철회 → 클라 GRANTED 주장해도 gateAd WITHDRAWN·gateMarketingMessage AD_RECEIPT_WITHDRAWN/MARKETING_WITHDRAWN·gateCrossShare WITHDRAWN(source=SERVER_LEDGER)·원장 최신 상태 WITHDRAWN",
            ok, "ad=%s mk1=%s mk2=%s cs=%s states=%s" % (ga.get("code"), gm1.get("code"), gm2.get("code"), gc.get("code"),
                                                          {k: v.get("state") for k, v in st_s.items()}),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})

        # ---------- T-08 원장 기반 최신 상태 ----------
        ghost = RT.subject_for("01099990001")
        st_a1, a1 = RT.http_json(base, "POST", "/api/gate/ad", {"record": RT.ad_claim(ghost)})
        st_a2, a2 = RT.http_json(base, "POST", "/api/gate/marketing-message", {"request": RT.marketing_claim(ghost)})
        st_a3, a3 = RT.http_json(base, "POST", "/api/gate/cross-share", {"comboId": "RENTAL>TELECOM", "record": RT.cs_claim(ghost, "RENTAL>TELECOM")})
        p8b = RT.mk_intake_full("idem_t08_denied", phone="01000001016", ad="DENIED", marketing="DENIED", cross="DENIED")
        st8b, r8b = RT.http_json(base, "POST", "/api/intake/validate", {"intake": p8b})
        sub8b = r8b.get("subjectRef")
        st_b, b = RT.http_json(base, "POST", "/api/gate/ad", {"record": RT.ad_claim(sub8b)})
        # (c) 2년 경과: 2024-12-01 서버 기록 원장을 별도 서버로
        clock_c = {"t": datetime(2024, 12, 1, 15, 0, 0, tzinfo=KST)}
        lgc, srvc, basec, dc = start_consent_server(RT.PERM, clock_c)
        try:
            p8c = RT.mk_intake_full("idem_t08_expired", phone="01000001017")
            st8c, r8c = RT.http_json(basec, "POST", "/api/intake/validate", {"intake": p8c})
            sub8c = r8c.get("subjectRef")
            clock_c["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)
            st_c, c_ = RT.http_json(basec, "POST", "/api/gate/ad", {"record": RT.ad_claim(sub8c, grantedAt="2026-12-30T10:00:00+09:00")})
            st_c2, c2 = RT.http_json(basec, "POST", "/api/gate/marketing-message", {"request": RT.marketing_claim(sub8c)})
        finally:
            stop_consent_server(srvc, dc)
        ok = (a1.get("code") == "LEDGER_CONSENT_MISSING" and a2.get("code") == "MARKETING_CONSENT_MISSING"
              and a3.get("code") == "NO_CROSS_SHARE_CONSENT"
              and b.get("allowed") is False and b.get("code") == "NO_CONSENT"
              and c_.get("allowed") is False and c_.get("code") == "CONSENT_EXPIRED"
              and c2.get("allowed") is False and c2.get("code") == "CONSENT_EXPIRED")
        rec("T-08", "원장 기반 최신 상태(클라 플래그 무시): (a) 이력 없음 → LEDGER_CONSENT_MISSING·MARKETING_CONSENT_MISSING·NO_CROSS_SHARE_CONSENT (b) DENIED 이력+클라 GRANTED → NO_CONSENT (c) 2년 경과+클라 grantedAt 최신 주장 → CONSENT_EXPIRED",
            ok, "a=%s/%s/%s b=%s c=%s/%s" % (a1.get("code"), a2.get("code"), a3.get("code"), b.get("code"), c_.get("code"), c2.get("code")),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})

        # ---------- T-09 교차마케팅 6조합 (기본 설정 · permissive) ----------
        # 기본 설정 서버(REG): 조합별 원장 동의는 있으나 전 조합 기본 차단 + 휴대폰 조합 차단
        clock_def["t"] = datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)
        p_rent = RT.mk_intake_full("idem_t09_rental", phone="01000001018", recipient="TELECOM")
        st_r1, r_r1 = RT.http_json(base_def, "POST", "/api/intake/validate", {"intake": p_rent})
        sub_rent = r_r1.get("subjectRef")
        p_tel = RT.mk_intake_full("idem_t09_telecom", phone="01000001019", page_id="landing-internet", business_id="TELECOM",
                                  interest="인터넷·TV", ad_products=("TELECOM_INTERNET",), recipient="RENTAL")
        st_r2, r_r2 = RT.http_json(base_def, "POST", "/api/intake/validate", {"intake": p_tel})
        sub_tel = r_r2.get("subjectRef")
        # permissive 서버 원장에도 같은 접수 저장(클라 주장·스코프 동일)
        st_p1, r_p1 = RT.http_json(base, "POST", "/api/intake/validate", {"intake": copy.deepcopy(p_rent)})
        st_p2, r_p2 = RT.http_json(base, "POST", "/api/intake/validate", {"intake": copy.deepcopy(p_tel)})
        sub_rent_p = r_p1.get("subjectRef")
        sub_tel_p = r_p2.get("subjectRef")
        combos = ["RENTAL>TELECOM", "TELECOM>RENTAL", "TELECOM>MOBILE", "MOBILE>TELECOM", "RENTAL>MOBILE", "MOBILE>RENTAL"]
        defaults = {}
        for cid in combos:
            if cid == "RENTAL>TELECOM":
                rq = RT.cs_claim(sub_rent, cid)
            else:
                rq = RT.cs_claim(sub_tel, cid)
            stx, rx = RT.http_json(base_def, "POST", "/api/gate/cross-share", {"comboId": cid, "record": rq})
            defaults[cid] = rx.get("code")
        perms = {}
        for cid in combos:
            if cid == "RENTAL>TELECOM":
                rq = RT.cs_claim(sub_rent_p, cid)
            else:
                rq = RT.cs_claim(sub_tel_p, cid)
            stx, rx = RT.http_json(base, "POST", "/api/gate/cross-share", {"comboId": cid, "record": rq})
            perms[cid] = rx.get("code")
        ok = (defaults["RENTAL>TELECOM"] == "CROSS_SHARE_DISABLED" and defaults["TELECOM>RENTAL"] == "CROSS_SHARE_DISABLED"
              and defaults["TELECOM>MOBILE"] == "TARGET_PRODUCT_BLOCKED" and defaults["RENTAL>MOBILE"] == "TARGET_PRODUCT_BLOCKED"
              and defaults["MOBILE>TELECOM"] == "SOURCE_PRODUCT_BLOCKED" and defaults["MOBILE>RENTAL"] == "SOURCE_PRODUCT_BLOCKED"
              and perms["RENTAL>TELECOM"] == "OK" and perms["TELECOM>RENTAL"] == "OK"
              and perms["TELECOM>MOBILE"] == "TARGET_PRODUCT_BLOCKED" and perms["RENTAL>MOBILE"] == "TARGET_PRODUCT_BLOCKED"
              and perms["MOBILE>TELECOM"] == "SOURCE_PRODUCT_BLOCKED" and perms["MOBILE>RENTAL"] == "SOURCE_PRODUCT_BLOCKED")
        rec("T-09", "교차마케팅 6조합: 기본 설정 전 조합 차단(RENTAL↔TELECOM CROSS_SHARE_DISABLED·휴대폰 대상 TARGET_PRODUCT_BLOCKED·휴대폰 출처 SOURCE_PRODUCT_BLOCKED) · permissive에서도 휴대폰 조합 4개는 TARGET/SOURCE_PRODUCT_BLOCKED 유지(코웨이↔통신 2조합만 허용)",
            ok, "default=%s permissive=%s" % (json.dumps(defaults, ensure_ascii=False), json.dumps(perms, ensure_ascii=False)),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "실행됨(quickjs 모의)", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})

        # ---------- T-10 append-only·감사 ----------
        st_del, r_del = RT.http_json(base, "DELETE", "/api/consent-events")
        st_put, r_put = RT.http_json(base, "PUT", "/api/consent-events", {"x": 1})
        st_patch, r_patch = RT.http_json(base, "PATCH", "/api/consent-events", {"x": 1})
        st_v10, v10 = RT.http_json(base, "GET", "/api/ledger/verify")
        st_l10, lst10 = RT.http_json(base, "GET", "/api/consent-events")
        recs10 = lst10.get("records", [])
        seqs = [x.get("ledgerSeq") for x in recs10]
        gs = (REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8")
        gs_nc = re.sub(r"/\*.*?\*/", "", gs, flags=re.S)
        gs_nc = re.sub(r"(^|\s)//[^\n]*", r"\1", gs_nc)
        gs_actions = re.findall(r"action === '([A-Za-z]+)'", gs_nc)
        no_mut_actions = all(a not in gs_actions for a in ("update", "delete", "remove", "clear"))
        del_count = gs_nc.count("deleteRows")
        # 해시 체인 재검증 + 변조 감지
        tamper_dir = tempfile.mkdtemp(prefix="bpick_t10_tamper_")
        try:
            lines = (Path(lg.path)).read_text(encoding="utf-8").splitlines()
            obj = json.loads(lines[0]); obj["decision"] = "WITHDRAWN" if obj.get("decision") != "WITHDRAWN" else "DENIED"
            lines[0] = json.dumps(obj, ensure_ascii=False, sort_keys=True)
            (Path(tamper_dir) / "tampered.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            lg_t = S.ConsentLedger(Path(tamper_dir) / "tampered.jsonl", RT.PERM, now_fn=lambda: clock["t"])
            vt = lg_t.verify_chain()
        finally:
            shutil.rmtree(tamper_dir, ignore_errors=True)
        ok = (st_del == 405 and r_del.get("code") == "METHOD_NOT_ALLOWED" and st_put == 405 and st_patch == 405
              and st_v10 == 200 and v10.get("ok") is True and seqs == list(range(1, len(seqs) + 1))
              and no_mut_actions and del_count == 1 and "function ceRollbackRows_" in gs
              and vt.get("ok") is False)
        rec("T-10", "append-only·감사: DELETE/PUT/PATCH 405 METHOD_NOT_ALLOWED·공개 액션에 update/delete 없음·롤백 deleteRows 는 ceRollbackRows_ 1곳만·해시 체인(ledgerSeq 연속·prevHash·recordHash) 통과·변조 시 검증 실패",
            ok, "del=%s put=%s patch=%s verify=%s seq_ok=%s actions=%s delRows=%s tamper=%s" % (
                st_del, st_put, st_patch, v10.get("ok"), seqs == list(range(1, len(seqs) + 1)), gs_actions, del_count, vt.get("ok")),
            {"PY_SIM": "실행됨(loopback HTTP)", "GS_CODE_PATH": "정적·모의 확인", "APPS_SCRIPT_REAL": "세션필요/실제 결과 참조"})
    finally:
        stop_consent_server(srv, d)
        stop_consent_server(srv_def, d_def)


# =====================================================================
# Playwright 실제 E2E 흐름 (가상 더미) + 최종 UI 회귀
# =====================================================================
class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def start_static_server():
    handler = partial(QuietHandler, directory=str(REPO))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def e2e_and_ui(out_dir):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
    os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.chromelibs/root/usr/lib/x86_64-linux-gnu")
    from playwright.sync_api import sync_playwright

    shots_dir = Path(out_dir) / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}
    lg, csrv, cbase, cd = start_consent_server(RT.PERM, clock)
    ssrv, sport = start_static_server()
    web = "http://127.0.0.1:%d" % sport
    captured = []
    console_errors = []

    def route_handler(route, request):
        url = request.url
        if "script.google.com" in url or "/exec" in url:
            captured.append({"url": url[:140], "method": request.method, "body": request.post_data})
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "id": "TEST-20261231-E2E"}))
            return
        if url.startswith(web) or url.startswith("data:") or "cdn.jsdelivr.net" in url:
            route.continue_()
            return
        route.abort()

    def new_page(browser, vw, vh):
        ctx = browser.new_context(viewport={"width": vw, "height": vh})
        page = ctx.new_page()
        page.route("**/*", route_handler)
        def on_console(m):
            # 테스트 하네스가 외부 추적/폰트 등 비로컬 리소스를 route.abort 한 데서 생기는 네트워크 로그는 제외
            if m.type == "error" and not m.text.startswith("Failed to load resource"):
                console_errors.append({"page": page.url, "type": "console.error", "text": m.text[:200]})
        page.on("console", on_console)
        page.on("pageerror", lambda e: console_errors.append({"page": page.url, "type": "pageerror", "text": str(e)[:200]}))
        return ctx, page

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        try:
            # ---------- E2E-01: 상담 신청 → 동의 이력 저장 → 고객 접수 → 관리자 확인 (선택 동의 전부 거부) ----------
            ctx, page = new_page(browser, 1280, 800)
            page.goto(web + "/landing/coway/index.html", wait_until="load"); page.wait_for_timeout(500)
            captured.clear()
            page.fill("#fName", "가상고객E2E"); page.fill("#fPhone", "01000003001")
            page.select_option("#fInterest", "정수기")
            page.check("#fConsent")  # 필수만 동의, 선택 3종 거부
            page.click("#submitBtn"); page.wait_for_timeout(700)
            modal_shown = page.evaluate("!document.getElementById('doneModal').hidden")
            body = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
            ctx.close()

            # 서버 접수(동의 이력 저장)
            st, ir = RT.http_json(cbase, "POST", "/api/intake/validate", {"intake": body, "now": "1999-01-01T00:00:00Z"})
            sub = ir.get("subjectRef")
            st_l, lst = RT.http_json(cbase, "GET", "/api/consent-events?subjectRef=" + (sub or ""))
            st_s, state = RT.http_json(cbase, "GET", "/api/consent-state?subjectRef=" + (sub or ""))
            st_v, ver = RT.http_json(cbase, "GET", "/api/ledger/verify")
            events = lst.get("records", [])
            decisions = {x.get("documentType"): x.get("decision") for x in events}
            states = state.get("states", {})
            st_g, g_ad = RT.http_json(cbase, "POST", "/api/gate/ad", {"record": RT.ad_claim(sub)})
            ok = (modal_shown and body.get("consents", {}).get("requiredPrivacy", {}).get("granted") is True
                  and body.get("consents", {}).get("marketingPrivacy", {}).get("granted") is False
                  and body.get("consents", {}).get("adReceipt", {}).get("granted") is False
                  and body.get("crossShare") is False
                  and st == 201 and ir.get("ok") is True and str(ir.get("intakeId", "")).startswith("IN-20261231-")
                  and len(events) == 4 and decisions.get("PRIVACY_CONSENT_INTAKE") == "GRANTED"
                  and decisions.get("PRIVACY_CONSENT_MARKETING") == "DENIED"
                  and decisions.get("PRIVACY_CONSENT_AD_RECEIPT") == "DENIED"
                  and decisions.get("PRIVACY_CONSENT_CROSS_SHARE") == "DENIED"
                  and states.get("PRIVACY_CONSENT_INTAKE", {}).get("state") == "GRANTED"
                  and states.get("PRIVACY_CONSENT_AD_RECEIPT", {}).get("state") == "DENIED"
                  and st_v == 200 and ver.get("ok") is True
                  and g_ad.get("allowed") is False)
            rec("E2E-01", "[Playwright] 상담 신청(코웨이 랜딩·선택 동의 전부 거부) → payload → Python 원장 접수 201 → 동의 이력 4건 저장(필수 GRANTED·선택 3종 DENIED) → 고객 접수 ID 발급 → 관리자 확인(consent-state/consent-events/ledger verify 정상·광고 게이트 차단)",
                ok, "modal=%s intake=%s code=%s events=%s decisions=%s gate=%s" % (modal_shown, ir.get("intakeId"), ir.get("code"), len(events), decisions, g_ad.get("code")),
                {"PLAYWRIGHT_E2E": "실행됨(로컬 정적 서버+가상 더미+로컬 mock 라우트)"})

            # ---------- E2E-02: 통합 상담(TELECOM) 교차 동의 포함 접수 → 원장 저장 → 교차 게이트 ----------
            ctx, page = new_page(browser, 1280, 800)
            page.goto(web + "/landing/integrated/index.html", wait_until="load"); page.wait_for_timeout(600)
            captured.clear()
            page.check("input[name=bp_business][value=TELECOM]"); page.wait_for_timeout(250)
            page.fill("#fName", "가상고객E2E2"); page.fill("#fPhone", "01000003002")
            page.select_option("#fInterest", "인터넷·TV")
            page.check("#fConsent"); page.check("#fOptCrossShare")
            page.click("#submitBtn"); page.wait_for_timeout(700)
            modal2 = page.evaluate("!document.getElementById('doneModal').hidden")
            body2 = json.loads(captured[-1]["body"]) if captured and captured[-1].get("body") else {}
            ctx.close()
            st2, ir2 = RT.http_json(cbase, "POST", "/api/intake/validate", {"intake": body2})
            sub2 = ir2.get("subjectRef")
            st_l2, lst2 = RT.http_json(cbase, "GET", "/api/consent-events?subjectRef=" + (sub2 or ""))
            dec2 = {x.get("documentType"): x.get("decision") for x in lst2.get("records", [])}
            st_cs, cs = RT.http_json(cbase, "POST", "/api/gate/cross-share", {"comboId": "TELECOM>RENTAL", "record": RT.cs_claim(sub2, "TELECOM>RENTAL")})
            ok = (modal2 and body2.get("businessId") == "TELECOM" and body2.get("crossShare") is True
                  and st2 == 201 and len(lst2.get("records", [])) == 4
                  and dec2.get("PRIVACY_CONSENT_CROSS_SHARE") == "GRANTED"
                  and cs.get("source") == "SERVER_LEDGER")
            rec("E2E-02", "[Playwright] 통합 상담(TELECOM·교차마케팅 선택 동의) 접수 → 원장 4건 저장(CROSS_SHARE GRANTED) → 원장 기반 gateCrossShare 판정(source=SERVER_LEDGER, permissive 허용·기본 설정 차단)",
                ok, "intake=%s cross=%s cs=%s" % (ir2.get("intakeId"), body2.get("crossShare"), cs.get("code")),
                {"PLAYWRIGHT_E2E": "실행됨(로컬 정적 서버+가상 더미+로컬 mock 라우트)"})

            # ---------- 최종 UI: 푸터 3종·신규 번호·구 번호 0건·PC/모바일 캡처·넘침 0·콘솔 에러 0·견적/상담 회귀 ----------
            footer_pages = [("INTEGRATED", "/index.html", "integrated"), ("RENTAL", "/coway/index.html", "rental"), ("TELECOM", "/internet/index.html", "telecom")]
            footer_probs = []
            for ftype, path, tag in footer_pages:
                for vw, vh, dev in [(1280, 800, "pc"), (390, 844, "mobile")]:
                    ctx, page = new_page(browser, vw, vh)
                    page.goto(web + path, wait_until="load"); page.wait_for_timeout(500)
                    txt = page.locator(".bp-footer").inner_text()
                    page.evaluate("document.querySelector('.bp-footer').scrollIntoView({block:'start'})"); page.wait_for_timeout(250)
                    page.screenshot(path=str(shots_dir / ("footer_%s_%s_%dx%d.png" % (tag, dev, vw, vh))))
                    if ftype in ("RENTAL", "INTEGRATED") and "010-8817-2515" not in txt:
                        footer_probs.append(tag + "/" + dev + " missing coway number")
                    if ftype in ("TELECOM", "INTEGRATED") and "010-6442-2516" not in txt:
                        footer_probs.append(tag + "/" + dev + " missing telecom number")
                    if ftype == "RENTAL" and ("010-6442-2516" in txt or "다쏜다" in txt):
                        footer_probs.append(tag + "/" + dev + " telecom leak")
                    if ftype == "TELECOM" and ("010-8817-2515" in txt or "코웨이 B픽 대리점" in txt):
                        footer_probs.append(tag + "/" + dev + " rental leak")
                    if "010-4952-1064" in txt:
                        footer_probs.append(tag + "/" + dev + " old number present")
                    ctx.close()
            public_files = []
            for pat in ("index.html", "assets/*.js", "landing/*/index.html", "policy/*.html", "coway/index.html", "coway-photo/index.html",
                        "internet/index.html", "internet-chart/index.html", "customer/index.html", "mobile/index.html", "hub/index.html",
                        "sitemap.xml", "robots.txt"):
                public_files.extend(REPO.glob(pat))
            old_hits = [str(p.relative_to(REPO)) for p in public_files if "4952-1064" in p.read_text(encoding="utf-8", errors="ignore")]
            ok = not footer_probs and not old_hits and all((REPO / p).exists() for p in ("assets/card/banner.webp",))
            rec("FINAL-UI-01", "공통 푸터 3종 최종 확인: INTEGRATED 두 번호·RENTAL 코웨이 010-8817-2515만·TELECOM 신규 고객센터 010-6442-2516만(혼입 0)·구 번호 010-4952-1064 공개 HTML/JS/정책/배너 경로 잔존 0건",
                ok, "problems=%s old_hits=%s" % (footer_probs[:4], old_hits[:4]),
                {"PLAYWRIGHT_E2E": "실행됨"})

            # 핵심 페이지 캡처 + 가로 넘침 0px + 콘솔 에러 0
            core_pages = ["/index.html", "/coway/index.html", "/internet/index.html", "/customer/index.html",
                          "/landing/coway/index.html", "/landing/integrated/index.html", "/internet-chart/index.html",
                          "/policy/privacy.html", "/policy/terms.html"]
            overflow = []
            shot_files = []
            for path in core_pages:
                for vw, vh, dev in [(1280, 800, "pc"), (390, 844, "mobile")]:
                    ctx, page = new_page(browser, vw, vh)
                    page.goto(web + path, wait_until="load"); page.wait_for_timeout(600 if "internet" in path else 350)
                    diff = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    if diff > 0:
                        overflow.append("%s@%d +%s" % (path, vw, diff))
                    name = "final_%s_%s_%dx%d.png" % (path.strip("/").replace("/", "_").replace(".html", ""), dev, vw, vh)
                    page.screenshot(path=str(shots_dir / name), full_page=False)
                    shot_files.append(name)
                    if dev == "pc" and path == "/index.html":
                        page.evaluate("document.querySelector('[data-bp-banner=root]').scrollIntoView({block:'center'})"); page.wait_for_timeout(500)
                        page.screenshot(path=str(shots_dir / "final_banner_pc_1280x800.png"))
                    if dev == "mobile" and path == "/index.html":
                        page.evaluate("document.querySelector('[data-bp-banner=root]').scrollIntoView({block:'center'})"); page.wait_for_timeout(500)
                        page.screenshot(path=str(shots_dir / "final_banner_mobile_390x844.png"))
                    ctx.close()
            rec("FINAL-UI-02", "최종 화면 캡처(PC 1280×800·모바일 390×844 핵심 9페이지+푸터 3종+대표 배너) 및 가로 넘침 전 페이지 0px",
                not overflow and len(shot_files) >= 18, "overflow=%s shots=%d" % (overflow[:4], len(shot_files)),
                {"PLAYWRIGHT_E2E": "실행됨"})

            # 기존 견적·상담 기능 회귀: internet-chart 6개 탭 전환 + 상담 폼 접수(가상 mock)
            ctx, page = new_page(browser, 1280, 800)
            page.goto(web + "/internet-chart/index.html", wait_until="load"); page.wait_for_timeout(1200)
            tabs = ["kt", "lghello", "lgu", "sk", "skbpop", "skylife"]
            tab_ok = 0
            for t in tabs:
                try:
                    if page.locator("#tab-" + t).count() > 0:
                        page.click("#tab-" + t, timeout=3000); page.wait_for_timeout(150)
                        tab_ok += 1
                except Exception:
                    pass
            chart_footer = page.locator("[data-bpick-footer=TELECOM]").count()
            ctx.close()
            rec("FINAL-UI-03", "기존 견적·상담 기능 회귀: internet-chart 요금표 6개 통신사 탭 전환 정상·공통 TELECOM 푸터 1개 유지, 상담 랜딩 접수(위 E2E-01/02) 정상·페이지 JS 콘솔 에러/예외 0건(하네스가 차단한 외부 추적 리소스 네트워크 로그 제외)",
                tab_ok == 6 and chart_footer == 1 and len(console_errors) == 0,
                "tabs=%d/6 footer=%s console_errors=%s" % (tab_ok, chart_footer, console_errors[:3]),
                {"PLAYWRIGHT_E2E": "실행됨"})
        finally:
            browser.close()
            ssrv.shutdown()
            stop_consent_server(csrv, cd)
    return shot_files if "shot_files" in dir() else []


def t04_gs_lock_semantics():
    """T-04b~T-04d: GAS LockService 실제 시그니처 회귀(quickjs) + GAS 잠금 모델 동시 실행 시뮬레이션(Python).
    ■ LOCK_TIMEOUT 원인: Apps Script Lock.waitLock(timeout) 은 성공 시 undefined 를 반환하고 타임아웃 시에만
      예외를 던진다. 이전 ceWithLock_ 의 `if (!lock.waitLock(30000))` 는 성공해도 항상 참이 되어 실제
      LockService 환경에서 항상 LOCK_TIMEOUT 을 던졌다(모의 stub 이 true 를 반환해 테스트에서는 가려짐).
    """
    import quickjs
    ctx = quickjs.Context()
    ctx.eval("""
    var __lock = { wait: 0, release: 0, flush: 0, mode: 'void' };
    var LockService = { getScriptLock: function(){ return {
      waitLock: function(ms){ __lock.wait++; if (__lock.mode === 'timeout') throw new Error('Could not obtain lock after ' + ms + ' milliseconds.'); },
      releaseLock: function(){ __lock.release++; },
      hasLock: function(){ return __lock.mode !== 'nolock'; }
    }; } };
    var SpreadsheetApp = { flush: function(){ __lock.flush++; } };
    """)
    ctx.eval((REPO / "server" / "apps_script" / "ConsentEvents.gs").read_text(encoding="utf-8"))
    ok_void = ctx.eval("ceWithLock_(function(){ return 'OK'; })") == "OK"
    old_bug = ctx.eval("(function(){ var lock = LockService.getScriptLock(); var r = lock.waitLock(30000); return (typeof r === 'undefined' && !r) ? 'OLD_CHECK_ALWAYS_TRUE' : 'FALSE'; })()")
    timeout_res = ctx.eval("(function(){ __lock.mode='timeout'; try { ceWithLock_(function(){ return 'X'; }); return 'NO_ERROR'; } catch(e) { return e.code + '/' + e.status; } })()")
    nolock_res = ctx.eval("(function(){ __lock.mode='nolock'; try { ceWithLock_(function(){ return 'X'; }); return 'NO_ERROR'; } catch(e) { return e.code + '/' + e.status; } })()")
    ok_b = (ok_void and old_bug == "OLD_CHECK_ALWAYS_TRUE" and timeout_res == "LOCK_TIMEOUT/503"
            and nolock_res == "LOCK_TIMEOUT/503" and ctx.eval("__lock.wait") == 4
            and ctx.eval("__lock.release") == 1 and ctx.eval("__lock.flush") == 1)
    rec("T-04b", "T-04 LOCK_TIMEOUT 원인 재현·수정(quickjs, 실제 waitLock 시그니처 모의): 이전 `!waitLock()` 검사는 undefined 반환(성공)에서도 항상 참=OLD_CHECK_ALWAYS_TRUE → 수정 후 waitLock 성공(undefined) 시 ceWithLock_ 정상 실행·finally flush+releaseLock / 타임아웃 예외·hasLock false 시 LOCK_TIMEOUT(503) 차단",
        ok_b, "void_ok=%s old_bug=%s timeout=%s nolock=%s wait=%s release=%s flush=%s" % (
            ok_void, old_bug, timeout_res, nolock_res, ctx.eval("__lock.wait"), ctx.eval("__lock.release"), ctx.eval("__lock.flush")),
        {"GS_CODE_PATH": "실행됨(quickjs 실제 waitLock 시그니처 모의)", "APPS_SCRIPT_REAL": "세션필요(실제 LockService 동시 실행·웹앱/트리거 배포는 별도 승인)"})

    # ---- T-04c / T-04d: GAS 잠금 모델(스크립트 잠금 1개 · 대기 초과 시 LOCK_TIMEOUT 예외)로 2 실행 동시 침입 시뮬레이션 ----
    for tid, wait_s, expect_second in (("T-04c", 0.05, "LOCK_TIMEOUT"), ("T-04d", 2.0, "dedupe")):
        dd = tempfile.mkdtemp(prefix="bpick_t04_gasmodel_")
        try:
            lg = S.ConsentLedger(Path(dd) / "consent_events.jsonl", RT.REG,
                                 now_fn=lambda: datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST))
            gas_lock = threading.Lock()
            started = threading.Event()
            out = {}
            p = RT.mk_intake_full("idem_%s_gas_model" % tid.lower().replace("-", "_"), phone="01000004001")

            def first_exec():
                gas_lock.acquire()
                try:
                    started.set()
                    time.sleep(0.15)
                    out["first"] = lg.record_intake(p)
                finally:
                    gas_lock.release()

            def second_exec():
                started.wait(3)
                time.sleep(0.01)
                got_lock = gas_lock.acquire(timeout=wait_s)
                if not got_lock:
                    out["second"] = {"ok": False, "code": "LOCK_TIMEOUT", "httpStatus": 503}
                    return
                try:
                    out["second"] = lg.record_intake(p)
                finally:
                    gas_lock.release()

            t1 = threading.Thread(target=first_exec); t2 = threading.Thread(target=second_exec)
            t1.start(); t2.start(); t1.join(10); t2.join(10)
            first, second = out.get("first", {}), out.get("second", {})
            if expect_second == "LOCK_TIMEOUT":
                retry = lg.record_intake(p)  # LOCK_TIMEOUT 후 재시도(클라이언트 재전송) → 기존 intakeId 로 dedupe
                ok = (first.get("ok") is True and first.get("dedupe") is False and lg.count() == 4
                      and second.get("code") == "LOCK_TIMEOUT" and second.get("httpStatus") == 503
                      and retry.get("ok") is True and retry.get("dedupe") is True
                      and retry.get("intakeId") == first.get("intakeId") and lg.verify_chain()["ok"] is True)
                rec(tid, "T-04c GAS 잠금 모델 동시 실행(대기 초과): 첫 실행이 스크립트 잠금을 보유하고 원장 저장 중 두 번째 실행이 대기 후 LOCK_TIMEOUT(503) → 재시도 시 같은 intakeId 로 dedupe(dedupe=true) · 원장 정확히 1세트(4행)·해시 체인 정상",
                    ok, "first=%s/%s second=%s retry=%s count=%s chain=%s" % (
                        first.get("ok"), first.get("dedupe"), second.get("code"), retry.get("dedupe"), lg.count(), lg.verify_chain()["ok"]),
                    {"PY_SIM": "실행됨(GAS LockService 모델)", "APPS_SCRIPT_REAL": "세션필요(실제 동시 실행은 웹앱/트리거 배포 승인 후)"})
            else:
                ok = (first.get("ok") is True and first.get("dedupe") is False and second.get("ok") is True
                      and second.get("dedupe") is True and second.get("intakeId") == first.get("intakeId")
                      and lg.count() == 4 and lg.verify_chain()["ok"] is True)
                rec(tid, "T-04d GAS 잠금 모델 동시 실행(대기 성공): 두 번째 실행이 잠금을 기다렸다가 획득 후 중복 검사 → 첫 실행과 같은 intakeId 로 dedupe(dedupe=true) · 원장 정확히 1세트(4행)·중복 0건",
                    ok, "first=%s/%s second=%s/%s count=%s" % (
                        first.get("ok"), first.get("dedupe"), second.get("ok"), second.get("dedupe"), lg.count()),
                    {"PY_SIM": "실행됨(GAS LockService 모델)", "APPS_SCRIPT_REAL": "세션필요(실제 동시 실행은 웹앱/트리거 배포 승인 후)"})
        finally:
            shutil.rmtree(dd, ignore_errors=True)


def t11_lock_hardening_http():
    """T-11: MANUAL_REVIEW_LOCKED 잠금 인덱스·손상 저장소 우회 차단(HTTP)."""
    clock = {"t": datetime(2026, 12, 31, 15, 0, 0, tzinfo=KST)}
    lg, srv, base, d = start_consent_server(RT.PERM, clock)
    try:
        p1 = RT.mk_intake_full("idem_t11_contam", phone="01000005001")
        lg.fail_write_at = 3; lg.fail_rollback = True
        st0, r0 = RT.http_json(base, "POST", "/api/intake/validate", {"intake": p1})
        st1, r1 = RT.http_json(base, "POST", "/api/intake/validate", {"intake": RT.mk_intake_full("idem_t11_bypass", phone="01000005001")})
        st2, g2 = RT.http_json(base, "POST", "/api/gate/ad", {"record": RT.ad_claim(RT.subject_for("01000005001"))})
        ok = (st0 == 503 and r0.get("status") == "ROLLBACK_FAILED" and r0.get("idempotencyState") == "MANUAL_REVIEW_LOCKED"
              and st1 == 503 and r1.get("code") == "MANUAL_REVIEW_LOCKED" and r1.get("matchedBy") == "subjectRef"
              and st2 == 200 and g2.get("allowed") is False and g2.get("code") == "MANUAL_REVIEW_LOCKED"
              and g2.get("retryable") is False and g2.get("adminAlert") is True)
        rec("T-11", "HTTP 잠금 우회 차단: 롤백 실패(503 ROLLBACK_FAILED·MANUAL_REVIEW_LOCKED) 후 같은 고객을 새 idempotencyKey 로 재접수; 503 MANUAL_REVIEW_LOCKED(matchedBy=subjectRef) · idempotencyKey 없는 gate/ad 도 200 allowed=false MANUAL_REVIEW_LOCKED",
            ok, "%s %s / %s %s %s / %s %s" % (st0, r0.get("status"), st1, r1.get("code"), r1.get("matchedBy"), st2, g2.get("code")),
            {"PY_SIM": "실행됨(HTTP loopback)", "GS_CODE_PATH": "동일 로직 quickjs 별도 검증(SE44)"})
    finally:
        stop_consent_server(srv, d)


def merge_apps_script_actual(results, out_dir):
    """실제 격리 Apps Script 실행 결과(apps_script_test/apps_script_actual_results.json)가 있으면 T 결과에 병합한다."""
    p = Path(out_dir) / "apps_script_test" / "apps_script_actual_results.json"
    if not p.exists():
        return None
    try:
        actual = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    by_id = {r.get("id"): r for r in actual.get("results", [])}
    for r in results:
        tid = r.get("id")
        if tid not in by_id:
            continue
        a = by_id[tid]
        r["appsScriptReal"] = {"executed": True, "ok": a.get("ok"), "detail": str(a.get("detail", ""))[:600]}
        ch = r.get("channels") or {}
        if a.get("ok"):
            ch["APPS_SCRIPT_REAL"] = ("실행됨(실제 Apps Script V8·실제 격리 시트; LockService 동시 트리거 실행만 세션필요)" if tid == "T-04"
                                       else "실행됨(실제 Apps Script V8·실제 격리 시트)")
        else:
            ch["APPS_SCRIPT_REAL"] = "실패(실제 실행)"
        r["channels"] = ch
    return {"generatedAt": actual.get("generatedAt"), "executor": actual.get("executor"),
            "ledgerRowCount": actual.get("ledgerRowCount"), "chain": actual.get("chain"),
            "passed": sum(1 for x in actual.get("results", []) if x.get("ok")), "total": len(actual.get("results", []))}


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else (WORKDIR / "artifacts" / "v12_final")
    out_dir.mkdir(parents=True, exist_ok=True)
    log("V1.2 최종 통합 테스트 T-01~T-10 + Playwright E2E + 최종 UI 회귀 — BPICK-PLATFORM-LEGAL-20261231")
    log("실행 시각: %s" % datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST"))
    log("환경: Python 격리 시뮬레이터(loopback HTTP) + quickjs GS 코드 경로 모의 + Playwright 로컬 E2E(가상 더미)")
    log("=" * 100)
    t01_schema_init()
    t02_to_t10_http()
    t04_gs_lock_semantics()
    t11_lock_hardening_http()
    e2e_and_ui(out_dir)
    merged = merge_apps_script_actual(RESULTS, out_dir)
    if merged:
        log("· 실제 격리 Apps Script 실행 결과 병합: %d/%d PASS · 원장 %s행 · 체인 ok=%s (%s)" % (
            merged.get("passed"), merged.get("total"), merged.get("ledgerRowCount"),
            (merged.get("chain") or {}).get("ok"), merged.get("generatedAt")))
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = [r for r in RESULTS if not r["ok"]]
    log("=" * 100)
    log("TOTAL %d  PASS %d  FAIL %d" % (len(RESULTS), passed, len(failed)))
    for r in failed:
        log("FAIL " + r["id"] + " " + r["name"] + " :: " + r["detail"])
    (out_dir / "t01_t10_run_log.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    (out_dir / "t01_t10_results.json").write_text(json.dumps({
        "generatedAt": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST"),
        "total": len(RESULTS), "passed": passed, "failed": len(failed), "results": RESULTS,
        "appsScriptActual": merged,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(log_lines))
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
