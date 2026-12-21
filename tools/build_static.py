#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 (apt.1yeol.com) — 정적 산출물 빌더.

data/site_data.json + data/sample_complexes.json (단일 원본) →
  public/index.html · public/c/{id}.html(단지별 36개) · public/privacy.html · public/data.js
  public/sitemap.xml · robots.txt · ads.txt · 404.html · _headers
  functions/_lib/sample-data.js (Functions API용 샘플 데이터 모듈, JSON과 동기화)
실행: python3 tools/build_static.py
"""
from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((ROOT / "data" / "sample_complexes.json").read_text(encoding="utf-8"))
PUBLIC = ROOT / "public"
TOOLS = ROOT / "tools"
FUNCTIONS_LIB = ROOT / "functions" / "_lib"

SITE_URL = SITE["site"]["url"].rstrip("/")
ADS = SITE["adsense"]
SLOTS = ADS["slots"]
RISK = SITE["risk"]
COMPLEXES = SAMPLE["complexes"]
BY_ID = {c["id"]: c for c in COMPLEXES}
PH = re.compile(r"\[\[([A-Za-z0-9_.]+)\]\]")
BUILD_DATE = "2026-12-21"


def esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def fmt_price(manwon: int) -> str:
    """만원 단위 정수 → '31억 5,000만원' / '5,200만원'."""
    m = int(manwon)
    eok, rest = divmod(m, 10000)
    if eok and rest:
        return f"{eok}억 {rest:,}만원"
    if eok:
        return f"{eok}억원"
    return f"{rest:,}만원"


def ratio_of(sale: int, jeonse: int) -> float:
    return round(jeonse / sale * 100, 1)


def risk_of(ratio: float) -> str:
    if ratio <= RISK["safeMax"]:
        return "safe"
    if ratio >= RISK["dangerMin"]:
        return "danger"
    return "caution"


def delta_text(change: float) -> str:
    sign = "+" if change > 0 else ""
    return f"{sign}{change:.1f}%"


def pct_change(cur: int, prev: int) -> float:
    if not prev:
        return 0.0
    return round((cur / prev - 1) * 100, 1)


def ad_mid_block() -> str:
    return (
        '<div class="ad-wrap ad-mid-wrap">\n'
        '      <span class="ad-label">광고</span>\n'
        '      <div class="ad-slot ad-mid" data-ad="mid">\n'
        '        <ins class="adsbygoogle"\n'
        '             style="display:block; text-align:center;"\n'
        '             data-ad-layout="in-article"\n'
        '             data-ad-format="fluid"\n'
        f'             data-ad-client="{ADS["client"]}"\n'
        f'             data-ad-slot="{SLOTS["mid"]}"></ins>\n'
        '        <script>(adsbygoogle = window.adsbygoogle || []).push({});</script>\n'
        '      </div>\n'
        '    </div>'
    )


def related_html() -> str:
    cards = []
    for r in SITE["related"]:
        cards.append(
            f'<a class="card related-card" href="{esc(r["url"])}" rel="noopener">'
            f'<span class="related-emoji" aria-hidden="true">{esc(r["emoji"])}</span>'
            f'<strong>{esc(r["name"])}</strong>'
            f'<span class="related-desc">{esc(r["desc"])}</span>'
            f'<span class="related-go">바로 가기 →</span></a>'
        )
    return (
        '<section class="section" id="related" aria-labelledby="related-title">\n'
        '        <div class="section-head">\n'
        '          <h2 id="related-title">함께 쓰면 좋은 계산기</h2>\n'
        '          <p class="section-sub">전세 계약 전에 대출 한도와 청약 가점도 함께 확인하세요.</p>\n'
        '        </div>\n'
        '        <div class="related-grid">' + "".join(cards) + '</div>\n'
        '      </section>'
    )


def faq_html() -> str:
    out = []
    for i, item in enumerate(SITE["faq"], 1):
        out.append(
            f'<details class="faq-item"{"" if i > 1 else " open"}><summary>{esc(item["q"])}</summary>'
            f'<p>{esc(item["a"])}</p></details>'
        )
    return "\n          ".join(out)


def base_mapping() -> dict:
    d = {
        "site.url": esc(SITE_URL),
        "site.brand": esc(SITE["site"]["brand"]),
        "site.brandEmoji": esc(SITE["site"]["brandEmoji"]),
        "site.asOf": esc(SITE["site"]["asOf"]),
        "site.title": esc(SITE["site"]["title"]),
        "site.description": esc(SITE["site"]["description"]),
        "site.ogTitle": esc(SITE["site"]["ogTitle"]),
        "site.ogDescription": esc(SITE["site"]["ogDescription"]),
        "site.dataModeLabel": esc(SITE["site"]["dataModeLabel"]),
        "site.dataNotice": esc(SITE["site"]["dataNotice"]),
        "ad.client": esc(ADS["client"]),
        "ad.top": esc(SLOTS["top"]),
        "ad.mid": esc(SLOTS["mid"]),
        "ad.bottom": esc(SLOTS["bottom"]),
        "risk.safeMax": str(RISK["safeMax"]),
        "risk.dangerMin": str(RISK["dangerMin"]),
        "risk.cautionWidth": str(RISK["dangerMin"] - RISK["safeMax"]),
        "risk.dangerWidth": str(100 - RISK["dangerMin"]),
    }
    return d


def fill(template: str, mapping: dict, jsonld: dict | None = None) -> str:
    def sub(m):
        key = m.group(1)
        if key not in mapping:
            raise KeyError(f"missing placeholder: {key}")
        return mapping[key]
    out = PH.sub(sub, template)
    out = out.replace("<!--AD-MID-->", ad_mid_block())
    out = out.replace("<!--RELATED-->", related_html())
    out = out.replace("<!--FAQ-->", faq_html())
    if jsonld is not None:
        out = out.replace("<!--JSONLD-->", json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/"))
    return out


def home_jsonld() -> dict:
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebApplication",
                "name": SITE["site"]["brand"],
                "url": SITE_URL + "/",
                "description": SITE["site"]["description"],
                "applicationCategory": "FinanceApplication",
                "operatingSystem": "Any",
                "inLanguage": "ko",
                "isAccessibleForFree": True,
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
            },
            {
                "@type": "FAQPage",
                "inLanguage": "ko",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item["q"],
                        "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
                    }
                    for item in SITE["faq"]
                ],
            },
        ],
    }


def complex_jsonld(c: dict) -> dict:
    url = f"{SITE_URL}/c/{c['id']}"
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebPage",
                "name": f"{c['name']} 실거래가·전세가율 ({c['sigungu']} {c['dong']})",
                "url": url,
                "description": f"{c['name']} 전세가율 {ratio_of(c['sale'], c['jeonse'])}% 샘플 기준값. 최근 12개월 매매·전세 추이와 거래 내역.",
                "inLanguage": "ko",
                "isPartOf": {"@type": "WebSite", "name": SITE["site"]["brand"], "url": SITE_URL + "/"},
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
                    {"@type": "ListItem", "position": 2, "name": f"{c['sido']} {c['sigungu']}", "item": SITE_URL + "/#complexes"},
                    {"@type": "ListItem", "position": 3, "name": c["dong"], "item": SITE_URL + "/#complexes"},
                    {"@type": "ListItem", "position": 4, "name": c["name"], "item": url},
                ],
            },
        ],
    }


def trend_rows(c: dict) -> str:
    rows = []
    for t in c["trend"]:
        r = ratio_of(t["sale"], t["jeonse"])
        rows.append(
            f'<tr><td>{esc(t["ym"])}</td><td>{fmt_price(t["sale"])}</td>'
            f'<td>{fmt_price(t["jeonse"])}</td><td>{r}%</td></tr>'
        )
    return "".join(rows)


def deal_rows(deals: list) -> str:
    rows = []
    for d in deals:
        rows.append(
            f'<tr><td>{esc(d["date"])}</td><td>{fmt_price(d["price"])}</td>'
            f'<td>{d["area"]}㎡</td><td>{d["floor"]}층</td></tr>'
        )
    return "".join(rows)


def same_dong_html(c: dict) -> str:
    others = [x for x in COMPLEXES if x["dong"] == c["dong"] and x["id"] != c["id"]]
    if not others:
        others = [x for x in COMPLEXES if x["sigungu"] == c["sigungu"] and x["id"] != c["id"]][:3]
    cards = []
    for x in others[:6]:
        r = ratio_of(x["sale"], x["jeonse"])
        rk = risk_of(r)
        cards.append(
            f'<a class="complex-card" href="/c/{esc(x["id"])}">'
            f'<span class="complex-name">{esc(x["name"])}</span>'
            f'<span class="complex-loc">{esc(x["sigungu"])} {esc(x["dong"])}</span>'
            f'<span class="complex-prices"><span>매매 {fmt_price(x["sale"])}</span><span>전세 {fmt_price(x["jeonse"])}</span></span>'
            f'<span class="complex-foot"><span class="ratio">전세가율 <strong>{r}%</strong></span>'
            f'<span class="risk-badge {rk}">{RISK["labels"][rk]}</span></span></a>'
        )
    return "".join(cards)


def build_home():
    tpl = (TOOLS / "index.template.html").read_text(encoding="utf-8")
    html = fill(tpl, base_mapping(), home_jsonld())
    (PUBLIC / "index.html").write_text(html, encoding="utf-8")
    return html


def build_complexes():
    tpl = (TOOLS / "complex.template.html").read_text(encoding="utf-8")
    for c in COMPLEXES:
        mapping = base_mapping()
        ratio = ratio_of(c["sale"], c["jeonse"])
        rk = risk_of(ratio)
        trend = c["trend"]
        sale_chg = pct_change(trend[-1]["sale"], trend[0]["sale"])
        jeonse_chg = pct_change(trend[-1]["jeonse"], trend[0]["jeonse"])
        mapping.update({
            "c.id": esc(c["id"]),
            "c.name": esc(c["name"]),
            "c.sido": esc(c["sido"]),
            "c.sigungu": esc(c["sigungu"]),
            "c.dong": esc(c["dong"]),
            "c.location": esc(c["location"]),
            "c.built": str(c["built"]),
            "c.households": f"{c['households']:,}",
            "c.area": str(c["area"]),
            "c.asOf": esc(SAMPLE["asOf"]),
            "c.saleText": fmt_price(c["sale"]),
            "c.jeonseText": fmt_price(c["jeonse"]),
            "c.ratio": f"{ratio}",
            "c.riskClass": rk,
            "c.riskLabel": RISK["labels"][rk],
            "c.riskDesc": esc(RISK["desc"][rk]),
            "c.saleChangeText": delta_text(sale_chg),
            "c.jeonseChangeText": delta_text(jeonse_chg),
            "c.saleDelta": esc(f"기준월 {SAMPLE['asOf']} 샘플 기준가"),
            "c.jeonseDelta": esc(f"기준월 {SAMPLE['asOf']} 샘플 기준가"),
            "c.trendRows": trend_rows(c),
            "c.saleDealRows": deal_rows(c["deals"]["sale"]),
            "c.jeonseDealRows": deal_rows(c["deals"]["jeonse"]),
            "c.sameDong": same_dong_html(c),
        })
        html = fill(tpl, mapping, complex_jsonld(c))
        (PUBLIC / "c" / f"{c['id']}.html").write_text(html, encoding="utf-8")


def build_privacy():
    tpl = (TOOLS / "privacy.template.html").read_text(encoding="utf-8")
    m = {"site.url": esc(SITE_URL), "site.brand": esc(SITE["site"]["brand"])}
    html = PH.sub(lambda mm: m[mm.group(1)], tpl)
    (PUBLIC / "privacy.html").write_text(html, encoding="utf-8")


def build_data_js():
    payload = {
        "site": SITE["site"],
        "adsense": ADS,
        "risk": RISK,
        "related": SITE["related"],
        "news": SITE["news"],
        "asOf": SAMPLE["asOf"],
        "complexes": COMPLEXES,
    }
    js = (
        "// 🏠 아파트 실거래·전세가율 비교기 — data/*.json에서 생성된 파일 (직접 수정하지 마세요)\n"
        "window.APT_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n"
    )
    (PUBLIC / "data.js").write_text(js, encoding="utf-8")


def build_functions_sample_lib():
    FUNCTIONS_LIB.mkdir(parents=True, exist_ok=True)
    js = (
        "// 🏠 아파트 실거래·전세가율 비교기 — data/sample_complexes.json에서 생성된 Functions용 샘플 데이터 (직접 수정하지 마세요)\n"
        "export const SAMPLE_AS_OF = " + json.dumps(SAMPLE["asOf"], ensure_ascii=False) + ";\n"
        "export const SAMPLE_DISCLAIMER = " + json.dumps(SAMPLE["disclaimer"], ensure_ascii=False) + ";\n"
        "export const SAMPLE_COMPLEXES = " + json.dumps(COMPLEXES, ensure_ascii=False) + ";\n"
    )
    (FUNCTIONS_LIB / "sample-data.js").write_text(js, encoding="utf-8")


def build_sitemap():
    urls = [
        (f"{SITE_URL}/", "1.0", "weekly"),
        (f"{SITE_URL}/privacy", "0.3", "yearly"),
    ]
    for c in COMPLEXES:
        urls.append((f"{SITE_URL}/c/{c['id']}", "0.8", "daily"))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, prio, freq in urls:
        lines.append("  <url>")
        lines.append(f"    <loc>{loc}</loc>")
        lines.append(f"    <lastmod>{BUILD_DATE}</lastmod>")
        lines.append(f"    <changefreq>{freq}</changefreq>")
        lines.append(f"    <priority>{prio}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    (PUBLIC / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(urls)


def build_misc():
    (PUBLIC / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nDisallow: /api/\n\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    (PUBLIC / "ads.txt").write_text(
        "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0\n", encoding="utf-8")
    (PUBLIC / "_headers").write_text(
        "/*\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Referrer-Policy: strict-origin-when-cross-origin\n"
        "  Permissions-Policy: microphone=(), camera=(), geolocation=()\n"
        "\n"
        "/style.css\n"
        "  Cache-Control: public, max-age=3600\n"
        "\n"
        "/app.js\n"
        "  Cache-Control: public, max-age=3600\n"
        "\n"
        "/data.js\n"
        "  Cache-Control: public, max-age=3600\n", encoding="utf-8")
    (PUBLIC / "404.html").write_text(
        "<!doctype html>\n<html lang=\"ko\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "<title>404 — 아파트 전세가율 비교기</title>\n"
        "<meta name=\"robots\" content=\"noindex\">\n"
        "<link rel=\"stylesheet\" href=\"/style.css\">\n</head>\n<body class=\"notfound-page\">\n"
        "<main class=\"wrap notfound\">\n"
        "<h1>404</h1>\n<p>찾으시는 단지나 페이지가 없습니다.</p>\n"
        "<a class=\"btn btn-primary\" href=\"/\">홈으로 가기</a>\n"
        "</main>\n</body>\n</html>\n", encoding="utf-8")


def main():
    build_home()
    build_complexes()
    build_privacy()
    build_data_js()
    build_functions_sample_lib()
    n = build_sitemap()
    build_misc()
    print(f"built: index.html · {len(COMPLEXES)} complex pages · privacy.html · data.js · "
          f"sample-data.js · sitemap.xml({n} urls) · robots.txt · ads.txt · 404.html · _headers")


if __name__ == "__main__":
    main()
