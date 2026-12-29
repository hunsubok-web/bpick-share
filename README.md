# bpick-share — B픽 고객용 안내 페이지 (GitHub Pages 정적 서빙)

B픽(다쏜다 B픽통신점 · 코웨이 B픽 대리점)의 **고객용 페이지**를 GitHub Pages에서 **전면 HTML로 직접 서빙**합니다.
2026-12-28 전환: 예전에는 카톡 OG 미리보기용 정적 페이지가 Apps Script `/exec`로 리다이렉트했지만,
이제 고객용 4종(`mobile`·`internet`·`coway`·`coway-photo`)과 랜딩 4종(`landing/*`)은
**리다이렉트 없이 GitHub Pages에서 바로 열립니다** (구글 Apps Script 안내 바 없음).

- 사이트 주소: https://bpickmall.co.kr/
- 랜딩 4종 상담 접수는 GitHub Pages에서 Apps Script `B픽 고객 랜딩 상담` `doPost(JSON)`으로 전송합니다
  (접수 시트 저장 + 담당자 메일 알림). `/exec` 주소는 공개(익명) 상담 접수 전용 엔드포인트입니다.
- 고객용 인터넷·TV / 휴대폰 페이지는 **공개 고객 응답 스냅샷**을 HTML 안에 내장해 바로 그립니다.
  - `internet/` — 요금 기준 **2026-12-21** (`getQuoteData` 공개 응답)
  - `mobile/` — **정책 기준 2026.12.24** 표시 (공개 고객 응답 스냅샷 2026-12-26 수집 · `getCustomerData` · `0원 +@` 현금 금액 비공개 원칙 유지)
  - 내부 정산 자료·고객 개인정보는 들어 있지 않습니다.
- 페이지별 브랜드 문구(OG · `og:site_name`):
  - `mobile/` · `internet/` — `다쏜다 B픽통신점`
  - `coway/` · `coway-photo/` — `코웨이 B픽 대리점`
  - `/`(허브) — `B픽몰`

## 페이지 목록

| 경로 | 카톡 미리보기 제목 | 서빙 방식 |
|---|---|---|
| `/` | 복헌수 · 코웨이 B픽 대리점 · 다쏜다 B픽통신점 | **전면 HTML** — 복헌수 대표 **모바일 명함 + 리틀리형 통합 페이지** (프로필·연락처 저장 vCard·코웨이/인터넷·IPTV·휴대폰 링크·대표 배너·채널 · 유입 분석 추적) |
| `/hub/` | B픽몰 허브 (내부용) | Apps Script 허브로 리다이렉트 (내부용 · `noindex`) |
| `/mobile/` | 오늘의 휴대폰 가격 · 다쏜다 B픽통신점 | **전면 HTML** (휴대폰 고객 V1.15.7 · 정책 기준 2026.12.24 표시 · `?p=P302` 딥링크 유지) |
| `/internet/` | 인터넷·TV 견적 계산기 · 다쏜다 B픽통신점 | **전면 HTML** (인터넷·TV 고객 V1.13.5 · 요금 기준 2026-12-21 표시) |
| `/coway/` | 코웨이 12월 프로모션 · 코웨이 B픽 대리점 | **전면 HTML** (코웨이 고객 포털 v1.2 · 26년 12월 기준 표시) |
| `/coway-photo/` | 코웨이 12월 프로모션 포스터 · 코웨이 B픽 대리점 | **전면 HTML** (포스터 사진 페이지 v1.1 · 26.12.26 기준 표시 · 201장) |
| `/landing/coway/` | 코웨이 렌탈 상담 · 코웨이 B픽 대리점 | **전면 HTML** + 상담 접수 |
| `/landing/mobile/` | 휴대폰 상담 · 다쏜다 B픽통신점 | **전면 HTML** + 상담 접수 |
| `/landing/internet/` | 인터넷·TV 상담 · 다쏜다 B픽통신점 | **전면 HTML** + 상담 접수 |
| `/landing/integrated/` | 정수기·인터넷·TV·휴대폰 통합 상담 · B픽 | **전면 HTML** + 상담 접수 |
| `/customer/` | 고객용 페이지 모음 · B픽 | **전면 HTML** — 고객용 4장만 모은 공유 페이지 (허브 고객용 섹션과 같은 디자인 · `링크 복사` 버튼) |

