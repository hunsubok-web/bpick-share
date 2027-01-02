# mobile-guide 빌드 안내 (꽁폰 벤치마킹 3번 · 4번 매일 아침 자동 갱신용)

`mobile-guide/` 정적 페이지(기종 허브 22종 + 기종×통신사×번호이동/기기변경 조합 106개 + 인덱스 1개 = HTML 129개)를
`data/mobile-snapshot.json` 에서 다시 만드는 방법입니다. 표준 라이브러리만 쓰는 Python 3 스크립트 3개로 동작합니다.

```
scripts/extract-mobile-snapshot.py     스냅샷 HTML → data/mobile-snapshot.json 추출
scripts/build-mobile-pages.py          스냅샷 JSON → mobile-guide/ 정적 HTML 생성
scripts/verify-mobile-guide.py         생성 결과 검증 (개수·로봇 메타·금지 문구·내부 링크·탭 구성)
scripts/mobile-guide-assets/guide.css  공용 스타일 (빌드가 mobile-guide/assets/ 로 복사)
scripts/mobile-guide-assets/guide.js   공용 스크립트 (탭 전환·부가서비스 계산·인덱스 필터)
data/mobile-snapshot.json              스냅샷 JSON (extract 결과 · 원문 스냅샷 단독 JSON 도 가능)
data/last7days.json                    지난 7일 가격 기록 — 든든22 일별 스냅샷 산출물(last7days.json) 사본
data/price-history.json                구버전 가격 이력(bpick-mobile-price-history/1) — 호환용으로 유지
```

## 1. 실행 명령

```bash
# ① (선택) mobile/index.html 에서 스냅샷 JSON 추출 — 이미 data/mobile-snapshot.json 이 있으면 생략 가능
python3 scripts/extract-mobile-snapshot.py \
    --git-repo . --git-rev 'e9e5da2^' --git-path mobile/index.html \
    --out data/mobile-snapshot.json

# ② 정적 페이지 생성 (결과: mobile-guide/)
python3 scripts/build-mobile-pages.py \
    --snapshot data/mobile-snapshot.json \
    --out mobile-guide \
    --history data/last7days.json \
    --noindex

# ③ 검증
python3 scripts/verify-mobile-guide.py \
    --out mobile-guide --snapshot data/mobile-snapshot.json
```

### `data/last7days.json` 갱신 (든든22 산출물에서 복사)

`feat/mobile-daily-snapshot` 브랜치에 매일 아침 파일이 쌓이면 아래처럼 이 브랜치의 `data/last7days.json` 으로 복사한 뒤 다시 빌드합니다(실제 기록만 옮기며, 기록이 없는 과거 날짜를 지어 넣지 않음).

```bash
git fetch origin feat/mobile-daily-snapshot
git show origin/feat/mobile-daily-snapshot:mobile/history/last7days.json > data/last7days.json
```

기록이 아직 1일치뿐이면 1일치만(날짜·최종 구매가·‘–’) 표시되고 "기록 수집 시작 YYYY-MM-DD · 현재 1일치" 안내가 붙습니다. 파일이 없거나 `entries` 가 비어 있어도 깨지지 않고 "매일 가격 기록 수집 시작 전" 안내가 나옵니다.

`extract-mobile-snapshot.py` 는 `--input data/mobile-index.html` 처럼 파일 경로로도 읽습니다.
`build-mobile-pages.py --report PATH` 를 주면 생성 개수·경고를 JSON 으로 남깁니다(자동 갱신 기록용).

### build-mobile-pages.py 인자

| 인자 | 내용 |
|---|---|
| `--snapshot PATH` | **필수.** 스냅샷 JSON. `extract-mobile-snapshot.py` 출력(래퍼) 또는 `window.__BPICK_MOBILE_SNAPSHOT__` 원문 스냅샷 단독 JSON 모두 읽음 |
| `--out DIR` | 출력 디렉터리 (기본 `mobile-guide`). 기존 결과물은 통째로 교체하며, 이 빌더 결과물이 아닌 폴더는 `--force` 없이 덮어쓰지 않음 |
| `--history PATH` | 선택. 지난 7일 가격 기록 JSON. 든든22 산출물 `last7days.json`(`kind: "bpick-mobile-last7days"`, `key` + `prices{날짜: 값}`)을 직접 읽고, 구버전 `bpick-mobile-price-history/1`(날짜 1개 = 항목 1개)도 같은 어댑터로 읽습니다. 없거나 비어 있으면 모든 조합 페이지에 "매일 가격 기록 수집 시작 전" 안내 |
| `--noindex` / `--indexable` | 서로 배타. `--noindex` = `noindex, nofollow` / `--indexable` = `index, follow` (둘 다 없으면 `DEFAULT_NOINDEX` 상수 값) |
| `--report PATH` | 선택. 빌드 결과 요약 JSON 저장 |
| `--force` | 출력 폴더가 이 빌더 결과물이 아니어도 비우고 생성 |

