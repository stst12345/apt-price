// 🏠 아파트 실거래·전세가율 비교기 (apt.1yeol.com) — Cloudflare Pages Functions API (D1)
// 라우트: /api/*  (functions/api/[[path]].js)
// 데이터 원칙:
//  · 국토교통부 실거래가 API(DATA_GO_KR_API_KEY)가 승인·활성화되면 시군구·계약월별로 24시간 캐싱해 실거래를 제공하고,
//    승인 전(또는 장애 시)에는 "샘플(예시) 데이터"로 자동 폴백한다(모드 표시는 응답의 dataMode).
//  · IP 원문은 저장하지 않고 SHA-256 앞 16자 해시만 속도 제한·중복 투표 방지에 단기 사용한다.

import { SAMPLE_COMPLEXES, SAMPLE_AS_OF, SAMPLE_DISCLAIMER } from '../_lib/sample-data.js';

export const SITE_URL = 'https://apt.1yeol.com';
export const ADSENSE_CLIENT = 'ca-pub-3132562341790872';
export const ADSENSE_ENABLED = true;
export const ADSENSE_SLOTS = { top: '2898743924', mid: '3936493420', bottom: '6349711805' };

export const RISK = { safeMax: 60, dangerMin: 80 };
export const RISK_LABELS = { safe: '안전', caution: '주의', danger: '위험' };
export const CHOICES = ['safe', 'caution', 'danger'];
export const CACHE_TTL_SEC = 24 * 3600;
export const LIVE_TREND_MONTHS = 6;
export const RTMS_DAILY_BUDGET = 700;
export const RTMS_PAGE_ROWS = 1000;
export const RTMS_MAX_PAGES = 4;
export const RECENT_MONTHS_FOR_AVG = 3;
export const LIMITS = {
  review: { windowSec: 3600, max: 5 },
  vote: { windowSec: 3600, max: 30 },
  view: { windowSec: 3600, max: 240 },
  news: { windowSec: 3600, max: 60 },
};
export const REVIEW_MIN = 2;
export const REVIEW_MAX = 200;
export const NICK_MAX = 12;
export const NEWS_DISPLAY = 4;
export const BAD_WORDS = [
  '시발', '씨발', '병신', '개새끼', '꺼져', '좆', '미친년', '미친놈', 'ㅅㅂ', 'ㅂㅅ',
  'fuck', 'shit', 'bitch', '카지노', '바카라', '토토사이트', '도박사이트', '불법대출', '성인광고', '비아그라',
];
export const BAD_PATTERNS = [
  /https?:\/\//i,
  /www\./i,
  /t\.me\//i,
  /open\.kakao\.com/i,
  /(카톡|카카오톡|텔레그램|오픈채팅)\s*(문의|주소|아이디|방)/i,
];
export const VOTER_RE = /^[a-z0-9-]{8,64}$/i;
export const PASSWORD_RE = /^\d{4}$/;
const LIVE_NOTICE = '국토교통부 아파트 매매·전월세 실거래가 API에서 최근 계약을 불러와 시군구·계약월별 24시간 캐싱한 값입니다. 시세는 최근 3개월 거래 평균입니다.';

const RTMS_TRADE_URL = 'https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev';
const RTMS_RENT_URL = 'https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent';
const NAVER_NEWS_URL = 'https://openapi.naver.com/v1/search/news.json';
const NAVER_BLOG_URL = 'https://openapi.naver.com/v1/search/blog.json';

const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
};

const COMPLEX_BY_ID = new Map(SAMPLE_COMPLEXES.map((c) => [c.id, c]));

// ───────────────────────────── 공통 헬퍼 ─────────────────────────────

export function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

export function jsonError(status, code, message, extra = {}) {
  return json({ ok: false, error: code, message, ...extra }, status);
}

function utcIso(ms) {
  return new Date(ms).toISOString();
}

export function kstDayKey(ms) {
  return new Date(ms + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

export function round1(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  return Math.round(n * 10) / 10;
}

export function calcRatio(sale, jeonse) {
  const s = Number(sale);
  const j = Number(jeonse);
  if (!Number.isFinite(s) || !Number.isFinite(j) || s <= 0 || j < 0) return null;
  return round1((j / s) * 100);
}

export function riskOf(ratio) {
  if (ratio === null || ratio === undefined || !Number.isFinite(Number(ratio))) return null;
  const r = Number(ratio);
  if (r <= RISK.safeMax) return 'safe';
  if (r >= RISK.dangerMin) return 'danger';
  return 'caution';
}

export function pctChange(cur, prev) {
  const c = Number(cur);
  const p = Number(prev);
  if (!Number.isFinite(c) || !Number.isFinite(p) || p <= 0) return 0;
  return round1((c / p - 1) * 100);
}

export async function sha256Hex(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(String(text)));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, '0')).join('');
}

export function clientKeyFromIp(ip) {
  // crypto.subtle은 비동기라 외부에서 sha256Hex('apt-price:' + ip)로 계산한다.
  return 'apt-price:' + (ip || 'unknown');
}

export function normalizeName(s) {
  return String(s === undefined || s === null ? '' : s).replace(/\s+/g, '').toLowerCase();
}

export function cleanText(value, maxLen) {
  let s = String(value === undefined || value === null ? '' : value);
  s = s.replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim();
  if (maxLen && s.length > maxLen) s = s.slice(0, maxLen);
  return s;
}

export function textIsBanned(text) {
  const s = String(text || '').toLowerCase();
  for (const w of BAD_WORDS) if (s.includes(w.toLowerCase())) return true;
  for (const p of BAD_PATTERNS) if (p.test(s)) return true;
  return false;
}

export function validateReview(body) {
  if (!body || typeof body !== 'object') return { ok: false, error: 'invalid_payload' };
  if (typeof body.website === 'string' && body.website.trim() !== '') return { ok: false, error: 'spam' };
  const complexId = String(body.complex_id || '');
  if (!COMPLEX_BY_ID.has(complexId)) return { ok: false, error: 'unknown_complex' };
  const text = cleanText(body.body, 500);
  if (text.length < REVIEW_MIN || text.length > REVIEW_MAX) return { ok: false, error: 'body_length' };
  if (textIsBanned(text)) return { ok: false, error: 'bad_word' };
  const nick = cleanText(body.nickname, 100);
  if (nick.length > NICK_MAX) return { ok: false, error: 'nickname_length' };
  const password = String(body.password === undefined || body.password === null ? '' : body.password).trim();
  if (!PASSWORD_RE.test(password)) return { ok: false, error: 'password_format' };
  return { ok: true, value: { complexId, body: text, nickname: nick || '익명', password } };
}

