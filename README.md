# 🏠 아파트 실거래가·전세가율 비교기 (`apt.1yeol.com`)

아파트 매매가와 전세가로 **전세가율(%)** 을 계산하고 **안전·주의·위험 신호등**으로 보여 주는 무료 웹서비스.
동네·단지 검색, 최근 12개월 추이 차트, 단지별 익명 한줄평·전세 위험도 투표, "오늘 많이 본 동네·단지" 보드, 네이버 뉴스·블로그 보조 검색까지 한 화면에 담았습니다.
회원가입·로그인·외부 라이브러리가 없고, 서버 비용은 Cloudflare Pages Functions + D1 무료 한도 안에서 돌아갑니다.

- 라이브: https://apt.1yeol.com
- 저장소: https://github.com/stst12345/apt-price
- 스택: 정적 HTML/CSS/JS + Cloudflare Pages Functions(`/api/*`) + Cloudflare D1(`apt-price-db`)
- 게시자: `ca-pub-3132562341790872` · 전용 광고 슬롯 3개 — 상단 디스플레이 `2898743924` / 중간 인아티클 `3936493420` / 하단 멀티플렉스 `6349711805`

## 데이터 (국토교통부 실거래가 실연동)

| 모드 | 조건 | 화면 표시 |
|---|---|---|
| **국토교통부 실거래가** (기본) | `DATA_GO_KR_API_KEY`(활용승인 완료)로 `RTMSDataSvcAptTradeDev`·`RTMSDataSvcAptRent` 호출 성공 | 초록 배지 "국토교통부 실거래가" + `기준월 2026-12 · 최근 3개월 거래 평균` |
| **샘플(예시) 데이터** (폴백) | API 실패·미설정·해당 단지 거래 없음 | 주황 배지 "샘플(예시) 데이터" + `sale/data.js` 샘플 기준값 |

- **수집·계산**: 최근 6개월(현재 월 포함)의 시군구·계약월별로 매매(`getRTMSDataSvcAptTradeDev`)·전월세(`getRTMSDataSvcAptRent`) 전체 페이지를 받아, 카탈로그 단지명 + 대표 전용면적 ±8% 밴드로 매칭한다. 전세는 `monthlyRent = 0`인 전세 거래만 사용한다.
  - **시세**: 최근 3개월 거래를 건수 가중 평균 → 전세가율·신호등. **추이**: 월별 평균(매매/전세, 없는 달은 null) 6개월.
  - **캐싱**: `price_cache`에 `시군구코드:계약월` 키로 **24시간 TTL**. 캐시 히트 시 RTMS 호출 0.
  - **무료 한도 방어**: `api_usage(day, api, calls)`로 하루 RTMS 호출 상한 `RTMS_DAILY_BUDGET = 700`건(개발계정 1,000건/일 이내). 소진 시 샘플 캐시를 쓰지 않고 다음 날 재시도.
  - **실패 폴백**: 실패는 `live_status`에 기록하고 24시간 쿨다운 뒤 재시도. 그동안 해당 단지는 샘플(예시) 데이터로 표시한다.
- 샘플은 카탈로그(36개 단지 메타)와 폴백 값으로만 남아 있고, 화면·API는 `dataMode: live|sample`으로 항상 어느 쪽인지 명시한다.
- 전세가율 계산기(모의계산)는 입력값을 브라우저에서만 계산합니다.

## 핵심 기능

1. **검색** — 시도/동/단지명·별칭 검색(샘플 36개 단지, 26개 시군구) + 시도 필터 + 빠른 검색 칩
2. **전세가율 계산기(모의계산)** — 매매가·전세가 입력(만원 또는 `31.5억` 형식) → 전세가율 %, 게이지, 신호등, 80% 기준까지 여유
3. **단지 상세** — 매매·전세 기준가, 전세가율·신호등, 최근 12개월 추이 SVG 차트 + 월별 표, 최근 매매/전세 거래 표(샘플)
4. **익명 한줄평** — 닉네임(선택)·본문 2~200자·삭제용 4자리 비밀번호(해시 저장), 도배·링크·욕설 필터, 삭제
5. **전세 위험도 투표** — 안전/주의/위험, 브라우저당 1표(변경 가능), 집계 표시
6. **오늘 많이 본 동네·단지** — 한국 시간 날짜별 단지 조회 집계(D1), 오늘 기록이 없으면 최근 7일 인기
7. **뉴스·블로그 보조** — 네이버 검색 API 뉴스·블로그(서버 프록시 + 24시간 캐시), 미설정·장애 시 조용한 폴백
8. **관련 계산기 연결** — `cheongyak.1yeol.com`(청약 진단기) · `rent.1yeol.com`(전월세 계산기)
9. **SEO** — 홈·단지 36개 정적 페이지(제목·설명·canonical·JSON-LD), `sitemap.xml`(38 URL), `robots.txt`, `ads.txt`, `og-image.png`, `privacy.html`, `404.html`

