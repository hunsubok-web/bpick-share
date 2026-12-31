# CONSENT_EVENTS Apps Script 격리 통합 테스트 계획 (V1.2 final)

> **테스트/격리 전용.** 이 문서는 운영 Apps Script · 운영 Google Sheets · 운영 DB에 붙이기 **전에**
> 별도로 만든 격리 테스트 시트에서 `server/apps_script/ConsentEvents.gs` 후보 코드를 검증하기 위한 계획입니다.
> 운영 시트·운영 배포·운영 DB 변경·실제 광고 발송은 절대 금지이며, 모든 검증은 격리 테스트 시트와
> `server/consent_events_server.py`(로컬 시뮬레이터)에서만 수행합니다.

## 1. 목적과 범위

- `CONSENT_EVENTS` 동의 이력 원장 후보(`ConsentEvents.gs`)를 **격리 테스트 전용 스프레드시트**에 붙여
  실제 Apps Script 환경(LockService·appendRow·read-back)에서 아래를 확인한다.
  1. 서버 시각만 사용(클라이언트 `body.now` / `clientTimestamp` / `serverTimestamp` 조작 차단)
  2. 중복 접수(`idempotencyKey`) 검사 + 검증 + 저장의 **원자적 잠금(`LockService.getScriptLock().waitLock(30000)`)**
  3. 배치 일부 저장 실패 시 **롤백(`FAILED_ROLLED_BACK`)** 및 불완전 접수 성공 처리 금지
  4. **서버 원장 기반 최신 상태 판정**(`gateAd` / `gateMarketingMessage` / `gateCrossShare`) — 클라이언트 동의 플래그 무시
  5. 교차마케팅 **6방향 조합**(`MOBILE>RENTAL` 포함) 기본 차단·철회 차단
  6. 공개 HTML·클라이언트 JS에 **API 토큰/시크릿 하드코딩 0건** 및 서버 보관 구조 확인
- 범위 밖: 운영 배포, 운영 시트 사용, 실제 광고 발송, 결제·계약 연동.

## 2. 격리 테스트 시트 구성

| 항목 | 값 / 규칙 |
|---|---|
| 스프레드시트 | **테스트 전용 별도 파일** (예: `[TEST-ONLY] BPICK CONSENT_EVENTS 격리검증`). 운영 시트·운영 Drive와 분리 |
| 공유 범위 | 소유자 1명 단독 (`permissionCount=1`). 다른 계정 공유·링크 공개 금지 |
| 시트 이름 | `CONSENT_EVENTS` (없으면 코드가 자동 생성하지 않고 `SHEET_NOT_FOUND` 로 실패) |
| 헤더 1행 | `CE_COLUMNS` 32열 그대로: `ledgerSeq, eventId, intakeId, subjectRef, businessId, recipientId, pageId, purposeCode, legalBasisCode, documentType, documentVersion, displayedTextHash, documentTextSha256, decision, channel, method, evidenceRef, actorRole, priorEventId, retentionClass, approvalStatus, idempotencyKey, intakePayloadHash, scopeProducts, scopeChannels, clientTimestampUtc, clientTimestampKst, serverTimestampUtc, serverTimestampKst, recordedAt, prevHash, recordHash` |
| 리본/시트 보호 | 헤더 행·열 삽입 금지(수동 편집 금지). 테스트 종료 후 데이터 행 전체 삭제 후 폐기 |
| Apps Script 프로젝트 | **테스트 전용 프로젝트**에만 `ConsentEvents.gs` 붙여넣기. 운영 배포·운영 트리거 등록 금지 |

### ScriptProperties (테스트 프로젝트 전용)

| 키 | 용도 | 비고 |
|---|---|---|
| `CONSENT_EVENTS_SHEET_ID` | 격리 테스트 시트 ID | 운영 시트 ID 금지 |
| `CONSENT_EVENTS_TOKEN` | 호출 토큰(스크립트 속성에만 보관) | 코드·HTML·문서에 값 기록 금지. 테스트 후 회전(재발급) |
| `CONSENT_DOCUMENTS_JSON` | `server/consent_registry.json`의 `documentIndex` JSON | 문서 원문 해시·버전 대조용 |
| `CONSENT_EVENTS_TEST_MODE` | `true` 인 **테스트 프로젝트에서만** 테스트 시각/실패 주입 허용 | 운영 후보 환경에서는 미설정(또는 `false`) 유지 |

