# CONSENT_EVENTS 동의 이력 원장 — API/저장 스펙 및 Apps Script 후보 (V1.2 final)

> **테스트/격리 환경 전용.** 운영 Apps Script · 운영 Google Sheets · 운영 DB에는 연결·배포하지 않았습니다.
> 검증은 `server/consent_events_server.py` (로컬 loopback 시뮬레이터) + `server/tests/run_consent_events_tests.py` 로만 수행했습니다.
> `server/apps_script/ConsentEvents.gs` 는 **미배포 후보 코드**이며, 붙여넣기·배포는 별도 승인 후
> `server/APPS_SCRIPT_INTEGRATION_TEST_PLAN.md` 의 격리 테스트 시트에서만 진행합니다.

## 1. 구성 파일

| 파일 | 역할 |
|---|---|
| `server/consent_events_server.py` | CONSENT_EVENTS 원장(JSONL append-only + 해시 체인) · 검증 · 원장 기반 게이트 · 보유기간 · HTTP API (Python 표준 라이브러리만) |
| `server/consent_registry.json` | `assets/bpick-config.js`·`bpick-consent.js` 에서 내보낸 서버 대조용 레지스트리 (동의 원문 canonicalText · FNV-1a/SHA-256 해시 · 버전 · 조합 6방향 · 조용시간 · 보유기간 · 채널/승인 상태) |
| `tools/export_consent_registry.py` | 레지스트리 재생성 스크립트 (드리프트 검증용) |
| `server/apps_script/ConsentEvents.gs` | Apps Script 후보 코드 (doPost 라우터 · 시트 appendRow · LockService.waitLock 원자적 잠금 · read-back/롤백 · 원장 기반 게이트) |
| `server/APPS_SCRIPT_INTEGRATION_TEST_PLAN.md` | 격리 Apps Script 테스트 시트 구성 · LockService 동시성/부분 실패/시각 조작/철회 후 발송 시나리오 · 토큰/시크릿 노출 금지 원칙 |
| `server/tests/run_consent_events_tests.py` | 자동 검증 99건 (SE01~SE44) · 실패 시 종료 코드 1 |
| `server/tests/run_t01_t10_integration_tests.py` | 최종 통합 테스트 T-01~T-11/T-04b~d + Playwright E2E(가상 더미) + 최종 UI 회귀 · 실패 시 종료 코드 1 |
| `artifacts/v12_rc/consent_events/consent_events_server_test_log.txt` | 실제 실행 로그 증적 (99 PASS / 0 FAIL) |
| `artifacts/v12_rc/t01_t10_results.json` | T-01~T-11 + T-04b~d + E2E + 최종 UI 실행 결과 |
| `artifacts/v12_rc/consent_events/consent_events_sample.jsonl` | 실제 테스트 원장 샘플 (가상 고객 · 전화번호는 해시 `subjectRef` 만 저장) |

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
| `scopeProducts`, `scopeChannels` | (선택) 동의 범위 상품·채널 목록 — 이벤트에 포함된 경우 원장에 함께 보관, 원장 기반 게이트가 정본으로 사용 |
| `retentionClass` | `CONSULT_END_PLUS_90D` / `MARKETING_MAX_2Y` |
| `approvalStatus` | 기록 시점 동의 문구 승인 상태 (`DRAFT_TEST_ONLY`) |
| `idempotencyKey`, `requestId`, `intakePayloadHash` | **중복 접수 방지** 키 · 요청 ID · 요청 내용 해시 |
| `clientTimestamp` | 브라우저가 보낸 참고용 시각 (신뢰하지 않음 — 기록·만료·조용시간 판정에 미사용) |
| `serverTimestamp` | **서버가 부여하는 시각** `{utc, kst, source:"SERVER"}` — 서버 시계만 사용, 클라이언트 `body.now`/`serverTimestamp` 는 무시·폐기 |
| `recordedAt` | 서버 기록 시각(KST) |
| `prevHash`, `recordHash` | 해시 체인 — 직전 레코드 해시 연결, 기존 행 변조 시 `verify_chain` 실패 |