## API (`/api/*`)

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | `{ok, db, runtime}` |
| GET | `/api/config` | 데이터 모드, 슬롯, 위험 기준, RTMS·Naver 설정 여부 |
| GET | `/api/complexes?q=&sido=` | 샘플 단지 검색 |
| GET | `/api/complex/{id}` | 단지 상세(최근 6개월 실거래 합산 + `price_cache` 24h 캐시 hit·월별 상세 + 투표 집계) |
| GET | `/api/popular` | 오늘/최근 7일 인기 단지·동네 |
| GET | `/api/reviews?complex_id=` | 한줄평 목록 + 투표 집계 |
| POST | `/api/reviews` | 한줄평 등록 (`complex_id, body, nickname?, password, website` 허니팟) |
| POST | `/api/reviews/delete` | 비밀번호 확인 후 삭제 |
| POST | `/api/vote` | 투표 (`complex_id, choice, voter?`) |
| POST | `/api/view` | 단지 조회 기록 (세션당 1회) |
| GET | `/api/news?q=` | 네이버 뉴스·블로그 보조 검색 (24h 캐시) |
| GET | `/api/stats` | 단지·한줄평·투표·오늘 조회 합계 |

속도 제한(IP는 SHA-256 16자 해시만): 한줄평 5건/시간 · 투표 30건/시간 · 조회 240건/시간 · 뉴스 60건/시간.

## D1 테이블 (`apt-price-db`)

- `price_cache(cache_key, sigungu_code, deal_ym, source, payload_json, fetched_at, expires_at)` — 시군구·계약월별 **24시간 캐싱** (`rtms` 실거래 / `sample` 폴백)
- `api_usage(day, api, calls)` — RTMS 일일 호출 수 (하루 700건 상한)
- `live_status(id, last_attempt_at, last_ok_at, last_error, live_active)` — RTMS 연결 상태
- `views_daily(day, complex_id, name, dong, sigungu, views)` — 오늘 많이 본 동네·단지
- `reviews(id, complex_id, nickname, body, pw_hash, created_at, is_hidden)`
- `votes(complex_id, choice, voter_key, day, created_at)` — PK(complex_id, voter_key)
- `naver_cache(cache_key, query, payload_json, fetched_at, expires_at)`
- `rate_events(id, client_key, scope, created_at)`

## 구조

```
data/site_data.json          # 사이트 설정·애드센스 슬롯·위험 기준·FAQ
data/sample_complexes.json   # 샘플 단지 36개 (매매/전세 기준가·12개월 추이·거래 3+3)
tools/gen_sample_data.py     # 샘플 데이터 결정적 생성기
tools/build_static.py        # public/* · functions/_lib/sample-data.js 빌드
tools/index.template.html · complex.template.html · privacy.template.html
tools/make_og.py             # og-image.png (1200×630)
public/                      # Cloudflare Pages 출력 (index.html, c/*.html, app.js, data.js, style.css …)
functions/api/[[path]].js    # Pages Functions API
functions/_lib/sample-data.js# 빌드 산출 샘플 데이터 모듈 (직접 수정 금지)
local_server.py              # 로컬 SQLite D1 에뮬레이션 + 같은 API 계약
schema.sql · wrangler.toml
tests/                       # test_core · test_functions_js · test_api · test_ui
```

## 로컬 실행·테스트

```bash
python3 tools/gen_sample_data.py && python3 tools/build_static.py && python3 tools/make_og.py
python3 tests/test_core.py
python3 tests/test_functions_js.py
python3 tests/test_api.py
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
python3 local_server.py --port 8793 --fresh
```

## 비밀값 (Cloudflare Pages production secrets)

`DATA_GO_KR_API_KEY` · `NAVER_CLIENT_ID` · `NAVER_CLIENT_SECRET` — 저장소·클라이언트 코드에 없음(테스트로 검증).

## 상태 (2026-12-21)

- Cloudflare Pages `apt-price` (Git 연결 `stst12345/apt-price`, 프로덕션 `main`, 빌드 명령 없음, 출력 `public`) · https://apt.1yeol.com
- D1 `apt-price-db` = `85fbca21-8e64-4d1b-a50b-e957282b6a40` · production secrets `DATA_GO_KR_API_KEY` · `NAVER_CLIENT_ID` · `NAVER_CLIENT_SECRET`
- 커스텀 도메인 `apt.1yeol.com` (CNAME `apt` → `apt-price.pages.dev`, 프록시 켜짐)
