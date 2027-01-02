# 모바일 일별 스냅샷 파이프라인 (판매정책 시트 → 공개 스냅샷 JSON → 일별 기록장)

- 작성: 2027-01-02 (KST) · 브랜치 `feat/mobile-daily-snapshot`
- 상태: **드라이런 1회분(2027-01-02) 생성 완료 · 스케줄은 초안(미등록) · main/라이브 무변경**
- 원칙: 사전승낙서 발급·재개 승인 전에는 운영 `main`·라이브 `/mobile/`·`/landing/mobile/` 를 건드리지 않는다.
  이 브랜치의 산출물은 **승인 시 함께 공개**하는 전제다.

---

## 1. 한눈에 보기

```
판매정책 시트 (읽기 전용)
   │  gog --readonly sheets get  (로컬 드라이런)
   │  Google Sheets API values:batchGet + 서비스 계정 spreadsheets.readonly  (GitHub Actions)
   ▼
build_mobile_snapshot.py
   ├─ 화이트리스트 추출 (고객 공개 열만) → 기존 __BPICK_MOBILE_SNAPSHOT__ 와 동일 스키마 JSON
   ├─ 자동 검증 20종 (스키마·키 화이트리스트·산술 불변식·민감 키워드 0건 …)
   └─ 저장
        mobile/history/YYYY-MM-DD.json   그날 스냅샷(전체)
        mobile/history/latest.json       최신 스냅샷(최신 날짜 파일과 바이트 동일)
        mobile/history/index.json        최근 7일 인덱스(있는 날짜만)
        mobile/history/last7days.json    최근 7일 조합별 최종가 시계열
```

시트 ID(읽기 전용): `1viiOUeJBp5Tse0wwss1y8lwoZVIF_hZRqSPsCQi3RKg` — **B픽 모바일 판매정책 TEST**
(탭 `단말기`·`요금제`·`부가서비스`·`정책`·`정책_부가서비스`·`설정`·`거래처_신청링크`·`단말기_이미지` 만 읽는다.)

### 파일 목록

| 경로 | 용도 |
|---|---|
| `tools/mobile_snapshot/build_mobile_snapshot.py` | 추출·검증·저장 메인 스크립트 (Python 3 표준 라이브러리만; API 모드만 `google-auth/requests`) |
| `tools/mobile_snapshot/requirements.txt` | GitHub Actions API 모드 의존성 (`google-auth`, `requests`) |
| `tools/mobile_snapshot/tests/test_build_mobile_snapshot.py` | 합성 데이터 단위 테스트 9건 |
| `tools/mobile_snapshot/drafts/mobile-daily-snapshot.workflow.yml` | **초안·미등록** 매일 08:30 KST 스케줄 워크플로 (기본 OFF). `.github/workflows/` 밖에 둔 비활성 초안 |
| `mobile/history/2027-01-02.json` | 2027-01-02 드라이런 스냅샷 (기존 스냅샷 스키마와 100% 호환) |
| `mobile/history/latest.json` | 위 파일과 동일 바이트 |
| `mobile/history/index.json` | 최근 7일 인덱스 |
| `mobile/history/last7days.json` | 최근 7일 조합별 최종가 시계열 |

---

## 2. 시트 → 스냅샷 매핑 규칙 (기존 스냅샷과 동일하게 재현)

기준 스냅샷: `git show e9e5da2^:mobile/index.html` 내장 `window.__BPICK_MOBILE_SNAPSHOT__` (2026-12-26 수집, 203건·22기종·21이미지).
아래 규칙으로 재현한 결과 **203건 전부 값이 기존 스냅샷과 완전 일치**(최상위 `today` 만 실행일 2027-01-02 로 바뀜).

### 포함/제외
- 정책 탭에서 **`게시(Y/N)=Y` 이고 `거래처ID=V01`** 인 행만 포함(2027-01-02 기준 203행).
  - `V02`~`V04`(다른 거래처) 행은 절대 싣지 않는다.
  - 단말기 `노출(Y/N)=N` 이거나 `단말기` 탭에 없는 정책은 제외하고 경고로 남긴다(현재 0건).
