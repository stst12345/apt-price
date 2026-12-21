#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 — 프론트엔드 코어 JS · Functions 공통 헬퍼 · 정적 HTML 검사 (QuickJS).

실행: python3 tests/test_functions_js.py
"""
from __future__ import annotations

import json
import pathlib
import re

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((ROOT / "data" / "sample_complexes.json").read_text(encoding="utf-8"))
SLOTS = SITE["adsense"]["slots"]
COMPLEXES = SAMPLE["complexes"]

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


def main():
    app_src = (PUBLIC / "app.js").read_text(encoding="utf-8")
    data_src = (PUBLIC / "data.js").read_text(encoding="utf-8")
    api_src = (ROOT / "functions" / "api" / "[[path]].js").read_text(encoding="utf-8")
    lib_src = (ROOT / "functions" / "_lib" / "sample-data.js").read_text(encoding="utf-8")
    idx_src = (PUBLIC / "index.html").read_text(encoding="utf-8")

    # ── app.js (data.js 선행 로드) ──
    ctx = quickjs.Context()
    ctx.eval("var window = globalThis;")
    ctx.eval(data_src)
    ctx.eval(app_src)

    def js(expr):
        return json.loads(ctx.eval(f"JSON.stringify({expr})"))

    print("\n[1. 금액 표기]")
    check("formatEok 315000", js("formatEok(315000)"), "31억 5,000만원")
    check("formatEok 155000", js("formatEok(155000)"), "15억 5,000만원")
    check("formatEok 50000", js("formatEok(50000)"), "5억원")
    check("formatEok 5200", js("formatEok(5200)"), "5,200만원")
    check("formatEok 0", js("formatEok(0)"), "–")
    check("formatEok NaN", js("formatEok(NaN)"), "–")
    check("formatEokShort 315000", js("formatEokShort(315000)"), "31.5억")
    check("formatEokShort 290000", js("formatEokShort(290000)"), "29억")
    check("formatEokShort 5200", js("formatEokShort(5200)"), "5,200만")
    check("formatNumber 1234567", js("formatNumber(1234567)"), "1,234,567")

    print("\n[2. 전세가율 · 신호등]")
    check("calcRatio 155000/315000", js("calcRatio(315000,155000)"), 49.2)
    check("calcRatio 130000/215000", js("calcRatio(215000,130000)"), 60.5)
    check("calcRatio 28000/34000", js("calcRatio(34000,28000)"), 82.4)
    check("calcRatio 0", js("calcRatio(0,100)"), None)
    check("calcRatio 음수", js("calcRatio(100,-1)"), None)
    check("riskLevel 60", js("riskLevel(60)"), "safe")
    check("riskLevel 60.01", js("riskLevel(60.01)"), "caution")
    check("riskLevel 79.9", js("riskLevel(79.9)"), "caution")
    check("riskLevel 80", js("riskLevel(80)"), "danger")
    check("riskLevel null", js("riskLevel(null)"), None)
    check("riskLabel safe", js("riskLabel('safe')"), "안전")
    check("riskLabel caution", js("riskLabel('caution')"), "주의")
    check("riskLabel danger", js("riskLabel('danger')"), "위험")

    print("\n[3. 금액 입력 파서]")
    cases = [
        ("315000", 315000), ("315,000", 315000), ("31.5억", 315000), ("31억 5,000", 315000),
        ("31억5천", None), ("3.4억", 34000), ("31억", 310000), ("155000만원", 155000),
        ("15.5억원", 155000), (" 31억 5000 ", 315000), ("", None), ("abc", None),
        ("0", None), ("-5", None), ("1억 2,300", 12300), (315000, 315000),
    ]
    for raw, want in cases:
        label = str(raw).replace(" ", "_")
        check(f"parsePriceInput {label}", js(f"parsePriceInput({json.dumps(raw)})"), want)

    print("\n[4. 계산기 평가]")
    ok = js("evaluateCalc('315000','155000')")
    check("정상 ok", ok["ok"], True)
    check("정상 ratio", ok["ratio"], 49.2)
    check("정상 risk", ok["risk"], "safe")
    check("정상 sale", ok["sale"], 315000)
    ok2 = js("evaluateCalc('31.5억','15.5억')")
    check("억 단위 ratio", ok2["ratio"], 49.2)
    bad = js("evaluateCalc('abc','155000')")
    check("매매가 오류 ok", bad["ok"], False)
    check_true("매매가 오류 메시지", "매매가" in bad["error"])
    bad2 = js("evaluateCalc('315000','')")
    check("전세가 오류 ok", bad2["ok"], False)
    check_true("전세가 오류 메시지", "전세가" in bad2["error"])
    over = js("evaluateCalc('30000','28000')")
    check("전세가율 93.3", over["ratio"], 93.3)
    check("전세가율 93.3 위험", over["risk"], "danger")

    print("\n[5. 검색 필터]")
    check("잠실", js("filterComplexes(window.APT_DATA.complexes,'잠실').length"), 3)
    check("은마", js("filterComplexes(window.APT_DATA.complexes,'은마').map(c=>c.id)"), ["eunma"])
    check("별칭(아크로)", js("filterComplexes(window.APT_DATA.complexes,'아크로').map(c=>c.id)"), ["acro-riverpark"])
    check("서울만", js("filterComplexes(window.APT_DATA.complexes,'','서울').length"), sum(1 for c in COMPLEXES if c["sido"] == "서울"))
    check("전체", js("filterComplexes(window.APT_DATA.complexes,'','전체').length"), 36)
    check("분당 판교", js("filterComplexes(window.APT_DATA.complexes,'분당 판교').map(c=>c.id)"), ["pangyo-won5"])
    check("없음", js("filterComplexes(window.APT_DATA.complexes,'없는단지명').length"), 0)
    check("normalizeQuery", js("normalizeQuery('  잠실 동 ' )"), "잠실동")

    print("\n[6. 차트 좌표]")
    pts = js("buildChartPoints(window.APT_DATA.complexes[0].trend, 640, 260)")
    check("매매 점 12개", len(pts["sale"]), 12)
    check("전세 점 12개", len(pts["jeonse"]), 12)
    check("첫 x = left", pts["sale"][0]["x"], 58)
    check("마지막 x = 626", pts["sale"][11]["x"], 626)
    check_true("x 단조 증가", all(pts["sale"][i]["x"] < pts["sale"][i + 1]["x"] for i in range(11)))
    check_true("y 범위", all(16 <= p["y"] <= 230 for p in pts["sale"] + pts["jeonse"]))
    check_true("y 최소·최대", pts["min"] < pts["max"])
    empty = js("buildChartPoints([], 640, 260)")
    check("빈 추이", empty["sale"], [])
    flat = js("buildChartPoints([{ym:'2026-01',sale:100,jeonse:50},{ym:'2026-02',sale:100,jeonse:50}], 640, 260)")
    check_true("평평한 추이도 좌표 생성", len(flat["sale"]) == 2 and flat["min"] < flat["max"])

    print("\n[7. 투표·한줄평 검증]")
    vp = js("computeVotePercents({safe:2,caution:1,danger:1})")
    check("투표 total", vp["total"], 4)
    check("투표 safePct", vp["safePct"], 50)
    check("투표 cautionPct", vp["cautionPct"], 25)
    check("투표 dangerPct", vp["dangerPct"], 25)
    vp0 = js("computeVotePercents({})")
    check("투표 0 total", vp0["total"], 0)
    check("투표 0 pct", vp0["safePct"], 0)
    vr = js("validateReviewInput({body:'  좋은   단지 ', nickname:'', password:'1234'})")
    check("리뷰 정상", vr["ok"], True)
    check("리뷰 공백 정리", vr["value"]["body"], "좋은 단지")
    check("리뷰 기본 닉네임", vr["value"]["nickname"], "익명")
    check("리뷰 짧음", js("validateReviewInput({body:'짧',password:'1234'}).error"), "body_length")
    check("리뷰 201자", js("validateReviewInput({body:'가'.repeat(201),password:'1234'}).error"), "body_length")
    check("리뷰 200자", js("validateReviewInput({body:'가'.repeat(200),password:'1234'}).ok"), True)
    check("리뷰 비번 3자리", js("validateReviewInput({body:'좋아요',password:'123'}).error"), "password_format")
    check("리뷰 비번 문자", js("validateReviewInput({body:'좋아요',password:'12a4'}).error"), "password_format")
    check("리뷰 닉네임 13자", js("validateReviewInput({body:'좋아요',nickname:'가'.repeat(13),password:'1234'}).error"), "nickname_length")
    check("escapeHtml", js("escapeHtml('<b>\"x\"&</b>')"), "&lt;b&gt;&quot;x&quot;&amp;&lt;/b&gt;")
    check("kstDayKey", js("kstDayKey(Date.UTC(2026,11,20,15,0,0))"), "2026-12-21")
    check("kstDayKey 이전", js("kstDayKey(Date.UTC(2026,11,20,14,59,59))"), "2026-12-20")

    # ── Functions API 공통 헬퍼 (QuickJS) ──
    print("\n[8. Functions API 헬퍼]")
    lib_clean = re.sub(r"^export\s+", "", lib_src, flags=re.M)
    api_clean = re.sub(r"^import\s+.*$", "", api_src, flags=re.M)
    api_clean = re.sub(r"^export\s+", "", api_clean, flags=re.M)
    exported = (
        "SITE_URL, ADSENSE_CLIENT, ADSENSE_SLOTS, RISK, RISK_LABELS, CHOICES, CACHE_TTL_SEC, LIMITS, "
        "LIVE_TREND_MONTHS, RTMS_DAILY_BUDGET, RTMS_PAGE_ROWS, RTMS_MAX_PAGES, RECENT_MONTHS_FOR_AVG, "
        "SAMPLE_COMPLEXES, SAMPLE_AS_OF, SAMPLE_DISCLAIMER, "
        "REVIEW_MIN, REVIEW_MAX, NICK_MAX, BAD_WORDS, BAD_PATTERNS, VOTER_RE, PASSWORD_RE, LIVE_NOTICE, "
        "kstDayKey, round1, calcRatio, riskOf, pctChange, normalizeName, cleanText, textIsBanned, "
        "validateReview, normalizeChoice, validVoter, decodeEntities, cleanSearchText, "
        "buildSampleEntry, buildSampleMap, filterSampleComplexes, parseRtmsPayload, buildLiveMap, "
        "kstYm, lastMonths, aggregateLiveComplex, rtmsDealYmd"
    )
    wrapped = "(function(){\n" + lib_clean + "\n" + api_clean + "\nreturn { " + exported + " };\n})()"
    fctx = quickjs.Context()
    fctx.eval("var F = " + wrapped + ";")

    def fjs(expr):
        return json.loads(fctx.eval(f"JSON.stringify({expr})"))

    check("ADSENSE_SLOTS 일치", fjs("F.ADSENSE_SLOTS"), SLOTS)
    check("SITE_URL", fjs("F.SITE_URL"), "https://apt.1yeol.com")
    check("CACHE_TTL 86400", fjs("F.CACHE_TTL_SEC"), 86400)
    check("RISK 기준", fjs("F.RISK"), {"safeMax": 60, "dangerMin": 80})
    check("calcRatio", fjs("F.calcRatio(315000,155000)"), 49.2)
    check("riskOf 60", fjs("F.riskOf(60)"), "safe")
    check("riskOf 60.1", fjs("F.riskOf(60.1)"), "caution")
    check("riskOf 80", fjs("F.riskOf(80)"), "danger")
    check("pctChange", fjs("F.pctChange(315000,301500)"), 4.5)
    check("pctChange 0", fjs("F.pctChange(100,0)"), 0)
    check("normalizeName", fjs("F.normalizeName(' 잠실 엘스 ')"), "잠실엘스")
    check("cleanText 제어문자", fjs("F.cleanText('a\\u0000b   c',50)"), "a b c")
    check("textIsBanned 욕설", fjs("F.textIsBanned('시발')"), True)
    check("textIsBanned 링크", fjs("F.textIsBanned('https://a.com')"), True)
    check("textIsBanned 정상", fjs("F.textIsBanned('전세 물량이 줄었어요')"), False)

    vr1 = fjs("F.validateReview({complex_id:'jamsil-els', body:'전세 물량이 줄었어요', nickname:'테스터', password:'1234'})")
    check("JS 리뷰 정상", vr1["ok"], True)
    check("JS 리뷰 값", vr1["value"]["nickname"], "테스터")
    check("JS 리뷰 짧음", fjs("F.validateReview({complex_id:'jamsil-els',body:'짧',password:'1234'}).error"), "body_length")
    check("JS 리뷰 욕설", fjs("F.validateReview({complex_id:'jamsil-els',body:'시발 별로',password:'1234'}).error"), "bad_word")
    check("JS 리뷰 링크", fjs("F.validateReview({complex_id:'jamsil-els',body:'https://x.com',password:'1234'}).error"), "bad_word")
    check("JS 리뷰 비번", fjs("F.validateReview({complex_id:'jamsil-els',body:'좋아요',password:'12'}).error"), "password_format")
    check("JS 리뷰 허니팟", fjs("F.validateReview({complex_id:'jamsil-els',body:'좋아요',password:'1234',website:'x'}).error"), "spam")
    check("JS 리뷰 없는 단지", fjs("F.validateReview({complex_id:'nope',body:'좋아요',password:'1234'}).error"), "unknown_complex")
    check("JS 리뷰 닉네임 13자", fjs("F.validateReview({complex_id:'jamsil-els',body:'좋아요',password:'1234',nickname:'가'.repeat(13)}).error"), "nickname_length")
    check("JS 선택값", fjs("F.normalizeChoice(' Caution ')"), "caution")
    check("JS 잘못된 선택값", fjs("F.normalizeChoice('x')"), None)
    check("JS voter", fjs("F.validVoter('abc-1234')"), "abc-1234")
    check("JS voter 무효", fjs("F.validVoter('a b')"), "")
    check("decodeEntities", fjs("F.decodeEntities('a &amp; &quot;b&quot; &lt;c&gt;')"), 'a & "b" <c>')
    check("cleanSearchText", fjs("F.cleanSearchText('<b>잠실</b> 아파트  &quot;시세&quot;', 50)"), '잠실 아파트 "시세"')
    check("cleanSearchText 자름", fjs("F.cleanSearchText('가'.repeat(20), 10)"), "가" * 9 + "…")
    check("kstDayKey JS", fjs("F.kstDayKey(Date.UTC(2026,11,20,15,0,0))"), "2026-12-21")

    print("\n[9. 샘플 엔트리 · 검색]")
    els = fjs("F.buildSampleEntry(F.SAMPLE_COMPLEXES.find(c=>c.id==='jamsil-els'))")
    check("샘플 엔트리 mode", els["dataMode"], "sample")
    check("샘플 엔트리 ratio", els["price"]["ratio"], 49.2)
    check("샘플 엔트리 risk", els["price"]["risk"], "safe")
    check("샘플 엔트리 riskLabel", els["price"]["riskLabel"], "안전")
    check("샘플 엔트리 변동", els["price"]["saleChange12m"], 4.5)
    check("샘플 엔트리 추이 12", len(els["trend"]), 12)
    mapa = fjs("F.buildSampleMap('11710')")
    check("송파구 샘플 맵 3단지", sorted(mapa.keys()), ["jamsil-els", "jamsil-ricenz", "jamsil-trizium"])
    check("잠실엘스만 검색", [c["id"] for c in fjs("F.filterSampleComplexes('은마','')")], ["eunma"])
    check("서울 필터 수", fjs("F.filterSampleComplexes('','서울').length"), sum(1 for c in COMPLEXES if c["sido"] == "서울"))
    check("전체 수", fjs("F.filterSampleComplexes('','').length"), 36)

    print("\n[10. RTMS 실거래 파서 · 월별 맵 (실연동)]")
    err = fjs("F.parseRtmsPayload({OpenAPI_ServiceResponse:{cmmMsgHeader:{errMsg:'SERVICE_KEY_IS_NOT_REGISTERED_ERROR',returnAuthMsg:'등록되지 않은 서비스키',returnReasonCode:'30'}}})")
    check("RTMS 에러 ok", err["ok"], False)
    check_true("RTMS 에러 메시지", "등록되지 않은 서비스키" in err["error"] and "30" in err["error"], err.get("error", ""))
    okp = fjs("F.parseRtmsPayload({response:{header:{resultCode:'000',resultMsg:'OK'},body:{items:{item:[{aptNm:'잠실엘스',dealAmount:'31,500',excluUseAr:'84.0',floor:'12',dealYear:2026,dealMonth:12,dealDay:3}],totalCount:1}}}})")
    check("RTMS 정상 ok (resultCode 000)", okp["ok"], True)
    check("RTMS 정상 건수", len(okp["items"]), 1)
    check("RTMS totalCount", okp["totalCount"], 1)
    ok4 = fjs("F.parseRtmsPayload({response:{header:{resultCode:'0000',resultMsg:'NORMAL SERVICE.'},body:{items:{item:[]},totalCount:0}}})")
    check("RTMS 0000도 허용", ok4["ok"], True)
    single = fjs("F.parseRtmsPayload({response:{header:{resultCode:'000'},body:{items:{item:{aptNm:'은마',dealAmount:'21,000'}},totalCount:1}}})")
    check("RTMS 단건도 배열", len(single["items"]), 1)
    empty = fjs("F.parseRtmsPayload({response:{header:{resultCode:'000'},body:{items:'',totalCount:0}}})")
    check("RTMS 빈 결과", empty["items"], [])
    badcode = fjs("F.parseRtmsPayload({response:{header:{resultCode:'99',resultMsg:'ERROR'},body:{}}})")
    check("RTMS 오류 코드", badcode["ok"], False)
    check("RTMS 실거래 상수", [fjs("F.LIVE_TREND_MONTHS"), fjs("F.RECENT_MONTHS_FOR_AVG"), fjs("F.RTMS_DAILY_BUDGET")], [6, 3, 700])

    print("\n[10b. 계약월 목록 · 월별 실거래 맵]")
    check("lastMonths 6 (2026-12)", fjs("F.lastMonths('2026-12', 6)"), ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"])
    check("lastMonths 연도 넘기기", fjs("F.lastMonths('2026-02', 3)"), ["2025-12", "2026-01", "2026-02"])
    check("kstYm", fjs("F.kstYm(Date.UTC(2026,11,20,15,0,0))"), "2026-12")
    check("kstYm 월초", fjs("F.kstYm(Date.UTC(2026,11,31,14,59,59))"), "2026-12")
    check("rtmsDealYmd 2026-11 → 202611", fjs("F.rtmsDealYmd('2026-11')"), "202611")
    check("rtmsDealYmd 202612 → 202612", fjs("F.rtmsDealYmd('202612')"), "202612")
    check("rtmsDealYmd 공백·이상", fjs("F.rtmsDealYmd(' 2026-07 ')"), "202607")

    live_map = fjs("""F.buildLiveMap('11710', [
      {aptNm:'잠실엘스', dealAmount:'31,500', excluUseAr:'84.0', floor:'12', dealYear:2026, dealMonth:12, dealDay:3},
      {aptNm:'잠실엘스', dealAmount:'32,000', excluUseAr:'84.9', floor:'21', dealYear:2026, dealMonth:12, dealDay:10},
      {aptNm:'잠실엘스', dealAmount:'9,000', excluUseAr:'41.5', floor:'2', dealYear:2026, dealMonth:12, dealDay:1},
      {aptNm:'리센츠', dealAmount:'30,000', excluUseAr:'84.99', floor:'5', dealYear:2026, dealMonth:12, dealDay:7}
    ], [
      {aptNm:'잠실엘스', deposit:'15,000', monthlyRent:'0', excluUseAr:'84.0', floor:'9', dealYear:2026, dealMonth:12, dealDay:4},
      {aptNm:'잠실엘스', deposit:'1,000', monthlyRent:'150', excluUseAr:'84.0', floor:'9', dealYear:2026, dealMonth:12, dealDay:5},
      {aptNm:'잠실엘스', deposit:'14,000', monthlyRent:'0', excluUseAr:'59.9', floor:'3', dealYear:2026, dealMonth:12, dealDay:6},
      {aptNm:'리센츠', deposit:'15,500', monthlyRent:'0', excluUseAr:'84.99', floor:'11', dealYear:2026, dealMonth:12, dealDay:8}
    ], '2026-12')""")
    check("실거래 맵 2단지", sorted(live_map.keys()), ["jamsil-els", "jamsil-ricenz"])
    le = live_map["jamsil-els"]
    check("실거래 매매 평균(면적밴드 밖 41.5 제외)", le["sale"], 31750)
    check("실거래 매매 건수", le["saleCount"], 2)
    check("실거래 전세 평균(월세·면적밖 제외)", le["jeonse"], 15000)
    check("실거래 전세 건수", le["jeonseCount"], 1)
    check("실거래 매매 거래 2건", len(le["deals"]["sale"]), 2)
    check("실거래 전세 거래 1건", len(le["deals"]["jeonse"]), 1)
    check("실거래 거래일 정렬(최신 먼저)", le["deals"]["sale"][0]["date"], "2026-12-10")
    check("실거래 거래가", le["deals"]["sale"][0]["price"], 32000)
    check("실거래 거래 면적", le["deals"]["sale"][0]["area"], 84.9)
    check("리센츠 전세", live_map["jamsil-ricenz"]["jeonse"], 15500)
    check("리센츠 매매", live_map["jamsil-ricenz"]["sale"], 30000)
    check("실거래 매칭 없음 → 빈 맵", fjs("F.buildLiveMap('11710', [], [], '2026-12')"), {})
    alias_map = fjs("F.buildLiveMap('11560', [{aptNm:'시범', dealAmount:'235,000', excluUseAr:'114.0', floor:'5', dealYear:2026, dealMonth:11, dealDay:3}], [], '2026-11')")
    check("별칭 매칭(여의도시범 ← 시범)", list(alias_map.keys()), ["yeouido-sibeom"])
    alias_map2 = fjs("F.buildLiveMap('11680', [{aptNm:'럭키(963)', dealAmount:'260,000', excluUseAr:'84.0', floor:'5', dealYear:2026, dealMonth:11, dealDay:3}], [], '2026-11')")
    check("별칭 매칭(역삼럭키 ← 럭키(963))", list(alias_map2.keys()), ["yeoksam-lucky"])
    partial = fjs("F.buildLiveMap('11710', [{aptNm:'잠실엘스', dealAmount:'31,500', excluUseAr:'84.0', floor:'12', dealYear:2026, dealMonth:10, dealDay:3}], [], '2026-10')")
    check("매매만 있으면 jeonse null", partial["jamsil-els"]["jeonse"], None)

    print("\n[10c. 월별 맵 합산 (최근 3개월 가중평균 · 추이 · 변동)]")
    agg = fjs("""F.aggregateLiveComplex(F.SAMPLE_COMPLEXES.find(c=>c.id==='jamsil-els'),
      ['2026-09','2026-10','2026-11','2026-12'], {
        '2026-09': {'jamsil-els': {sale: 300000, jeonse: 150000, saleCount: 1, jeonseCount: 1, deals: {sale: [], jeonse: []}}},
        '2026-10': {'jamsil-els': {sale: 310000, jeonse: null, saleCount: 2, jeonseCount: 0, deals: {sale: [{date:'2026-10-05', price:310000, area:84, floor:5, kind:'sale'}], jeonse: []}}},
        '2026-11': {},
        '2026-12': {'jamsil-els': {sale: 320000, jeonse: 160000, saleCount: 1, jeonseCount: 2, deals: {sale: [{date:'2026-12-03', price:320000, area:84, floor:9, kind:'sale'}], jeonse: [{date:'2026-12-04', price:160000, area:84, floor:3, kind:'jeonse'}]}}}
      })""")
    check("합산 mode", agg["dataMode"], "live")
    check("합산 매매 가중평균", agg["price"]["sale"], 310000)
    check("합산 전세 최근2개월 평균", agg["price"]["jeonse"], 156667)
    check("합산 전세가율", agg["price"]["ratio"], 50.5)
    check("합산 신호등", agg["price"]["risk"], "safe")
    check("합산 기준월", agg["price"]["asOf"], "2026-12")
    check_true("합산 basis 문구", "최근" in agg["price"]["basis"] and "평균" in agg["price"]["basis"])
    check("합산 추이 3개월(전세 없는 달 포함)", [t["ym"] for t in agg["trend"]], ["2026-09", "2026-10", "2026-12"])
    check("합산 추이 10월 전세 null", agg["trend"][1]["jeonse"], None)
    check("합산 매매 변동", agg["price"]["saleChange12m"], 6.7)
    check("합산 전세 변동", agg["price"]["jeonseChange12m"], 6.7)
    check("합산 매매 거래 2건 최신순", [d["date"] for d in agg["deals"]["sale"]], ["2026-12-03", "2026-10-05"])
    check("합산 전세 거래 1건", len(agg["deals"]["jeonse"]), 1)
    check("매매만 있는 달만 있으면 null", fjs("F.aggregateLiveComplex(F.SAMPLE_COMPLEXES[0], ['2026-12'], {'2026-12': {'jamsil-els': {sale: 300000, jeonse: null, saleCount: 1, jeonseCount: 0}}})"), None)
    check("매칭 없음이면 null", fjs("F.aggregateLiveComplex(F.SAMPLE_COMPLEXES[0], ['2026-12'], {})"), None)

    print("\n[11. 정적 HTML 슬롯 · SEO]")
    for path in [PUBLIC / "index.html", PUBLIC / "c" / "jamsil-els.html", PUBLIC / "c" / "juan-ssangyong.html"]:
        html = path.read_text(encoding="utf-8")
        label = path.name
        slots_in = re.findall(r'data-ad-slot="(\d+)"', html)
        check(f"{label} 슬롯 3개", len(slots_in), 3)
        check(f"{label} 슬롯 서로 다른 3개", set(slots_in), set(SLOTS.values()))
        check(f"{label} 로더 1회", html.count("adsbygoogle.js?client="), 1)
        check(f"{label} push 3회", html.count("(adsbygoogle = window.adsbygoogle || []).push({});"), 3)
        check(f"{label} ins 3개", html.count('<ins class="adsbygoogle"'), 3)
        check(f"{label} viewport", 'name="viewport" content="width=device-width, initial-scale=1"' in html, True)
        check(f"{label} og:image", "https://apt.1yeol.com/og-image.png" in html, True)
        check(f"{label} 플레이스홀더 0", "[[" in html, False)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        check_true(f"{label} JSON-LD 파싱", bool(m) and isinstance(json.loads(m.group(1)), dict))
    check("index adsense 메타", '<meta name="google-adsense-account" content="ca-pub-3132562341790872">' in idx_src, True)
    check("index h1", idx_src.count("<h1>") == 1, True)
    check("index search form", 'id="search-form"' in idx_src and 'id="search-input"' in idx_src, True)
    check("index data-notice", 'id="data-notice"' in idx_src and 'id="data-mode-badge"' in idx_src, True)
    check("index 빠른 칩 6개", idx_src.count('class="chip" data-q='), 6)
    check("index faq 7", idx_src.count('<details class="faq-item"'), len(SITE["faq"]))
    check("index related 2", idx_src.count("related-card"), 2)
    els_html = (PUBLIC / "c" / "jamsil-els.html").read_text(encoding="utf-8")
    check("단지 페이지 h1 1개", els_html.count("<h1") == 1, True)
    check_true("단지 페이지 샘플 폴백 안내", "샘플(예시) 데이터" in els_html)
    check_true("단지 페이지 실거래 표기", "국토교통부 실거래가" in els_html)
    check_true("단지 페이지 렌더 타깃", all(x in els_html for x in ('id="stat-sale"', 'id="trend-tbody"', 'id="deals-sale-tbody"', 'id="deals-jeonse-tbody"')))
    check_true("단지 페이지 메타에 샘플 수치 없음", "49.2%" not in els_html.split("<body")[0])

    print(f"\n=== test_functions_js: {passes} PASS / {len(fails)} FAIL ===")
    if fails:
        print("FAILED:", fails[:20])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