export function normalizeChoice(value) {
  const s = String(value || '').trim().toLowerCase();
  return CHOICES.includes(s) ? s : null;
}

export function validVoter(voter) {
  return typeof voter === 'string' && VOTER_RE.test(voter) ? voter : '';
}

export function decodeEntities(s) {
  return String(s === undefined || s === null ? '' : s)
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&apos;/g, "'")
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&');
}

export function cleanSearchText(s, maxLen) {
  let t = decodeEntities(String(s === undefined || s === null ? '' : s).replace(/<[^>]*>/g, ''));
  t = t.replace(/\s+/g, ' ').trim();
  if (maxLen && t.length > maxLen) t = t.slice(0, maxLen - 1).trimEnd() + '…';
  return t;
}

function formatPubDate(pubDate) {
  const d = new Date(pubDate);
  if (Number.isNaN(d.getTime())) return '';
  return d.toISOString().slice(0, 10);
}

function formatPostDate(postdate) {
  const s = String(postdate || '');
  if (/^\d{8}$/.test(s)) return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
  return '';
}

// ───────────────────────────── 샘플 데이터 계산 ─────────────────────────────

export function buildSampleEntry(c) {
  const ratio = calcRatio(c.sale, c.jeonse);
  const trend = Array.isArray(c.trend) ? c.trend : [];
  const saleChange = trend.length >= 2 ? pctChange(trend[trend.length - 1].sale, trend[0].sale) : 0;
  const jeonseChange = trend.length >= 2 ? pctChange(trend[trend.length - 1].jeonse, trend[0].jeonse) : 0;
  return {
    dataMode: 'sample',
    price: {
      sale: c.sale,
      jeonse: c.jeonse,
      ratio,
      risk: riskOf(ratio),
      riskLabel: RISK_LABELS[riskOf(ratio)] || '',
      saleChange12m: saleChange,
      jeonseChange12m: jeonseChange,
      asOf: SAMPLE_AS_OF,
    },
    trend,
    deals: c.deals || { sale: [], jeonse: [] },
  };
}

export function buildSampleMap(sigunguCode) {
  const map = {};
  for (const c of SAMPLE_COMPLEXES) {
    if (c.sigungu_code === sigunguCode) map[c.id] = buildSampleEntry(c);
  }
  return map;
}

function complexSummary(c) {
  const ratio = calcRatio(c.sale, c.jeonse);
  return {
    id: c.id, name: c.name, sido: c.sido, sigungu: c.sigungu, dong: c.dong,
    location: c.location, built: c.built, households: c.households, area: c.area,
    sale: c.sale, jeonse: c.jeonse, ratio, risk: riskOf(ratio),
  };
}