- 정렬: `hot`(인기) 내림차순 → `devOrder`(단말기 순서) → 통신사 → 가입유형 → 지원방식 → 정책ID
  (기존 스냅샷 순서와 동일).

### 항목(item) 필드

| 스냅샷 키 | 시트 출처 | 규칙 |
|---|---|---|
| `id` | 정책.정책ID | |
| `date` | 정책.적용일 | |
| `devId` / `devModel` / `devName` / `cap` / `maker` / `devOrder` / `hot` | 단말기.단말기ID / 모델명(펫네임) / 모델명(펫네임)+" "+용량 / 용량 / 제조사 / 순서 / 메모 | `hot=1` 은 메모의 `태그:` 목록에 `베스트` 가 있을 때 |
| `spec` | 단말기.주요 특징·출시일·무게·화면·스펙 출처(확인일)·배터리·카메라 | 키: `features, release, weight, screen, source, battery, camera` |
| `carrier` / `gubun` / `mode` | 정책.통신사 / 가입유형 / 지원방식 | |
| `P` | 단말기.출고가 | |
| `S` | 정책.통신사지원금 | **`mode=선택약정` 이면 0** (기존 화면과 동일) |
| `A` / `F` / `hasCash` | 정책.B픽 추가지원금(A) / 최종 단말기 구매가격(F) | `base=P−S`, `F=max(0, base−A시트)`, `A=base−F`. `base−A시트<0` 이면 `hasCash=1`(현금 +@, 금액 비공개) |
| `offMap` | (계산) | `hasCash=1` 인 항목에만. 부가서비스 미유치 차감액 부분합(0 포함)별 `[기기값, 현금여부(0/1)]` |
| `plan` / `changePlan` | 요금제.최초요금제ID / 유지후_변경가능요금제ID → `{name: 요금제명, amount: 월정액}` | |
| `keep` / `contract` / `usim` | 정책.요금제유지기간 / 약정기간 / 유심비 | |
| `disc` / `disc2` | (계산) | `선택약정` 이면 각각 `floor(plan.amount×0.25)`, `floor(changePlan.amount×0.25)`, 아니면 0 |
| `inst` | (계산) | `24/36/48` 각 `{pay, interest, total}` — 연 `rate`(설정.할부수수료율 0.059) 원리금균등, JS `Math.round` 와 동일 반올림 |
| `monthly` | (계산) | `24/36/48` 각 `{total, planFee, interest, planDiscount, pay, keepBurden, afterKeep}` — `total=pay+planFee−disc`, `keepBurden=total+bugaSum`, `afterKeep=pay+changePlan.amount−disc2` |
| `buga[]` | 정책_부가서비스(+부가서비스.서비스명) | `{note:"", total:price×months, months, deduction, dedKnown, price, kind, priceKnown, name, keepLabel}` · `priceKnown=false` 이면 `price=0` |
| `bugaTotal` / `bugaSum` | (계산) | `Σ total`, `Σ price` |
| `cond` | 정책.기타가입조건 | 고객용 요약 규칙(아래) |
| `v16` | 정책.회선유지_기간·회선유지_추가조건·추가지원금_지급처·_지급일·_지급방식·변경가능_최저요금제_기준·반환_사유_및_기간·반환_금액_산정기준·반환_예외 | 빈 값은 설정의 `추가지원금 지급* 기본값` 폴백. 키: `lineKeep, lineExtra, payPlace, payDate, payWay, changeBasis, returnReason, returnCalc, returnExcept` |
| `applyUrl` | 거래처_신청링크.공식신청_URL | 거래처+통신사(+가입유형 일치 또는 빈칸) 행에 URL 이 있을 때만(현재 전부 빈칸 → `""`) |

