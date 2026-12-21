#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 — 로컬 API 서버(SQLite D1 에뮬레이션) 왕복 테스트.

실행: python3 tests/test_api.py
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import create_server, reset_baseline  # noqa: E402

SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SLOTS = SITE["adsense"]["slots"]
T0 = int(datetime(2026, 12, 21, 3, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)  # 2026-12-21 12:00 KST
HOUR = 3600 * 1000
DAY = 24 * HOUR

passes = 0
fails: list[str] = []


def check(name, got, want):
    global passes
    if got == want:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}: {got!r} (기대 {want!r})")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http(base, path, method="GET", body=None, headers=None, raw=None):
    h = {"User-Agent": "Mozilla/5.0 apt-price-test"}
    if headers:
        h.update(headers)
    data = None
    if raw is not None:
        data = raw
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, method=method, headers=h)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=20) as res:
            text = res.read().decode("utf-8", errors="replace")
            ctype = res.headers.get("Content-Type", "")
            return res.status, ctype, text
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", errors="replace")
        return e.code, e.headers.get("Content-Type", ""), text


def jget(base, path, **kw):
    code, _, text = http(base, path, **kw)
    try:
        return code, json.loads(text)
    except Exception:
        return code, {"_raw": text[:200]}


def stub_fetcher(q):
    return [
        {"kind": "news", "title": f"{q} 뉴스 1", "description": "설명", "link": "https://example.com/n1", "source": "뉴스", "date": "2026-12-21"},
        {"kind": "news", "title": f"{q} 뉴스 2", "description": "설명", "link": "https://example.com/n2", "source": "뉴스", "date": "2026-12-20"},
        {"kind": "blog", "title": f"{q} 블로그 1", "description": "설명", "link": "https://example.com/b1", "source": "블로그A", "date": "2026-12-19"},
    ]