export function filterSampleComplexes(q, sido) {
  const rawTokens = String(q || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
  return SAMPLE_COMPLEXES.filter((c) => {
    if (sido && sido !== '전체' && c.sido !== sido) return false;
    if (!rawTokens.length) return true;
    const hay = normalizeName([c.name, c.dong, c.sigungu, c.sido, c.location, (c.aliases || []).join(' ')].join(' '));
    return rawTokens.every((t) => hay.includes(normalizeName(t)));
  });
}

// ───────────────────────────── RTMS 실거래 (승인 후 활성) ─────────────────────────────

function parseAmount(v) {
  const s = String(v === undefined || v === null ? '' : v).replace(/[^0-9]/g, '');
  if (!s) return null;
  const n = Number(s);
  return Number.isFinite(n) && n > 0 ? n : null;
}

export const RTMS_OK_CODES = ['000', '0000', '00'];

export function parseRtmsPayload(data) {
  if (data && data.OpenAPI_ServiceResponse) {
    const h = data.OpenAPI_ServiceResponse.cmmMsgHeader || {};
    const code = h.returnReasonCode ? ` (${h.returnReasonCode})` : '';
    return { ok: false, error: (h.returnAuthMsg || h.errMsg || 'openapi_error') + code };
  }
  const resp = data && data.response;
  const code = resp && resp.header ? String(resp.header.resultCode) : '';
  if (!resp || !resp.header || !RTMS_OK_CODES.includes(code)) {
    return { ok: false, error: (resp && resp.header && resp.header.resultMsg) || 'rtms_error' };
  }
  const body = resp.body || {};
  const items = body.items ? body.items.item : null;
  const list = Array.isArray(items) ? items : (items ? [items] : []);
  const totalCount = Number(body.totalCount);
  return { ok: true, items: list, totalCount: Number.isFinite(totalCount) ? totalCount : list.length };
}

export function rtmsDealYmd(ym) {
  // RTMS DEAL_YMD는 'YYYYMM' 6자리 (하이픈 없음)
  return String(ym === undefined || ym === null ? '' : ym).replace(/[^0-9]/g, '').slice(0, 6);
}

async function fetchRtmsPage(env, baseUrl, code, ym, pageNo) {
  const params = new URLSearchParams({
    serviceKey: env.DATA_GO_KR_API_KEY || '',
    pageNo: String(pageNo), numOfRows: String(RTMS_PAGE_ROWS), LAWD_CD: code,
    DEAL_YMD: rtmsDealYmd(ym), _type: 'json',
  });
  try {
    const res = await fetch(`${baseUrl}?${params.toString()}`, { headers: { Accept: 'application/json' } });
    const text = await res.text();
    let data;
    try { data = JSON.parse(text); } catch (e) { return { ok: false, error: 'invalid_json', calls: 1 }; }
    const parsed = parseRtmsPayload(data);
    parsed.calls = 1;
    return parsed;
  } catch (e) {
    return { ok: false, error: 'fetch_failed', calls: 1 };
  }
}

/** 한 시군구·계약월의 전체 페이지를 가져온다 (numOfRows 1000, 최대 RTMS_MAX_PAGES 페이지). */
export async function fetchRtmsAll(env, baseUrl, code, ym) {
  const first = await fetchRtmsPage(env, baseUrl, code, ym, 1);
  if (!first.ok) return { ok: false, error: first.error, items: [], calls: first.calls || 1 };
  let items = first.items.slice();
  let calls = first.calls || 1;
  const pages = Math.min(RTMS_MAX_PAGES, Math.ceil((first.totalCount || items.length) / RTMS_PAGE_ROWS));
  for (let p = 2; p <= pages; p++) {
    const r = await fetchRtmsPage(env, baseUrl, code, ym, p);
    calls += r.calls || 1;
    if (!r.ok) break;
    items = items.concat(r.items);
  }
  return { ok: true, items, calls, totalCount: first.totalCount };
}

function nameMatches(aptName, complexName) {
  const a = normalizeName(aptName);
  const b = normalizeName(complexName);
  if (!a || !b) return false;
  return a.includes(b) || (a.length >= 3 && b.includes(a));
}

/** 실거래/전월세 응답으로 시군구·계약월 단위 맵을 만든다 (카탈로그 단지명 + 대표 전용면적 ±8% 밴드 매칭). */
export function buildLiveMap(sigunguCode, tradeItems, rentItems, ym) {
  const map = {};
  const pad2 = (v, fallback) => String(v === undefined || v === null || v === '' ? fallback : v).padStart(2, '0');
  for (const c of SAMPLE_COMPLEXES) {
    if (c.sigungu_code !== sigunguCode) continue;
    const band = Math.max(3, c.area * 0.08);
    const inBand = (it) => {
      const a = Number(it.excluUseAr);
      return Number.isFinite(a) && Math.abs(a - c.area) <= band;
    };
    const trades = (tradeItems || []).filter((it) => nameMatches(it.aptNm, c.name) && inBand(it));
    const rentsAll = (rentItems || []).filter((it) => nameMatches(it.aptNm, c.name) && inBand(it));
    const jeonse = rentsAll.filter((it) => {
      const mr = parseAmount(it.monthlyRent);
      return mr === null || mr === 0;
    });
    const salePrices = trades.map((it) => parseAmount(it.dealAmount)).filter((v) => v !== null);
    const jeonsePrices = jeonse.map((it) => parseAmount(it.deposit)).filter((v) => v !== null);
    if (!salePrices.length && !jeonsePrices.length) continue;
    const avg = (arr) => Math.round(arr.reduce((a, b) => a + b, 0) / arr.length);
    const mkDeals = (arr, kind) => arr.map((it) => ({
      date: `${it.dealYear || ym.slice(0, 4)}-${pad2(it.dealMonth, ym.slice(5, 7))}-${pad2(it.dealDay, '01')}`,
      price: parseAmount(kind === 'sale' ? it.dealAmount : it.deposit) || 0,
      area: Math.round((Number(it.excluUseAr) || c.area) * 100) / 100,
      floor: Number(it.floor) || 0,
      kind,
    })).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 8);
    map[c.id] = {
      sale: salePrices.length ? avg(salePrices) : null,
      jeonse: jeonsePrices.length ? avg(jeonsePrices) : null,
      saleCount: salePrices.length,
      jeonseCount: jeonsePrices.length,
      deals: { sale: mkDeals(trades, 'sale'), jeonse: mkDeals(jeonse, 'jeonse') },
    };
  }
  return map;
}

// ── 계약월 목록·동시 실행 풀 ──

export function kstYm(ms) {
  return kstDayKey(ms).slice(0, 7);
}

export function lastMonths(endYm, n) {
  const parts = String(endYm).split('-').map(Number);
  let y = parts[0];
  let m = parts[1];
  const out = [];
  for (let i = 0; i < n; i++) {
    out.unshift(`${y}-${String(m).padStart(2, '0')}`);
    m -= 1;
    if (m === 0) { m = 12; y -= 1; }
  }
  return out;
}

export async function mapPool(items, fn, concurrency = 3) {
  const out = new Array(items.length);
  let idx = 0;
  const size = Math.max(1, Math.min(concurrency, items.length));
  const workers = [];
  for (let w = 0; w < size; w++) {
    workers.push((async () => {
      for (;;) {
        const i = idx++;
        if (i >= items.length) return;
        out[i] = await fn(items[i], i);
      }
    })());
  }
  await Promise.all(workers);
  return out;
}

// ── 일일 API 호출 예산 (무료 한도 방어) ──

async function getApiCalls(env, day) {
  try {
    const row = await env.DB.prepare('SELECT calls FROM api_usage WHERE day = ? AND api = ?').bind(day, 'rtms').first();
    return row ? Number(row.calls) || 0 : 0;
  } catch (e) { return 0; }
}

async function addApiCalls(env, day, n) {
  if (!n) return;
  try {
    await env.DB.prepare(
      `INSERT INTO api_usage (day, api, calls) VALUES (?, 'rtms', ?)
       ON CONFLICT(day, api) DO UPDATE SET calls = calls + excluded.calls`
    ).bind(day, n).run();
  } catch (e) { /* 예산 기록 실패 무시 */ }
}

async function readLiveStatus(env) {
  try {
    const row = await env.DB.prepare('SELECT last_attempt_at, last_ok_at, last_error, live_active FROM live_status WHERE id = 1').first();
    return row || { live_active: 0, last_error: null, last_attempt_at: null, last_ok_at: null };
  } catch (e) {
    return { live_active: 0, last_error: null, last_attempt_at: null, last_ok_at: null };
  }
}

async function writeLiveStatus(env, ok, error, nowMs) {
  try {
    const iso = utcIso(nowMs);
    await env.DB.prepare(
      `INSERT INTO live_status (id, last_attempt_at, last_ok_at, last_error, live_active) VALUES (1, ?, ?, ?, ?)
       ON CONFLICT(id) DO UPDATE SET last_attempt_at = excluded.last_attempt_at,
         last_ok_at = CASE WHEN excluded.live_active = 1 THEN excluded.last_attempt_at ELSE live_status.last_ok_at END,
         last_error = excluded.last_error, live_active = excluded.live_active`
    ).bind(iso, ok ? iso : null, error ? String(error).slice(0, 200) : null, ok ? 1 : 0).run();
  } catch (e) { /* 상태 기록 실패는 무시 */ }
}