최상위 키(기존과 동일): `defaultMonths, imgs, shop, subsidyAsOf, rate, today, items, notice`
- `shop` ← 설정(매장명·상담사·전화번호·카카오톡 채널 URL·안내문구·사전승낙 표시 문구·대표자·사업자등록번호·통신판매업신고번호·사업장 소재지)
- `subsidyAsOf` ← 설정.통신사지원금 기준일_SKT/KT/LG U+ · `rate` ← 할부수수료율 · `defaultMonths` ← 기본 할부개월
- `notice` ← 설정.가입안내 시행일/고지문 버전 · `imgs` ← 단말기_이미지(스냅샷에 쓰인 모델만)
- `today` ← 실행 날짜(KST, `--date` 로 지정 가능)

### `cond` 요약 규칙
`기타가입조건` 을 ` · ` 로 나눠 고객 안내에 필요한 조각만 남긴다:
`183일/185일 → D+185`, 추가지원금·제휴카드·유통망지원금·단기해지/기변·기가입자·차감/환수 꼬리(`미유치…`, `-N만원 차감`, `(미가입시 …)`) 제거, `부가서비스:` 항목의 ` / ` 나열은 ` · ` 로 이어 붙임.
2026-12-26 스냅샷 203건의 `cond` 와 **203/203 완전 일치** 검증됨(신규 문구가 생기면 요약이 조금 달라질 수 있음 — 표시용 텍스트).

---

## 3. 민감정보 차단 · 자동 검증

### 화이트리스트
스크립트는 시트 열을 이름으로 지정해 **허용 열만** 읽어 JSON 을 만든다.
`목표마진`, `예상 마진(G)`, `수수료등급`, `거래처ID`, `비고`, `정책_이력`, `거래처_수수료`, `내부_환수조건`, `부가서비스_단가표`, `V01_부가제외_마진시나리오`, `문의기록` 등은 **읽지도, 싣지도 않는다**.
(시트 조회 범위도 `TAB_RANGES` 의 8개 탭으로 고정 — 그 외 탭은 요청하지 않음.)

### 검증 체크 (실패 시 종료코드 2 · 산출물 미커밋)
1. 최상위/`shop`/`biz`/`notice`/`subsidyAsOf` 키 정확 일치
2. 항목 키 = 화이트리스트(필수 33키 + `hasCash=1` 일 때만 `offMap`) — **허용 외 키 0**
3. `plan`·`spec`·`v16`·`buga[]`·`inst`·`monthly` 키 정확 일치
4. 값 타입 검사(정수/실수/문자열/불리언)
5. 산술 불변식: `F+A+S=P`, `F≥0`, `선택약정⇒S=0`, `bugaSum/bugaTotal` 합계, `monthly.pay==inst.pay` 등
6. 정책ID 유일성, 이미지가 모든 기기 모델 커버, 장치 수 ≥1, 항목 수 ≤ 게시 V01 행 수
7. **민감 키워드 정적 스캔 0건** — 이미지 data URI 제외 JSON 전체에서 `수수료·마진·목표마진·예상 마진·거래처·원가·수수료등급·비밀번호·주민등록·주민번호·계좌번호·정산서·연락처·생년월일·내부_·V01`
8. **금지 키 이름 스캔 0건** (`margin`, `fee`, `commission`, `cost`, `dealer`, `pin`, `settlement`, `history`, …)
9. `--compare <기존 스냅샷>` 옵션: 최상위 키·항목 키 합집합·counts·항목별 값 비교

> 검증 스캔은 값(문자열)까지 보지만 이미지 base64 는 예외 처리한다(불투명 이미지 데이터).
> `shop.phone`(매장 대표번호)·사업자 정보는 기존 스냅샷에도 있는 공개 항목이다.

---

## 4. 실행 방법

### 4-1. 로컬 드라이런 (워크스페이스 `gog` 읽기 전용)
저장소 루트에서:
```bash
python3 tools/mobile_snapshot/build_mobile_snapshot.py \
  --source gog --out-dir mobile/history --date 2027-01-02 \
  --compare /path/to/old_snapshot.json \
  --report ../report.json
```
- `gog --readonly sheets get` 로 8개 탭만 읽는다. 큰 응답은 `gog` 가 저장한 파일(`data.saved_to`)을 읽는다.
- `--no-write` 를 붙이면 검증만 한다.
- `--dump tabs.json` 으로 오프라인(합성/캐시 덤프) 실행도 가능.