## 3. 시간·동시성·부분 실패 규칙 (rev3 2차 검수 1·2)

- **서버 시각만 사용**: `ConsentLedger.now()` 는 기본적으로 서버 시계(`now_fn`, 기본 UTC 현재 시각)만 사용한다.
  HTTP 본문의 `now` / `clientTimestamp` / `serverTimestamp` 는 기록 시각·2년 만료·조용시간(21~08시 KST) 판정을 바꾸지 못한다.
  테스트 시간 주입은 생성자에 `allow_test_now=True` 와 `test_env=True` 를 **둘 다 명시한 격리 테스트 인스턴스**에서만 허용되며,
  Apps Script 후보는 `ScriptProperties.CONSENT_EVENTS_TEST_MODE=true` + `ceTestSetNowForIsolatedTest_()` 에서만 허용된다.
- **원자적 잠금**: `record_intake`/`append_event`/`withdraw` 는 `threading.RLock + fcntl.flock` 파일 락(Apps Script 는
  `LockService.getScriptLock()` + `waitLock(30000)` — **타임아웃 예외를 try/catch 로 판정**하고 `hasLock()` 재확인, finally 에서 `SpreadsheetApp.flush()` 후 `releaseLock()`) 안에서 `중복 접수(idempotencyKey) 검사 → 검증 → 저장` 전체를 한 번에 수행한다.
  잠금 대기 초과는 `LOCK_TIMEOUT`(503)으로 차단한다.
  ※ V1.2 RC 수정: Apps Script `Lock.waitLock(timeout)` 은 **성공 시 `undefined` 반환·타임아웃 시에만 예외**를 던진다. 이전 코드의 `if (!lock.waitLock(30000))` 는 성공해도 항상 참이 되어 실제 LockService 환경(편집기 실제 실행)에서 항상 `LOCK_TIMEOUT` 을 던졌다(모의 stub 이 `true` 를 반환해 테스트에서는 가려졌다). 지금은 try/catch + `hasLock()` 로 판정한다.
- **MANUAL_REVIEW_LOCKED 잠금 보안 보완(교차검증 항목 1)**:
  - `idempotencyKey` **미전달 요청**에서도 **잠금 저장소 손상 여부**(`__CORRUPTED__` / 파일 파싱 오류·빈 파일·형식 불일치)를 먼저 확인해 손상 시 즉시 fail-closed(`MANUAL_REVIEW_LOCKED`, `lockStoreCorrupted:true`, `status:'LOCK_STORE_CORRUPTED'`)로 차단한다.
  - 원장에서 조회한 **최신 동의 상태의 `idempotencyKey`(및 해당 이력의 관련 키)** 가 잠겨 있으면 요청 `idempotencyKey` 가 없거나 다른 키여도 `matchedBy:'ledger:idempotencyKey'` 로 차단한다.
  - 부분 저장·복구 실패로 오염된 접수·고객이 **다른 요청 키로 우회**하지 못하도록 잠금 항목에 `subjectRef`(고객)·`requestId`·`customerId`·`intakeId`·`contaminatedRecords` 를 함께 저장하고, 접수·단건 이벤트·철회·게이트가 이 인덱스로도 잠금을 확인한다(`matchedBy: subjectRef|requestId|customerId|intakeId|idempotencyKey`).
  - `MANUAL_REVIEW_LOCKED` 상태에서는 광고 발송(`gate/ad`)·통합 광고(`gate/marketing-message`)·교차 제공(`gate/cross-share`)·자동 재시도(접수 재전송)·단건 이벤트 append·철회가 전면 차단된다(`retryable:false`, `manualReviewRequired:true`, `adminAlert:true`, `warning`).