/**
 * 시군구·계약월별 24시간 캐시 조회.
 * 캐시가 신선하면 그대로, 없으면 (a) RTMS 실거래 시도 → (b) 실패/미설정/일일 예산 초과 시 샘플 맵 폴백.
 * 반환: { source:'rtms'|'sample'|'budget', map, hit, fetchedAt, expiresAt }
 */
export async function getPriceMap(env, sigunguCode, ym, nowMs) {
  const key = `${sigunguCode}:${ym}`;
  let row = null;
  try {
    row = await env.DB.prepare(
      'SELECT source, payload_json, fetched_at, expires_at FROM price_cache WHERE cache_key = ?'
    ).bind(key).first();
  } catch (e) { row = null; }

  if (row && row.expires_at && Date.parse(row.expires_at) > nowMs) {
    try {
      return { source: row.source, map: JSON.parse(row.payload_json), hit: true, fetchedAt: row.fetched_at, expiresAt: row.expires_at };
    } catch (e) { /* 손상된 캐시는 다시 만든다 */ }
  }

  // 실거래 시도 (키가 있고, 승인 활성 상태이거나 첫 시도/24시간 쿨다운 경과 시)
  if (env.DATA_GO_KR_API_KEY) {
    const st = await readLiveStatus(env);
    const lastAttempt = st.last_attempt_at ? Date.parse(st.last_attempt_at) : 0;
    const cooldownPassed = !lastAttempt || (nowMs - lastAttempt >= CACHE_TTL_SEC * 1000);
    const liveOn = Number(st.live_active) === 1;
    if (liveOn || cooldownPassed) {
      const day = kstDayKey(nowMs);
      const used = await getApiCalls(env, day);
      if (used < RTMS_DAILY_BUDGET) {
        const trade = await fetchRtmsAll(env, RTMS_TRADE_URL, sigunguCode, ym);
        let calls = trade.calls || 1;
        if (trade.ok) {
          const rent = await fetchRtmsAll(env, RTMS_RENT_URL, sigunguCode, ym);
          calls += rent.calls || 1;
          await addApiCalls(env, day, calls);
          if (rent.ok) {
            const map = buildLiveMap(sigunguCode, trade.items, rent.items, ym);
            const expiresAt = utcIso(nowMs + CACHE_TTL_SEC * 1000);
            await writeLiveStatus(env, true, null, nowMs);
            await savePriceCache(env, key, sigunguCode, ym, 'rtms', map, nowMs, expiresAt);
            return { source: 'rtms', map, hit: false, fetchedAt: utcIso(nowMs), expiresAt };
          }
          await writeLiveStatus(env, false, rent.error, nowMs);
        } else {
          await addApiCalls(env, day, calls);
          await writeLiveStatus(env, false, trade.error, nowMs);
        }
      } else {
        // 일일 예산 소진: 샘플을 캐시에 쓰지 않고 비워 둔다(다음 날 다시 실거래 시도)
        return { source: 'budget', map: {}, hit: false, fetchedAt: null, expiresAt: null };
      }
    }
  }

  // 폴백: 샘플 맵 (명확히 source='sample'로 저장, 24시간 TTL)
  const map = buildSampleMap(sigunguCode);
  const expiresAt = utcIso(nowMs + CACHE_TTL_SEC * 1000);
  await savePriceCache(env, key, sigunguCode, ym, 'sample', map, nowMs, expiresAt);
  return { source: 'sample', map, hit: false, fetchedAt: utcIso(nowMs), expiresAt };
}

/**
 * 월별 실거래 맵들을 합쳐 단지의 최신 전세가율·추이·거래를 만든다 (순수 함수, QuickJS 테스트).
 * - 최근 RECENT_MONTHS_FOR_AVG개월 매매·전세 거래를 건수 가중 평균
 * - 추이: 매매/전세가 있는 달만(null 허용)
 * - 매매·전세 둘 다 있어야 live 성립(아니면 null → 호출부 샘플 폴백)
 */
export function aggregateLiveComplex(c, months, liveMapsByYm) {
  const trend = [];
  const saleSeries = [];
  const jeonseSeries = [];
  const saleDeals = [];
  const jeonseDeals = [];
  let latestYm = null;
  for (const ym of months) {
    const monthMap = liveMapsByYm[ym];
    const e = monthMap ? monthMap[c.id] : null;
    if (!e) continue;
    const sale = (e.sale === null || e.sale === undefined) ? null : Number(e.sale);
    const jeonse = (e.jeonse === null || e.jeonse === undefined) ? null : Number(e.jeonse);
    if (sale === null && jeonse === null) continue;
    trend.push({ ym, sale, jeonse });
    if (sale !== null) saleSeries.push({ ym, v: sale, n: Math.max(1, Number(e.saleCount) || 1) });
    if (jeonse !== null) jeonseSeries.push({ ym, v: jeonse, n: Math.max(1, Number(e.jeonseCount) || 1) });
    if (e.deals) {
      if (Array.isArray(e.deals.sale)) saleDeals.push(...e.deals.sale);
      if (Array.isArray(e.deals.jeonse)) jeonseDeals.push(...e.deals.jeonse);
    }
    latestYm = ym;
  }
  if (!saleSeries.length || !jeonseSeries.length) return null;
  const recent = (arr) => arr.slice(-RECENT_MONTHS_FOR_AVG);
  const wavg = (arr) => Math.round(arr.reduce((a, x) => a + x.v * x.n, 0) / arr.reduce((a, x) => a + x.n, 0));
  const sale = wavg(recent(saleSeries));
  const jeonse = wavg(recent(jeonseSeries));
  const ratio = calcRatio(sale, jeonse);
  const risk = riskOf(ratio);
  const s0 = saleSeries[0];
  const s1 = saleSeries[saleSeries.length - 1];
  const j0 = jeonseSeries[0];
  const j1 = jeonseSeries[jeonseSeries.length - 1];
  const uniqDeals = (arr) => {
    const seen = new Set();
    const out = [];
    for (const d of arr.slice().sort((a, b) => String(b.date || '').localeCompare(String(a.date || '')))) {
      const k = `${d.date}|${d.price}|${d.area}|${d.floor}`;
      if (seen.has(k)) continue;
      seen.add(k);
      out.push(d);
      if (out.length >= 5) break;
    }
    return out;
  };
  return {
    dataMode: 'live',
    price: {
      sale, jeonse, ratio, risk, riskLabel: RISK_LABELS[risk] || '',
      saleChange12m: pctChange(s1.v, s0.v), jeonseChange12m: pctChange(j1.v, j0.v),
      asOf: latestYm, basis: `최근 ${recent(saleSeries).length}개월 거래 평균`,
    },
    trend,
    deals: { sale: uniqDeals(saleDeals), jeonse: uniqDeals(jeonseDeals) },
  };
}

