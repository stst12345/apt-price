# 🏠 아파트 실거래가·전세가율 비교기 (`apt.1yeol.com`)

아파트 매매가와 전세가로 **전세가율(%)** 을 계산하고 **안전·주의·위험 신호등**으로 보여 주는 무료 웹서비스.
동네·단지 검색, 최근 12개월 추이 차트, 단지별 익명 한줄평·전세 위험도 투표, "오늘 많이 본 동네·단지" 보드, 네이버 뉴스·블로그 보조 검색까지 한 화면에 담았습니다.
회원가입·로그인·외부 라이브러리가 없고, 서버 비용은 Cloudflare Pages Functions + D1 무료 한도 안에서 돌아갑니다.

- 라이브: https://apt.1yeol.com
- 저장소: https://github.com/stst12345/apt-price
- 스택: 정적 HTML/CSS/JS + Cloudflare Pages Functions(`/api/*`) + Cloudflare D1(`apt-price-db`)
- 게시자: `ca-pub-3132562341790872` · 전용 광고 슬롯 3개 — 상단 디스플레이 `2898743924` / 중간 인아티클 `3936493420` / 하단 멀티플렉스 `6349711805`

## ⚠️ 데이터 모드 (중요)

| 모드 | 조건 | 화면 표시 |
|---|---|---|
| **샘플(예시) 데이터** (현재) | 국토교통부 실거래가 API 활용승인 전 | 주황 배지 "샘플(예시) 데이터" + 모든 금액 옆 `샘플` 태그 + 상세 안내 문구 |
| **국토교통부 실거래가** (승인 후 자동 전환) | `DATA_GO_KR_API_KEY`가 `RTMSDataSvcAptTradeDev`·`RTMSDataSvcAptRent`에 승인되면 자동 | 초록 배지 + 시군구·계약월별 24시간 캐시 실거래 |

- 지금은 `DATA_GO_KR_API_KEY`(공공데이터포털 인증키)가 국세청 사업자 API에는 등록돼 있지만 **국토교통부 아파트 실거래가 API에는 활용신청이 안 돼 있어** `SERVICE_KEY_IS_NOT_REGISTERED_ERROR(코드 30)`가 돌아옵니다.
  → data.go.kr 로그인 후 「국토교통부_아파트 매매 실거래가 상세 자료」·「국토교통부_아파트 전월세 실거래가 자료」에 활용신청(자동승인)하면 같은 키로 라이브 전환됩니다.
- 승인 전까지 화면의 시세·거래 내역은 **샘플(예시)** 이며 실제 거래가가 아닙니다. 전세가율 계산기(모의계산)는 입력값을 브라우저에서만 계산합니다.
- 앱은 실거래 경로(요청·파싱·매칭·D1 24시간 캐시·실패 시 샘플 폴백)를 미리 구현해 두었고, 실패 결과는 `live_status`에 기록한 뒤 24시간 동안 재시도하지 않습니다.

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
| GET | `/api/complex/{id}` | 단지 상세(+ `price_cache` 24h 캐시 hit 여부, 투표 집계) |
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

- `price_cache(cache_key, sigungu_code, deal_ym, source, payload_json, fetched_at, expires_at)` — 시군구·계약월별 **24시간 캐싱**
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

- Cloudflare Pages `apt-price` (Git 연결 `stst12345/apt-price`, 프로덕션 `main`, 빌드 명령 없음, 출력 `public`)
- D1 `apt-price-db` = `85fbca21-8e64-4d1b-a50b-e957282b6a40` · production secrets `DATA_GO_KR_API_KEY` · `NAVER_CLIENT_ID` · `NAVER_CLIENT_SECRET`
- 커스텀 도메인 `apt.1yeol.com` (CNAME `apt` → `apt-price.pages.dev`, 프록시 켜짐)