- **부분 저장 실패 롤백**: N개 배치 중 K번째 레코드 쓰기가 실패하면 이번 트랜잭션에서 쓴 부분을 원래 크기로 되돌리고
  (`truncate+fsync`, Apps Script `ceRollbackRows_` 의 `deleteRows` — 커밋된 원장은 불변) 해시 체인을 재확인한다.
  실패한 접수는 성공으로 처리하지 않으며 응답은 HTTP **503** `{ok:false, code:'STORAGE_WRITE_FAILED', status:'FAILED_ROLLED_BACK', rolledBack:true, idempotencyState:'ROLLED_BACK', retryable:true, committed:false}` 이다.
  `idempotencyKey` 실패 상태는 `ROLLED_BACK` 으로 기록 후 원복되어 **같은 키로 재시도**할 수 있다(중복 접수로 막지 않음).

## 4. HTTP API (테스트 서버 `http://127.0.0.1:<port>`)

| 메서드 · 경로 | 기능 | 성공 |
|---|---|---|
| `GET /api/health` | 상태 (`timeSource`, `serverClockOnly:true`) | 200 `{ok, service:"consent_events_isolated_test_server", records}` |
| `GET /api/consent-events?subjectRef=&documentType=` | 원장 조회(읽기 전용) | 200 `{ok, count, records}` |
| `GET /api/consent-state?subjectRef=` | **원장 기반 최신 상태 조회**(문서 유형 4종: GRANTED/DENIED/WITHDRAWN/NONE·서버 기록 시각) | 200 `{ok, subjectRef, source:"SERVER_LEDGER", states}` |
| `GET /api/ledger/verify` | 해시 체인 무결성 | 200 `{ok:true, count, headHash}` / 변조 시 409 `{ok:false, reason}` |
| `POST /api/consent-events` | 단일 이벤트 append (검증 후 서버 시각 부여) | 201 `{ok:true, record}` |
| `POST /api/consent-events/withdraw` | 철회 이벤트 append (`priorEventId` 연결, 재요청 시 200 dedupe) | 201 / 200 |
| `POST /api/intake/validate` | 접수 검증 + 동의 이벤트 일괄 append (같은 `idempotencyKey`+같은 내용 → 200 dedupe, 다른 내용 → 409, 저장 실패 → 503 `FAILED_ROLLED_BACK`) | 201 / 200 |
| `POST /api/gate/ad` | **원장 기반 `canSendAds`** — `record.subjectRef` 로 원장 최신 광고 수신 동의 상태 조회, 클라 동의 플래그 무시 | 200 `{allowed, code, source:"SERVER_LEDGER", ledgerConsentState}` |
| `POST /api/gate/marketing-message` | **원장 기반 광고 발송 통합 검증** (마케팅 동의 + 광고 수신동의 + 교차 제공 동의) | 200 `{allowed, code, source}` |
| `POST /api/gate/cross-share` | **원장 기반 교차마케팅 조합별 게이트** (철회 즉시 차단, 사업자·수령 사업자도 원장 정본) | 200 `{allowed, code, source}` |
| `POST /api/gate/mobile-sales` | 휴대폰 판매·접수 API 게이트 | 200 `{ok:true}` / 422 `MOBILE_SALES_DISABLED` |
| `POST /api/retention/evaluate` | 보유기간 평가 (90일·30일·2년·14일 통지) | 200 `{state, action, deletionDue, noticeDue}` |
| `PUT` / `DELETE` / `PATCH` | **허용하지 않음** — append-only | 405 `METHOD_NOT_ALLOWED` |

### 오류 코드(주요)