### 4-2. GitHub Actions (초안 — 시트 API 모드)
```bash
pip install -r tools/mobile_snapshot/requirements.txt
GOOGLE_SERVICE_ACCOUNT_JSON=/path/to/sa.json \
  python3 tools/mobile_snapshot/build_mobile_snapshot.py \
    --source api --sheet-id 1viiOUeJBp5Tse0wwss1y8lwoZVIF_hZRqSPsCQi3RKg \
    --out-dir mobile/history --report artifacts/mobile_snapshot_report.json
```
서비스 계정은 **`https://www.googleapis.com/auth/spreadsheets.readonly`** 스코프만 사용하고, 판매정책 시트를 서비스 계정 이메일에 **뷰어**로 공유해야 한다. JSON 키는 공개 저장소에 커밋하지 않는다.

### 4-3. 단위 테스트
```bash
python3 tools/mobile_snapshot/tests/test_build_mobile_snapshot.py
# Ran 9 tests ... OK
```
- 합성 데이터만 사용(실제 시트 값 없음). 필터(게시N·V02 제외), 현금 +@ 캡·offMap, 선택약정 S=0·할인, 부가서비스 매핑, cond, v16 폴백, applyUrl, 민감 키워드 검출, 허용 외 키 거절, 멱등성, 7일 창(빈 날짜 생략) 검증.

---

## 5. 3번(든든2님 측) 연동 스펙

### 5-1. `mobile/history/latest.json` (그리고 `YYYY-MM-DD.json`)
- **기존 `window.__BPICK_MOBILE_SNAPSHOT__` 와 동일한 객체** 를 그대로 인라인할 수 있다.
  ```html
  <script>window.__BPICK_MOBILE_SNAPSHOT__ = /* latest.json 내용 그대로 */;</script>
  <script>window.__BPICK_MOBILE_SNAPSHOT_ASOF__ = "2027-01-02";</script> <!-- today 값 -->
  ```
- 최상위 키(8): `defaultMonths`, `imgs`, `shop`, `subsidyAsOf`, `rate`, `today`, `items`, `notice`
- `items[]` 필드(기존 HTML 이 읽는 이름 그대로):
  `id, date, devId, devModel, devName, cap, maker, devOrder, hot, carrier, gubun, mode, P, S, A, F, disc, disc2, hasCash, offMap?, plan{name,amount}, changePlan{name,amount}, keep, contract, usim, inst{"24"|"36"|"48":{pay,interest,total}}, monthly{"24"|"36"|"48":{total,planFee,interest,planDiscount,pay,keepBurden,afterKeep}}, buga[], bugaSum, bugaTotal, spec{...}, v16{...}, cond, applyUrl`
