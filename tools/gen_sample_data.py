#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 — 샘플(예시) 단지 데이터 생성기.

국토교통부 실거래가 API 활용승인이 나기 전까지 화면에 쓰는 **샘플(예시) 기준값**을
결정적으로(같은 입력 → 같은 출력) 만든다. 실제 거래 내역이 아니며, 화면·API·문서
어디에서도 "샘플" 표시 없이 쓰지 않는다.

산출물: data/sample_complexes.json
실행:  python3 tools/gen_sample_data.py
"""
from __future__ import annotations

import json
import pathlib
import random

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sample_complexes.json"

# id, 단지명, 검색 별칭, 시도, 시군구, 동, 법정동 시군구코드(LAWD_CD), 준공, 세대수, 전용면적(㎡), 매매 기준가(만원), 전세 기준가(만원)
COMPLEXES = [
    ("jamsil-els", "잠실엘스", ["엘스"], "서울", "송파구", "잠실동", "11710", 2008, 5678, 84.0, 315000, 155000),
    ("jamsil-ricenz", "리센츠", ["잠실리센츠"], "서울", "송파구", "잠실동", "11710", 2008, 5564, 84.99, 310000, 150000),
    ("jamsil-trizium", "트리지움", ["잠실트리지움"], "서울", "송파구", "잠실동", "11710", 2007, 3696, 84.0, 290000, 145000),
    ("eunma", "은마", ["은마아파트", "대치은마"], "서울", "강남구", "대치동", "11680", 1979, 4424, 76.79, 215000, 130000),
    ("daechi-ipark", "대치아이파크", ["대치 아이파크"], "서울", "강남구", "대치동", "11680", 2011, 1050, 84.0, 420000, 210000),
    ("banpo-xi", "반포자이", ["반포 자이"], "서울", "서초구", "반포동", "11650", 2009, 3415, 84.9, 370000, 180000),
    ("acro-riverpark", "아크로리버파크", ["아크로"], "서울", "서초구", "반포동", "11650", 2016, 1612, 84.8, 460000, 210000),
    ("mapo-prugio", "마포래미안푸르지오", ["마포프루지오", "아현래미안"], "서울", "마포구", "아현동", "11440", 2014, 3885, 84.0, 185000, 110000),
    ("sangam-wc9", "상암월드컵파크9단지", ["상암월드컵파크"], "서울", "마포구", "상암동", "11440", 2004, 857, 84.0, 108000, 58000),
    ("junggye-mugungae", "중계무지개", ["무지개"], "서울", "노원구", "중계동", "11350", 1998, 1868, 59.9, 53000, 32000),
    ("gireum-raemian", "길음뉴타운래미안", ["길음래미안"], "서울", "성북구", "길음동", "11290", 2011, 2131, 84.0, 92000, 60000),
    ("yeouido-sibeom", "여의도시범", ["여의도 시범", "시범"], "서울", "영등포구", "여의도동", "11560", 1974, 1536, 114.0, 235000, 150000),
    ("heukseok-prugio", "흑석한강푸르지오", ["흑석푸르지오"], "서울", "동작구", "흑석동", "11590", 2014, 1212, 84.0, 145000, 95000),
    ("olympic-foreon", "올림픽파크포레온", ["포레온", "둔촌주공"], "서울", "강동구", "둔촌동", "11740", 2024, 12032, 84.0, 215000, 140000),
    ("jayang-woosung", "자양우성", ["자양 우성"], "서울", "광진구", "자양동", "11215", 1996, 1100, 84.0, 105000, 75000),
    ("sillim-sambu", "신림삼부", ["신림 삼부"], "서울", "관악구", "신림동", "11620", 1997, 620, 59.0, 48000, 32000),
    ("hwagok-prugio", "화곡푸르지오", ["화곡푸르지오"], "서울", "강서구", "화곡동", "11500", 2004, 906, 59.0, 55000, 40000),
    ("mokdong-central", "목동센트럴아이파크위브", ["목동센트럴"], "서울", "양천구", "목동", "11470", 2021, 925, 59.0, 118000, 70000),
    ("seohyeon-hyoja", "서현효자촌6단지", ["효자촌"], "경기", "성남시 분당구", "서현동", "41135", 1992, 1495, 84.0, 118000, 75000),
    ("jeongdon-hanjin", "정든마을한진6단지", ["정든마을"], "경기", "성남시 분당구", "정자동", "41135", 1995, 1096, 84.0, 125000, 80000),
    ("pangyo-won5", "판교원마을5단지", ["판교원마을"], "경기", "성남시 분당구", "판교동", "41135", 2010, 640, 84.0, 190000, 108000),
    ("gwanggyo-chamnuri", "광교호수마을참누리", ["광교참누리"], "경기", "수원시 영통구", "하동", "41117", 2012, 1015, 84.0, 98000, 60000),
    ("sinjeong-maeul", "신정마을", ["수지신정마을"], "경기", "용인시 수지구", "풍덕천동", "41465", 1996, 1430, 84.0, 82000, 55000),
    ("dongtan-richer", "동탄역린더파크", ["린더파크"], "경기", "화성시", "오산동", "41590", 2021, 1028, 84.0, 102000, 64000),
    ("ilsan-yojin", "일산요진와이시티", ["요진와이시티"], "경기", "고양시 일산동구", "백석동", "41285", 2014, 1780, 84.0, 78000, 48000),
    ("pyeongchon-xy", "평촌자이엘라", ["평촌자이"], "경기", "안양시 동안구", "비산동", "41173", 2019, 900, 84.0, 95000, 60000),
    ("songdo-firstworld", "송도더샵퍼스트월드", ["송도더샵"], "인천", "연수구", "송도동", "28185", 2009, 2816, 84.0, 94000, 58000),
    ("juan-ssangyong", "주안쌍용스위트닉스", ["주안쌍용"], "인천", "미추홀구", "주안동", "28177", 1995, 660, 84.0, 34000, 28000),
    ("haeundae-xi", "해운대자이", ["해운대자이2차"], "부산", "해운대구", "우동", "26350", 2010, 1180, 84.0, 108000, 62000),
    ("beomeo-doosan", "범어두산위브더제니스", ["범어두산", "두산위브더제니스"], "대구", "수성구", "범어동", "27260", 2014, 1317, 84.0, 145000, 82000),
    ("dalseo-sibeom", "달서시범", ["두류동 달서시범"], "대구", "달서구", "두류동", "27290", 1988, 780, 84.0, 25000, 20500),
    ("daedeok-tb4", "대덕테크노밸리4단지", ["대덕테크노밸리"], "대전", "유성구", "지족동", "30200", 2005, 900, 84.0, 52000, 34000),
    ("jungdong-hanareum", "중동한아름", ["부천한아름"], "경기", "부천시 원미구", "중동", "41192", 1994, 1230, 59.0, 30000, 23000),
    ("sanggye-jugong7", "상계주공7단지", ["상계주공", "상계주공7"], "서울", "노원구", "상계동", "11350", 1987, 1650, 59.0, 52000, 36000),
    ("yeoksam-lucky", "역삼럭키", ["역삼 럭키", "럭키(963)"], "서울", "강남구", "역삼동", "11680", 1988, 1120, 84.0, 260000, 120000),
    ("suwan-buyeong", "수완부영사랑으로", ["수완부영"], "광주", "광산구", "수완동", "29200", 2008, 1110, 84.0, 46000, 37000),
]

MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
DEAL_MONTHS = ["2026-09", "2026-10", "2026-11", "2026-12"]


def round500(x: float) -> int:
    return int(round(x / 500.0) * 500)


def build_trend(rng: random.Random, sale: int, jeonse: int):
    """12개월 추이 — 최신월(2026-12)이 기준가가 되도록 뒤로 거슬러 계산."""
    s, j = float(sale), float(jeonse)
    back = [(s, j)]
    for _ in range(11):
        r_sale = rng.uniform(-0.008, 0.014)
        r_jeonse = rng.uniform(-0.012, 0.010)
        s = s / (1.0 + r_sale)
        j = j / (1.0 + r_jeonse)
        back.append((s, j))
    back.reverse()
    out = []
    for ym, (sv, jv) in zip(MONTHS, back):
        out.append({"ym": ym, "sale": round500(sv), "jeonse": round500(jv)})
    # 최신월은 기준가와 정확히 일치시킨다
    out[-1]["sale"] = sale
    out[-1]["jeonse"] = jeonse
    return out


def build_deals(rng: random.Random, base_price: int, area: float, kind: str):
    deals = []
    picks = rng.sample(DEAL_MONTHS, 3)
    picks.sort(reverse=True)
    for i, ym in enumerate(picks):
        day = rng.randint(2, 27)
        price = round500(base_price * (1.0 + rng.uniform(-0.035, 0.035)))
        a = round(area + rng.choice([0.0, 0.0, 0.0, 2.5, -2.5, 1.2]), 2)
        if a < 20:
            a = area
        deals.append({
            "date": f"{ym}-{day:02d}",
            "price": price,
            "area": a,
            "floor": rng.randint(2, 29),
            "kind": kind,
        })
    return deals


def main():
    complexes = []
    for (cid, name, aliases, sido, sigungu, dong, code, built, households, area, sale, jeonse) in COMPLEXES:
        rng = random.Random("apt-price:" + cid)
        trend = build_trend(rng, sale, jeonse)
        sale_deals = build_deals(rng, sale, area, "sale")
        jeonse_deals = build_deals(rng, jeonse, area, "jeonse")
        complexes.append({
            "id": cid,
            "name": name,
            "aliases": aliases,
            "sido": sido,
            "sigungu": sigungu,
            "dong": dong,
            "location": f"{sido} {sigungu} {dong}",
            "sigungu_code": code,
            "built": built,
            "households": households,
            "area": area,
            "sale": sale,
            "jeonse": jeonse,
            "trend": trend,
            "deals": {"sale": sale_deals, "jeonse": jeonse_deals},
        })

    payload = {
        "asOf": "2026-12",
        "dataMode": "sample",
        "disclaimer": "화면의 시세·거래 내역은 실제 국토교통부 실거래가가 아닌 샘플(예시) 데이터입니다. 국토교통부 실거래가 API 활용승인 후 실제 데이터로 자동 전환됩니다.",
        "complexes": complexes,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(complexes)} complexes)")


if __name__ == "__main__":
    main()