- 검증: `UNKNOWN_DOCUMENT` · `CONSENT_VERSION_MISSING` · `STALE_VERSION`(409) · `PURPOSE_MISMATCH` · `HASH_MISMATCH` · `INVALID_DECISION` · `INVALID_BUSINESS` · `DUPLICATE_EVENT`(409) · `PRIOR_EVENT_NOT_FOUND`(404) · `ALREADY_WITHDRAWN`(409) · `PRIOR_DOCUMENT_MISMATCH`
- 접수: `IDEMPOTENCY_KEY_REQUIRED`(400) · `IDEMPOTENCY_CONFLICT`(409) · `MOBILE_SALES_DISABLED` · `UNKNOWN_PAGE` · `PAGE_NO_INTAKE` · `BUSINESS_NOT_SELECTED` · `INVALID_BUSINESS` · `WRONG_BUSINESS_FOR_PAGE` · `SERVICE_BLOCKED` · `INTEREST_NOT_ALLOWED` · `REQUIRED_CONSENT_MISSING` · `CONSENT_EVENTS_MISSING` · `LOCK_TIMEOUT`(503)
- 저장: `STORAGE_WRITE_FAILED`(503, `status: FAILED_ROLLED_BACK` / `ROLLBACK_FAILED`) — append·fsync·read-back 불일치·예외 시 이번 트랜잭션을 되돌리고 **성공 응답을 보내지 않는다(fail-closed)**
- 최종 보완 3 — 롤백마저 실패(`ROLLBACK_FAILED`): `idempotencyKey` 를 `MANUAL_REVIEW_LOCKED` 로 **영속 잠금**(Python `<ledger>.manual_review_locks.json`, Apps Script `ScriptProperties.CONSENT_MANUAL_REVIEW_LOCKED_KEYS`)하고 응답은 HTTP 503 `{ok:false, code:'STORAGE_WRITE_FAILED', status:'ROLLBACK_FAILED', idempotencyState:'MANUAL_REVIEW_LOCKED', retryable:false, manualReviewRequired:true, adminAlert:true, locked:true, warning:'…'}`. 잠긴 키로 재시도하거나 `gateAd`/`gateMarketingMessage`/`gateCrossShare` 를 호출하면 자동 재시도·통과 없이 즉시 `code:'MANUAL_REVIEW_LOCKED'`(HTTP 503 / gate 는 `allowed:false`) + `manualReviewRequired:true`·`retryable:false`·`warning`·`adminAlert:true` 를 반환한다.
- 최종 보완 1 — 원장 범위 검증: 원장 이벤트에 기록된 동의 상품(`scopeProducts`)·광고 채널(`scopeChannels`)·사업자(`businessId`/`recipientId`)를 정본으로 대조해 요청값이 범위를 벗어나거나 원장에 범위가 없으면 `PRODUCT_SCOPE_MISMATCH` · `CHANNEL_SCOPE_MISMATCH` · `BUSINESS_SCOPE_MISMATCH` 로 차단한다(설정 차단·동의 상태/철회/만료 코드는 기존 우선순위 유지). Apps Script 시트는 `CE_COLUMNS` 32열(`scopeProducts`·`scopeChannels` 추가).
- 최종 보완 2 — 통합 광고 발송 2년 만료: `can_send_marketing_message` · `can_send_marketing_message_with_ledger` · `ceCanSendMarketingMessage_`/`ceCanSendMarketingMessageLedger_` 모두 마케팅 동의와 광고 수신동의의 **서버 기록 시각(`grantedAt`) 기준 2년(Asia/Seoul 달력) 경과 시 `CONSENT_EXPIRED`** 로 차단한다.
- 클라이언트 동의 이력 `displayedTextHash` 는 `BPickConsent._util.canonicalText(documentType)`(서버 `documentIndex.canonicalText` 와 동일 규칙·FNV-1a UTF-16) 해시로 기록한다 — 실제 상담 신청 payload 가 서버 원장 검증을 통과하도록 단일 소스화했다.
- 원장 기반 게이트: `SUBJECT_REF_REQUIRED`(400) · `LEDGER_CONSENT_MISSING` · `NO_CROSS_SHARE_CONSENT` · `NO_CONSENT` · `WITHDRAWN` · `MARKETING_CONSENT_MISSING` · `MARKETING_WITHDRAWN` · `AD_RECEIPT_CONSENT_MISSING` · `AD_RECEIPT_WITHDRAWN` · `CONSENT_EXPIRED` · `PRODUCT_SCOPE_MISMATCH` · `CHANNEL_SCOPE_MISMATCH` · `BUSINESS_SCOPE_MISMATCH` · `MANUAL_REVIEW_LOCKED`(503 상당)
- 게이트(기존): `ADS_DISABLED` · `PRODUCT_NOT_ALLOWED` · `BUSINESS_PRODUCT_MISMATCH` · `SENDER_MISMATCH` · `CHANNEL_DISABLED` · `FREE_OPT_OUT_NOT_READY` · `SENDER_NOT_APPROVED` · `PRODUCT_CONSENT_LIST_MISSING` · `CHANNEL_CONSENT_LIST_MISSING` · `REQUIRED_CONSENT_EVIDENCE_MISSING` · `INTAKE_ID_MISSING` · `EVIDENCE_REF_MISSING` · `CONSENT_TEXT_HASH_MISSING` · `VERSION_NOT_APPROVED` · `STALE_VERSION` · `SUBCONTRACTED_DATA` · `EXISTING_CUSTOMER_UNVERIFIED` · `RECONFIRM_DUE` · `QUIET_HOURS` · `PRODUCT_NOT_CONSENTED` · `CHANNEL_NOT_CONSENTED` · `CROSS_SHARE_DISABLED` · `CROSS_PRODUCT_DISABLED` · `COMBINATION_NOT_APPROVED` · `UNKNOWN_COMBINATION` · `TARGET_PRODUCT_BLOCKED` · `SOURCE_PRODUCT_BLOCKED` · `RECIPIENT_MISMATCH` · `WRONG_SOURCE_BUSINESS`
- 테스트 전용: `TEST_MODE_REQUIRED` — `CONSENT_EVENTS_TEST_MODE=true` 없는 환경에서 테스트 시각/실패 주입 시도 시 거부

