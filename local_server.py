#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 (apt.1yeol.com) — 로컬 D1(SQLite) 에뮬레이션 + API 서버.

Cloudflare Pages Functions(`functions/api/[[path]].js`)와 같은 엔드포인트·응답 계약을
로컬 SQLite에서 그대로 구현한다. 실제 API 왕복·브라우저 UI 테스트에 사용한다.

실행:
    python3 local_server.py --port 8793 --fresh
    python3 local_server.py --db /tmp/apt-test.db --fresh
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import pathlib
import re
import sqlite3
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
DEFAULT_DB = ROOT / "local.db"
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((ROOT / "data" / "sample_complexes.json").read_text(encoding="utf-8"))
COMPLEXES = SAMPLE["complexes"]
BY_ID = {c["id"]: c for c in COMPLEXES}

SITE_URL = SITE["site"]["url"].rstrip("/")
ADSENSE_CLIENT = SITE["adsense"]["client"]
ADSENSE_ENABLED = bool(SITE["adsense"]["enabled"])
ADSENSE_SLOTS = dict(SITE["adsense"]["slots"])
RISK = {"safeMax": int(SITE["risk"]["safeMax"]), "dangerMin": int(SITE["risk"]["dangerMin"])}
RISK_LABELS = {"safe": "안전", "caution": "주의", "danger": "위험"}
CHOICES = ("safe", "caution", "danger")
SAMPLE_AS_OF = SAMPLE["asOf"]
SAMPLE_DISCLAIMER = SAMPLE["disclaimer"]
LIVE_NOTICE = "국토교통부 아파트 매매·전월세 실거래가 API에서 최근 계약을 불러와 시군구·계약월별 24시간 캐싱한 값입니다."

CACHE_TTL_SEC = 24 * 3600
LIMITS = {
    "review": (3600, 5),
    "vote": (3600, 30),
    "view": (3600, 240),
    "news": (3600, 60),
}
REVIEW_MIN = 2
REVIEW_MAX = 200
NICK_MAX = 12
BAD_WORDS = [
    "시발", "씨발", "병신", "개새끼", "꺼져", "좆", "미친년", "미친놈", "ㅅㅂ", "ㅂㅅ",
    "fuck", "shit", "bitch", "카지노", "바카라", "토토사이트", "도박사이트", "불법대출", "성인광고", "비아그라",
]
BAD_PATTERNS = [
    re.compile(r"https?://", re.I),
    re.compile(r"www\.", re.I),
    re.compile(r"t\.me/", re.I),
    re.compile(r"open\.kakao\.com", re.I),
    re.compile(r"(카톡|카카오톡|텔레그램|오픈채팅)\s*(문의|주소|아이디|방)", re.I),
]
VOTER_RE = re.compile(r"^[a-z0-9-]{8,64}$", re.I)
PASSWORD_RE = re.compile(r"^\d{4}$")
KST = timezone(timedelta(hours=9))


# ───────────────────────────── 공통 헬퍼 ─────────────────────────────

def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def kst_day_key(ms: int) -> str:
    dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc) + timedelta(hours=9)
    return dt.strftime("%Y-%m-%d")


def round1(v) -> float | None:
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return None


def calc_ratio(sale, jeonse):
    try:
        s, j = float(sale), float(jeonse)
    except (TypeError, ValueError):
        return None
    if s <= 0 or j < 0:
        return None
    return round1(j / s * 100)


def risk_of(ratio):
    if ratio is None:
        return None
    if ratio <= RISK["safeMax"]:
        return "safe"
    if ratio >= RISK["dangerMin"]:
        return "danger"
    return "caution"


def pct_change(cur, prev):
    try:
        c, p = float(cur), float(prev)
    except (TypeError, ValueError):
        return 0.0
    if p <= 0:
        return 0.0
    return round1((c / p - 1) * 100)


def clean_text(value, max_len: int = 0) -> str:
    s = re.sub(r"[\u0000-\u001f\u007f]", " ", str(value if value is not None else ""))
    s = re.sub(r"\s+", " ", s).strip()
    if max_len and len(s) > max_len:
        s = s[:max_len]
    return s


