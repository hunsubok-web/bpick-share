# CONSENT_EVENTS 동의 이력 원장 — API/저장 스펙 및 Apps Script 후보 (V1.2 rev2)

> **테스트/격리 환경 전용.** 운영 Apps Script · 운영 Google Sheets · 운영 DB에는 연결·배포하지 않았습니다.
> 검증은 `server/consent_events_server.py` (로컬 loopback 시뮬레이터) + `server/tests/run_consent_events_tests.py` 로만 수행했습니다.
> `server/apps_script/ConsentEvents.gs` 는 **미배포 후보 코드**이며, 붙여넣기·배포는 별도 승인 후 테스트용 시트에서만 진행합니다.

## 1. 구성 파일

| 파일 | 역할 |
|---|---|
| `server/consent_events_server.py` | CONSENT_EVENTS 원장(JSONL append-only + 해시 체인) · 검증 · 게이트 · 보유기간 · HTTP API (Python 표준 라이브러리만) |
| `server/consent_registry.json` | `assets/bpick-config.js`·`bpick-consent.js` 에서 내보낸 서버 대조용 레지스트리 (동의 원문 canonicalText · FNV-1a/SHA-256 해시 · 버전 · 조합 · 조용시간 · 보유기간 · 채널/승인 상태) |
| `tools/export_consent_registry.py` | 레지스트리 재생성 스크립트 (드리프트 검증용) |
| `server/apps_script/ConsentEvents.gs` | Apps Script 후보 코드 (doPost 라우터 · 시트 appendRow 만 사용 · LockService · read-back 검증 · fail-closed) |
| `server/tests/run_consent_events_tests.py` | 자동 검증 53건 (SE01~SE30) · 실패 시 종료 코드 1 |
| `artifacts/consent_events/consent_events_server_test_log.txt` | 실제 실행 로그 증적 (53 PASS / 0 FAIL) |
| `artifacts/consent_events/consent_events_sample.jsonl` | 실제 테스트 원장 샘플 (가상 고객 · 전화번호는 해시 `subjectRef` 만 저장) |

## 2. CONSENT_EVENTS 레코드 스키마 (append-only)

| 필드 | 설명 |
|---|---|
| `ledgerSeq` | 서버가 부여하는 1부터 연속 번호 (수정·삭제 없음) |
| `eventId` | 이벤트 ID (클라이언트 제안 또는 서버 생성) |
| `intakeId` | **고객 접수 ID — 서버가 발급** (`IN-YYYYMMDD-XXXXXX`) |
| `subjectRef` | 전화번호 원문 대신 저장하는 단방향 해시 식별자 (`sub_` + sha256 16자) |
| `businessId`, `recipientId`, `pageId` | 담당 사업자 · 수령 사업자(교차 제공 시) · 페이지 |
| `purposeCode`, `legalBasisCode`, `documentType` | 처리 목적 · 적법 근거 · 동의 문서 유형 |
| `documentVersion` | 동의 문서 버전 (현재 `V1.2`) — 서버 레지스트리와 불일치 시 거절 |
| `displayedTextHash` (FNV-1a, UTF-16) / `documentTextSha256` | **동의 원문 해시** — 서버 레지스트리 원문과 불일치 시 `HASH_MISMATCH` 거절 |
| `decision` | `GRANTED` / `DENIED` / `WITHDRAWN` |
| `channel`, `method`, `evidenceRef`, `actorRole`, `priorEventId` | 채널(문자/카카오) · 수단(WEB) · 증빙 참조 · 주체 · 철회 대상 이벤트 |
| `retentionClass` | `CONSULT_END_PLUS_90D` / `MARKETING_MAX_2Y` |
| `approvalStatus` | 기록 시점 동의 문구 승인 상태 (`DRAFT_TEST_ONLY`) |
| `idempotencyKey`, `requestId`, `intakePayloadHash` | **중복 접수 방지** 키 · 요청 ID · 요청 내용 해시 |
| `clientTimestamp` | 브라우저가 보낸 참고용 시각 (신뢰하지 않음) |
| `serverTimestamp` | **서버가 부여하는 시각** `{utc, kst, source:"SERVER"}` — 클라이언트가 보낸 `serverTimestamp` 는 무시·폐기 |
| `recordedAt` | 서버 기록 시각(KST) |
| `prevHash`, `recordHash` | 해시 체인 — 직전 레코드 해시 연결, 기존 행 변조 시 `verify_chain` 실패 |

