-- 🏠 아파트 실거래·전세가율 비교기 (apt.1yeol.com) — Cloudflare D1 schema (apt-price-db)
-- 개인정보 없음: IP는 해시만, 한줄평은 닉네임·내용·비밀번호 해시만 저장한다.

-- 시군구·계약월별 24시간 시세 캐시 (source: 'rtms' 실거래 | 'sample' 샘플)
CREATE TABLE IF NOT EXISTS price_cache (
  cache_key TEXT PRIMARY KEY,
  sigungu_code TEXT NOT NULL,
  deal_ym TEXT NOT NULL,
  source TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_price_cache_sigungu_ym ON price_cache(sigungu_code, deal_ym);

-- 국토교통부 실거래가 API 연결 상태 (승인·활성 여부, 마지막 오류) — 단일 행
CREATE TABLE IF NOT EXISTS live_status (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  last_attempt_at TEXT,
  last_ok_at TEXT,
  last_error TEXT,
  live_active INTEGER NOT NULL DEFAULT 0
);

-- 오늘 많이 본 동네·단지: 한국 시간 날짜별 단지 조회 수 집계
CREATE TABLE IF NOT EXISTS views_daily (
  day TEXT NOT NULL,
  complex_id TEXT NOT NULL,
  name TEXT NOT NULL,
  dong TEXT NOT NULL,
  sigungu TEXT NOT NULL,
  views INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, complex_id)
);
CREATE INDEX IF NOT EXISTS idx_views_daily_day ON views_daily(day);

-- 단지별 익명 한줄평 (비밀번호는 원문 없이 SHA-256 해시만)
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  complex_id TEXT NOT NULL,
  nickname TEXT NOT NULL,
  body TEXT NOT NULL,
  pw_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  is_hidden INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reviews_complex ON reviews(complex_id, id);

-- 단지별 전세 위험도 투표 (safe | caution | danger) — 방문자별 1표(바꿀 수 있음)
CREATE TABLE IF NOT EXISTS votes (
  complex_id TEXT NOT NULL,
  choice TEXT NOT NULL,
  voter_key TEXT NOT NULL,
  day TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (complex_id, voter_key)
);
CREATE INDEX IF NOT EXISTS idx_votes_complex ON votes(complex_id, choice);

-- 네이버 뉴스·블로그 검색 24시간 캐시
CREATE TABLE IF NOT EXISTS naver_cache (
  cache_key TEXT PRIMARY KEY,
  query TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

-- 속도 제한 이벤트 (IP 해시 + scope) — 24시간 지난 행은 제출 시 정리
CREATE TABLE IF NOT EXISTS rate_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_key TEXT NOT NULL,
  scope TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate_events_key ON rate_events(client_key, scope, created_at);

-- 국토교통부 API 일일 호출 수 (무료 한도 방어: 하루 RTMS_DAILY_BUDGET건 상한)
CREATE TABLE IF NOT EXISTS api_usage (
  day TEXT NOT NULL,
  api TEXT NOT NULL,
  calls INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, api)
);