### 원장 기반 판정 규칙 (rev3 2차 검수 3)

- 게이트 엔드포인트는 요청의 `decision=GRANTED`, `marketingOptIn=true`, `withdrawnAt`, `grantedAt`, `evidenceRef`, `intakeId` 등
  **클라이언트 동의 플래그를 신뢰하지 않는다.** `subjectRef` 로 원장의 최신 이벤트(GRANTED/DENIED/WITHDRAWN, 서버 기록 시각)를 조회해
  동의 여부·철회·2년 만료를 판정하고, 증빙·버전·해시·접수 ID 도 원장 값으로 덮어쓴다.
- 원장 이력이 없으면(미동의) 클라이언트 값이 `true` 여도 무조건 차단한다: `gateAd` → `LEDGER_CONSENT_MISSING`,
  `gateMarketingMessage` → `MARKETING_CONSENT_MISSING`/`AD_RECEIPT_CONSENT_MISSING`, `gateCrossShare` → `NO_CROSS_SHARE_CONSENT`.
- 원장 최신 이벤트가 `WITHDRAWN` 이면 `gateAd` → `WITHDRAWN`, `gateMarketingMessage` → `AD_RECEIPT_WITHDRAWN`/`MARKETING_WITHDRAWN`,
  `gateCrossShare` → `WITHDRAWN` 으로 차단한다.
- 동의일부터 2년(Asia/Seoul 달력) 경과 시 `CONSENT_EXPIRED` 로 차단한다(원장 서버 기록 시각 기준).
- 교차마케팅 6방향 조합: `RENTAL>TELECOM` · `TELECOM>RENTAL` · `TELECOM>MOBILE` · `MOBILE>TELECOM` · `RENTAL>MOBILE` · `MOBILE>RENTAL`.
  전 조합 `approved:false` 기본 차단이며, 휴대폰 상품(`MOBILE`)은 판매·접수 재개 승인 전까지 대상 조합 `TARGET_PRODUCT_BLOCKED`·출처 조합 `SOURCE_PRODUCT_BLOCKED` 로 차단된다.