## 3. API 토큰/시크릿 노출 금지 원칙과 보관 구조

- **공개 HTML과 클라이언트 JS**(`assets/`, `index.html`, `landing/`, `policy/`)에는
  API 토큰·시크릿·시트 ID·서비스 계정 정보·`PropertiesService` 접근 코드를 **하드코딩하지 않는다(0건)**.
- 토큰은 **Apps Script `PropertiesService.getScriptProperties()`**(=`ScriptProperties`)에만 보관하고,
  코드에도 리터럴로 쓰지 않는다(`ceProps_().getProperty('CONSENT_EVENTS_TOKEN')` 로만 읽음).
- 호출 구조(권장):
  ```
  [브라우저: 공개 HTML/JS]  --(토큰 없음)-->  [서버 프록시]  --(ScriptProperties 토큰 첨부)-->  [Apps Script 웹앱 doPost]
                                                                    |
                                                                    +--> ScriptProperties.CONSENT_EVENTS_SHEET_ID 시트에 appendRow
  ```
  - 브라우저는 토큰을 받지도, 저장하지도, 전송하지도 않는다. 토큰 검증과 첨부는 **서버 프록시**가 수행한다.
  - 프록시가 없어 브라우저가 Apps Script를 직접 호출해야 하는 경우에도 URL 쿼리(`?token=...`)·본문에
    토큰을 넣지 않도록 별도 인증(예: 세션·서명) 구조를 먼저 마련하고, 토큰은 서버 측에서만 붙인다.
- 자동 검증:
  - 플랫폼 테스트 `R18`: `assets/**/*.js`, `index.html`, `landing/*/index.html`, `policy/*.html` 를 정규식 스캔해
    토큰/시크릿/키류 리터럴(`CONSENT_EVENTS_TOKEN`, `client_secret`, `apiKey`, `Bearer ...`, `AIza...`, `ya29....`,
    `sk-...`, `ghp_...`, `PRIVATE KEY`, `?token=`, `PropertiesService` 등) **0건** 확인 + `ConsentEvents.gs` 가
    토큰을 `ScriptProperties` 로만 읽는지 확인.
  - 서버 테스트 `SE30`: 후보 코드에 시트 ID/배포 URL 하드코딩·`body.now` 사용이 없는지 정적 검사.

## 4. 격리 통합 테스트 시나리오

각 시나리오는 테스트 시트를 비운 상태에서 시작하며, 실행 후 `ledgerSeq` 연속성과 `recordHash` 체인을 함께 확인한다.