- `imgs`: `{ "기기 모델명": "data:image/webp;base64,…" }` (항목에 등장하는 모델만, 21개)
- 예시 조각:
  ```json
  {
    "defaultMonths": 24, "rate": 0.059, "today": "2027-01-02",
    "shop": {"name":"다쏜다 B픽통신점","staff":"B픽통신","phone":"010-4952-1064","kakao":"http://pf.kakao.com/_TxfqQn","notice":"사전승낙서 발급 진행 중 · 발급 후 반영 예정","guide":"…","biz":{"regNo":"252-37-01682","mailOrder":"제 2026-충남천안-1723 호","addr":"…","ceo":"복헌수"}},
    "notice": {"effective":"2026-12-23","version":"BPICK-POLICY-AFTERCARE-20261223"},
    "subsidyAsOf": {"LG U+":"2026-12-23","KT":"2026-12-18","SKT":"2026-12-18"},
    "items": [{
      "id":"P023","date":"2026-12-21","devId":"D178","devModel":"갤럭시 S26 울트라 (New)",
      "devName":"갤럭시 S26 울트라 (New) 256GB","cap":"256GB","maker":"삼성전자","devOrder":1,"hot":1,
      "carrier":"KT","gubun":"기기변경","mode":"공시지원금",
      "P":1947000,"S":600000,"A":520000,"F":827000,"disc":0,"disc2":0,"hasCash":0,
      "plan":{"name":"5G 110K 이상 (유튜브 초이스)","amount":110000},
      "changePlan":{"name":"베이직10GB","amount":50000},"keep":6,"contract":24,"usim":8800,
      "inst":{"24":{"pay":36616,"interest":51781,"total":878781},"36":{"…":0},"48":{"…":0}},
      "monthly":{"24":{"total":146616,"planFee":110000,"interest":51781,"planDiscount":0,"pay":36616,"keepBurden":164016,"afterKeep":86616},"36":{"…":0},"48":{"…":0}},
      "buga":[{"name":"필수팩 L","kind":"선택","price":9900,"priceKnown":true,"months":4,"keepLabel":"M+3","deduction":50000,"dedKnown":true,"total":39600,"note":""}],
      "bugaSum":17400,"bugaTotal":69600,"spec":{"screen":"…","weight":"…","battery":"…","camera":"…","features":"…","release":"","source":"…"},
      "v16":{"lineKeep":"","lineExtra":"","payPlace":"","payDate":"","payWay":"","changeBasis":"","returnReason":"","returnCalc":"","returnExcept":""},
      "cond":"부가서비스 M+3: 필수팩L1,2,3 · … · 24개월 개통만 가능","applyUrl":""
    }]
  }
  ```
  (위 예시는 길이를 줄이려 일부 필드를 생략한 조각이다. 실제 전체는 `mobile/history/latest.json` 참고.)
- `hasCash=1` 항목에만 `offMap` 이 있다: `{"0":[0,1],"60000":[3600,0],…}` — 키는 부가서비스 미유치 차감액 부분합, 값은 `[해당 선택에서의 기기값, 현금 +@ 여부]`.

### 5-2. `mobile/history/index.json` — 최근 7일 인덱스
```json
{
  "schemaVersion": "1.0", "kind": "bpick-mobile-history-index",
  "generatedAt": "2027-01-02T22:04:xx+09:00",
  "windowDays": 7,
  "count": 1, "from": "2027-01-02", "to": "2027-01-02",
  "dates": ["2027-01-02"],
  "latest": "latest.json", "last7days": "last7days.json",
  "days": [{
    "date": "2027-01-02", "file": "2027-01-02.json",
    "items": 203, "devices": 22, "images": 21,
    "policyDateMin": "2026-12-21", "policyDateMax": "2026-12-24"
  }],
  "note": "7일 창에 실제로 기록이 있는 날짜만 담습니다(빈 날짜는 생략). 기록 시작 전 날짜는 없습니다."
}
```
- **7일이 안 찼을 때**: `dates`·`days` 에는 기록이 있는 날짜만(빈 날짜는 아예 항목 없음). `count`=기록 일수, `from`=창 안 가장 이른 기록일, `to`=최신 기록일. 2027-01-02 현재는 `count=1, from=to="2027-01-02"`.
- 창(window)은 최신 기록일 기준 7일(최신일−6일 ~ 최신일). 창 밖의 과거 날짜 파일은 저장소에 남지만 index 에는 안 들어간다.

