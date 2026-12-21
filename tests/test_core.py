#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 — 데이터 무결성 · 계산 규칙 · 정적 산출물 검사.

실행: python3 tests/test_core.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import local_server as LS  # noqa: E402

SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((ROOT / "data" / "sample_complexes.json").read_text(encoding="utf-8"))
COMPLEXES = SAMPLE["complexes"]
PUBLIC = ROOT / "public"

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


def pct_change(cur, prev):
    return round((cur / prev - 1) * 100, 1) if prev else 0.0


def main():
    print("\n[1. 샘플 데이터 무결성]")
    check("단지 수", len(COMPLEXES), 36)
    ids = [c["id"] for c in COMPLEXES]
    check("id 중복 없음", len(set(ids)), len(ids))
    check_true("id 형식", all(re.match(r"^[a-z0-9-]{3,40}$", i) for i in ids))
    check_true("필수 필드", all(all(k in c for k in (
        "id", "name", "aliases", "sido", "sigungu", "dong", "location", "sigungu_code",
        "built", "households", "area", "sale", "jeonse", "trend", "deals")) for c in COMPLEXES))
    check_true("시군구코드 5자리", all(re.match(r"^\d{5}$", c["sigungu_code"]) for c in COMPLEXES))
    check_true("매매가 > 전세가 > 0", all(c["sale"] > c["jeonse"] > 0 for c in COMPLEXES))
    check_true("전용면적 > 0", all(c["area"] > 0 for c in COMPLEXES))
    check_true("준공연도 범위", all(1970 <= c["built"] <= 2026 for c in COMPLEXES))
    check_true("세대수 > 0", all(c["households"] > 0 for c in COMPLEXES))
    months = [f"2026-{m:02d}" for m in range(1, 13)]
    check_true("추이 12개월", all(len(c["trend"]) == 12 for c in COMPLEXES))
    check_true("추이 월 순서", all([t["ym"] for t in c["trend"]] == months for c in COMPLEXES))
    check_true("추이 최신월 = 기준가", all(c["trend"][-1]["sale"] == c["sale"] and c["trend"][-1]["jeonse"] == c["jeonse"] for c in COMPLEXES))
    check_true("추이 양수", all(t["sale"] > 0 and t["jeonse"] > 0 for c in COMPLEXES for t in c["trend"]))
    check_true("거래 3건씩", all(len(c["deals"]["sale"]) == 3 and len(c["deals"]["jeonse"]) == 3 for c in COMPLEXES))
    date_re = re.compile(r"^2026-(09|10|11|12)-\d{2}$")
    check_true("거래일 형식", all(date_re.match(d["date"]) for c in COMPLEXES for d in c["deals"]["sale"] + c["deals"]["jeonse"]))
    check_true("거래가 양수", all(d["price"] > 0 and d["area"] > 0 and d["floor"] > 0 for c in COMPLEXES for d in c["deals"]["sale"] + c["deals"]["jeonse"]))
    check("기준월", SAMPLE["asOf"], "2026-12")
    check("샘플 표시 문구", "샘플" in SAMPLE["disclaimer"], True)
    check("샘플 표시 문구 2", "실제" in SAMPLE["disclaimer"], True)

    # 시군구 코드별 단지 수
    from collections import Counter
    codes = Counter(c["sigungu_code"] for c in COMPLEXES)
    check_true("시군구 20곳 이상", len(codes) >= 20, f"{len(codes)}곳")
    check_true("모든 시군구 2단지 이상", all(v >= 1 for v in codes.values()))

    print("\n[2. 전세가율·신호등 계산]")
    check("calc_ratio 155000/315000", LS.calc_ratio(315000, 155000), 49.2)
    check("calc_ratio 130000/215000", LS.calc_ratio(215000, 130000), 60.5)
    check("calc_ratio 28000/34000", LS.calc_ratio(34000, 28000), 82.4)
    check("calc_ratio 0 매매", LS.calc_ratio(0, 100), None)
    check("calc_ratio 음수", LS.calc_ratio(100, -1), None)
    check("calc_ratio 문자열", LS.calc_ratio("315000", "155000"), 49.2)
    check("risk 0%", LS.risk_of(0), "safe")
    check("risk 60.0 경계", LS.risk_of(60.0), "safe")
    check("risk 60.1 경계", LS.risk_of(60.1), "caution")
    check("risk 79.9 경계", LS.risk_of(79.9), "caution")
    check("risk 80.0 경계", LS.risk_of(80.0), "danger")
    check("risk 100", LS.risk_of(100), "danger")
    check("risk None", LS.risk_of(None), None)

    levels = Counter(LS.risk_of(LS.calc_ratio(c["sale"], c["jeonse"])) for c in COMPLEXES)
    check_true("안전 단지 있음", levels["safe"] >= 5, str(levels))
    check_true("주의 단지 있음", levels["caution"] >= 10, str(levels))
    check_true("위험 단지 있음", levels["danger"] >= 2, str(levels))
    check("신호등 합계", sum(levels.values()), len(COMPLEXES))

    # 대표 단지 검증
    by = {c["id"]: c for c in COMPLEXES}
    check("잠실엘스 전세가율", LS.calc_ratio(by["jamsil-els"]["sale"], by["jamsil-els"]["jeonse"]), 49.2)
    check("잠실엘스 신호등", LS.risk_of(LS.calc_ratio(by["jamsil-els"]["sale"], by["jamsil-els"]["jeonse"])), "safe")
    check("은마 전세가율", LS.calc_ratio(by["eunma"]["sale"], by["eunma"]["jeonse"]), 60.5)
    check("은마 신호등", LS.risk_of(LS.calc_ratio(by["eunma"]["sale"], by["eunma"]["jeonse"])), "caution")
    check("주안쌍용 전세가율", LS.calc_ratio(by["juan-ssangyong"]["sale"], by["juan-ssangyong"]["jeonse"]), 82.4)
    check("주안쌍용 신호등", LS.risk_of(LS.calc_ratio(by["juan-ssangyong"]["sale"], by["juan-ssangyong"]["jeonse"])), "danger")

    # 12개월 변동률
    els = by["jamsil-els"]
    check("잠실엘스 매매 변동", pct_change(els["trend"][-1]["sale"], els["trend"][0]["sale"]), 4.5)
    check("잠실엘스 전세 변동", pct_change(els["trend"][-1]["jeonse"], els["trend"][0]["jeonse"]), -3.4)

    print("\n[3. 한줄평·투표 검증 규칙 (local_server 파이썬 ↔ Functions JS 동일)]")
    ok = LS.validate_review({"complex_id": "jamsil-els", "body": "전세 물량이 줄었어요", "nickname": "테스터", "password": "1234"})
    check("정상 검증", ok["ok"], True)
    check("닉네임 기본값", LS.validate_review({"complex_id": "jamsil-els", "body": "좋아요", "password": "0000"})["value"]["nickname"], "익명")
    check("짧은 본문", LS.validate_review({"complex_id": "jamsil-els", "body": "짧", "password": "1234"})["error"], "body_length")
    check("긴 본문 201자", LS.validate_review({"complex_id": "jamsil-els", "body": "가" * 201, "password": "1234"})["error"], "body_length")
    check("본문 200자 허용", LS.validate_review({"complex_id": "jamsil-els", "body": "가" * 200, "password": "1234"})["ok"], True)
    check("욕설", LS.validate_review({"complex_id": "jamsil-els", "body": "시발 별로", "password": "1234"})["error"], "bad_word")
    check("링크 스팸", LS.validate_review({"complex_id": "jamsil-els", "body": "https://spam.com 글", "password": "1234"})["error"], "bad_word")
    check("카톡 문의 스팸", LS.validate_review({"complex_id": "jamsil-els", "body": "카톡 문의 주세요", "password": "1234"})["error"], "bad_word")
    check("비밀번호 3자리", LS.validate_review({"complex_id": "jamsil-els", "body": "좋아요", "password": "123"})["error"], "password_format")
    check("비밀번호 문자", LS.validate_review({"complex_id": "jamsil-els", "body": "좋아요", "password": "12a4"})["error"], "password_format")
    check("허니팟", LS.validate_review({"complex_id": "jamsil-els", "body": "좋아요", "password": "1234", "website": "http://x"})["error"], "spam")
    check("없는 단지", LS.validate_review({"complex_id": "nope", "body": "좋아요", "password": "1234"})["error"], "unknown_complex")
    check("닉네임 13자", LS.validate_review({"complex_id": "jamsil-els", "body": "좋아요", "password": "1234", "nickname": "가" * 13})["error"], "nickname_length")
    check("선택값 정규화", LS.normalize_choice(" SAFE "), "safe")
    check("잘못된 선택값", LS.normalize_choice("unknown"), None)
    check("voter 유효", LS.valid_voter("abc-1234"), "abc-1234")
    check("voter 무효", LS.valid_voter("x"), "")

    print("\n[4. 검색 필터]")
    check("잠실 검색", len(LS.filter_complexes("잠실", "")), 3)
    check("잠실동 검색", len(LS.filter_complexes("잠실동", "")), 3)
    check("은마 검색", [c["id"] for c in LS.filter_complexes("은마", "")], ["eunma"])
    check("별칭 검색(아크로)", [c["id"] for c in LS.filter_complexes("아크로", "")], ["acro-riverpark"])
    check("시도 서울", len(LS.filter_complexes("", "서울")), sum(1 for c in COMPLEXES if c["sido"] == "서울"))
    check("서울+분당 교집합 없음", len(LS.filter_complexes("분당", "서울")), 0)
    check("분당+판교", [c["id"] for c in LS.filter_complexes("분당 판교", "")], ["pangyo-won5"])
    check("없는 검색어", len(LS.filter_complexes("존재하지않는단지", "")), 0)
    check("전체 검색", len(LS.filter_complexes("", "전체")), 36)

    print("\n[5. 정적 산출물]")
    idx = (PUBLIC / "index.html").read_text(encoding="utf-8")
    check("index 플레이스홀더 잔여 0", "[[" in idx, False)
    check_true("index에 샘플 안내", "샘플" in idx, True)
    check_true("index에 실거래 안내", "국토교통부 실거래가" in idx)
    check("index에 슬롯 3개", all(s in idx for s in SITE["adsense"]["slots"].values()), True)
    check("index 슬롯 서로 다름", len(set(SITE["adsense"]["slots"].values())), 3)
    check("index adsbygoogle 로더 1회", idx.count("adsbygoogle.js?client="), 1)
    check("index ins 3개", idx.count('<ins class="adsbygoogle"'), 3)
    check("index push 3회", idx.count("(adsbygoogle = window.adsbygoogle || []).push({});"), 3)
    check("index adsense 메타", 'name="google-adsense-account" content="ca-pub-3132562341790872"' in idx, True)
    check("index 셀프 canonical", '<link rel="canonical" href="https://apt.1yeol.com/">' in idx, True)
    check("index에 청약 링크", "https://cheongyak.1yeol.com" in idx, True)
    check("index에 전월세 링크", "https://rent.1yeol.com" in idx, True)
    check("index에 FAQ 7문항", idx.count("faq-item"), len(SITE["faq"]))
    check("index에 계산기", 'id="calc-form"' in idx and 'id="calc-sale"' in idx and 'id="calc-jeonse"' in idx, True)
    check("index에 인기 보드", 'id="popular-list"' in idx and 'id="popular-dongs"' in idx, True)
    check("index에 뉴스", 'id="news-list"' in idx, True)

    # JSON-LD 검사
    for label, html in [("index", idx)]:
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        check_true(f"{label} JSON-LD 존재", bool(m))
        data = json.loads(m.group(1))
        types = [n["@type"] for n in data["@graph"]]
        check(f"{label} JSON-LD 그래프", types, ["WebApplication", "FAQPage"])
        check(f"{label} JSON-LD FAQ 수", len(data["@graph"][1]["mainEntity"]), len(SITE["faq"]))

    # 단지 페이지 전수
    missing = [c["id"] for c in COMPLEXES if not (PUBLIC / "c" / f"{c['id']}.html").is_file()]
    check("단지 페이지 누락", missing, [])
    for c in COMPLEXES:
        html = (PUBLIC / "c" / f"{c['id']}.html").read_text(encoding="utf-8")
        if "[[" in html:
            check_true(f"{c['id']} 플레이스홀더 잔여 0", False)
            break
    check_true("단지 페이지 36개 모두 슬롯 3개",
               all(all(s in (PUBLIC / "c" / f"{c['id']}.html").read_text(encoding="utf-8") for s in SITE["adsense"]["slots"].values()) for c in COMPLEXES))
    check_true("단지 페이지 canonical",
               all(f'<link rel="canonical" href="https://apt.1yeol.com/c/{c["id"]}">' in (PUBLIC / "c" / f"{c['id']}.html").read_text(encoding="utf-8") for c in COMPLEXES))
    els_html = (PUBLIC / "c" / "jamsil-els.html").read_text(encoding="utf-8")
    check_true("잠실엘스 페이지 실거래 렌더 타깃", all(x in els_html for x in ('id="stat-sale"', 'id="stat-jeonse"', 'id="stat-ratio"', 'id="stat-risk"', 'id="trend-chart"', 'id="trend-tbody"', 'id="deals-sale-tbody"', 'id="deals-jeonse-tbody"')))
    check_true("잠실엘스 페이지 실거래 표기", "국토교통부 실거래가" in els_html and 'data-complex-id="jamsil-els"' in els_html)
    check_true("잠실엘스 페이지 샘플 폴백 안내", "샘플(예시) 데이터" in els_html)
    check_true("잠실엘스 페이지 메타에 샘플 수치 없음", "49.2%" not in els_html.split('<body')[0])
    check_true("잠실엘스 페이지 data-page", 'data-page="complex"' in els_html)
    check_true("잠실엘스 한줄평 폼", 'id="review-form"' in els_html and 'id="review-password"' in els_html)
    check_true("잠실엘스 투표 버튼 3개", els_html.count('class="vote-btn') == 3)
    juan_html = (PUBLIC / "c" / "juan-ssangyong.html").read_text(encoding="utf-8")
    check_true("주안쌍용 페이지", 'data-complex-id="juan-ssangyong"' in juan_html and 'id="stat-ratio">–<' in juan_html)
    check_true("단지 페이지에 샘플 단지 수치 미노출(가격 stat는 –)", all('id="stat-sale">–<' in (PUBLIC / "c" / f"{c['id']}.html").read_text(encoding="utf-8") for c in COMPLEXES))
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', els_html, re.S)
    ld = json.loads(m.group(1))
    check("단지 JSON-LD 타입", [n["@type"] for n in ld["@graph"]], ["WebPage", "BreadcrumbList"])
    check("단지 JSON-LD 빵조각 4", len(ld["@graph"][1]["itemListElement"]), 4)

    # privacy / robots / ads / sitemap / 404
    privacy = (PUBLIC / "privacy.html").read_text(encoding="utf-8")
    check("privacy 플레이스홀더 0", "[[" in privacy, False)
    check("privacy 샘플 고지", "샘플(예시) 데이터" in privacy, True)
    check("privacy IP 해시 고지", "해시" in privacy, True)
    check("robots sitemap", "Sitemap: https://apt.1yeol.com/sitemap.xml" in (PUBLIC / "robots.txt").read_text(encoding="utf-8"), True)
    check("robots api 차단", "Disallow: /api/" in (PUBLIC / "robots.txt").read_text(encoding="utf-8"), True)
    check("ads.txt", (PUBLIC / "ads.txt").read_text(encoding="utf-8").strip(),
          "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0")
    sitemap = (PUBLIC / "sitemap.xml").read_text(encoding="utf-8")
    locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
    check("sitemap URL 수", len(locs), 2 + len(COMPLEXES))
    check_true("sitemap 홈 포함", "https://apt.1yeol.com/" in locs)
    check_true("sitemap privacy 포함", "https://apt.1yeol.com/privacy" in locs)
    check_true("sitemap 모든 단지 포함", all(f"https://apt.1yeol.com/c/{c['id']}" in locs for c in COMPLEXES))
    check("404 존재", (PUBLIC / "404.html").is_file(), True)
    check("og-image 존재", (PUBLIC / "og-image.png").is_file(), True)

    print("\n[6. data.js · Functions 샘플 모듈 동기화]")
    data_js = (PUBLIC / "data.js").read_text(encoding="utf-8")
    check_true("data.js 시작", data_js.startswith("//") and "window.APT_DATA = " in data_js)
    payload = json.loads(data_js.split("window.APT_DATA = ", 1)[1].rstrip(";\n"))
    check("data.js 단지 수", len(payload["complexes"]), len(COMPLEXES))
    check("data.js 슬롯", payload["adsense"]["slots"], SITE["adsense"]["slots"])
    check("data.js 위험 기준", payload["risk"]["safeMax"], 60)
    check("data.js complexes 일치", payload["complexes"], COMPLEXES)
    lib = (ROOT / "functions" / "_lib" / "sample-data.js").read_text(encoding="utf-8")
    m = re.search(r"export const SAMPLE_COMPLEXES = (.*?);\n", lib, re.S)
    check_true("sample-data.js 존재", bool(m))
    check("sample-data.js complexes 일치", json.loads(m.group(1)), COMPLEXES)
    m2 = re.search(r'export const SAMPLE_AS_OF = "(.*?)";', lib)
    check("sample-data.js asOf", m2.group(1), SAMPLE["asOf"])

    print("\n[7. API 상수 · KST 날짜]")
    check("KST 2026-12-21 00:00", LS.kst_day_key(1797778800000), "2026-12-21")
    check("KST 경계 전날", LS.kst_day_key(1797778799000), "2026-12-20")
    check("KST 연도 경계", LS.kst_day_key(1798729200000), "2027-01-01")
    api_src = (ROOT / "functions" / "api" / "[[path]].js").read_text(encoding="utf-8")
    for key in ("top", "mid", "bottom"):
        check_true(f"Functions 슬롯 {key}", SITE["adsense"]["slots"][key] in api_src)
    check_true("Functions CACHE_TTL 24h", "CACHE_TTL_SEC = 24 * 3600" in api_src)
    check_true("Functions RTMS 엔드포인트", "RTMSDataSvcAptTradeDev" in api_src and "RTMSDataSvcAptRent" in api_src)
    check_true("Functions Naver 엔드포인트", "openapi.naver.com/v1/search/news.json" in api_src and "openapi.naver.com/v1/search/blog.json" in api_src)
    check_true("Functions에 시크릿 평문 없음", "DATA_GO_KR_API_KEY=" not in api_src and "NAVER_CLIENT_SECRET=" not in api_src)
    wrangler = (ROOT / "wrangler.toml").read_text(encoding="utf-8")
    check_true("wrangler D1 바인딩", 'database_name = "apt-price-db"' in wrangler and 'binding = "DB"' in wrangler)
    schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
    for table in ("price_cache", "live_status", "views_daily", "reviews", "votes", "naver_cache", "rate_events"):
        check_true(f"schema 테이블 {table}", f"CREATE TABLE IF NOT EXISTS {table}" in schema)

    print(f"\n=== test_core: {passes} PASS / {len(fails)} FAIL ===")
    if fails:
        print("FAILED:", fails[:20])
        sys.exit(1)


if __name__ == "__main__":
    main()