### 자주 바꾸는 상수 (`scripts/build-mobile-pages.py` 상단)

| 상수 | 기본값 | 설명 |
|---|---|---|
| `MVNO_MONTHLY_COST` | `20000` | 자급제+알뜰폰 24개월 총비용 비교에 쓰는 알뜰폰 월 요금 가정값(원/월) |
| `PLAN_KEEP_MONTHS` | `6` | 24개월 총비용 비교에서 요금제를 유지하는 기간(개월, 6개월 = D+185). 이 뒤부터 하향선 요금제 적용 |
| `PLAN_LOWER_MONTHS` | `18` | 하향선(변경 가능 최저 요금제)으로 내려 유지하는 기간(개월). `24 − PLAN_KEEP_MONTHS` |
| `BEST_MARGIN_THRESHOLD` | `30000` | 최저 조건과 다음 조건의 차이가 이 값(원) 미만이면 '가장 저렴' 노란 강조(배지·테두리·진한 결론 상자)를 하지 않고 차액만 부드럽게 표시 |
| `DEFAULT_NOINDEX` | `True` | `True` → 모든 페이지 `noindex, nofollow` · `False` → `index, follow` |
| `ROBOTS_NOINDEX` / `ROBOTS_INDEXABLE` | `"noindex, nofollow"` / `"index, follow"` | 로봇 메타 값 |
| `DEVICE_TOKEN_MAP` | (표) | 기종 한글 이름 → URL 슬러그 영문 토큰 (새 기종 등장 시 추가) |

사전승낙서 발급·재개 시: `--noindex` 대신 `--indexable` 로 한 번만 다시 빌드하거나 `DEFAULT_NOINDEX = False` 로 바꿉니다.

## 2. 스냅샷 JSON 필수 스키마 요약

`data/mobile-snapshot.json` 은 `{"snapshot": {...}}` 래퍼(또는 스냅샷 객체 자체)입니다. 빌드가 실제로 쓰는 필드:

**최상위**
- `items[]` : 정책 목록 (현재 203건)
- `imgs{기종명}` : `data:image/webp;base64,...` 기종 이미지 (현재 21개 → 기종 22개 중 같은 모델 2용량은 공유)
- `shop{name, kakao, notice, biz{ceo, regNo, mailOrder, addr}}` : 푸터·카카오 상담 링크 (`phone` 은 개인 010 표시 금지 원칙에 따라 쓰지 않음)
- `subsidyAsOf{통신사: "YYYY-MM-DD"}` : 공시지원금 기준일
- `rate` : 할부 연이율 (예 0.059)
- `today` : 스냅샷 기준일(래퍼의 `asof` 가 우선)

**item (정책 1건)**
- 식별: `id`, `devId`, `devModel`, `devName`, `cap`, `maker`, `devOrder`, `date`
- 조합: `carrier` (`SKT`·`KT`·`LG U+`), `gubun` (`번호이동`·`기기변경`), `mode` (`공시지원금`·`선택약정`)
- 가격: `P` 출고가, `S` 통신사지원금(공시), `A` B픽 추가지원금, `F` 최종 구매가(=할부원금; 공시 `P−S−A` · 선택 `P−A`), `disc` 선택약정 월 할인, `disc2` 변경요금제 월 할인
- 조건: `contract`(24), `keep`(6 → 표기 "6개월 (D+185)"), `plan{name, amount}`, `changePlan{name, amount}`, `usim`
- 부가서비스: `buga[]` 각 `{name, price, months, keepLabel, deduction, total, priceKnown, dedKnown}`, `bugaSum`, `bugaTotal`
- 현금 `+@`: `hasCash`(0/1), `offMap{"미가입 추가금 합": [기기값, cash여부]}` — 있으면 라이브 앱과 같은 규칙으로 체크 해제 금액 계산
- 할부: `inst{"24": {pay, interest, total}, ...}` (상단 "단말기 할부금 월 N원")
- 스펙: `spec{screen, battery, camera, weight, release, features, source}`
- `changePlan.name` 이 비면 "변경 가능 요금제 상담 시 안내", `spec.release` 가 비면 "출시 상담 시 안내" 로 표시(값을 지어내지 않음)