| ID | 시나리오 | 절차 | 기대 결과 |
|---|---|---|---|
| T-01 | 스키마/초기화 | `CONSENT_EVENTS_SHEET_ID` 미설정 또는 시트 없음 상태로 `intake` 호출 | `ok:false`, `code: SHEET_NOT_FOUND`/`NOT_CONFIGURED_TEST_ONLY`, 시트 자동 생성 0건 |
| T-02 | 정상 접수 | `action:'intake'` 로 동의 이벤트 4건 포함 접수 | `ok:true, dedupe:false, idempotencyState:'COMMITTED'`, `intakeId` 서버 발급, 4행 append, `serverTimestamp*` 서버 시각, read-back 해시 일치 |
| T-03 | 중복 접수 | 같은 `idempotencyKey`+같은 내용 재전송 / 같은 키+다른 내용 | 같은 내용 → `ok:true, dedupe:true`, append 0건. 다른 내용 → `IDEMPOTENCY_CONFLICT`(409 상당) |
| T-04 | **LockService 동시성(트리거/동시 실행)** | 같은 `idempotencyKey` 로 **두 실행을 동시에** 호출한다: (a) 브라우저 탭 2개에서 동시 `intake` 호출, (b) 테스트 전용 Apps Script 트리거(시간 기반 또는 테스트 함수)로 거의 동시에 두 번 실행, (c) 편집기 두 창에서 동시 실행. `ceWithLock_` 의 `LockService.getScriptLock().waitLock(30000)` 대기 시간 안에 두 번째 실행이 들어오도록 타임스탬프를 맞춘다 | 한 실행만 실제 저장(`dedupe:false`), 나머지는 `dedupe:true` 또는 `LOCK_TIMEOUT`(503 상당) 후 재시도 시 `dedupe:true`. 원장은 정확히 1세트(4행), `ledgerSeq` 연속·해시 체인 정상. 중복 행 0건. 트리거는 **테스트 프로젝트에만** 등록하고 테스트 후 해제 |
| T-05 | **부분 저장 실패 롤백** | 테스트 모드에서 `ceTestFailWriteAtForIsolatedTest_(3)` 설정 후 4건 배치 `intake` 호출 → 이어서 같은 키로 재시도 | 실패 시 `ok:false, code:'STORAGE_WRITE_FAILED', status:'FAILED_ROLLED_BACK', idempotencyState:'ROLLED_BACK', retryable:true`. 이번 트랜잭션에서 쓴 2행은 `ceRollbackRows_` 로 제거되어 시트 행 수 0, 해시 헤드 원복. 같은 키 재시도는 정상 접수(4행) |
| T-05b | **롤백 실패 잠금(최종 보완 3)** | `ceTestFailWriteAtForIsolatedTest_(2)` + `ceTestFailRollbackForIsolatedTest_(true)` 설정 후 `intake` 호출 → 같은 키 재시도 · `gateAd`/`gateMarketingMessage`/`gateCrossShare` 에 같은 `idempotencyKey` 포함 호출 | 첫 응답 `ok:false, code:'STORAGE_WRITE_FAILED', status:'ROLLBACK_FAILED', idempotencyState:'MANUAL_REVIEW_LOCKED', retryable:false, manualReviewRequired:true, adminAlert:true, warning` · 재시도 및 게이트는 즉시 `MANUAL_REVIEW_LOCKED`(허용 없음·관리자 수동 점검 경고). 잠금은 `ScriptProperties.CONSENT_MANUAL_REVIEW_LOCKED_KEYS` 에 영속 저장 |
| T-06 | **기록 시각 조작** | `intake`/`consentEvent`/`withdraw` 요청 본문에 `now:'1999-01-01T00:00:00Z'`, `serverTimestamp:{...}`, `clientTimestamp:1999...`, `body.now:'2099-...'` 를 넣어 호출. `gateAd` 에 `now` 를 23:30 KST 또는 14:00 KST 로 넣어 호출 | `serverTimestampUtc/Kst`, `recordedAt` 은 **서버 시각(`new Date()`)만** 기록. `clientTimestamp*` 는 참고용 컬럼에만 저장. 조용시간·2년 만료 판정은 서버 시각 기준 그대로. `ceTestSetNowForIsolatedTest_` 는 `CONSENT_EVENTS_TEST_MODE=true` 가 아니면 `TEST_MODE_REQUIRED` 로 거부 |
| T-07 | **철회 후 발송 시도** | 접수(동의 GRANTED) → `action:'withdraw'` 로 광고 수신/마케팅/교차 동의 철회 → 클라이언트가 여전히 `decision:'GRANTED'`, `marketingOptIn:true`, 자가 증빙으로 `gateAd`/`gateMarketingMessage`/`gateCrossShare` 호출 | `gateAd` → `allowed:false, code:'WITHDRAWN'`, `gateMarketingMessage` → `AD_RECEIPT_WITHDRAWN`/`MARKETING_WITHDRAWN`, `gateCrossShare` → `WITHDRAWN`, `source:'SERVER_LEDGER'`. 원장 최신 상태는 WITHDRAWN |
| T-08 | 원장 기반 최신 상태 | (a) 원장에 이력 없는 `subjectRef` + 클라 `GRANTED` (b) 원장에 `DENIED` 이력 + 클라 `GRANTED` (c) 2년 경과 동의 + 클라 `grantedAt` 최신 주장 | (a) `LEDGER_CONSENT_MISSING`/`MARKETING_CONSENT_MISSING`/`NO_CROSS_SHARE_CONSENT`, (b) `NO_CONSENT`, (c) `CONSENT_EXPIRED` — 모두 `allowed:false` |
| T-09 | 교차마케팅 6조합 | `gateCrossShare` 로 `RENTAL>TELECOM`, `TELECOM>RENTAL`, `TELECOM>MOBILE`, `MOBILE>TELECOM`, `RENTAL>MOBILE`, `MOBILE>RENTAL` 호출(기본 설정/permissive) | 전 조합 기본 차단. 휴대폰 대상 `TELECOM>MOBILE`·`RENTAL>MOBILE` → `TARGET_PRODUCT_BLOCKED`, 휴대폰 출처 `MOBILE>TELECOM`·`MOBILE>RENTAL` → `SOURCE_PRODUCT_BLOCKED`(판매·접수 재개 승인 전까지 유지) |
| T-10 | append-only·감사 | 시트 직접 수정 시도 대신 코드 경로 확인: 수정·삭제 액션 없음, 롤백용 `deleteRows` 는 `ceRollbackRows_` 1곳만 | 공개 액션 목록에 update/delete 없음. 해시 체인 재검증(`ledgerSeq`·`prevHash`·`recordHash`) 통과 |

