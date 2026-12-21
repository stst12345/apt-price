#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 — 실제 Chromium UI 종단 테스트 + 대표 스크린샷.

실행:
    LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import create_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS = ROOT / "screenshots"
SHOTS.mkdir(exist_ok=True)
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((ROOT / "data" / "sample_complexes.json").read_text(encoding="utf-8"))
COMPLEXES = SAMPLE["complexes"]
SLOTS = SITE["adsense"]["slots"]
SEOUL = sum(1 for c in COMPLEXES if c["sido"] == "서울")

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


def stub_fetcher(q):
    return [
        {"kind": "news", "title": f"{q} 관련 뉴스 1", "description": "뉴스 설명입니다.", "link": "https://example.com/n1", "source": "뉴스", "date": "2026-12-21"},
        {"kind": "news", "title": f"{q} 관련 뉴스 2", "description": "뉴스 설명입니다.", "link": "https://example.com/n2", "source": "뉴스", "date": "2026-12-20"},
        {"kind": "blog", "title": f"{q} 블로그 후기", "description": "블로그 설명입니다.", "link": "https://example.com/b1", "source": "블로그A", "date": "2026-12-19"},
    ]


def text(page, selector):
    return page.locator(selector).inner_text().strip()


def main():
    db_path = ROOT / "tmp" / "apt-test-ui.db"
    db_path.parent.mkdir(exist_ok=True)
    srv = create_server(port=0, db_path=db_path, fresh=True, naver_fetcher=stub_fetcher)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    page_errors: list[str] = []

    def attach(page):
        page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
            page = ctx.new_page()
            attach(page)

            print("\n[1. 홈 — 렌더링 · 검색 · 필터]")
            page.goto(base + "/", wait_until="networkidle")
            check("홈 title", "아파트 실거래가·전세가율 비교기" in page.title(), True)
            check("홈 h1", text(page, "h1"), "아파트 실거래가·전세가율 비교기")
            check("단지 카드 36", page.locator("#complex-list .complex-card").count(), 36)
            check("데이터 배지", text(page, "#data-mode-badge"), "샘플(예시) 데이터")
            check_true("데이터 안내 문구", "샘플" in text(page, "#data-notice-text"))
            check("빠른 칩 6", page.locator("#quick-chips .chip").count(), 6)
            check("시도 칩", page.locator("#sido-chips .filter-chip").count(), 1 + len({c["sido"] for c in COMPLEXES}))
            check("광고 ins(슬롯 지정) 3", page.locator("ins.adsbygoogle[data-ad-slot]").count(), 3)
            ins_slots = page.evaluate("Array.from(document.querySelectorAll('ins.adsbygoogle[data-ad-slot]')).map(e=>e.getAttribute('data-ad-slot')).sort()")
            check("광고 슬롯 ID", ins_slots, sorted(SLOTS.values()))

            page.fill("#search-input", "잠실")
            page.click("#search-btn")
            page.wait_for_timeout(300)
            check("잠실 검색 3", page.locator("#complex-list .complex-card").count(), 3)
            check_true("검색 상태 문구", '"잠실" 검색 결과 3개' in text(page, "#search-status"))
            hrefs = page.evaluate("Array.from(document.querySelectorAll('#complex-list .complex-card')).map(a=>a.getAttribute('href'))")
            check("검색 카드 링크", hrefs, ["/c/jamsil-els", "/c/jamsil-ricenz", "/c/jamsil-trizium"])
            page.click("#search-status button")
            page.wait_for_timeout(200)
            check("검색 초기화 36", page.locator("#complex-list .complex-card").count(), 36)

            page.fill("#search-input", "은마")
            page.click("#search-btn")
            page.wait_for_timeout(200)
            check("은마 1건", page.locator("#complex-list .complex-card").count(), 1)
            check_true("은마 카드 링크", page.locator("#complex-list .complex-card").get_attribute("href") == "/c/eunma" and "은마" in page.locator("#complex-list .complex-card").inner_text())
            page.click("#search-status button")

            page.click("#quick-chips .chip[data-q='분당']")
            page.wait_for_timeout(200)
            check("빠른칩 분당 3", page.locator("#complex-list .complex-card").count(), 3)
            check("검색창에 분당", page.input_value("#search-input"), "분당")
            page.click("#search-status button")

            page.click("#sido-chips .filter-chip[data-sido='서울']")
            page.wait_for_timeout(200)
            check("서울 필터", page.locator("#complex-list .complex-card").count(), SEOUL)
            page.click("#sido-chips .filter-chip[data-sido='전체']")
            page.wait_for_timeout(200)
            check("전체 복귀 36", page.locator("#complex-list .complex-card").count(), 36)
            check("홈 가로 넘침 0", page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)

            print("\n[2. 전세가율 계산기]")
            page.fill("#calc-sale", "315000")
            page.fill("#calc-jeonse", "155000")
            page.click("#calc-run")
            page.wait_for_timeout(200)
            check("계산 결과 표시", page.locator("#calc-output").is_visible(), True)
            check("계산 비율", text(page, "#calc-ratio"), "49.2")
            check("계산 신호등", text(page, "#calc-risk"), "안전")
            check("계산 매매가", text(page, "#calc-sale-out"), "31억 5,000만원")
            check("계산 전세가", text(page, "#calc-jeonse-out"), "15억 5,000만원")
            check_true("계산 여유", "30.8%p 남음" in text(page, "#calc-margin"))
            check("마커 위치", page.evaluate("document.getElementById('calc-marker').style.left"), "49.2%")
            check_true("안전 설명", "60% 이하" in text(page, "#calc-desc"))

            page.fill("#calc-sale", "31.5억")
            page.fill("#calc-jeonse", "15.5억")
            page.click("#calc-run")
            check("억 단위 입력 49.2", text(page, "#calc-ratio"), "49.2")

            page.click(".calc-examples .chip[data-sale='34000']")
            page.wait_for_timeout(150)
            check("예시 칩 82.4", text(page, "#calc-ratio"), "82.4")
            check("예시 칩 위험", text(page, "#calc-risk"), "위험")
            check_true("위험 여유 초과", "초과" in text(page, "#calc-margin"))

            page.fill("#calc-sale", "abc")
            page.fill("#calc-jeonse", "155000")
            page.click("#calc-run")
            check("잘못된 매매가 결과 숨김", page.locator("#calc-output").is_visible(), False)
            check_true("잘못된 입력 메시지", "매매가" in text(page, "#calc-empty"))

            page.fill("#calc-sale", "215000")
            page.fill("#calc-jeonse", "130000")
            page.click("#calc-run")
            check("60.5 주의", text(page, "#calc-risk"), "주의")
            page.click("#calc-reset")
            check("지우기 결과 숨김", page.locator("#calc-output").is_visible(), False)
            check("지우기 입력 비움", page.input_value("#calc-sale"), "")

            print("\n[3. 뉴스 · 인기 보드(홈)]")
            check("홈 뉴스 카드 3", page.locator("#news-list .news-card").count(), 3)
            check_true("뉴스 카드 제목", "관련 뉴스 1" in page.locator("#news-list").inner_text())
            check("뉴스 카드 새창", page.locator("#news-list .news-card").first.get_attribute("target"), "_blank")
            check_true("인기 보드 초기 비어 있음", "조회 기록이 없습니다" in text(page, "#popular-list"))
            page.screenshot(path=str(SHOTS / "ui-01-home-desktop.png"))

            print("\n[4. 단지 상세 — 수치 · 차트 · 투표 · 한줄평]")
            page.goto(base + "/c/jamsil-els", wait_until="networkidle")
            check("단지 title", "잠실엘스" in page.title(), True)
            check_true("단지 h1", "잠실엘스" in text(page, "h1"))
            check("stat 매매", text(page, "#stat-sale"), "31억 5,000만원")
            check("stat 전세", text(page, "#stat-jeonse"), "15억 5,000만원")
            check("stat 전세가율", text(page, "#stat-ratio"), "49.2%")
            check("stat 신호등", text(page, "#stat-risk"), "안전")
            check("stat 12개월 변동", text(page, "#stat-change"), "+4.5%")
            check("stat 전세 변동", text(page, "#stat-change-sub"), "전세 -3.4%")
            check("마커 49.2%", page.evaluate("document.getElementById('complex-marker').style.left"), "49.2%")
            check("차트 원 24", page.locator("#trend-chart circle").count(), 24)
            check("차트 선 2", page.locator("#trend-chart path").count(), 2)
            check("매매 거래 3행", page.locator("#deals .section-card").nth(0).locator("tbody tr").count(), 3)
            check("전세 거래 3행", page.locator("#deals .section-card").nth(1).locator("tbody tr").count(), 3)
            check("같은 동네 다른 단지", page.locator("#same-dong-list .complex-card").count(), 2)
            check("단지 광고 ins(슬롯 지정) 3", page.locator("ins.adsbygoogle[data-ad-slot]").count(), 3)
            check("단지 뉴스 3", page.locator("#news-list .news-card").count(), 3)
            check_true("단지 뉴스 검색어에 단지명", "잠실엘스" in page.locator("#news-list").inner_text())

            check_true("투표 초기 없음", "아직 투표가 없습니다" in text(page, "#vote-summary"))
            page.click(".vote-btn[data-choice='caution']")
            page.wait_for_timeout(400)
            check("주의 1표", text(page, "#vote-caution"), "1")
            check_true("투표 요약", "총 1표" in text(page, "#vote-summary") and "주의 100%" in text(page, "#vote-summary"))
            check("투표 메시지", text(page, "#vote-msg"), "투표했습니다: 주의")
            check_true("선택 버튼 표시", "is-selected" in (page.locator(".vote-btn[data-choice='caution']").get_attribute("class") or ""))

            page.reload(wait_until="networkidle")
            check("새로고침 후 표 유지", text(page, "#vote-caution"), "1")
            check_true("새로고침 후 내 선택 유지", "is-selected" in (page.locator(".vote-btn[data-choice='caution']").get_attribute("class") or ""))
            page.click(".vote-btn[data-choice='safe']")
            page.wait_for_timeout(400)
            check("투표 변경 → 안전 1", text(page, "#vote-safe"), "1")
            check("투표 변경 → 주의 0", text(page, "#vote-caution"), "0")
            check_true("총 1표 유지", "총 1표" in text(page, "#vote-summary"))

            page.fill("#review-body", "짧")
            page.fill("#review-password", "1234")
            page.click("#review-submit")
            page.wait_for_timeout(150)
            check_true("짧은 한줄평 오류", "2~200자" in text(page, "#review-msg"))
            page.fill("#review-body", "역세권이라 실수요는 꾸준한데 전세 물량이 줄었어요")
            page.fill("#review-password", "12")
            page.click("#review-submit")
            page.wait_for_timeout(150)
            check_true("비밀번호 형식 오류", "4자리" in text(page, "#review-msg"))
            page.fill("#review-nickname", "테스터")
            page.fill("#review-password", "1234")
            page.click("#review-submit")
            page.wait_for_timeout(500)
            check("한줄평 1건", page.locator("#review-list .review-item").count(), 1)
            check("한줄평 카운트", text(page, "#review-count"), "(1)")
            check("한줄평 메시지", text(page, "#review-msg"), "한줄평을 등록했습니다.")
            check_true("한줄평 내용 표시", "전세 물량이 줄었어요" in text(page, "#review-list"))
            check("등록 후 본문 비움", page.input_value("#review-body"), "")

            page.reload(wait_until="networkidle")
            check("새로고침 후 한줄평 유지", page.locator("#review-list .review-item").count(), 1)

            # 삭제: 틀린 비번 → 거절, 맞는 비번 → 삭제
            def answer(pw):
                def handler(dialogs):
                    dialogs.accept(pw)
                return handler

            page.once("dialog", answer("9999"))
            page.click(".review-delete")
            page.wait_for_timeout(400)
            check_true("틀린 비번 삭제 거절", "일치하지 않습니다" in text(page, "#review-msg"))
            check("거절 후 유지", page.locator("#review-list .review-item").count(), 1)
            page.once("dialog", answer("1234"))
            page.click(".review-delete")
            page.wait_for_timeout(400)
            check("비번 맞으면 삭제", page.locator("#review-list .review-item").count(), 0)
            check_true("삭제 후 빈 안내", "아직 한줄평이 없습니다" in text(page, "#review-list"))
            check("삭제 메시지", text(page, "#review-msg"), "삭제했습니다.")

            page.locator("#trend").scroll_into_view_if_needed()
            page.wait_for_timeout(150)
            page.screenshot(path=str(SHOTS / "ui-02-complex-desktop.png"))

            print("\n[5. 인기 보드에 조회 반영]")
            page.goto(base + "/", wait_until="networkidle")
            check_true("인기 단지에 잠실엘스", "잠실엘스" in text(page, "#popular-list"))
            check_true("인기 단지 1회", "1회" in text(page, "#popular-list"))
            check_true("인기 동네에 잠실동", "잠실동" in text(page, "#popular-dongs"))
            check_true("인기 보드 오늘 라벨", "오늘(2026-" in text(page, "#popular-day"))

            print("\n[6. 위험 단지 · 404]")
            page.goto(base + "/c/juan-ssangyong", wait_until="networkidle")
            check("주안쌍용 전세가율", text(page, "#stat-ratio"), "82.4%")
            check("주안쌍용 위험", text(page, "#stat-risk"), "위험")
            check_true("위험 설명", "깡통전세" in text(page, "#risk-desc"))
            resp = page.goto(base + "/c/no-such-complex")
            check("없는 단지 404", resp.status, 404)
            check_true("404 페이지", "404" in page.locator("body").inner_text())

            print("\n[7. 모바일 390×844]")
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
            mpage = mctx.new_page()
            attach(mpage)
            mpage.goto(base + "/", wait_until="networkidle")
            check("모바일 홈 가로 넘침 0", mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            check("모바일 카드 36", mpage.locator("#complex-list .complex-card").count(), 36)
            mpage.fill("#calc-sale", "315000")
            mpage.fill("#calc-jeonse", "155000")
            mpage.click("#calc-run")
            mpage.wait_for_timeout(200)
            check("모바일 계산 49.2", text(mpage, "#calc-ratio"), "49.2")
            check("모바일 홈 계산 후 넘침 0", mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            mpage.screenshot(path=str(SHOTS / "ui-03-home-mobile.png"))
            mpage.goto(base + "/c/jamsil-els", wait_until="networkidle")
            check("모바일 단지 가로 넘침 0", mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            check("모바일 단지 차트", mpage.locator("#trend-chart circle").count(), 24)
            mpage.click(".vote-btn[data-choice='safe']")
            mpage.wait_for_timeout(400)
            check("모바일 투표", text(mpage, "#vote-safe"), "2")
            check("모바일 단지 계산 후 넘침 0", mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            mpage.screenshot(path=str(SHOTS / "ui-04-complex-mobile.png"))
            mctx.close()

            print("\n[8. API 장애 폴백 (data.js 정적 데이터로 동작)]")
            fctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
            fpage = fctx.new_page()
            attach(fpage)
            fpage.route("**/api/**", lambda route: route.abort())
            fpage.goto(base + "/", wait_until="domcontentloaded")
            fpage.wait_for_timeout(600)
            check("폴백 홈 카드 36", fpage.locator("#complex-list .complex-card").count(), 36)
            check_true("폴백 인기 보드 안내", "지금 불러올 수 없습니다" in text(fpage, "#popular-list"))
            check_true("폴백 뉴스 안내", "지금 불러올 수 없습니다" in text(fpage, "#news-list"))
            fpage.fill("#calc-sale", "315000")
            fpage.fill("#calc-jeonse", "155000")
            fpage.click("#calc-run")
            check("폴백 계산기 동작", text(fpage, "#calc-ratio"), "49.2")
            fpage.goto(base + "/c/jamsil-els", wait_until="domcontentloaded")
            fpage.wait_for_timeout(600)
            check("폴백 단지 수치", text(fpage, "#stat-ratio"), "49.2%")
            check("폴백 차트", fpage.locator("#trend-chart circle").count(), 24)
            check_true("폴백 한줄평 안내", "지금 불러올 수 없습니다" in text(fpage, "#review-list"))
            check("폴백 단지 가로 넘침 0", fpage.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            fctx.close()

            check("pageerror 총 0", page_errors, [])
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n=== test_ui: {passes} PASS / {len(fails)} FAIL ===")
    if fails:
        print("FAILED:", fails[:25])
        sys.exit(1)


if __name__ == "__main__":
    main()