async function savePriceCache(env, key, sigunguCode, ym, source, map, nowMs, expiresAt) {
  try {
    await env.DB.prepare(
      `INSERT INTO price_cache (cache_key, sigungu_code, deal_ym, source, payload_json, fetched_at, expires_at)
       VALUES (?, ?, ?, ?, ?, ?, ?)
       ON CONFLICT(cache_key) DO UPDATE SET source = excluded.source, payload_json = excluded.payload_json,
         fetched_at = excluded.fetched_at, expires_at = excluded.expires_at`
    ).bind(key, sigunguCode, ym, source, JSON.stringify(map), utcIso(nowMs), expiresAt).run();
  } catch (e) { /* 캐시 저장 실패는 응답을 막지 않는다 */ }
}

// ───────────────────────────── D1 조회 헬퍼 ─────────────────────────────

async function loadVoteCounts(env, complexId) {
  const out = { safe: 0, caution: 0, danger: 0, total: 0 };
  try {
    const res = await env.DB.prepare(
      'SELECT choice, COUNT(*) AS n FROM votes WHERE complex_id = ? GROUP BY choice'
    ).bind(complexId).all();
    for (const r of (res.results || [])) {
      if (out[r.choice] !== undefined) out[r.choice] = Number(r.n) || 0;
    }
  } catch (e) { /* 0으로 폴백 */ }
  out.total = out.safe + out.caution + out.danger;
  return out;
}

async function checkRate(env, clientKey, scope, nowMs) {
  const lim = LIMITS[scope];
  const cutoff = utcIso(nowMs - lim.windowSec * 1000);
  try {
    const row = await env.DB.prepare(
      'SELECT COUNT(*) AS n FROM rate_events WHERE client_key = ? AND scope = ? AND created_at >= ?'
    ).bind(clientKey, scope, cutoff).first();
    return !(row && Number(row.n) >= lim.max);
  } catch (e) {
    return true;
  }
}

async function recordRate(env, clientKey, scope, nowMs) {
  try {
    const purgeBefore = utcIso(nowMs - 24 * 3600 * 1000);
    await env.DB.batch([
      env.DB.prepare('INSERT INTO rate_events (client_key, scope, created_at) VALUES (?, ?, ?)')
        .bind(clientKey, scope, utcIso(nowMs)),
      env.DB.prepare('DELETE FROM rate_events WHERE created_at < ?').bind(purgeBefore),
    ]);
  } catch (e) { /* 무시 */ }
}

async function clientKeyOf(request) {
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const h = await sha256Hex('apt-price:' + ip);
  return h.slice(0, 16);
}

// ───────────────────────────── 핸들러 ─────────────────────────────

async function handleHealth(env) {
  try {
    await env.DB.prepare('SELECT 1 AS one').first();
    return json({ ok: true, db: 'ok', runtime: 'cloudflare-pages-functions' });
  } catch (e) {
    return json({ ok: true, db: 'error', runtime: 'cloudflare-pages-functions' });
  }
}

async function handleConfig(env) {
  const st = await readLiveStatus(env);
  const rtmsConfigured = Boolean(env.DATA_GO_KR_API_KEY);
  const liveActive = Number(st.live_active) === 1;
  // 키가 있고 마지막 시도가 실패하지 않았으면 실거래 모드로 안내(첫 단지 조회 전에도 올바른 배지 표시)
  const liveMode = rtmsConfigured && (liveActive || !st.last_error);
  return json({
    ok: true,
    siteUrl: SITE_URL,
    dataMode: liveMode ? 'live' : 'sample',
    dataModeLabel: liveMode ? '국토교통부 실거래가' : '샘플(예시) 데이터',
    dataNotice: liveMode ? LIVE_NOTICE : SAMPLE_DISCLAIMER,
    rtmsConfigured,
    rtmsActive: liveActive,
    rtmsLastError: st.last_error || null,
    naverConfigured: Boolean(env.NAVER_CLIENT_ID && env.NAVER_CLIENT_SECRET),
    adsense: { enabled: ADSENSE_ENABLED, client: ADSENSE_CLIENT, slots: ADSENSE_SLOTS },
    thresholds: RISK,
    asOf: kstYm(Date.now()),
  });
}

async function handleComplexes(url) {
  const q = url.searchParams.get('q') || '';
  const sido = url.searchParams.get('sido') || '';
  const items = filterSampleComplexes(q, sido).map(complexSummary);
  return json({ ok: true, dataMode: 'sample', count: items.length, items });
}