## 3. 가격 이력 JSON 스키마

### 3-1. 든든22 일별 스냅샷 산출물 `last7days.json` (우선, `kind: "bpick-mobile-last7days"`)

```json
{
  "schemaVersion": "1.0",
  "kind": "bpick-mobile-last7days",
  "generatedAt": "2027-01-02T22:04:10+09:00",
  "windowDays": 7,
  "count": 1,
  "from": "2027-01-02",
  "to": "2027-01-02",
  "dates": ["2027-01-02"],
  "entries": [
    {
      "key": "D178|KT|기기변경|공시지원금",
      "devId": "D178", "carrier": "KT", "gubun": "기기변경", "mode": "공시지원금",
      "policyIdLatest": "P023",
      "prices": { "2027-01-02": 827000 },
      "latest": 827000, "prev": null, "change": null
    }
  ]
}
```

- **키 체계**: `key` = `devId|carrier|gubun|mode`. 3번 조합 페이지의 조합 식별자 `(devId, carrier, gubun)` + 모드 탭 `mode`(`공시지원금`·`선택약정`)와 **완전히 같은 체계**라 별도 매핑이 필요 없습니다. `key` 가 없거나 형식이 달라도 각 항목의 `devId`·`carrier`·`gubun`·`mode` 필드를 우선 읽습니다.
- **현재 스냅샷 대조(2027-01-02)**: `last7days.json` 203개 `key` = 스냅샷 203개 정책의 `(devId, carrier, gubun, mode)` 와 **203/203 일치**, `prices["2027-01-02"]` 값도 203건 모두 스냅샷 `F`(최종 구매가)와 일치(불일치 0).
- `prices` 는 날짜(`YYYY-MM-DD`) → 최종 구매가(원). **기록이 있는 날짜만 키가 있고, 없는 과거 날짜는 표시하지 않습니다(가짜 과거 데이터 금지).** 각 모드 탭(패널)별로 최근 7개 날짜를 날짜·최종 구매가·전일 대비(▲/▼/변동 없음)로 표시합니다. 첫 기록일은 `–`, 7일치가 덜 차면 "기록 수집 시작 YYYY-MM-DD · 현재 N일치" 안내가 붙습니다.
- `+@` 상품(스냅샷 `hasCash`)은 `last7days.json` 에 `hasCash` 가 없으므로 같은 키의 스냅샷 항목 `hasCash` 로 판단해 가격이 0원이면 `0원 +@` 로 표시합니다.
- `prev`·`change` 필드는 빌드가 쓰지 않고 `prices` 의 날짜 순서로 직접 계산합니다(중간에 빠진 날짜가 있어도 직전 기록일과 비교).

### 3-2. 구버전 `bpick-mobile-price-history/1` (호환 유지)

```json
{
  "schema": "bpick-mobile-price-history/1",
  "updatedAt": "2027-01-05T06:00:00+09:00",
  "entries": [
    {
      "date": "2027-01-05",
      "devId": "D178", "carrier": "KT", "gubun": "기기변경", "mode": "공시지원금",
      "finalPrice": 827000, "hasCash": false
    },
    { "date": "2027-01-05", "id": "P023", "finalPrice": 827000 }
  ]
}
```

- `date` (필수, `YYYY-MM-DD`), `finalPrice` (필수, 원 — 최종 구매가 `F`, `+@` 상품이면 0), `hasCash` (선택)
- 매칭 우선순위: `(devId, carrier, gubun, mode)` → `(devModel + cap, carrier, gubun, mode)` → `id`
- `entries` 가 날짜 1개 = 항목 1개인 이 모양도 `last7days.json` 어댑터가 그대로 읽습니다(`prices` 가 있으면 last7days 형식, 없으면 구버전 형식).
- 해당 기록이 없으면 "매일 가격 기록 수집 시작 전" 안내(가짜 과거 데이터 없음)

## 3-3. 24개월 총비용 비교 계산 기준 (rev2 · 2027-01-02)

조합 페이지의 **24개월 총비용 비교**는 일시불 기준 가정이며, 요금제는 **6개월(D+185) 유지 후 하향선 요금제 18개월** 가정으로 계산합니다.