## 3. HTTP API (테스트 서버 `http://127.0.0.1:<port>`)

| 메서드 · 경로 | 기능 | 성공 |
|---|---|---|
| `GET /api/health` | 상태 | 200 `{ok, service:"consent_events_isolated_test_server", records}` |
| `GET /api/consent-events?subjectRef=&documentType=` | 원장 조회(읽기 전용) | 200 `{ok, count, records}` |
| `GET /api/ledger/verify` | 해시 체인 무결성 | 200 `{ok:true, count, headHash}` / 변조 시 409 `{ok:false, reason}` |
| `POST /api/consent-events` | 단일 이벤트 append (검증 후 서버 시각 부여) | 201 `{ok:true, record}` |
| `POST /api/consent-events/withdraw` | 철회 이벤트 append (`priorEventId` 연결, 재요청 시 200 dedupe) | 201 / 200 |
| `POST /api/intake/validate` | 접수 검증 + 동의 이벤트 일괄 append (같은 `idempotencyKey`+같은 내용 → 200 dedupe, 다른 내용 → 409) | 201 / 200 |
| `POST /api/gate/ad` | `canSendAds` (강화판) | 200 `{allowed, code}` |
| `POST /api/gate/marketing-message` | 광고 발송 통합 검증 | 200 `{allowed, code}` |
| `POST /api/gate/cross-share` | 교차마케팅 조합별 게이트 (철회 즉시 차단) | 200 `{allowed, code}` |
| `POST /api/gate/mobile-sales` | 휴대폰 판매·접수 API 게이트 | 200 `{ok:true}` / 422 `MOBILE_SALES_DISABLED` |
| `POST /api/retention/evaluate` | 보유기간 평가 (90일·30일·2년·14일 통지) | 200 `{state, action, deletionDue, noticeDue}` |
| `PUT` / `DELETE` / `PATCH` | **허용하지 않음** — append-only | 405 `METHOD_NOT_ALLOWED` |

### 오류 코드(주요)

- 검증: `UNKNOWN_DOCUMENT` · `CONSENT_VERSION_MISSING` · `STALE_VERSION`(409) · `PURPOSE_MISMATCH` · `HASH_MISMATCH` · `INVALID_DECISION` · `INVALID_BUSINESS` · `DUPLICATE_EVENT`(409) · `PRIOR_EVENT_NOT_FOUND`(404) · `ALREADY_WITHDRAWN`(409) · `PRIOR_DOCUMENT_MISMATCH`
- 접수: `IDEMPOTENCY_KEY_REQUIRED`(400) · `IDEMPOTENCY_CONFLICT`(409) · `MOBILE_SALES_DISABLED` · `UNKNOWN_PAGE` · `PAGE_NO_INTAKE` · `BUSINESS_NOT_SELECTED` · `INVALID_BUSINESS` · `WRONG_BUSINESS_FOR_PAGE` · `SERVICE_BLOCKED` · `INTEREST_NOT_ALLOWED` · `REQUIRED_CONSENT_MISSING` · `CONSENT_EVENTS_MISSING`
- 저장: `STORAGE_WRITE_FAILED`(503) — append·fsync·read-back 불일치·예외 시 원장을 원래 크기로 되돌리고 **성공 응답을 보내지 않는다(fail-closed)**
- 게이트: `ADS_DISABLED` · `PRODUCT_NOT_ALLOWED` · `BUSINESS_PRODUCT_MISMATCH` · `SENDER_MISMATCH` · `CHANNEL_DISABLED` · `FREE_OPT_OUT_NOT_READY` · `SENDER_NOT_APPROVED` · `NO_CONSENT` · `WITHDRAWN` · `PRODUCT_CONSENT_LIST_MISSING` · `CHANNEL_CONSENT_LIST_MISSING` · `REQUIRED_CONSENT_EVIDENCE_MISSING` · `INTAKE_ID_MISSING` · `EVIDENCE_REF_MISSING` · `CONSENT_TEXT_HASH_MISSING` · `CONSENT_VERSION_MISSING` · `VERSION_NOT_APPROVED` · `STALE_VERSION` · `SUBCONTRACTED_DATA` · `EXISTING_CUSTOMER_UNVERIFIED` · `CONSENT_EXPIRED` · `RECONFIRM_DUE` · `QUIET_HOURS` · `PRODUCT_NOT_CONSENTED` · `CHANNEL_NOT_CONSENTED` · `MARKETING_CONSENT_MISSING` · `MARKETING_WITHDRAWN` · `AD_RECEIPT_CONSENT_MISSING` · `AD_RECEIPT_WITHDRAWN` · `CROSS_SHARE_DISABLED` · `CROSS_PRODUCT_DISABLED` · `COMBINATION_NOT_APPROVED` · `UNKNOWN_COMBINATION` · `TARGET_PRODUCT_BLOCKED` · `SOURCE_PRODUCT_BLOCKED` · `RECIPIENT_MISMATCH` · `WRONG_SOURCE_BUSINESS` · `NO_CROSS_SHARE_CONSENT`