async function handleComplex(env, id, debug = false, debugYm = '') {
  const c = COMPLEX_BY_ID.get(id);
  if (!c) return jsonError(404, 'not_found', '단지를 찾을 수 없습니다.');
  const nowMs = Date.now();
  const months = lastMonths(kstYm(nowMs), LIVE_TREND_MONTHS);
  let debugInfo = null;
  if (debug) {
    const ym = /^\d{4}-\d{2}$/.test(debugYm) ? debugYm : months[months.length - 1];
    const tr = await fetchRtmsAll(env, RTMS_TRADE_URL, c.sigungu_code, ym);
    const rn = await fetchRtmsAll(env, RTMS_RENT_URL, c.sigungu_code, ym);
    debugInfo = {
      ym, sigungu: c.sigungu_code, trade: { ok: tr.ok, error: tr.error || null, totalCount: tr.totalCount, items: (tr.items || []).length, sample: (tr.items || []).slice(0, 2).map((x) => ({ aptNm: x.aptNm, excluUseAr: x.excluUseAr, dealAmount: x.dealAmount })) },
      rent: { ok: rn.ok, error: rn.error || null, totalCount: rn.totalCount, items: (rn.items || []).length, sample: (rn.items || []).slice(0, 2).map((x) => ({ aptNm: x.aptNm, excluUseAr: x.excluUseAr, deposit: x.deposit, monthlyRent: x.monthlyRent })) },
      buildKeys: Object.keys(buildLiveMap(c.sigungu_code, tr.items || [], rn.items || [], ym)),
    };
  }
  const results = await mapPool(months, (ym) => getPriceMap(env, c.sigungu_code, ym, nowMs), 3);
  const liveMaps = {};
  const cacheRows = [];
  let hits = 0;
  let misses = 0;
  let budgetHit = false;
  let minExpires = null;
  let maxFetched = null;
  results.forEach((r, i) => {
    const ym = months[i];
    cacheRows.push({ ym, source: r.source, hit: Boolean(r.hit), expiresAt: r.expiresAt || null });
    if (r.source === 'rtms') liveMaps[ym] = r.map || {};
    if (r.source === 'budget') budgetHit = true;
    if (r.source === 'rtms' || r.source === 'sample') {
      if (r.hit) hits += 1; else misses += 1;
    }
    if (r.expiresAt && (!minExpires || Date.parse(r.expiresAt) < Date.parse(minExpires))) minExpires = r.expiresAt;
    if (r.fetchedAt && (!maxFetched || Date.parse(r.fetchedAt) > Date.parse(maxFetched))) maxFetched = r.fetchedAt;
  });

  const live = aggregateLiveComplex(c, months, liveMaps);
  const entry = live || buildSampleEntry(c);
  const dataMode = live ? 'live' : 'sample';
  const votes = await loadVoteCounts(env, id);
  const st = await readLiveStatus(env);
  return json({
    ok: true,
    id: c.id,
    dataMode,
    dataModeLabel: dataMode === 'live' ? '국토교통부 실거래가' : '샘플(예시) 데이터',
    notice: dataMode === 'live' ? LIVE_NOTICE : SAMPLE_DISCLAIMER,
    complex: complexSummary(c),
    price: entry.price,
    trend: entry.trend || [],
    deals: entry.deals || { sale: [], jeonse: [] },
    votes,
    cache: {
      hit: hits > 0 && misses === 0,
      key: `${c.sigungu_code}:${months[months.length - 1]}`,
      months: months.length,
      hits,
      misses,
      source: dataMode === 'live' ? 'rtms' : 'sample',
      budgetExhausted: budgetHit,
      fetchedAt: maxFetched,
      expiresAt: minExpires,
      ttlSec: CACHE_TTL_SEC,
      monthsDetail: cacheRows,
    },
    live: {
      configured: Boolean(env.DATA_GO_KR_API_KEY),
      active: Number(st.live_active) === 1,
      lastError: st.last_error || null,
    },
    ...(debugInfo ? { debug: debugInfo } : {}),
  });
}

async function handlePopular(env) {
  const nowMs = Date.now();
  const day = kstDayKey(nowMs);
  const weekStart = kstDayKey(nowMs - 6 * 24 * 3600 * 1000);
  const safeQuery = async (sql, binds) => {
    try {
      const res = await env.DB.prepare(sql).bind(...binds).all();
      return res.results || [];
    } catch (e) {
      return [];
    }
  };
  const todayItems = await safeQuery(
    'SELECT complex_id, name, dong, sigungu, views FROM views_daily WHERE day = ? ORDER BY views DESC, complex_id ASC LIMIT 10', [day]);
  const weekItems = await safeQuery(
    'SELECT complex_id, MAX(name) AS name, MAX(dong) AS dong, MAX(sigungu) AS sigungu, SUM(views) AS views FROM views_daily WHERE day >= ? AND day <= ? GROUP BY complex_id ORDER BY views DESC, complex_id ASC LIMIT 10', [weekStart, day]);
  const todayDongs = await safeQuery(
    'SELECT dong, sigungu, SUM(views) AS views FROM views_daily WHERE day = ? GROUP BY dong, sigungu ORDER BY views DESC, dong ASC LIMIT 5', [day]);
  const weekDongs = await safeQuery(
    'SELECT dong, MAX(sigungu) AS sigungu, SUM(views) AS views FROM views_daily WHERE day >= ? AND day <= ? GROUP BY dong ORDER BY views DESC, dong ASC LIMIT 5', [weekStart, day]);
  const norm = (rows) => rows.map((r) => ({
    complex_id: r.complex_id || null, name: r.name || '', dong: r.dong || '', sigungu: r.sigungu || '',
    views: Number(r.views) || 0,
  }));
  return json({
    ok: true,
    day,
    today: { items: norm(todayItems), dongs: norm(todayDongs) },
    week: { items: norm(weekItems), dongs: norm(weekDongs) },
  });
}

async function handleView(request, env) {
  let body;
  try { body = await request.json(); } catch (e) { return jsonError(400, 'invalid_json', '요청 형식이 올바르지 않습니다.'); }
  const id = String((body && body.complex_id) || '');
  const c = COMPLEX_BY_ID.get(id);
  if (!c) return jsonError(404, 'unknown_complex', '단지를 찾을 수 없습니다.');
  const nowMs = Date.now();
  const ck = await clientKeyOf(request);
  if (!(await checkRate(env, ck, 'view', nowMs))) return jsonError(429, 'rate_limited', '요청이 너무 많습니다.');
  const day = kstDayKey(nowMs);
  try {
    await env.DB.prepare(
      `INSERT INTO views_daily (day, complex_id, name, dong, sigungu, views) VALUES (?, ?, ?, ?, ?, 1)
       ON CONFLICT(day, complex_id) DO UPDATE SET views = views + 1`
    ).bind(day, id, c.name, c.dong, c.sigungu).run();
    await recordRate(env, ck, 'view', nowMs);
  } catch (e) {
    return jsonError(500, 'db_error', '조회 기록을 저장하지 못했습니다.');
  }
  return json({ ok: true, day, complex_id: id });
}