def text_is_banned(text: str) -> bool:
    s = str(text or "").lower()
    if any(w.lower() in s for w in BAD_WORDS):
        return True
    return any(p.search(s) for p in BAD_PATTERNS)


def validate_review(body) -> dict:
    if not isinstance(body, dict):
        return {"ok": False, "error": "invalid_payload"}
    website = body.get("website")
    if isinstance(website, str) and website.strip() != "":
        return {"ok": False, "error": "spam"}
    cid = str(body.get("complex_id") or "")
    if cid not in BY_ID:
        return {"ok": False, "error": "unknown_complex"}
    text = clean_text(body.get("body"), 500)
    if len(text) < REVIEW_MIN or len(text) > REVIEW_MAX:
        return {"ok": False, "error": "body_length"}
    if text_is_banned(text):
        return {"ok": False, "error": "bad_word"}
    nick = clean_text(body.get("nickname"), 100)
    if len(nick) > NICK_MAX:
        return {"ok": False, "error": "nickname_length"}
    pw = str(body.get("password") if body.get("password") is not None else "").strip()
    if not PASSWORD_RE.match(pw):
        return {"ok": False, "error": "password_format"}
    return {"ok": True, "value": {"complex_id": cid, "body": text, "nickname": nick or "익명", "password": pw}}


def normalize_choice(value):
    s = str(value or "").strip().lower()
    return s if s in CHOICES else None


def valid_voter(voter) -> str:
    return voter if isinstance(voter, str) and VOTER_RE.match(voter) else ""


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_sample_entry(c: dict) -> dict:
    ratio = calc_ratio(c["sale"], c["jeonse"])
    trend = c.get("trend") or []
    sale_chg = pct_change(trend[-1]["sale"], trend[0]["sale"]) if len(trend) >= 2 else 0.0
    jeonse_chg = pct_change(trend[-1]["jeonse"], trend[0]["jeonse"]) if len(trend) >= 2 else 0.0
    return {
        "dataMode": "sample",
        "price": {
            "sale": c["sale"], "jeonse": c["jeonse"], "ratio": ratio,
            "risk": risk_of(ratio), "riskLabel": RISK_LABELS.get(risk_of(ratio), ""),
            "saleChange12m": sale_chg, "jeonseChange12m": jeonse_chg, "asOf": SAMPLE_AS_OF,
        },
        "trend": trend,
        "deals": c.get("deals") or {"sale": [], "jeonse": []},
    }


def build_sample_map(sigungu_code: str) -> dict:
    return {c["id"]: build_sample_entry(c) for c in COMPLEXES if c["sigungu_code"] == sigungu_code}


def complex_summary(c: dict) -> dict:
    ratio = calc_ratio(c["sale"], c["jeonse"])
    return {
        "id": c["id"], "name": c["name"], "sido": c["sido"], "sigungu": c["sigungu"], "dong": c["dong"],
        "location": c["location"], "built": c["built"], "households": c["households"], "area": c["area"],
        "sale": c["sale"], "jeonse": c["jeonse"], "ratio": ratio, "risk": risk_of(ratio),
    }


