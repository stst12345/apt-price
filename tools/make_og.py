#!/usr/bin/env python3
"""🏠 아파트 실거래·전세가율 비교기 — og-image.png (1200×630) 생성."""
from __future__ import annotations

import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "og-image.png"
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
MONO = "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf"


def font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(MONO if mono else FONT, size)


def main() -> None:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), "#1d4ed8")
    d = ImageDraw.Draw(img)
    # 대각선 그라데이션 (블루 → 스카이 → 민트)
    c0, c1, c2 = (0x1d, 0x4e, 0xd8), (0x0e, 0x74, 0x90), (0x05, 0x96, 0x69)
    for y in range(H):
        ty = y / H
        for x in range(0, W, 8):
            tx = (x / W) * 0.55 + ty * 0.45
            if tx < 0.5:
                k = tx / 0.5
                r = int(c0[0] + (c1[0] - c0[0]) * k)
                g = int(c0[1] + (c1[1] - c0[1]) * k)
                b = int(c0[2] + (c1[2] - c0[2]) * k)
            else:
                k = (tx - 0.5) / 0.5
                r = int(c1[0] + (c2[0] - c1[0]) * k)
                g = int(c1[1] + (c2[1] - c1[1]) * k)
                b = int(c1[2] + (c2[2] - c1[2]) * k)
            d.rectangle([x, y, x + 8, y], fill=(r, g, b))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([W - 260, -150, W + 180, 290], fill=(255, 255, 255, 26))
    od.ellipse([-160, H - 220, 220, H + 160], fill=(255, 255, 255, 20))
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(img)

    # 왼쪽 타이틀
    d.text((64, 62), "아파트 전세가율 비교기", font=font(66), fill="#ffffff")
    d.text((66, 154), "실거래가 대비 전세가율, 한눈에", font=font(36), fill="#ffe08a")
    d.text((64, 228), "동네·단지 검색 → 매매가·전세가·전세가율(%)", font=font(27), fill="#ffffff")
    d.text((64, 270), "안전 · 주의 · 위험 신호등  /  최근 12개월 추이 차트", font=font(27), fill="#ffffff")
    d.text((64, 312), "단지별 익명 한줄평 & 전세 위험도 투표", font=font(27), fill="#ffffff")

    # 칩
    chips = ["무료", "회원가입 없음", "모의계산", "실거래 연동 준비"]
    x = 64
    for c in chips:
        tw = d.textlength(c, font=font(22))
        od2 = ImageDraw.Draw(ov)
        x1 = x + tw + 40
        od2.rounded_rectangle([x, 388, x1, 440], radius=26, fill=(255, 255, 255, 40), outline=(255, 255, 255, 120), width=2)
        x = x1 + 12
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(img)
    x = 64
    for c in chips:
        d.text((x + 20, 397), c, font=font(22), fill="#ffffff")
        x += d.textlength(c, font=font(22)) + 52

    # 오른쪽 전세가율 카드
    cx, cy, rad = 935, 300, 165
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill="#ffffff")
    d.pieslice([cx - rad, cy - rad, cx + rad, cy + rad], start=-90, end=-90 + int(360 * 0.492), fill="#34d399")
    d.ellipse([cx - rad + 46, cy - rad + 46, cx + rad - 46, cy + rad - 46], fill="#ffffff")
    d.text((cx, cy - 28), "49.2%", font=font(66, mono=True), fill="#0f172a", anchor="mm")
    d.text((cx, cy + 40), "전세가율 · 안전", font=font(24), fill="#059669", anchor="mm")

    d.text((64, 506), "apt.1yeol.com", font=font(38), fill="#ffe08a")
    d.text((64, 562), "전세가율 계산 · 단지 추이 · 익명 한줄평 · 오늘 많이 본 동네", font=font(22), fill="#dcfce7")

    img.save(OUT, "PNG", optimize=True)
    print("wrote", OUT.relative_to(ROOT), img.size)


if __name__ == "__main__":
    main()