### 5-3. `mobile/history/last7days.json` — "지난 7일 최종 납부금액" 표용
```json
{
  "schemaVersion": "1.0", "kind": "bpick-mobile-last7days",
  "generatedAt": "2027-01-02T22:04:xx+09:00",
  "windowDays": 7, "count": 1, "from": "2027-01-02", "to": "2027-01-02",
  "dates": ["2027-01-02"],
  "entries": [{
    "key": "D178|KT|기기변경|공시지원금",
    "devId": "D178", "devName": "갤럭시 S26 울트라 (New) 256GB", "devModel": "갤럭시 S26 울트라 (New)",
    "cap": "256GB", "carrier": "KT", "gubun": "기기변경", "mode": "공시지원금",
    "policyIdLatest": "P023",
    "prices": {"2027-01-02": 827000},
    "latest": 827000, "prev": null, "change": null
  }],
  "note": "prices 는 날짜(YYYY-MM-DD)→최종 구매가(F, 원). 기록 전 날짜는 키 자체가 없습니다. prev/change 는 직전 기록일 대비."
}
```
- 조합 키 = `devId|carrier|gubun|mode` (기기×통신사×번호이동/기기변경×공시/선택). 정책ID 가 바뀌어도 조합으로 이어진다.
- 7일이 안 찼으면 `prices` 에 있는 날짜만, `prev=null, change=null` (첫 기록일).
- 값은 `F`(최종 구매가, 원). `hasCash=1` 로 0원인 조합은 0으로 기록된다.
- 표시 문구("지난 7일" 표는 기록이 있는 날짜만, 첫날은 변동 없음)는 3번 페이지에서 이 파일로 그리면 된다.

---

## 6. 매일 아침 자동 실행 — 초안(미등록)

- 파일: `tools/mobile_snapshot/drafts/mobile-daily-snapshot.workflow.yml` — **초안이며 등록되지 않음**. `.github/workflows/` 밖(초안 폴더)에 두었기 때문에 어떤 브랜치에서도 GitHub Actions 가 실행하지 않는다. (GitHub App 토큰에 `workflows` 권한이 없어 `.github/workflows/` 로는 푸시할 수 없었고, 비활성 초안으로 두는 편이 안전하기도 하다.) 재개·등록 시 이 파일을 `.github/workflows/mobile-daily-snapshot.yml` 로 옮긴다.
- 스케줄: `cron: '30 23 * * *'` (UTC) = **매일 08:30 KST**, `workflow_dispatch` 수동 실행 포함.
- **공개 스위치 1개**: 저장소 변수 **`MOBILE_DAILY_PUBLISH`**
  - 미설정/`false`(기본값 = OFF) → **드라이런 모드**: 스냅샷 생성·검증·아티팩트 업로드만. 커밋·푸시·배포 없음.
  - `true`(재개 시 켜는 스위치) → `mobile/history` 커밋·푸시 + (3번 빌드 스크립트 연결 후) 정적 재빌드·배포 단계 실행. 안전 가드로 `main` 브랜치 외에는 동작하지 않는다.
- 재개 후 3번 정적 빌드 연결 지점: 워크플로 마지막 `(재개 후) 정적 페이지 재빌드·배포 — TODO` 스텝(현재는 안내 출력만).
- 필요한 자격증명·설정(등록 시):
  1. 저장소 Secret **`GOOGLE_SERVICE_ACCOUNT_JSON`** — Google Cloud 서비스 계정 키 JSON(스코프 `spreadsheets.readonly`만). 판매정책 시트를 서비스 계정 이메일에 **뷰어**로 공유.
  2. 저장소 Actions 에서 workflow 사용 허용 + `contents: write`(커밋용, 스위치 ON 시에만).
  3. 저장소 변수 `MOBILE_DAILY_PUBLISH` 는 기본 미설정으로 두고, 사전승낙서 발급·재개 승인 후에 `true` 로 바꾼다.
- 등록(활성화)은 사전승낙·재개 승인 뒤 main 에 merge 할 때까지 하지 않는다. 이 작업에서는 어떤 스케줄도 등록하지 않았다(워크스페이스 예약 작업 포함).

---

## 7. 2027-01-02 드라이런 결과