def main():
    db_path = ROOT / "tmp" / "apt-test-api.db"
    db_path.parent.mkdir(exist_ok=True)
    srv = create_server(port=0, db_path=db_path, fresh=True, now_ms=T0, naver_fetcher=stub_fetcher)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()

    def reset():
        reset_baseline(db_path)
        srv.now_ms = T0

    try:
        print("\n[1. health · config · 라우팅]")
        code, d = jget(base, "/api/health")
        check("health 200", code, 200)
        check("health ok", d.get("ok"), True)
        check("health db", d.get("db"), "ok")
        code, cfg = jget(base, "/api/config")
        check("config 200", code, 200)
        check("config dataMode", cfg.get("dataMode"), "sample")
        check("config rtmsActive", cfg.get("rtmsActive"), False)
        check("config naverConfigured", cfg.get("naverConfigured"), True)
        check("config adsense slots", cfg.get("adsense", {}).get("slots"), SLOTS)
        check("config adsense enabled", cfg.get("adsense", {}).get("enabled"), True)
        check("config thresholds", cfg.get("thresholds"), {"safeMax": 60, "dangerMin": 80})
        check_true("config 샘플 안내", "샘플" in cfg.get("dataNotice", ""))
        code, d = jget(base, "/api/unknown")
        check("없는 경로 404", code, 404)
        code, d = jget(base, "/api/health", method="POST", body={})
        check("POST health 405", code, 405)
        code, d = jget(base, "/api/config", method="POST", body={})
        check("POST config 405", code, 405)
        code, d = jget(base, "/api/nope", method="POST", body={})
        check("POST unknown 404", code, 404)

        print("\n[2. 단지 검색 API]")
        code, d = jget(base, "/api/complexes")
        check("전체 36", d.get("count"), 36)
        check("items 36", len(d.get("items", [])), 36)
        code, d = jget(base, "/api/complexes?q=" + urllib.parse.quote("잠실"))
        check("잠실 3", d.get("count"), 3)
        code, d = jget(base, "/api/complexes?q=" + urllib.parse.quote("은마"))
        check("은마 1", [x["id"] for x in d.get("items", [])], ["eunma"])
        seoul = sum(1 for c in json.loads((ROOT / "data" / "sample_complexes.json").read_text(encoding="utf-8"))["complexes"] if c["sido"] == "서울")
        code, d = jget(base, "/api/complexes?sido=" + urllib.parse.quote("서울"))
        check("서울 수", d.get("count"), seoul)
        code, d = jget(base, "/api/complexes?q=" + urllib.parse.quote("분당") + "&sido=" + urllib.parse.quote("서울"))
        check("서울+분당 0", d.get("count"), 0)
        item = d.get("items") if d.get("items") else jget(base, "/api/complexes?q=" + urllib.parse.quote("잠실엘스"))[1]["items"][0]
        check("summary ratio", item["ratio"], 49.2)

        print("\n[3. 단지 상세 · 24시간 캐시]")
        code, d = jget(base, "/api/complex/jamsil-els")
        check("복합 200", code, 200)
        check("dataMode sample", d.get("dataMode"), "sample")
        check_true("샘플 안내", "샘플" in d.get("notice", ""))
        check("price sale", d["price"]["sale"], 315000)
        check("price jeonse", d["price"]["jeonse"], 155000)
        check("price ratio", d["price"]["ratio"], 49.2)
        check("price risk", d["price"]["risk"], "safe")
        check("price riskLabel", d["price"]["riskLabel"], "안전")
        check("trend 12", len(d["trend"]), 12)
        check("deals sale 3", len(d["deals"]["sale"]), 3)
        check("deals jeonse 3", len(d["deals"]["jeonse"]), 3)
        check("cache key", d["cache"]["key"], "11710:2026-12")
        check("cache source", d["cache"]["source"], "sample")
        check("cache hit 첫 요청 false", d["cache"]["hit"], False)
        check("cache ttl", d["cache"]["ttlSec"], 86400)
        exp = datetime.fromisoformat(d["cache"]["expiresAt"].replace("Z", "+00:00")).timestamp() * 1000
        check("cache 만료 = +24h", int(exp), T0 + DAY)
        check("votes 초기", d["votes"], {"safe": 0, "caution": 0, "danger": 0, "total": 0})
        check("live configured", d["live"]["configured"], False)
        code, d2 = jget(base, "/api/complex/jamsil-els")
        check("cache hit 두번째 true", d2["cache"]["hit"], True)
        srv.now_ms = T0 + DAY - 1000
        code, d3 = jget(base, "/api/complex/jamsil-els")
        check("만료 1초 전 hit", d3["cache"]["hit"], True)
        srv.now_ms = T0 + DAY + 1000
        code, d4 = jget(base, "/api/complex/jamsil-els")
        check("만료 후 miss", d4["cache"]["hit"], False)
        exp2 = datetime.fromisoformat(d4["cache"]["expiresAt"].replace("Z", "+00:00")).timestamp() * 1000
        check("새 만료 = now+24h", int(exp2), T0 + DAY + 1000 + DAY)
        # DB에 캐시 행이 실제로 있는지
        conn = sqlite3.connect(db_path)
        rows = conn.execute("SELECT cache_key, source, deal_ym FROM price_cache").fetchall()
        conn.close()
        check("price_cache 행", rows, [("11710:2026-12", "sample", "2026-12")])
        code, d = jget(base, "/api/complex/does-not-exist")
        check("없는 단지 404", code, 404)
        reset()

        print("\n[4. 조회 기록 · 오늘 많이 본 동네/단지]")
        code, d = jget(base, "/api/popular")
        check("초기 popular today 빈 목록", d["today"]["items"], [])
        check("초기 popular week 빈 목록", d["week"]["items"], [])
        code, d = jget(base, "/api/view", method="POST", body={"complex_id": "jamsil-els"})
        check("view 200", code, 200)
        check("view ok", d.get("ok"), True)
        check("view day KST", d.get("day"), "2026-12-21")
        jget(base, "/api/view", method="POST", body={"complex_id": "jamsil-els"})
        jget(base, "/api/view", method="POST", body={"complex_id": "eunma"})
        jget(base, "/api/view", method="POST", body={"complex_id": "jamsil-ricenz"})
        code, d = jget(base, "/api/popular")
        check("오늘 1위 잠실엘스 2회", (d["today"]["items"][0]["complex_id"], d["today"]["items"][0]["views"]), ("jamsil-els", 2))
        check("오늘 단지 3개", len(d["today"]["items"]), 3)
        check("오늘 동네 1위 잠실동 3회", (d["today"]["dongs"][0]["dong"], d["today"]["dongs"][0]["views"]), ("잠실동", 3))
        check("주간 1위 잠실엘스", d["week"]["items"][0]["complex_id"], "jamsil-els")
        check("인기 단지 이름", d["today"]["items"][0]["name"], "잠실엘스")
        code, d = jget(base, "/api/view", method="POST", body={"complex_id": "nope"})
        check("view 없는 단지 404", code, 404)
        code = http(base, "/api/view", method="POST", raw=b"not-json")[0]
        check("view invalid json 400", code, 400)
        # 다음 날: 오늘 비고 주간에는 남는다
        srv.now_ms = T0 + DAY
        code, d = jget(base, "/api/popular")
        check("다음 날 today 빈 목록", d["today"]["items"], [])
        check("다음 날 week 유지", d["week"]["items"][0]["complex_id"], "jamsil-els")
        check("다음 날 day", d["day"], "2026-12-22")
        # 속도 제한: 조회 240건 초과
        srv.now_ms = T0
        conn = sqlite3.connect(db_path)
        for i in range(240):
            conn.execute("INSERT INTO rate_events (client_key, scope, created_at) VALUES (?, 'view', ?)",
                         (__import__("hashlib").sha256(b"apt-price:127.0.0.1").hexdigest()[:16], "2026-12-21T03:00:00.000Z"))
        conn.commit()
        conn.close()
        code, d = jget(base, "/api/view", method="POST", body={"complex_id": "jamsil-els"})
        check("view rate limit 429", code, 429)
        reset()

        print("\n[5. 투표]")
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "jamsil-els", "choice": "safe", "voter": "voter-aaaa"})
        check("vote 200", code, 200)
        check("vote counts safe 1", d["votes"], {"safe": 1, "caution": 0, "danger": 0, "total": 1})
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "jamsil-els", "choice": "danger", "voter": "voter-aaaa"})
        check("같은 방문자 재투표 → 변경", d["votes"], {"safe": 0, "caution": 0, "danger": 1, "total": 1})
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "jamsil-els", "choice": "caution", "voter": "voter-bbbb"})
        check("다른 방문자 추가", d["votes"], {"safe": 0, "caution": 1, "danger": 1, "total": 2})
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "jamsil-els", "choice": "unknown"})
        check("잘못된 선택 400", code, 400)
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "nope", "choice": "safe"})
        check("없는 단지 404", code, 404)
        code, d = jget(base, "/api/complex/jamsil-els")
        check("상세에 투표 반영", d["votes"], {"safe": 0, "caution": 1, "danger": 1, "total": 2})
        # voter 없이도 1표
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "eunma", "choice": "caution"})
        check("voter 없이 투표", d["votes"]["total"], 1)
        # 속도 제한 30건
        conn = sqlite3.connect(db_path)
        import hashlib
        ck = hashlib.sha256(b"apt-price:127.0.0.1").hexdigest()[:16]
        for i in range(30):
            conn.execute("INSERT INTO rate_events (client_key, scope, created_at) VALUES (?, 'vote', ?)", (ck, "2026-12-21T03:00:00.000Z"))
        conn.commit()
        conn.close()
        code, d = jget(base, "/api/vote", method="POST", body={"complex_id": "eunma", "choice": "safe"})
        check("vote rate limit 429", code, 429)
        reset()

        print("\n[6. 한줄평 CRUD · 검증 · 속도 제한]")
        code, d = jget(base, "/api/reviews", method="POST", body={
            "complex_id": "jamsil-els", "body": "  역세권이라 실수요는 꾸준한데 전세 물량이 줄었어요  ", "nickname": "테스터", "password": "1234"})
        check("리뷰 생성 201", code, 201)
        check("리뷰 ok", d.get("ok"), True)
        rid = d["item"]["id"]
        check("리뷰 body 정리", d["item"]["body"], "역세권이라 실수요는 꾸준한데 전세 물량이 줄었어요")
        check("리뷰 nickname", d["item"]["nickname"], "테스터")
        code, d = jget(base, "/api/reviews?complex_id=jamsil-els")
        check("리뷰 목록 1", d["count"], 1)
        check("리뷰 목록 id", d["items"][0]["id"], rid)
        check_true("리뷰 목록에 pw 없음", "pw_hash" not in d["items"][0] and "password" not in d["items"][0])
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "짧", "password": "1234"})
        check("짧은 글 400", (code, d.get("error")), (400, "body_length"))
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "시발 별로네요", "password": "1234"})
        check("욕설 400", (code, d.get("error")), (400, "bad_word"))
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "https://spam.com 확인", "password": "1234"})
        check("링크 400", (code, d.get("error")), (400, "bad_word"))
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "좋아요", "password": "12"})
        check("비번 형식 400", (code, d.get("error")), (400, "password_format"))
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "좋아요", "password": "1234", "website": "http://x"})
        check("허니팟 400", (code, d.get("error")), (400, "spam"))
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "nope", "body": "좋아요", "password": "1234"})
        check("없는 단지 404", (code, d.get("error")), (404, "unknown_complex"))
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "닉네임 기본값 확인", "password": "0000"})
        check("닉네임 기본값", d["item"]["nickname"], "익명")
        code, d = jget(base, "/api/reviews/delete", method="POST", body={"complex_id": "jamsil-els", "id": rid, "password": "9999"})
        check("틀린 비번 삭제 403", (code, d.get("error")), (403, "wrong_password"))
        code, d = jget(base, "/api/reviews/delete", method="POST", body={"complex_id": "jamsil-els", "id": rid, "password": "1234"})
        check("삭제 200", (code, d.get("deleted")), (200, rid))
        code, d = jget(base, "/api/reviews/delete", method="POST", body={"complex_id": "jamsil-els", "id": rid, "password": "1234"})
        check("이미 삭제 404", code, 404)
        code, d = jget(base, "/api/reviews/delete", method="POST", body={"complex_id": "jamsil-els", "id": 0, "password": "1234"})
        check("id 0 → 400", code, 400)
        code, d = jget(base, "/api/reviews/delete", method="POST", body={"complex_id": "jamsil-els", "id": rid, "password": "12"})
        check("삭제 비번 형식 400", code, 400)
        code, d = jget(base, "/api/reviews/delete", method="POST", body={"complex_id": "nope", "id": 1, "password": "1234"})
        check("삭제 없는 단지 404", code, 404)
        code, d = jget(base, "/api/reviews?complex_id=nope")
        check("목록 없는 단지 404", code, 404)
        # 속도 제한: 1시간 5건
        reset()
        codes = []
        for i in range(6):
            code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": f"좋은 단지입니다 {i}", "password": "1234"})
            codes.append(code)
        check("리뷰 5건 허용 후 429", codes, [201, 201, 201, 201, 201, 429])
        code, d = jget(base, "/api/reviews?complex_id=jamsil-els")
        check("리뷰 5건 저장", d["count"], 5)
        srv.now_ms = T0 + HOUR + 1000
        code, d = jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "한 시간 뒤 다시 작성", "password": "1234"})
        check("1시간 후 재허용", code, 201)
        reset()

        print("\n[7. 뉴스·블로그 (네이버 보조, 24시간 캐시)]")
        code, d = jget(base, "/api/news?q=" + urllib.parse.quote("잠실 아파트"))
        check("news 200", code, 200)
        check("news cached false", d.get("cached"), False)
        check("news items 3", len(d.get("items", [])), 3)
        check("news 첫 항목 kind", d["items"][0]["kind"], "news")
        check("news 제목", d["items"][0]["title"], "잠실 아파트 뉴스 1")
        code, d = jget(base, "/api/news?q=" + urllib.parse.quote("잠실 아파트"))
        check("news 2차 cached true", d.get("cached"), True)
        conn = sqlite3.connect(db_path)
        n_rows = conn.execute("SELECT COUNT(*) FROM naver_cache").fetchone()[0]
        conn.close()
        check("naver_cache 1행", n_rows, 1)
        srv.now_ms = T0 + DAY + 1000
        code, d = jget(base, "/api/news?q=" + urllib.parse.quote("잠실 아파트"))
        check("24시간 후 캐시 만료", d.get("cached"), False)
        code, d = jget(base, "/api/news")
        check("q 없음 400", code, 400)
        srv.now_ms = T0
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM naver_cache")
        conn.commit()
        conn.close()
        # 검색어 정규화(대소문자) 캐시 키
        code, d = jget(base, "/api/news?q=TEST")
        jget(base, "/api/news?q=test")
        code, d = jget(base, "/api/news?q=test")
        check("캐시 키 소문자 정규화", d.get("cached"), True)
        # 속도 제한 60건
        conn = sqlite3.connect(db_path)
        import hashlib
        ck = hashlib.sha256(b"apt-price:127.0.0.1").hexdigest()[:16]
        for i in range(60):
            conn.execute("INSERT INTO rate_events (client_key, scope, created_at) VALUES (?, 'news', ?)", (ck, "2026-12-21T03:00:00.000Z"))
        conn.commit()
        conn.close()
        code, d = jget(base, "/api/news?q=abc")
        check("news rate limit 429", code, 429)
        reset()

        print("\n[8. 뉴스 미설정 서버 폴백]")
        srv2 = create_server(port=0, db_path=db_path.parent / "apt-test-api2.db", fresh=True, now_ms=T0)
        base2 = f"http://127.0.0.1:{srv2.server_address[1]}"
        threading.Thread(target=srv2.serve_forever, daemon=True).start()
        code, cfg2 = jget(base2, "/api/config")
        check("naver 미설정 naverConfigured", cfg2.get("naverConfigured"), False)
        code, d = jget(base2, "/api/news?q=" + urllib.parse.quote("잠실"))
        check("뉴스 미설정 200", code, 200)
        check("뉴스 미설정 items 빈 배열", d.get("items"), [])
        check_true("뉴스 미설정 안내", "설정" in d.get("notice", ""))
        srv2.shutdown()
        srv2.server_close()

        print("\n[9. stats]")
        jget(base, "/api/view", method="POST", body={"complex_id": "jamsil-els"})
        jget(base, "/api/vote", method="POST", body={"complex_id": "jamsil-els", "choice": "safe", "voter": "voter-aaaa"})
        jget(base, "/api/reviews", method="POST", body={"complex_id": "jamsil-els", "body": "통계 확인용 한줄평", "password": "1234"})
        code, d = jget(base, "/api/stats")
        check("stats ok", d.get("ok"), True)
        check("stats complexes", d.get("complexes"), 36)
        check("stats reviews", d.get("reviews"), 1)
        check("stats votes", d.get("votes"), 1)
        check("stats viewsToday", d.get("viewsToday"), 1)
        check("stats day", d.get("day"), "2026-12-21")
        reset()

        print("\n[10. 라이브 모드 표시(승인 후 전환 시 계약 확인)]")
        srv3 = create_server(port=0, db_path=db_path.parent / "apt-test-api3.db", fresh=True, now_ms=T0,
                            naver_fetcher=stub_fetcher, live_active=True)
        base3 = f"http://127.0.0.1:{srv3.server_address[1]}"
        threading.Thread(target=srv3.serve_forever, daemon=True).start()
        code, cfg3 = jget(base3, "/api/config")
        check("live 모드 dataMode", cfg3.get("dataMode"), "live")
        check("live 모드 rtmsActive", cfg3.get("rtmsActive"), True)
        check_true("live 안내", "실거래" in cfg3.get("dataNotice", ""))
        code, d = jget(base3, "/api/complex/jamsil-els")
        check("live 모드 단지 dataMode", d.get("dataMode"), "live")
        check("live 모드 cache source", d["cache"]["source"], "rtms")
        check("live 모드 price 유지", d["price"]["ratio"], 49.2)
        srv3.shutdown()
        srv3.server_close()

        print("\n[11. 정적 파일]")
        code, ctype, text = http(base, "/")
        check("홈 200", code, 200)
        check_true("홈 html", "text/html" in ctype)
        check_true("홈 canonical", '<link rel="canonical" href="https://apt.1yeol.com/">' in text)
        check_true("홈 슬롯 3개", all(s in text for s in SLOTS.values()))
        code, ctype, text = http(base, "/c/jamsil-els")
        check("단지 페이지 200(확장자 없이)", code, 200)
        check_true("단지 페이지 전세가율", "49.2%" in text)
        code, ctype, text = http(base, "/c/juan-ssangyong")
        check("위험 단지 페이지 200", code, 200)
        check_true("위험 단지 렌더 타깃", 'data-complex-id="juan-ssangyong"' in text and 'id="stat-ratio">–<' in text)
        code, ctype, text = http(base, "/privacy")
        check("privacy 200", code, 200)
        code, ctype, text = http(base, "/robots.txt")
        check("robots 200", code, 200)
        check_true("robots sitemap", "Sitemap: https://apt.1yeol.com/sitemap.xml" in text)
        code, ctype, text = http(base, "/sitemap.xml")
        check("sitemap 200", code, 200)
        check("sitemap URL 38", text.count("<loc>"), 38)
        code, ctype, text = http(base, "/ads.txt")
        check("ads.txt 200", code, 200)
        check_true("ads.txt 게시자", "pub-3132562341790872" in text)
        code, ctype, body = http(base, "/og-image.png")
        check("og-image 200", code, 200)
        check_true("og-image png", "image/png" in ctype)
        for p in ("/data.js", "/app.js", "/style.css", "/_headers"):
            code, _, _ = http(base, p)
            check(f"{p} 200", code, 200)
        code, ctype, text = http(base, "/no-such-page")
        check("없는 페이지 404", code, 404)
        check_true("404 html", "404" in text)
        code, ctype, text = http(base, "/", method="HEAD")
        check("HEAD 홈 200", code, 200)
        check("HEAD 본문 없음", text, "")

    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n=== test_api: {passes} PASS / {len(fails)} FAIL ===")
    if fails:
        print("FAILED:", fails[:25])
        sys.exit(1)


if __name__ == "__main__":
    main()