| 항목 | 계산 |
|---|---|
| 공시지원금 요금제 24개월 | `plan.amount × 6 + changePlan.amount × 18` |
| 선택약정 25% 요금제 24개월 | `(plan.amount − disc) × 6 + (changePlan.amount − disc2) × 18` — 스냅샷 `disc`·`disc2` 는 각 요금의 25%이고 `round(amount × 0.75)` 와 같은 값(현재 98/98 일치) |
| 부가서비스 | 기존과 동일 — 월 요금 `price` × 유지 `months`(최대 24개월), 월 요금 ‘상담 시 안내’ 항목은 제외 |
| 최종 구매가 | 스냅샷 `F` (부가서비스 가입 기준, `+@` 상품은 0원 +@) |
| 자급제+알뜰폰(가정) | `출고가 P + MVNO_MONTHLY_COST × 24` |

- **하향선이 없는 항목**(`changePlan.amount` 없음/0)은 숫자를 지어내지 않고 **24개월 유지 기준**(`plan.amount × 24`, 선택약정은 할인 반영 × 24)으로 계산하며, 비교 행 부제에 `(하향선 정보 없음 — 24개월 유지 기준)` 이라고 명시합니다.
- 비교 표 각주에 `6개월(D+185) 유지 후 하향선 요금제 기준 가정(18개월) · 실제로 하향하지 않으면 더 낼 수 있음` 과 기존 단서(`할부이자·결합할인·데이터량 차이 제외 가정치 · 유심비 등 1회성 비용 제외`)를 함께 표시합니다.
- **최저가 강조**: 최저 조건과 다음 조건의 차이가 `BEST_MARGIN_THRESHOLD`(30,000원) 이상일 때만 노란 배지·테두리(`가장 저렴`)와 진한 결론 상자를 쓰고, 그보다 작으면 강조 없이 `N원 낮아요. 차이가 30,000원 이내라 조건을 함께 비교해 보세요.` 라고 부드럽게 표시합니다(동률이면 동률 문구만). `guide.js` 의 부가서비스 체크 해제 재계산도 같은 문구·같은 임계값을 씁니다.

## 4. 생성 결과물

```
mobile-guide/index.html                                   인덱스 (검색·통신사·유형 필터)
mobile-guide/{device-slug}/index.html                     기종 허브 22종
mobile-guide/{device-slug}/{carrier}/{gubun}/index.html   조합 페이지 106개 (스냅샷에 있는 조합만)
mobile-guide/assets/guide.css · guide.js                  공용 자산
mobile-guide/assets/devices/{device-slug}.webp            기종 이미지 22개
```

- carrier 슬러그: `skt` · `kt` · `lguplus`
- gubun 슬러그: `number-move`(번호이동) · `device-change`(기기변경)
- device 슬러그: `galaxy-s26-ultra-new-256gb` 처럼 기종명 영문 토큰 + 용량(소문자). 같은 모델명이 용량만 다르면(예 `galaxy-s26-plus-new-256gb` / `-512gb`) 용량으로 구분
- 구성이 바뀌어 사라진 조합의 페이지는 다시 빌드할 때 자동으로 없어짐(출력 폴더 통째 교체)

## 5. 주의

- 이 페이지들은 **사전승낙서 발급 전까지 `noindex, nofollow`** 이며, `main`·`feat/platform-legal-v12` 브랜치나 라이브 `/mobile/`·`/landing/mobile/` 을 건드리지 않습니다. 작업 브랜치 `feat/mobile-guide-pages` 에서만 다룹니다.
- GitHub Pages 는 저장소 `Pages` 설정상 **`main` 브랜치 루트에서만** 빌드됩니다(`gh api repos/hunsubok-web/bpick-share/pages` → `source.branch=main`). 다른 브랜치에 푸시해도 라이브로 공개되지 않습니다.
- 금지 문구(`1만 원 마진 정산서`·`실시간 문의 숫자`·`부가서비스 0개`·개인 `010-` 전화번호·`바로개통`)는 생성 HTML 에 들어가지 않으며 `verify-mobile-guide.py` 가 0건을 확인합니다.
- 현금 지급 혜택은 금액을 쓰지 않고 `+@` 상담 안내 원칙을 유지합니다(`0원 +@`, `+@ 추가 혜택은 카카오톡 상담으로 안내해 드려요.`).