### LOCK_TIMEOUT 원인과 T-04 동시성 검증 상태 (V1.2 RC)

- **원인(확정)**: Apps Script `Lock.waitLock(timeoutInMillis)` 은 공식 문서상 **성공 시 반환값이 없고(void/undefined), 타임아웃 시에만 예외를 던진다**. 이전 `ceWithLock_` 은 `if (!lock.waitLock(30000)) throw LOCK_TIMEOUT` 으로 반환값을 boolean 처럼 검사했으므로 **잠금을 정상 획득해도 항상 LOCK_TIMEOUT 을 던졌다**. 테스트 모의 stub 이 `waitLock` 에서 `true` 를 반환해 이 결함이 가려졌고, 실제 격리 실행 첫 실행에서 모든 잠금 경유 액션이 `LOCK_TIMEOUT`(503)을 반환했다. (같은 실행에서 별도 `tryLock(500)` 은 성공 → 잠금이 비어 있었음도 확인).
- **수정**: `try { lock.waitLock(30000); } catch (e) { throw LOCK_TIMEOUT(503) }` + `hasLock()` 재확인, `finally` 에서 `SpreadsheetApp.flush()` 후 `releaseLock()`.
- **승인 없이 완료한 검증**: (1) quickjs 로 실제 시그니처(`waitLock` 성공=undefined·타임아웃=예외) 모의 — 이전 코드는 OLD_CHECK_ALWAYS_TRUE, 수정 후 정상 실행·타임아웃 시 LOCK_TIMEOUT (T-04b / SE44b), (2) GAS 스크립트 잠금 모델(1개 잠금·대기 초과 시 예외)로 2 실행 동시 침입 시뮬레이션 — 대기 초과분 LOCK_TIMEOUT 후 재시도 dedupe, 대기 성공분 dedupe, 원장 1세트 (T-04c·T-04d), (3) Python 8-thread HTTP 동시 요청 1저장+7dedupe (T-04), (4) 원장 잠금 내부 임계구역(`threading.RLock + fcntl.flock`, 인스턴스 2개 파일 락) (SE31a·SE31b).
- **별도 승인이 필요한 실제 동시 실행(미수행)**: 웹앱 배포 2탭 동시 호출 또는 시간 기반 트리거 2중 실행. 절대 임의 배포·트리거 등록 금지. 절차·리스크·정리 방법은 제출물 `v12_rc_t04_approval_and_plan.md` 참조.

### V1.2 RC 동의 원장 잠금 보안 보완 (T-11·SE39~SE44)