## 브랜드 상표 표식

B픽 검정+골드 원형 로고가 상단 메인 로고이고, 아래 상표는 각 카드·필터·탭 옆의
**작은 상품 구분 표식**(높이 12~17px · 원본 비율 · 재채색 없음)으로만 씁니다.

- 루트 명함(`/`): `coway` — 코웨이 섹션 제목 옆(높이 15px) · 인터넷·IPTV 로고 줄 `SK브로드밴드` `SK텔레콤` `KT` `LG U+` `kt skylife` `LG HelloVision` (2줄 3개씩) · 휴대폰 로고 줄 `SAMSUNG` `Apple` (한 줄 · 2026-12-29 통신사 3종 제거) — data URI 인라인(높이 12~17px, 원본 비율·재채색 없음). 미니 일러스트 띠: 코웨이 섹션 `정수기 · 공기청정기 · 비데 · 매트리스 · 안마의자` 5칸, 인터넷·IPTV·휴대폰 섹션 소개 바로 아래 `인터넷 · IPTV · 휴대폰` 3칸(인라인 SVG 모노라인 · 딥 네이비 선 + 항목당 골드 포인트 1개)
- 코웨이: `coway` 워드마크 — `coway/`, `coway-photo/`, `landing/coway/`, `landing/integrated/`
- 통신사: SK telecom · SK브로드밴드 · KT · LG U+ · kt skylife · LG HelloVision · B tv · CMB · D'LIVE · SK · LG
  — `internet/`, `mobile/`, `landing/internet/`, `landing/mobile/`, `landing/integrated/`
- 휴대폰 제조사: SAMSUNG · Apple — `mobile/`, `landing/mobile/`, `landing/integrated/`
- 원본 파일·출처·최적화본: `deliverables/bpick-share-brand-marks/` (저장소 밖 로컬 자산 · `SOURCES.md`)
- `customer/` — 허브 고객용 카드 4장과 같은 상표 조합(인터넷 9 · 휴대폰 5 · 코웨이 포털 1 · 코웨이 사진 1)

## 구조

```
index.html              루트 — 복헌수 대표 모바일 명함 + 리틀리형 통합 페이지 (유입 추적 스크립트 포함)
hub/index.html          B픽몰 허브 (내부용) — Apps Script 허브로 리다이렉트
assets/og-card.png      루트 명함 페이지 OG 썸네일 (1200×630)
assets/card/            명함 페이지 자산 (profile.webp · logo-badge.webp(화면 배지로는 미사용) · favicon-64.png · banner.webp · icon-*.png 7종(icon-phone.png 포함) · naver-search.webp · 복헌수_B픽.vcf)
mobile/index.html       휴대폰 고객 판매페이지 전면 HTML (+ ?p=P302 딥링크)
internet/index.html     인터넷·TV 고객 견적 페이지 전면 HTML
coway/index.html        코웨이 12월 프로모션 포털 전면 HTML
coway-photo/index.html  코웨이 12월 프로모션 사진 페이지 전면 HTML (201장)
landing/*/index.html    고객용 랜딩 4종 (coway · mobile · internet · integrated) + 상담 접수
customer/index.html     고객용 4장만 모은 공유 페이지 (허브 고객용 섹션과 같은 디자인 · 링크 복사 버튼)
assets/og-*.png         1200×630 OG 썸네일 5장
.nojekyll               GitHub Pages 정적 서빙
```

## 수정할 때

1. 고객용 페이지 원본(Apps Script 소스)은 각 사업 폴더에서 고치고, 이 저장소의 해당 `index.html`에 반영합니다.
   (`_build/` 는 로컬 작업용, 저장소에 올리지 않음)