async function handleVote(request, env) {
  let body;
  try { body = await request.json(); } catch (e) { return jsonError(400, 'invalid_json', '요청 형식이 올바르지 않습니다.'); }
  const id = String((body && body.complex_id) || '');
  const c = COMPLEX_BY_ID.get(id);
  if (!c) return jsonError(404, 'unknown_complex', '단지를 찾을 수 없습니다.');
  const choice = normalizeChoice(body && body.choice);
  if (!choice) return jsonError(400, 'invalid_choice', '선택 값이 올바르지 않습니다.');
  if (typeof body.website === 'string' && body.website.trim() !== '') return jsonError(400, 'spam', '스팸으로 판단되었습니다.');
  const nowMs = Date.now();
  const ck = await clientKeyOf(request);
  if (!(await checkRate(env, ck, 'vote', nowMs))) return jsonError(429, 'rate_limited', '투표 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.');
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const voter = validVoter(body && body.voter);
  const voterKey = (await sha256Hex('apt-vote:' + ip + ':' + id + ':' + voter)).slice(0, 24);
  try {
    await env.DB.prepare(
      `INSERT INTO votes (complex_id, choice, voter_key, day, created_at) VALUES (?, ?, ?, ?, ?)
       ON CONFLICT(complex_id, voter_key) DO UPDATE SET choice = excluded.choice, day = excluded.day, created_at = excluded.created_at`
    ).bind(id, choice, voterKey, kstDayKey(nowMs), utcIso(nowMs)).run();
    await recordRate(env, ck, 'vote', nowMs);
  } catch (e) {
    return jsonError(500, 'db_error', '투표를 저장하지 못했습니다.');
  }
  const votes = await loadVoteCounts(env, id);
  return json({ ok: true, complex_id: id, choice, votes });
}

async function handleReviewsList(env, url) {
  const id = url.searchParams.get('complex_id') || '';
  if (!COMPLEX_BY_ID.has(id)) return jsonError(404, 'unknown_complex', '단지를 찾을 수 없습니다.');
  let items = [];
  try {
    const res = await env.DB.prepare(
      'SELECT id, nickname, body, created_at FROM reviews WHERE complex_id = ? AND is_hidden = 0 ORDER BY id DESC LIMIT 100'
    ).bind(id).all();
    items = (res.results || []).map((r) => ({ id: r.id, nickname: r.nickname, body: r.body, created_at: r.created_at }));
  } catch (e) { items = []; }
  const votes = await loadVoteCounts(env, id);
  return json({ ok: true, complex_id: id, count: items.length, items, votes });
}

async function handleReviewCreate(request, env) {
  let body;
  try { body = await request.json(); } catch (e) { return jsonError(400, 'invalid_json', '요청 형식이 올바르지 않습니다.'); }
  const valid = validateReview(body);
  if (!valid.ok) {
    const status = valid.error === 'unknown_complex' ? 404 : 400;
    return jsonError(status, valid.error, '한줄평 입력값을 확인해 주세요.');
  }
  const nowMs = Date.now();
  const ck = await clientKeyOf(request);
  if (!(await checkRate(env, ck, 'review', nowMs))) return jsonError(429, 'rate_limited', '한줄평 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.');
  const nowIso = utcIso(nowMs);
  const pwHash = await sha256Hex('apt-review:' + valid.value.complexId + ':' + valid.value.password);
  let row;
  try {
    row = await env.DB.prepare(
      'INSERT INTO reviews (complex_id, nickname, body, pw_hash, created_at) VALUES (?, ?, ?, ?, ?) RETURNING id, nickname, body, created_at'
    ).bind(valid.value.complexId, valid.value.nickname, valid.value.body, pwHash, nowIso).first();
    await recordRate(env, ck, 'review', nowMs);
  } catch (e) {
    return jsonError(500, 'db_error', '한줄평을 저장하지 못했습니다.');
  }
  return json({
    ok: true,
    item: { id: row ? row.id : null, nickname: valid.value.nickname, body: valid.value.body, created_at: nowIso },
  }, 201);
}

async function handleReviewDelete(request, env) {
  let body;
  try { body = await request.json(); } catch (e) { return jsonError(400, 'invalid_json', '요청 형식이 올바르지 않습니다.'); }
  const id = String((body && body.complex_id) || '');
  const reviewId = Number(body && body.id);
  const password = String((body && body.password) || '').trim();
  if (!COMPLEX_BY_ID.has(id)) return jsonError(404, 'unknown_complex', '단지를 찾을 수 없습니다.');
  if (!Number.isInteger(reviewId) || reviewId <= 0) return jsonError(400, 'invalid_payload', '삭제할 한줄평을 찾을 수 없습니다.');
  if (!PASSWORD_RE.test(password)) return jsonError(400, 'password_format', '삭제용 비밀번호는 숫자 4자리입니다.');
  let row;
  try {
    row = await env.DB.prepare('SELECT id, complex_id, pw_hash FROM reviews WHERE id = ? AND complex_id = ?').bind(reviewId, id).first();
  } catch (e) { return jsonError(500, 'db_error', '한줄평을 불러오지 못했습니다.'); }
  if (!row) return jsonError(404, 'not_found', '한줄평을 찾을 수 없습니다.');
  const pwHash = await sha256Hex('apt-review:' + id + ':' + password);
  if (pwHash !== row.pw_hash) return jsonError(403, 'wrong_password', '비밀번호가 일치하지 않습니다.');
  try {
    await env.DB.prepare('DELETE FROM reviews WHERE id = ? AND complex_id = ?').bind(reviewId, id).run();
  } catch (e) {
    return jsonError(500, 'db_error', '한줄평을 삭제하지 못했습니다.');
  }
  return json({ ok: true, deleted: reviewId });
}