- `idempotencyKey` 미전달 요청에서도 잠금 저장소 손상 여부를 먼저 확인해 손상 시 즉시 `MANUAL_REVIEW_LOCKED`(`lockStoreCorrupted:true`, `status:'LOCK_STORE_CORRUPTED'`)로 차단한다.
- 원장 최신 동의 상태의 `idempotencyKey`(관련 키 포함) 잠금을 확인해 요청 키가 없거나 다른 키여도 차단한다.
- 잠금 항목에 `subjectRef`·`requestId`·`customerId`·`intakeId`·`contaminatedRecords` 를 저장해 오염 접수·고객의 다른 요청 키 우회를 차단한다.
- `MANUAL_REVIEW_LOCKED` 상태에서는 광고 발송·교차 제공·자동 재시도·단건 이벤트·철회를 전면 금지한다.

### 최종 보완 3건 추가 확인 (V1.2 final)

- **원장 기준 범위 검증**: 원장 동의 이벤트에 기록된 `scopeProducts`·`scopeChannels`·`businessId`/`recipientId`를 정본으로 하여, 요청 상품·채널·사업자가 범위를 벗어나거나 원장에 해당 범위가 없으면 `PRODUCT_SCOPE_MISMATCH` · `CHANNEL_SCOPE_MISMATCH` · `BUSINESS_SCOPE_MISMATCH` 로 차단한다.
- **통합 광고 발송 2년 만료**: `ceCanSendMarketingMessage_`/`ceCanSendMarketingMessageLedger_` 에서 마케팅 동의·광고 수신동의의 원장 서버 기록 시각 기준 2년 경과 시 `CONSENT_EXPIRED` 차단.
- **롤백 실패 잠금**: T-05b 참조.
- 최종 통합 테스트(T-01~T-10 + Playwright E2E + 최종 UI)는 `server/tests/run_t01_t10_integration_tests.py` 로 재실행한다.

### HTTP 상태 매핑 주의

- Apps Script `doPost` 는 응답 HTTP 상태코드를 제어할 수 없다(항상 200). 따라서 후보 코드는 본문에
  `ok:false`, `code`(예: `STORAGE_WRITE_FAILED`), `status`(예: `FAILED_ROLLED_BACK`), `httpStatus`(503) 를 담아
  fail-closed 로 응답한다.
- **서버 프록시**가 이 본문을 해석해 클라이언트에 HTTP 503/409/422 등으로 변환하고, `ok !== true` 인 응답은
  접수 성공으로 표시하지 않는다. Python 격리 시뮬레이터(`server/consent_events_server.py`)는 같은 규약을
  실제 HTTP 503 + `{ok:false, code:'STORAGE_WRITE_FAILED', status:'FAILED_ROLLED_BACK', idempotencyState:'ROLLED_BACK'}` 로 구현해 두었다.

## 5. 합격 기준·증적·정리

- 합격 기준: T-01~T-10 전건 기대 결과 일치, 원장 해시 체인 정상, 시트 공유 `permissionCount=1` 유지,
  공개 파일 토큰/시크릿 하드코딩 0건(R18·SE30 PASS).
- 증적: 실행 시각, 요청/응답 JSON(토큰 값은 마스킹), 시트 행 수·`ledgerSeq`·`recordHash` 헤드, 실패 주입 설정값.
- 정리: 테스트 시트 데이터 행 삭제 후 파일 폐기(또는 보관 시 비공개 유지), `CONSENT_EVENTS_TOKEN` 회전,
  `CONSENT_EVENTS_TEST_MODE` 는 테스트 프로젝트가 아니면 반드시 미설정/`false`, 테스트 프로젝트 배포 URL 비공개.

## 6. 실행 방법

```bash
# 1) 로컬 격리 시뮬레이터 검증(권장 — 운영 무관)
cd work_platform_legal_v12/repo
python3 tools/export_consent_registry.py
python3 server/tests/run_consent_events_tests.py \
  ../artifacts/consent_events/consent_events_server_test_log.txt \
  ../artifacts/consent_events

# 2) 격리 Apps Script 테스트 프로젝트(수동, 별도 승인 후)
#    - 테스트 전용 스프레드시트에 CONSENT_EVENTS 시트·헤더 생성
#    - 테스트 전용 Apps Script 프로젝트에 ConsentEvents.gs 붙여넣기
#    - ScriptProperties 설정(위 표) 후 웹앱 테스트 배포(비공개) 또는 편집기에서 doPost 테스트 호출
#    - T-01~T-10 시나리오를 표대로 수행하고 증적 저장
```