2. `main` 브랜치에 커밋·푸시 → 1~2분 뒤 https://bpickmall.co.kr/ 반영
3. 카카오톡은 미리보기를 한동안 캐시합니다. 문구·이미지를 바꿨는데 예전 모습이 보이면
   새 주소로 공유하거나 Kakao Developers 의 OG 캐시 초기화 도구(https://developers.kakao.com/tool/clear/og)로 비웁니다.
4. 정적 스냅샷(`internet/`·`mobile/`)은 기준일이 지나면 최신 공개 고객 응답으로 다시 내장해야 합니다.

## 공개/비공개 원칙

- Public 저장소에는 고객 공개용 화면·제목·설명·OG 썸네일·공개 요금/상품 정보만 둡니다.
- 내부 정산 자료·정책표 원본, 내부 전용 코드·비밀번호, 고객 개인정보, API 키·토큰, 내부 운영 메모는 넣지 않습니다.
- 내부용(상담·관리) Apps Script 앱은 이 저장소로 옮기지 않습니다.

## 루트 명함 페이지 유입 분석 (2026-12-29)

- `index.html` 안의 설정 두 줄만 관리합니다.
  - `var GA4_ID = '';` — **비워 두면 GA4를 불러오지 않습니다.** 값을 넣으면 `gtag.js` 자동 로드 + `page_view` · 버튼 클릭 `click_link` 전송.
  - `var CARD_LOG_ENDPOINT = '…/exec';` — Apps Script `B픽몰 유입 로그` v1.0.1 (배포 2) 웹앱 주소.
- URL `?src=insta|blog|kakao|threads|sms_card|qr|…` 와 `utm_source/utm_medium/utm_campaign` 을 읽어 `sessionStorage` 에 보관 → 페이지 진입 `page_view` 1회, 모든 버튼·링크 클릭 `click` 기록 (sendBeacon → fetch no-cors → Image GET 순서).
- 기록 시트: **B픽몰_유입_로그** (비공개 시트 · 탭 `로그` · `요약`). IP·이름·전화번호 등 개인식별 정보는 수집하지 않습니다.
- 채널별 추적 링크: `https://bpickmall.co.kr/?src=insta` · `?src=blog` · `?src=kakao` · `?src=threads` · `?src=sms_card` · `?src=qr` (같은 방식으로 `&utm_source=…` 도 기록).
- 소스 백업: `deliverables/bpick-card-analytics/` (`Code.gs` · `appsscript.json` · `README.md` · `배포정보.md`).

## 변경 기록

- 2026-12-29: **루트 명함 휴대폰 로고 줄 통신사 3종 제거 + 인터넷·IPTV·휴대폰 미니 일러스트 띠 추가** — ① 휴대폰 로고 줄에서 `SK텔레콤` `KT` `LG U+` 3개를 빼고 `SAMSUNG` `Apple` 2개만 가운데 정렬 유지(인터넷·IPTV 통신사 6종 로고 줄·클래스·CSS 무변경 · `aria-label="취급 휴대폰 제조사"`) ② B픽통신 한 줄 소개(`.sec-lead`) 바로 아래에 코웨이 제품 띠와 같은 스타일의 3칸 미니 일러스트 띠(`.prod-strip.prod-strip-3`) 추가 — `인터넷`(공유기+와이파이) · `IPTV`(TV+재생) · `휴대폰`(스마트폰), 인라인 SVG 48 viewBox · 딥 네이비 `#0B1B33` 모노라인 2.2 · 항목당 골드 `#FFC400` 포인트 1개 · 36px(320px 32px)/라벨 11px(10px). `GA4_ID = 'G-WNQ7LRX363'` · `CARD_LOG_ENDPOINT` · 유입 추적 스크립트 2블록 · 링크·문구 그대로.
- 2026-12-29: **루트 명함 GA4 연동** — `index.html` `var GA4_ID = '';` → `var GA4_ID = 'G-WNQ7LRX363';` 한 줄만 변경 (GA4 속성 `B픽몰 웹사이트` 571921420 · 웹 스트림 `B픽몰 모바일 명함` 16646975903 · `gtag.js` 자동 로드 + `page_view` · `click_link` 전송). 그 외 코드·디자인·문구 무변경.
- 2026-12-29: **루트 명함 페이지 v3 — 디자인 임팩트·브랜드 업그레이드 7가지** — ① 얇은 노란 상단 줄을 지우고 맨 위에 딥 네이비→블랙 커버 배너(높이 164px, PC 172px · 골드 `B픽` 워드마크 54px · `렌탈 · 인터넷 · IPTV · 휴대폰` · 하단 3px 골드 라인)를 넣고 112px 실사 얼굴 사진(흰 테두리 4px)을 커버 아래 경계에 56px 반겹침 — 사진 우하단 B픽 원형 배지(`logo-badge.webp`)는 화면에서 제거(파일은 유지) ② 대표 훅을 딥 네이비 `#0B1B33` 둥근 박스 가운데 정렬로 — 흰색 `영업사원 말,` · 골드 `그대로 믿으세요?` · 본문 `제가 그 영업을 **14년 넘게** 했습니다. / 그래서 **조건부터 까고** 상담합니다.` · 작은 부제 `렌탈 · 인터넷/IPTV · 휴대폰 조건만 물어보셔도 괜찮습니다.` ③ 코웨이 섹션 제목 옆에 공식 `coway` 로고 + 정수기·공기청정기·비데·매트리스·안마의자 모노라인 제품 미니 일러스트 띠(48 viewBox 인라인 SVG · 딥네이비 선 + 골드 포인트 1개씩 · 라벨) · 인터넷·IPTV 통신사 로고 6종(2줄 3개씩) · 휴대폰 통신사 3종+SAMSUNG·Apple 로고 줄 ④ 코웨이 링크에 한 줄 부제 — 프로모션 보기 `B픽 정리본 · 한눈에 보기` · 공식 프로모션 `코웨이 본사 공식 페이지` · 포스터 보기 `이미지 포스터 모음` (+ 렌탈 상담하기 `카카오톡 채널 상담` · 공식 스토어 `B픽 대리점 공식 스토어`) ⑤ 전화상담 버튼 2곳(010-8817-2515 · 010-4952-1064) 아이콘을 `consult` 말풍선 → 새 `phone` 수화기 아이콘(`bpick-icons` 8번째 아이콘 · `assets/card/icon-phone.png`), 카톡 상담 2곳은 `consult` 유지 ⑥ 신뢰 카드 3장 리디자인 — `B픽은 제가 직접 상담합니다` 핵심 배지 3칸(`13년/현장 경력` · `직접/조건 비교` · `추가비용/사전 확인`) + 본문 굵은 강조 · `"복헌수" 네이버에 검색해보세요` 네이버 PC 검색 결과 캡처(`assets/card/naver-search.webp` 720×1036 — 복튜브 인물정보·최근활동·리틀리 결과만 크롭, 모바일 `m.search.naver.com`은 자동검색 차단 403으로 PC `search.naver.com` 사용)와 네이버 초록 `#03C75A` 버튼 `네이버에서 '복헌수' 검색하기 →`(`data-track="네이버 복헌수 검색"` · 새 창) · `B픽 상담 원칙` 01·02·03 번호 체크리스트(연회색 카드) ⑦ 채널 3개(네이버 블로그·인스타그램·티스토리)를 한 줄 3열 균등 그리드(`repeat(3,1fr)`, 320px은 12px·간격 축소)로 — `chip-wide` 제거. `GA4_ID = ''` · `CARD_LOG_ENDPOINT` · 유입 추적 스크립트 2블록 · 기존 링크 href · vCard · 이메일 · `<details>` 2개 · 신고증 문구 그대로, `data-track` 17→18개(네이버 검색 추가). 주소·내부 허브/PIN/9999/?k=/거래처 0건.
- 2026-12-29: **루트 명함 페이지 리틀리 누락 내용 보강 v2 · 스레드 제거 · 고객용 4개 페이지 `← 전체 메뉴` 주소 전환** — ① 대표 훅 문구(`영업사원 말, 그대로 믿으세요? … 조건만 물어보셔도 괜찮습니다.`)를 명함 헤더 빠른 액션 아래 골드 말풍선으로 추가 ② 코웨이 섹션에 한 줄 설명(`정수기 · 공기청정기 · 비데 · 매트리스 · 안마의자 · 생활가전`) + `코웨이 공식 프로모션` 링크(`https://promo.coway.com/?agency_id=…B픽대리점`, `promo` 아이콘, `data-track="코웨이 공식 프로모션"`) 추가, 순서 상담하기 → 프로모션 보기 → 공식 프로모션 → 공식 스토어 → 포스터 보기 → 전화상담 ③ 인터넷·IPTV·휴대폰 섹션에 B픽통신 소개(`온라인 매장으로 휴대폰은 원하시는 곳으로 택배 받아 개통하고, 인터넷은 주문 접수 후 통신사에서 직접 설치합니다.`)와 소제목 `인터넷 · IPTV`(`SK · KT · LG U+ 외 가정용 / 소상공인 / 기업용`) · `휴대폰`(`SK · KT · LG U+ 번호이동 / 기기변경 / 신규가입`) · `상담 · 문의`로 묶기 ④ 신뢰·소개 카드 3장(`B픽은 제가 직접 상담합니다` · `"복헌수" 네이버에 검색해보세요` — 고객님꼐→고객님께 오타 수정 · `B픽 상담 원칙`) 배너 아래 추가 ⑤ 채널에서 **스레드 제거**, 남은 3개(네이버 블로그·인스타그램·티스토리)는 2+1 꽉 찬 그리드(티스토리 전체 폭) ⑥ 푸터 위 접이식 `<details>` 2개(`상담 및 계약 안내` · `신고증` — 통신판매업 2026-충남 천안-0198 호 / 의료기기 2026-4490260-00002 호 / 다쏜다 2026-충남천안-1723호) 추가. 주소·내부 허브/PIN/9999/?k=/거래처 0건, `GA4_ID = ''` · `CARD_LOG_ENDPOINT` · vCard · 유입 추적·data-track 17개 그대로. 고객용 4개 페이지(`internet/` `mobile/` `coway/` `coway-photo/`) `← 전체 메뉴` 링크 `https://litt.ly/bpick` → `https://bpickmall.co.kr/` (litt.ly 0건, 그 외 무변경).
- 2026-12-29: **루트를 복헌수 대표 모바일 명함 + 리틀리형 통합 페이지로 전면 교체**, 기존 허브 리다이렉트는 `hub/index.html` 로 이동(`B픽몰 허브 (내부용)` · canonical·og:url `https://bpickmall.co.kr/hub/` · `noindex` · 리다이렉트 대상 그대로). 루트 구성: 실사 사진 원형(112px)+B픽 원형 로고 배지 · `복헌수` · `코웨이 B픽 대리점 · 다쏜다 B픽통신점 대표` · `렌탈 · 인터넷 · IPTV · 휴대폰 직접 상담` · 빠른 액션 3개(`연락처 저장` → `assets/card/복헌수_B픽.vcf`(주소 없음) · `이메일` · `링크 복사`+토스트) · 코웨이 5링크(카톡 상담·프로모션·포스터·공식 스토어·전화상담 010-8817-2515) · 인터넷·IPTV·휴대폰 4링크(요금·조건·카톡 상담·전화상담 010-4952-1064) · 대표 배너 v2(webp 900px 가로 꽉 차게) · 채널 4개(블로그·인스타·티스토리·스레드) · 푸터 `B픽몰 · 대표 복헌수 · bpick88s@gmail.com`(주소 없음 · 내부 허브/PIN 노출 0). 자산 `assets/card/` 최적화(profile 360 webp · 배지 128 webp · banner 900 webp · 아이콘 badge-128 6종 · favicon 64) · 새 OG `assets/og-card.png`(1200×630) · 유입 추적 스크립트(`GA4_ID` 빈 자리 + Apps Script `B픽몰 유입 로그` v1.0.1 로그) · 검증 로컬 67/67 · 라이브 28/28 PASS.
- 2026-12-29: B픽 아이콘 세트(`deliverables/bpick-icons/` badge 128) 배정 — `customer/` 4장 카드 이름 왼쪽에 `card-ico` 아이콘(인터넷·TV → internet · 휴대폰 → mobile · 코웨이 → coway · 코웨이 포스터 → promo · 34px, 태블릿·PC 36px · 허브 고객용 카드와 같은 크기 · `_build/build_customer_page.py` 원본도 수정해 재생성 · 인터넷 칩 V1.13.5는 라이브 값과 동기화) · 고객용 4개 페이지(`internet/` `mobile/` `coway/` `coway-photo/`) 제목 왼쪽에 badge 128 base64 인라인(인터넷 `.doc-title-ico` 36px · 휴대폰 `.title-ico` 36px · 코웨이/코웨이 포스터 `.title-ico` 40px · `alt="" aria-hidden="true"` · 외부 파일 요청 0). 문구·로직·기준일·리틀리 링크·버전 표기(`정책 기준 2026.12.24` 등) 무변경.
- 2026-12-29: 고객용 4개 페이지 상단 헤더 우측에 리틀리 복귀 링크 `← 전체 메뉴` 추가(인터넷·휴대폰 → https://litt.ly/bpicktel · 코웨이·코웨이 포스터 → https://litt.ly/bpick · 새 창) · 화면의 개발 버전명을 정책 기준일로 교체(휴대폰 `26.12.26VER` → `정책 기준 2026.12.24` · 코웨이 `26.12VER` → `26년 12월 기준` · 코웨이 포스터 `26.12.26VER` → `26.12.26 기준` · 대표 승인 09:12). 계산식·정책·요금·연락처·이미지 무변경. 인터넷 `← 전체 메뉴`는 통신사 선택 화면 topbar에만 두고 견적·셋톱·알뜰폰 하위 화면은 기존 뒤로가기 버튼을 유지(휴대폰 상세 `← 목록` 유지와 같은 규칙).
- 2026-12-29: 휴대폰 고객 페이지 '기계값 0원' 배너 조건 문구에 `공시지원금 기준` 추가 — `지금 0원에 받는 인기 모델 · 공시지원금 기준 · 추가 혜택은 상담 시 안내`(`zeroBannerHtml` `.zero-sub`, 대표 승인 09:39). 0원 기종 모두 공시지원금 조건이라 번호이동 대신 `공시지원금 기준`으로 표기. 다른 문구·로직·CSS·데이터·기준일·고지문 버전 무변경.
- 2026-12-29: 휴대폰 고객 페이지 '기계값 0원' 배너 문단 `.zero-sub`에 `word-break:keep-all` 추가 — 390px 모바일에서 '상담 시 안/내'로 글자 중간에서 줄바꿈되던 것을 단어 단위 줄바꿈으로 수정. CSS 속성 1개(`word-break:keep-all`) 추가만, 문구·로직·데이터·기준일 무변경.
- 2026-12-29: 리틀리 통합 — 휴대폰·인터넷 고객 페이지 상단 헤더 우측 `← 전체 메뉴` 링크 주소를 `https://litt.ly/bpicktel` → `https://litt.ly/bpick`으로 통일(코웨이·코웨이 포스터와 같은 주소 · 대표 지시 10:27 "리틀리 하나로 합치자" · `bpicktel` 잔존 0건). 그 외 문구·로직·CSS·기준일·아이콘·데이터 무변경.