export async function fetchNaverNews(env, q) {
  const out = { news: [], blog: [], errors: [] };
  const call = async (url, kind) => {
    const params = new URLSearchParams({ query: q, display: String(NEWS_DISPLAY), sort: 'date' });
    const res = await fetch(`${url}?${params.toString()}`, {
      headers: {
        'X-Naver-Client-Id': env.NAVER_CLIENT_ID || '',
        'X-Naver-Client-Secret': env.NAVER_CLIENT_SECRET || '',
        Accept: 'application/json',
      },
    });
    if (!res.ok) { out.errors.push(`${kind}_${res.status}`); return; }
    const data = await res.json();
    const items = Array.isArray(data.items) ? data.items : [];
    for (const it of items) {
      if (kind === 'news') {
        out.news.push({
          kind: 'news',
          title: cleanSearchText(it.title, 110),
          description: cleanSearchText(it.description, 140),
          link: String(it.originallink || it.link || ''),
          source: '뉴스',
          date: formatPubDate(it.pubDate),
        });
      } else {
        out.blog.push({
          kind: 'blog',
          title: cleanSearchText(it.title, 110),
          description: cleanSearchText(it.description, 140),
          link: String(it.link || ''),
          source: cleanSearchText(it.bloggername, 30) || '블로그',
          date: formatPostDate(it.postdate),
        });
      }
    }
  };
  try { await call(NAVER_NEWS_URL, 'news'); } catch (e) { out.errors.push('news_exception'); }
  try { await call(NAVER_BLOG_URL, 'blog'); } catch (e) { out.errors.push('blog_exception'); }
  return out;
}

async function handleNews(request, env, url) {
  const rawQ = url.searchParams.get('q') || '';
  const q = cleanText(rawQ, 60);
  if (!q) return jsonError(400, 'missing_query', '검색어를 입력하세요.');
  const nowMs = Date.now();
  const ck = await clientKeyOf(request);
  if (!(await checkRate(env, ck, 'news', nowMs))) return jsonError(429, 'rate_limited', '뉴스 검색 요청이 너무 많습니다.');
  const key = 'news:' + q.toLowerCase();
  let cacheRow = null;
  try {
    cacheRow = await env.DB.prepare('SELECT payload_json, fetched_at, expires_at FROM naver_cache WHERE cache_key = ?').bind(key).first();
  } catch (e) { cacheRow = null; }
  if (cacheRow && cacheRow.expires_at && Date.parse(cacheRow.expires_at) > nowMs) {
    try {
      const cached = JSON.parse(cacheRow.payload_json);
      return json({ ok: true, q, cached: true, fetchedAt: cacheRow.fetched_at, notice: '', items: cached.items || [] });
    } catch (e) { /* 캐시 손상 → 새로 조회 */ }
  }
  if (!env.NAVER_CLIENT_ID || !env.NAVER_CLIENT_SECRET) {
    return json({ ok: true, q, cached: false, fetchedAt: null, notice: '뉴스 검색이 아직 설정되지 않았습니다.', items: [] });
  }
  const fetched = await fetchNaverNews(env, q);
  const items = [...fetched.news, ...fetched.blog].filter((it) => it.link);
  const notice = items.length ? '' : '관련 뉴스·블로그 검색 결과가 없습니다.';
  if (items.length) {
    const expiresAt = utcIso(nowMs + CACHE_TTL_SEC * 1000);
    try {
      await env.DB.prepare(
        `INSERT INTO naver_cache (cache_key, query, payload_json, fetched_at, expires_at) VALUES (?, ?, ?, ?, ?)
         ON CONFLICT(cache_key) DO UPDATE SET payload_json = excluded.payload_json, fetched_at = excluded.fetched_at, expires_at = excluded.expires_at`
      ).bind(key, q, JSON.stringify({ items }), utcIso(nowMs), expiresAt).run();
    } catch (e) { /* 캐시 저장 실패 무시 */ }
  }
  await recordRate(env, ck, 'news', nowMs);
  return json({ ok: true, q, cached: false, fetchedAt: utcIso(nowMs), notice, items });
}

async function handleStats(env) {
  const nowMs = Date.now();
  const day = kstDayKey(nowMs);
  const safe = async (sql, binds) => {
    try { const r = await env.DB.prepare(sql).bind(...binds).first(); return r || {}; } catch (e) { return {}; }
  };
  const reviews = await safe('SELECT COUNT(*) AS n FROM reviews WHERE is_hidden = 0', []);
  const votes = await safe('SELECT COUNT(*) AS n FROM votes', []);
  const viewsToday = await safe('SELECT COALESCE(SUM(views), 0) AS n FROM views_daily WHERE day = ?', [day]);
  return json({
    ok: true,
    day,
    complexes: SAMPLE_COMPLEXES.length,
    reviews: Number(reviews.n) || 0,
    votes: Number(votes.n) || 0,
    viewsToday: Number(viewsToday.n) || 0,
  });
}

// ───────────────────────────── 라우터 ─────────────────────────────

const GET_ROUTES = new Set(['health', 'config', 'complexes', 'complex', 'news', 'popular', 'reviews', 'stats']);
const POST_ROUTES = new Set(['view', 'vote', 'reviews', 'reviews/delete']);

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const full = url.pathname.replace(/^\/api\/?/, '').replace(/\/+$/, '');
  const method = String(request.method || 'GET').toUpperCase();
  try {
    if (method === 'GET' || method === 'HEAD') {
      if (full === 'health') return await handleHealth(env);
      if (full === 'config') return await handleConfig(env);
      if (full === 'complexes') return await handleComplexes(url);
      if (full.startsWith('complex/')) return await handleComplex(env, decodeURIComponent(full.slice('complex/'.length)), url.searchParams.get('debug') === '1', url.searchParams.get('ym') || '');
      if (full === 'news') return await handleNews(request, env, url);
      if (full === 'popular') return await handlePopular(env);
      if (full === 'reviews') return await handleReviewsList(env, url);
      if (full === 'stats') return await handleStats(env);
      return jsonError(404, 'not_found', '없는 API 경로입니다.');
    }
    if (method === 'POST') {
      if (full === 'view') return await handleView(request, env);
      if (full === 'vote') return await handleVote(request, env);
      if (full === 'reviews') return await handleReviewCreate(request, env);
      if (full === 'reviews/delete') return await handleReviewDelete(request, env);
      if (GET_ROUTES.has(full.split('/')[0])) return jsonError(405, 'method_not_allowed', '허용되지 않은 메서드입니다.');
      return jsonError(404, 'not_found', '없는 API 경로입니다.');
    }
    return jsonError(405, 'method_not_allowed', '허용되지 않은 메서드입니다.');
  } catch (e) {
    return jsonError(500, 'server_error', '서버 오류가 발생했습니다.');
  }
}
