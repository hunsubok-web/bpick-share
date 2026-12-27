# bpick-share — B픽 고객 안내 페이지 (카톡 공유 미리보기)

B픽(다쏜다 B픽통신점 · 코웨이 B픽 대리점)의 고객용 안내 페이지를 카카오톡으로 공유했을 때
**제목 · 설명 · 썸네일(OG)** 이 깔끔하게 보이도록 만든 GitHub Pages 정적 페이지입니다.

페이지별 브랜드 문구(썸네일 하단 · `og:site_name` · `<title>` 접미사):
- `mobile/` · `internet/` — `다쏜다 B픽통신점`
- `coway/` · `coway-photo/` — `코웨이 B픽 대리점`
- `/`(허브) — `B픽 PLATFORM`

- 사이트 주소: https://hunsubok-web.github.io/bpick-share/
- 구글 Apps Script 웹앱(`/exec`)은 문서+iframe 구조라 `og:*` 메타 태그를 읽을 수 없어,
  이 정적 페이지가 미리보기를 맡고 브라우저로 열리면 원래 `/exec` 주소로 바로 넘깁니다.
- 페이지를 여는 즉시 `location.replace` 로 이동하며, 주소에 붙은 쿼리스트링을 그대로
  이어 붙입니다. 예: `/bpick-share/mobile/?p=P302` → `…/exec?p=P302` (모델 상세 딥링크 유지)

## 페이지 목록

| 경로 | 카톡 미리보기 제목 | 이동 대상 (Apps Script `/exec`) |
|---|---|---|
| `/` | B픽 PLATFORM 허브 | B픽 PLATFORM 허브 |
| `/mobile/` | 오늘의 휴대폰 가격 · 다쏜다 B픽통신점 | 휴대폰 고객 판매페이지 |
| `/internet/` | 인터넷·TV 견적 계산기 · 다쏜다 B픽통신점 | 인터넷·TV 고객 견적 페이지 |
| `/coway/` | 코웨이 12월 프로모션 · 코웨이 B픽 대리점 | 코웨이 12월 프로모션 포털 |
| `/coway-photo/` | 코웨이 12월 프로모션 포스터 · 코웨이 B픽 대리점 | 코웨이 12월 프로모션 사진 페이지 |

### 랜딩페이지 (`landing/`, 2026-12-28 추가 · 26.12.28VER 시안)

리다이렉트가 아니라 그 자체로 열리는 고객용 랜딩 시안 4종입니다(사진·로고 data URI 내장 · 단독 HTML).

| 경로 | 내용 |
|---|---|
| `/landing/coway/` | 코웨이 렌탈 랜딩 — 정수기·얼음정수기·공기청정기·비데·매트리스 |
| `/landing/mobile/` | 휴대폰 상담 랜딩 — 기계값 0원 +@ 11건 · 통신사 필터 · 기종 12종 |
| `/landing/internet/` | 인터넷·TV 상담 랜딩 — 통신사 9곳 · 가정용·알뜰·소호 |
| `/landing/integrated/` | B픽 통합 상담 랜딩 — 코웨이·인터넷·TV·휴대폰 탭 전환 · 카카오톡 채널 2개(코웨이 `_rxaiYn` / 인터넷·TV·휴대폰 `_TxfqQn`) |

## 구조

```
index.html              루트(허브 리다이렉트)
mobile/index.html       휴대폰 고객 판매페이지 리다이렉트 (+ ?p= 딥링크 유지)
internet/index.html     인터넷·TV 고객 견적 페이지 리다이렉트
coway/index.html        코웨이 12월 프로모션 포털 리다이렉트
coway-photo/index.html  코웨이 12월 프로모션 사진 페이지 리다이렉트
assets/og-*.png         1200×630 OG 썸네일 5장
landing/*/index.html    고객용 랜딩 4종 (coway · mobile · internet · integrated)
.nojekyll               GitHub Pages 정적 서빙
```

## 메타 태그

각 페이지 `<head>` 에 `og:type`, `og:locale`, `og:site_name`, `og:title`,
`og:description`, `og:url`, `og:image`(1200×630 절대 URL), `og:image:width/height`,
`twitter:card=summary_large_image` 를 넣습니다. 리다이렉트는 JavaScript 로만 하고
`meta http-equiv="refresh"` 는 쓰지 않습니다(쿼리스트링이 사라지고, 일부 스크래퍼가 따라가기 때문).
JavaScript 가 꺼진 환경에서는 본문의 **바로 열기** 버튼으로 이동합니다.

## 수정할 때

1. 프로젝트 폴더에서 `_build/build_site.py` 의 `PAGES`(제목·설명·이동 대상) 또는
   `_build/make_og.py` 의 `PAGES`(썸네일 문구·그림)를 고칩니다. (`_build/` 는 로컬 작업용, 저장소에 올리지 않음)
2. `python3 _build/build_site.py && python3 _build/make_og.py` 실행
3. `main` 브랜치에 커밋·푸시 → 1~2분 뒤 https://hunsubok-web.github.io/bpick-share/ 반영
4. 카카오톡은 미리보기를 한동안 캐시합니다. 문구·이미지를 바꿨는데 예전 모습이 보이면
   새 주소로 공유하거나 Kakao Developers 의 OG 캐시 초기화 도구(https://developers.kakao.com/tool/clear/og)로 비웁니다.