## 5. 접수 payload 추가 필드 (클라이언트 → 서버)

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

## 6. Apps Script 후보(`ConsentEvents.gs`) 적용 시 필요한 것 (미배포)

1. ScriptProperties: `CONSENT_EVENTS_SHEET_ID` (테스트 전용 별도 시트 — **운영 시트 금지**), `CONSENT_EVENTS_TOKEN` (호출 토큰 — ScriptProperties 에만 보관, 코드·공개 파일 하드코딩 금지), `CONSENT_DOCUMENTS_JSON` (`server/consent_registry.json` 의 `documentIndex`), (테스트 프로젝트에서만) `CONSENT_EVENTS_TEST_MODE=true`.
2. 시트 `CONSENT_EVENTS` 헤더 1행 = `CE_COLUMNS` (32열, `scopeProducts`·`scopeChannels` 포함). 시트가 없으면 자동 생성하지 않고 `SHEET_NOT_FOUND` 로 실패합니다.
3. 권한: 스크립트 실행 계정만 시트 편집 가능(공유 없음).
4. `doPost` action: `intake` · `consentEvent` · `withdraw` · `gateAd` · `gateMarketingMessage` · `gateCrossShare` · `consentState` · `gateMobileSales` · `retentionEvaluate`.
   `intake`/`consentEvent`/`withdraw` 는 `ceWithLock_`(LockService.getScriptLock().waitLock(30000)) 안에서 중복 검사·검증·저장을 수행합니다.
5. Apps Script 는 HTTP 상태코드를 제어할 수 없으므로 본문 `{ok:false, code, status, httpStatus}` 로 fail-closed 응답하고 서버 프록시가 503 등으로 변환합니다.
6. **배포 전 별도 승인 필요** — 이번 작업에서는 코드 후보 작성·문법 파스 검증(quickjs)만 수행했습니다. 격리 테스트 절차는 `server/APPS_SCRIPT_INTEGRATION_TEST_PLAN.md` 참조.

## 7. 보유기간 규칙 (서버·클라이언트 동일)

| 대상 | 규칙 |
|---|---|
| 일반 상담정보 (`CONSULT_END_PLUS_90D`) | 상담 종료일 + 90일 → 파기(`DISPOSE`) |
| 무응답 종결 | 마지막 실제 회신 요청 + 30일 → 종결(`CLOSE_AND_SCHEDULE_DISPOSE`), 종결 + 90일 → 파기 |
| 마케팅 (`MARKETING_MAX_2Y`) | 유효 동의일 + 2년(Asia/Seoul 달력) → 만료·파기, 2년 수신동의 확인(`RECONFIRM_DUE`) |
| 철회 | 철회 즉시 파기(`WITHDRAWN_DISPOSE_IMMEDIATE`), 철회 통지 14일 이내(`noticeDue`) |
| 발송 조용시간 | 21:00~08:00(KST) 차단 — 20:59:59 허용 / 21:00 차단 / 07:59:59 차단 / 08:00 허용 |

## 8. 실행 방법

```bash
cd work_platform_legal_v12/repo
python3 tools/export_consent_registry.py                     # 레지스트리 재생성(설정 변경 시)
python3 server/tests/run_consent_events_tests.py \
  ../artifacts/consent_events/consent_events_server_test_log.txt \
  ../artifacts/consent_events                                 # 90검증 실행 + 로그·원장 샘플·결과 JSON 저장
# V1.2 최종 통합 테스트 T-01~T-10 + Playwright E2E(가상 더미) + 최종 UI 회귀
python3 server/tests/run_t01_t10_integration_tests.py ../artifacts/v12_final
# 로컬 격리 서버 기동(선택 — loopback, 테스트 전용 · 서버 시각만 사용)
python3 server/consent_events_server.py --state-dir ../artifacts/consent_events/local_state --port 0
```