def normalize_name(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def filter_complexes(q: str, sido: str) -> list[dict]:
    tokens = [t for t in str(q or "").strip().lower().split() if t]
    out = []
    for c in COMPLEXES:
        if sido and sido != "전체" and c["sido"] != sido:
            continue
        if tokens:
            hay = normalize_name(" ".join([c["name"], c["dong"], c["sigungu"], c["sido"], c["location"], " ".join(c.get("aliases") or [])]))
            if not all(normalize_name(t) in hay for t in tokens):
                continue
        out.append(c)
    return out


def init_db(db_path: pathlib.Path, fresh: bool = True) -> None:
    if fresh and db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def reset_baseline(db_path: pathlib.Path) -> None:
    """동적 데이터(조회·투표·리뷰·캐시·속도제한)를 비운다 (기준 상태)."""
    conn = sqlite3.connect(db_path)
    try:
        for table in ("views_daily", "votes", "reviews", "rate_events", "price_cache", "naver_cache", "live_status"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
    finally:
        conn.close()


# ───────────────────────────── HTTP 서버 ─────────────────────────────

class AptPriceServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, addr, db_path: pathlib.Path, adsense_enabled: bool = True,
                 runtime: str = "local-sqlite", quiet: bool = True, now_ms: int | None = None,
                 naver_client_id: str = "", naver_client_secret: str = "",
                 naver_fetcher=None, live_active: bool = False):
        self.db_path = db_path
        self.adsense_enabled = adsense_enabled
        self.runtime = runtime
        self.quiet = quiet
        self.now_ms = now_ms
        self.naver_client_id = naver_client_id
        self.naver_client_secret = naver_client_secret
        self.naver_fetcher = naver_fetcher
        self.live_active = live_active
        super().__init__(addr, Handler)


class Handler(SimpleHTTPRequestHandler):
    server: AptPriceServer

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def log_message(self, fmt, *args):
        if not getattr(self.server, "quiet", True):
            super().log_message(fmt, *args)

    def _now_ms(self) -> int:
        if self.server.now_ms is not None:
            return int(self.server.now_ms)
        return int(utc_now().timestamp() * 1000)

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.server.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _path(self) -> str:
        return urllib.parse.urlsplit(self.path).path

    def _query(self) -> dict:
        qs = urllib.parse.urlsplit(self.path).query
        return {k: v[0] for k, v in urllib.parse.parse_qs(qs, keep_blank_values=True).items()}

    def do_GET(self):
        path = self._path()
        if path.startswith("/api/") or path == "/api":
            self._api_get(path[len("/api"):].strip("/"))
            return
        self._serve_static(path)

    def do_HEAD(self):
        path = self._path()
        if path.startswith("/api/") or path == "/api":
            self._api_get(path[len("/api"):].strip("/"), head=True)
            return
        self._serve_static(path, head=True)

    def do_POST(self):
        path = self._path()
        if not (path.startswith("/api/") or path == "/api"):
            self._send_json({"ok": False, "error": "not_found"}, 404)
            return
        name = path[len("/api"):].strip("/")
        if name == "view":
            self._api_view()
        elif name == "vote":
            self._api_vote()
        elif name == "reviews":
            self._api_review_create()
        elif name == "reviews/delete":
            self._api_review_delete()
        elif name.split("/")[0] in ("health", "config", "complexes", "complex", "news", "popular", "reviews", "stats"):
            self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
        else:
            self._send_json({"ok": False, "error": "not_found"}, 404)

    def _client_ip(self) -> str:
        hdr = self.headers.get("CF-Connecting-IP") or ""
        if not hdr:
            xff = self.headers.get("X-Forwarded-For") or ""
            hdr = xff.split(",")[0].strip() if xff else ""
        return hdr or self.client_address[0] or "unknown"

    def _client_key(self) -> str:
        return sha256_hex("apt-price:" + self._client_ip())[:16]

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b""
            if not raw:
                raise ValueError("empty body")
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None

    # ── 속도 제한 ──
    def _check_rate(self, conn: sqlite3.Connection, ck: str, scope: str, now_ms: int) -> bool:
        window, limit = LIMITS[scope]
        cutoff = utc_iso(datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc) - timedelta(seconds=window))
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM rate_events WHERE client_key = ? AND scope = ? AND created_at >= ?",
            (ck, scope, cutoff),
        ).fetchone()
        return not (row and int(row["n"]) >= limit)

    def _record_rate(self, conn: sqlite3.Connection, ck: str, scope: str, now_ms: int) -> None:
        now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
        conn.execute("INSERT INTO rate_events (client_key, scope, created_at) VALUES (?, ?, ?)",
                     (ck, scope, utc_iso(now)))
        purge = utc_iso(now - timedelta(hours=24))
        conn.execute("DELETE FROM rate_events WHERE created_at < ?", (purge,))
        conn.commit()

    # ── 가격 캐시 ──
    def _get_price_map(self, conn: sqlite3.Connection, sigungu_code: str, ym: str, now_ms: int):
        key = f"{sigungu_code}:{ym}"
        row = conn.execute(
            "SELECT source, payload_json, fetched_at, expires_at FROM price_cache WHERE cache_key = ?", (key,)
        ).fetchone()
        if row and row["expires_at"] and datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")).timestamp() * 1000 > now_ms:
            try:
                return {"source": row["source"], "map": json.loads(row["payload_json"]), "hit": True,
                        "fetchedAt": row["fetched_at"], "expiresAt": row["expires_at"]}
            except Exception:
                pass
        source = "rtms" if self.server.live_active else "sample"
        payload = build_sample_map(sigungu_code) if source == "sample" else build_sample_map(sigungu_code)
        now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
        fetched_at = utc_iso(now)
        expires_at = utc_iso(now + timedelta(seconds=CACHE_TTL_SEC))
        conn.execute(
            """INSERT INTO price_cache (cache_key, sigungu_code, deal_ym, source, payload_json, fetched_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(cache_key) DO UPDATE SET source = excluded.source, payload_json = excluded.payload_json,
                 fetched_at = excluded.fetched_at, expires_at = excluded.expires_at""",
            (key, sigungu_code, ym, source, json.dumps(payload, ensure_ascii=False), fetched_at, expires_at),
        )
        conn.commit()
        return {"source": source, "map": payload, "hit": False, "fetchedAt": fetched_at, "expiresAt": expires_at}

    def _load_vote_counts(self, conn: sqlite3.Connection, complex_id: str) -> dict:
        out = {"safe": 0, "caution": 0, "danger": 0, "total": 0}
        for row in conn.execute("SELECT choice, COUNT(*) AS n FROM votes WHERE complex_id = ? GROUP BY choice", (complex_id,)):
            if row["choice"] in out:
                out[row["choice"]] = int(row["n"] or 0)
        out["total"] = out["safe"] + out["caution"] + out["danger"]
        return out

    # ── GET 라우트 ──
    def _api_get(self, name: str, head: bool = False):
        if name == "health":
            try:
                conn = self._db()
                try:
                    conn.execute("SELECT 1").fetchone()
                finally:
                    conn.close()
                self._send_json({"ok": True, "db": "ok", "runtime": self.server.runtime})
            except Exception:
                self._send_json({"ok": True, "db": "error", "runtime": self.server.runtime})
            return
        if name == "config":
            now_ms = self._now_ms()
            live = bool(self.server.live_active)
            self._send_json({
                "ok": True, "siteUrl": SITE_URL,
                "dataMode": "live" if live else "sample",
                "dataModeLabel": "국토교통부 실거래가" if live else "샘플(예시) 데이터",
                "dataNotice": LIVE_NOTICE if live else SAMPLE_DISCLAIMER,
                "rtmsConfigured": bool(self.server.live_active),
                "rtmsActive": live,
                "rtmsLastError": None,
                "naverConfigured": bool(self.server.naver_client_id and self.server.naver_client_secret) or bool(self.server.naver_fetcher),
                "adsense": {"enabled": self.server.adsense_enabled, "client": ADSENSE_CLIENT, "slots": ADSENSE_SLOTS},
                "thresholds": RISK,
                "asOf": SAMPLE_AS_OF,
                "now": kst_day_key(now_ms),
            })
            return
        if name == "complexes":
            q = self._query()
            items = [complex_summary(c) for c in filter_complexes(q.get("q", ""), q.get("sido", ""))]
            self._send_json({"ok": True, "dataMode": "sample", "count": len(items), "items": items})
            return
        if name.startswith("complex/"):
            cid = urllib.parse.unquote(name[len("complex/"):])
            c = BY_ID.get(cid)
            if not c:
                self._send_json({"ok": False, "error": "not_found", "message": "단지를 찾을 수 없습니다."}, 404)
                return
            now_ms = self._now_ms()
            ym = SAMPLE_AS_OF
            conn = self._db()
            try:
                pm = self._get_price_map(conn, c["sigungu_code"], ym, now_ms)
                entry = pm["map"].get(cid) or build_sample_entry(c)
                votes = self._load_vote_counts(conn, cid)
            finally:
                conn.close()
            data_mode = "live" if pm["source"] == "rtms" else "sample"
            self._send_json({
                "ok": True, "id": cid, "dataMode": data_mode,
                "dataModeLabel": "국토교통부 실거래가" if data_mode == "live" else "샘플(예시) 데이터",
                "notice": LIVE_NOTICE if data_mode == "live" else SAMPLE_DISCLAIMER,
                "complex": complex_summary(c),
                "price": entry["price"], "trend": entry.get("trend") or [],
                "deals": entry.get("deals") or {"sale": [], "jeonse": []},
                "votes": votes,
                "cache": {"hit": bool(pm["hit"]), "key": f"{c['sigungu_code']}:{ym}", "source": pm["source"],
                          "fetchedAt": pm["fetchedAt"], "expiresAt": pm["expiresAt"], "ttlSec": CACHE_TTL_SEC},
                "live": {"configured": bool(self.server.live_active), "active": bool(self.server.live_active), "lastError": None},
            })
            return
        if name == "popular":
            now_ms = self._now_ms()
            day = kst_day_key(now_ms)
            week_start = kst_day_key(now_ms - 6 * 24 * 3600 * 1000)
            conn = self._db()
            try:
                today_items = [dict(r) for r in conn.execute(
                    "SELECT complex_id, name, dong, sigungu, views FROM views_daily WHERE day = ? ORDER BY views DESC, complex_id ASC LIMIT 10", (day,))]
                week_items = [dict(r) for r in conn.execute(
                    """SELECT complex_id, MAX(name) AS name, MAX(dong) AS dong, MAX(sigungu) AS sigungu, SUM(views) AS views
                       FROM views_daily WHERE day >= ? AND day <= ? GROUP BY complex_id ORDER BY views DESC, complex_id ASC LIMIT 10""",
                    (week_start, day))]
                today_dongs = [dict(r) for r in conn.execute(
                    "SELECT dong, sigungu, SUM(views) AS views FROM views_daily WHERE day = ? GROUP BY dong, sigungu ORDER BY views DESC, dong ASC LIMIT 5", (day,))]
                week_dongs = [dict(r) for r in conn.execute(
                    "SELECT dong, MAX(sigungu) AS sigungu, SUM(views) AS views FROM views_daily WHERE day >= ? AND day <= ? GROUP BY dong ORDER BY views DESC, dong ASC LIMIT 5",
                    (week_start, day))]
            finally:
                conn.close()

            def norm(rows, kind):
                out = []
                for r in rows:
                    out.append({
                        "complex_id": r.get("complex_id"), "name": r.get("name", ""), "dong": r.get("dong", ""),
                        "sigungu": r.get("sigungu", ""), "views": int(r.get("views") or 0),
                    })
                return out
            self._send_json({
                "ok": True, "day": day,
                "today": {"items": norm(today_items, "complex"), "dongs": norm(today_dongs, "dong")},
                "week": {"items": norm(week_items, "complex"), "dongs": norm(week_dongs, "dong")},
            })
            return
        if name == "reviews":
            cid = self._query().get("complex_id", "")
            if cid not in BY_ID:
                self._send_json({"ok": False, "error": "unknown_complex"}, 404)
                return
            conn = self._db()
            try:
                rows = [dict(r) for r in conn.execute(
                    "SELECT id, nickname, body, created_at FROM reviews WHERE complex_id = ? AND is_hidden = 0 ORDER BY id DESC LIMIT 100", (cid,))]
                votes = self._load_vote_counts(conn, cid)
            finally:
                conn.close()
            self._send_json({"ok": True, "complex_id": cid, "count": len(rows), "items": rows, "votes": votes})
            return
        if name == "news":
            self._api_news()
            return
        if name == "stats":
            now_ms = self._now_ms()
            day = kst_day_key(now_ms)
            conn = self._db()
            try:
                reviews = conn.execute("SELECT COUNT(*) AS n FROM reviews WHERE is_hidden = 0").fetchone()["n"]
                votes = conn.execute("SELECT COUNT(*) AS n FROM votes").fetchone()["n"]
                views_today = conn.execute("SELECT COALESCE(SUM(views), 0) AS n FROM views_daily WHERE day = ?", (day,)).fetchone()["n"]
            finally:
                conn.close()
            self._send_json({"ok": True, "day": day, "complexes": len(COMPLEXES), "reviews": int(reviews),
                             "votes": int(votes), "viewsToday": int(views_today)})
            return
        self._send_json({"ok": False, "error": "not_found"}, 404)

    def _api_news(self):
        q = clean_text(self._query().get("q", ""), 60)
        if not q:
            self._send_json({"ok": False, "error": "missing_query"}, 400)
            return
        now_ms = self._now_ms()
        ck = self._client_key()
        conn = self._db()
        try:
            if not self._check_rate(conn, ck, "news", now_ms):
                self._send_json({"ok": False, "error": "rate_limited"}, 429)
                return
            key = "news:" + q.lower()
            row = conn.execute("SELECT payload_json, fetched_at, expires_at FROM naver_cache WHERE cache_key = ?", (key,)).fetchone()
            if row and datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")).timestamp() * 1000 > now_ms:
                cached = json.loads(row["payload_json"])
                self._send_json({"ok": True, "q": q, "cached": True, "fetchedAt": row["fetched_at"], "notice": "", "items": cached.get("items", [])})
                return
            fetcher = self.server.naver_fetcher
            configured = bool(self.server.naver_client_id and self.server.naver_client_secret) or bool(fetcher)
            if not configured:
                self._send_json({"ok": True, "q": q, "cached": False, "fetchedAt": None,
                                 "notice": "뉴스 검색이 아직 설정되지 않았습니다.", "items": []})
                return
            items = []
            if fetcher is not None:
                try:
                    items = fetcher(q) or []
                except Exception:
                    items = []
            else:
                items = self._fetch_naver_live(q)
            notice = "" if items else "관련 뉴스·블로그 검색 결과가 없습니다."
            now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
            fetched_at = utc_iso(now)
            expires_at = utc_iso(now + timedelta(seconds=CACHE_TTL_SEC))
            if items:
                conn.execute(
                    """INSERT INTO naver_cache (cache_key, query, payload_json, fetched_at, expires_at) VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(cache_key) DO UPDATE SET payload_json = excluded.payload_json, fetched_at = excluded.fetched_at, expires_at = excluded.expires_at""",
                    (key, q, json.dumps({"items": items}, ensure_ascii=False), fetched_at, expires_at),
                )
            self._record_rate(conn, ck, "news", now_ms)
            self._send_json({"ok": True, "q": q, "cached": False, "fetchedAt": fetched_at, "notice": notice, "items": items})
        finally:
            conn.close()

    def _fetch_naver_live(self, q: str) -> list[dict]:
        import urllib.request

        def clean(s, maxlen):
            t = re.sub(r"<[^>]*>", "", str(s or ""))
            for a, b in (("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'"), ("&lt;", "<"), ("&gt;", ">"), ("&nbsp;", " "), ("&amp;", "&")):
                t = t.replace(a, b)
            t = re.sub(r"\s+", " ", t).strip()
            return (t[: maxlen - 1].rstrip() + "…") if len(t) > maxlen else t

        import json as _json
        items: list[dict] = []
        for url, kind in (
            ("https://openapi.naver.com/v1/search/news.json", "news"),
            ("https://openapi.naver.com/v1/search/blog.json", "blog"),
        ):
            try:
                params = urllib.parse.urlencode({"query": q, "display": 4, "sort": "date"})
                req = urllib.request.Request(url + "?" + params, headers={
                    "X-Naver-Client-Id": self.server.naver_client_id,
                    "X-Naver-Client-Secret": self.server.naver_client_secret,
                })
                with urllib.request.urlopen(req, timeout=15) as res:
                    data = _json.loads(res.read().decode("utf-8"))
                for it in (data.get("items") or []):
                    if kind == "news":
                        items.append({"kind": "news", "title": clean(it.get("title"), 110), "description": clean(it.get("description"), 140),
                                      "link": it.get("originallink") or it.get("link") or "", "source": "뉴스", "date": ""})
                    else:
                        items.append({"kind": "blog", "title": clean(it.get("title"), 110), "description": clean(it.get("description"), 140),
                                      "link": it.get("link") or "", "source": clean(it.get("bloggername"), 30) or "블로그", "date": ""})
            except Exception:
                continue
        return [it for it in items if it.get("link")]

    # ── POST 라우트 ──
    def _api_view(self):
        body = self._read_json()
        if body is None:
            self._send_json({"ok": False, "error": "invalid_json"}, 400)
            return
        cid = str(body.get("complex_id") or "")
        c = BY_ID.get(cid)
        if not c:
            self._send_json({"ok": False, "error": "unknown_complex"}, 404)
            return
        now_ms = self._now_ms()
        ck = self._client_key()
        day = kst_day_key(now_ms)
        conn = self._db()
        try:
            if not self._check_rate(conn, ck, "view", now_ms):
                self._send_json({"ok": False, "error": "rate_limited"}, 429)
                return
            conn.execute(
                """INSERT INTO views_daily (day, complex_id, name, dong, sigungu, views) VALUES (?, ?, ?, ?, ?, 1)
                   ON CONFLICT(day, complex_id) DO UPDATE SET views = views + 1""",
                (day, cid, c["name"], c["dong"], c["sigungu"]),
            )
            conn.commit()
            self._record_rate(conn, ck, "view", now_ms)
        finally:
            conn.close()
        self._send_json({"ok": True, "day": day, "complex_id": cid})

    def _api_vote(self):
        body = self._read_json()
        if body is None:
            self._send_json({"ok": False, "error": "invalid_json"}, 400)
            return
        cid = str(body.get("complex_id") or "")
        if cid not in BY_ID:
            self._send_json({"ok": False, "error": "unknown_complex"}, 404)
            return
        choice = normalize_choice(body.get("choice"))
        if not choice:
            self._send_json({"ok": False, "error": "invalid_choice"}, 400)
            return
        if isinstance(body.get("website"), str) and body["website"].strip() != "":
            self._send_json({"ok": False, "error": "spam"}, 400)
            return
        now_ms = self._now_ms()
        ck = self._client_key()
        conn = self._db()
        try:
            if not self._check_rate(conn, ck, "vote", now_ms):
                self._send_json({"ok": False, "error": "rate_limited"}, 429)
                return
            voter = valid_voter(body.get("voter"))
            voter_key = sha256_hex(f"apt-vote:{self._client_ip()}:{cid}:{voter}")[:24]
            now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
            conn.execute(
                """INSERT INTO votes (complex_id, choice, voter_key, day, created_at) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(complex_id, voter_key) DO UPDATE SET choice = excluded.choice, day = excluded.day, created_at = excluded.created_at""",
                (cid, choice, voter_key, kst_day_key(now_ms), utc_iso(now)),
            )
            conn.commit()
            self._record_rate(conn, ck, "vote", now_ms)
            votes = self._load_vote_counts(conn, cid)
        finally:
            conn.close()
        self._send_json({"ok": True, "complex_id": cid, "choice": choice, "votes": votes})

    def _api_review_create(self):
        body = self._read_json()
        if body is None:
            self._send_json({"ok": False, "error": "invalid_json"}, 400)
            return
        valid = validate_review(body)
        if not valid["ok"]:
            status = 404 if valid["error"] == "unknown_complex" else 400
            self._send_json({"ok": False, "error": valid["error"]}, status)
            return
        v = valid["value"]
        now_ms = self._now_ms()
        ck = self._client_key()
        now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
        now_iso = utc_iso(now)
        conn = self._db()
        try:
            if not self._check_rate(conn, ck, "review", now_ms):
                self._send_json({"ok": False, "error": "rate_limited"}, 429)
                return
            pw_hash = sha256_hex("apt-review:" + v["complex_id"] + ":" + v["password"])
            cur = conn.execute(
                "INSERT INTO reviews (complex_id, nickname, body, pw_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (v["complex_id"], v["nickname"], v["body"], pw_hash, now_iso),
            )
            conn.commit()
            rid = cur.lastrowid
            self._record_rate(conn, ck, "review", now_ms)
        finally:
            conn.close()
        self._send_json({"ok": True, "item": {"id": rid, "nickname": v["nickname"], "body": v["body"], "created_at": now_iso}}, 201)

    def _api_review_delete(self):
        body = self._read_json()
        if body is None:
            self._send_json({"ok": False, "error": "invalid_json"}, 400)
            return
        cid = str(body.get("complex_id") or "")
        try:
            rid = int(body.get("id"))
        except (TypeError, ValueError):
            rid = 0
        pw = str(body.get("password") or "").strip()
        if cid not in BY_ID:
            self._send_json({"ok": False, "error": "unknown_complex"}, 404)
            return
        if rid <= 0:
            self._send_json({"ok": False, "error": "invalid_payload"}, 400)
            return
        if not PASSWORD_RE.match(pw):
            self._send_json({"ok": False, "error": "password_format"}, 400)
            return
        conn = self._db()
        try:
            row = conn.execute("SELECT id, complex_id, pw_hash FROM reviews WHERE id = ? AND complex_id = ?", (rid, cid)).fetchone()
            if not row:
                self._send_json({"ok": False, "error": "not_found"}, 404)
                return
            if sha256_hex("apt-review:" + cid + ":" + pw) != row["pw_hash"]:
                self._send_json({"ok": False, "error": "wrong_password"}, 403)
                return
            conn.execute("DELETE FROM reviews WHERE id = ? AND complex_id = ?", (rid, cid))
            conn.commit()
        finally:
            conn.close()
        self._send_json({"ok": True, "deleted": rid})

    # ── 정적 파일 ──
    def _serve_static(self, path: str, head: bool = False):
        rel = path.lstrip("/")
        if rel == "":
            rel = "index.html"
        candidates = [rel]
        if rel.endswith("/"):
            candidates = [rel + "index.html"]
        elif "." not in pathlib.Path(rel).name:
            candidates.append(rel + ".html")
            candidates.append(rel + "/index.html")
        target = None
        for cand in candidates:
            p = (PUBLIC / cand).resolve()
            if PUBLIC.resolve() in p.parents and p.is_file():
                target = p
                break
        if target is None:
            not_found = PUBLIC / "404.html"
            if not_found.is_file():
                data = not_found.read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if not head:
                    self.wfile.write(data)
                return
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            if not head:
                self.wfile.write(b"404 Not Found")
            return
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "application/xml"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if not head:
            self.wfile.write(data)


def create_server(port: int = 0, db_path: pathlib.Path | str | None = None, fresh: bool = True,
                  adsense_enabled: bool = True, runtime: str = "local-sqlite", now_ms: int | None = None,
                  naver_client_id: str = "", naver_client_secret: str = "", naver_fetcher=None,
                  live_active: bool = False) -> AptPriceServer:
    db = pathlib.Path(db_path) if db_path else DEFAULT_DB
    if fresh and db.exists():
        db.unlink()
    init_db(db, fresh=True)
    return AptPriceServer(("127.0.0.1", port), db, adsense_enabled=adsense_enabled, runtime=runtime,
                          now_ms=now_ms, naver_client_id=naver_client_id, naver_client_secret=naver_client_secret,
                          naver_fetcher=naver_fetcher, live_active=live_active)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8793)
    ap.add_argument("--db", type=str, default=str(DEFAULT_DB))
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--no-ads", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    srv = create_server(port=args.port, db_path=args.db, fresh=args.fresh, adsense_enabled=not args.no_ads)
    srv.quiet = not args.verbose
    print(f"apt-price local server: http://127.0.0.1:{srv.server_address[1]}  db={args.db}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