| 항목 | 결과 |
|---|---|
| 입력 | `gog --readonly sheets get` (B픽 모바일 판매정책 TEST, 8개 탭만) |
| 정책 | **203건** (게시 Y · 거래처 V01 기준 203행 전부) |
| 기기 | **22종** (모델명 21종, 이미지 **21종**) |
| 구성 | KT 72 / LG U+ 56 / SKT 75 · 공시지원금 105 / 선택약정 98 · 현금 +@(hasCash) 11 |
| 적용일 분포 | 2026-12-21: 13 · 2026-12-22: 70 · 2026-12-24: 120 |
| 검증 | **20/20 PASS** (스키마·화이트리스트·불변식·민감 키워드 **0건** 포함) |
| 기존 스냅샷 호환 | 최상위 키·항목 키 동일 · 203건 **203/203 값 완전 일치** · 순서 동일 · 이미지 동일 · 다른 값은 `today`(2026-12-28 → 2027-01-02) 뿐 |
| 재실행 멱등 | 같은 날 2회 재실행 시 4개 파일 SHA-256 동일 |

생성 파일:

| 파일 | 크기 | SHA-256 |
|---|---|---|
| `mobile/history/2027-01-02.json` | 715,269 B | `485270275a9a34efddc44526944269ec4b4b3ab047102b6a11b457ccc93868a5` |
| `mobile/history/latest.json` | 715,269 B | 위와 동일 |
| `mobile/history/index.json` | 653 B | `ae01afef63f660fa38555a8321a1cac39229d674e2be4b5c1169d1536f4ee9b4` |
| `mobile/history/last7days.json` | 89,643 B | `065326a4d6633dfe3e82c2361acbba5ec9ccf656596928994f800962803851a6` |

(전체 검증 리포트: 작업 폴더 `work_mobile_snapshot/reports/dryrun_20270102_report.json` — 저장소 밖 보고용.)

---

## 8. 한계 · 주의

1. **사전승낙 전 공개 금지**: `mobile/history/` 는 이 브랜치에만 있다. `main` 에 merge 되어 GitHub Pages 로 배포되면 `https://bpickmall.co.kr/mobile/history/*.json` 는 **직접 URL 로 열람 가능**해진다. 현재 `robots.txt` 에 `Disallow: /mobile/` 이 있어 검색 크롤은 막지만 이는 접근 제어가 아니다. **사전승낙서 발급·재개 승인 전에는 main 에 merge·배포하지 말 것.** (재개 전에 공개하고 싶지 않으면 merge 전 `mobile/history` 를 빼거나 게이트 경로 뒤로 옮긴다.)
2. **과거 7일 없음**: 과거 데이터는 만들지 않았다. `2027-01-02` 가 기록 1일차 → **7일 표는 2027-01-08(기록 7일째)부터** 7일이 다 찬다. 그 전에는 `index.json.count` 가 1~6.
3. **파일 크기**: 일별 파일에 이미지 data URI(약 0.6MB)가 포함되어 1일 약 715KB, 7일이면 약 5MB. 매일 커밋으로 저장소가 커지므로, 장기 운영 시 이미지는 `latest.json` 에만 두거나 별도 정적 자산으로 분리하는 것을 검토.
4. **시트 변경 시**: 시트에 새 열이 추가돼도 화이트리스트에 없으면 무시된다(유출 없음). 반대로 `cond` 문구 규칙(기존 203건과 100% 일치)은 새 표현이 나오면 요약이 기존 앱스크립트와 조금 달라질 수 있다(고객 안내 텍스트, 계산값 아님).
5. **비어 있는 필드**: 현재 `v16` 9필드와 `applyUrl` 은 시트 값이 비어 있어 전부 `""` 이다(기존 스냅샷과 동일). 시트에 입력되면 자동 반영된다.
6. **같은 조합의 정책이 2건 이상**이면(현재 0건) 조합이 중복될 수 있다 — `last7days.json` 은 조합 키 기준으로 마지막 항목 값을 쓴다.
7. **운영 반영 전** `PUBLISH_ENABLED` 기본 OFF 를 유지한다. 스위치를 켜도 현재는 히스토리 JSON 커밋까지만 하고 라이브 페이지는 바뀌지 않는다(3번 빌드 연결 후 배포).