## 4. 접수 payload 추가 필드 (클라이언트 → 서버)

기존 필드 `name, phone, interest, detail, consent, page, source` 유지 + 아래를 추가해 전송합니다 (`bpick-consent.js buildPayloadExtra`).

```
businessId, businessName, pageId, formVersion, consentVersion,
idempotencyKey, requestId, submittedAt,
consents{requiredPrivacy, marketingPrivacy, adReceipt, crossShare},
marketingOptIn, adReceipt{products:[],channels:{SMS:false,KAKAO:false},enabled:false},
crossShare, crossShareMatrix[ {comboId, transferType, fromBusinessId, toBusinessId, applicable, consentGiven, status, allowed, withdrawn} ],
consentEvents[ {eventId, documentType, documentVersion, purposeCode, displayedTextHash, decision, recipientId, clientTimestamp, ...} ]
```

- `idempotencyKey` 는 실패 후 재시도 동안 같은 값 유지, 접수 성공 후 `reset()` 시 해제(다음 고객은 새 키).
- `serverTimestamp` 는 클라이언트가 보내지 않으며, 보내더라도 서버가 폐기하고 서버 시각만 기록합니다.

## 5. Apps Script 후보(`ConsentEvents.gs`) 적용 시 필요한 것 (미배포)

1. ScriptProperties: `CONSENT_EVENTS_SHEET_ID` (테스트 전용 별도 시트 — **운영 시트 금지**), `CONSENT_EVENTS_TOKEN` (호출 토큰), `CONSENT_DOCUMENTS_JSON` (`server/consent_registry.json` 의 `documentIndex`).
2. 시트 `CONSENT_EVENTS` 헤더 1행 = `CE_COLUMNS` (30열). 시트가 없으면 자동 생성하지 않고 `SHEET_NOT_FOUND` 로 실패합니다.
3. 권한: 스크립트 실행 계정만 시트 편집 가능(공유 없음).
4. `doPost` action: `intake` · `consentEvent` · `withdraw` · `gateAd` · `gateMarketingMessage` · `gateCrossShare` · `gateMobileSales` · `retentionEvaluate`.
5. **배포 전 별도 승인 필요** — 이번 작업에서는 코드 후보 작성·문법 파스 검증(quickjs)만 수행했습니다.

## 6. 보유기간 규칙 (서버·클라이언트 동일)

| 대상 | 규칙 |
|---|---|
| 일반 상담정보 (`CONSULT_END_PLUS_90D`) | 상담 종료일 + 90일 → 파기(`DISPOSE`) |
| 무응답 종결 | 마지막 실제 회신 요청 + 30일 → 종결(`CLOSE_AND_SCHEDULE_DISPOSE`), 종결 + 90일 → 파기 |
| 마케팅 (`MARKETING_MAX_2Y`) | 유효 동의일 + 2년(Asia/Seoul 달력) → 만료·파기, 2년 수신동의 확인(`RECONFIRM_DUE`) |
| 철회 | 철회 즉시 파기(`WITHDRAWN_DISPOSE_IMMEDIATE`), 철회 통지 14일 이내(`noticeDue`) |
| 발송 조용시간 | 21:00~08:00(KST) 차단 — 20:59:59 허용 / 21:00 차단 / 07:59:59 차단 / 08:00 허용 |

## 7. 실행 방법

```bash
cd work_platform_legal_v12/repo
python3 tools/export_consent_registry.py                     # 레지스트리 재생성(설정 변경 시)
python3 server/tests/run_consent_events_tests.py \
  ../artifacts/consent_events/consent_events_server_test_log.txt \
  ../artifacts/consent_events                                 # 53검증 실행 + 로그·원장 샘플·결과 JSON 저장
# 로컬 격리 서버 기동(선택 — loopback, 테스트 전용)
python3 server/consent_events_server.py --state-dir ../artifacts/consent_events/local_state --port 0
```
