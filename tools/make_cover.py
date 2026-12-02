"""生成演示视频封面（竖版 1080×1920 + 横版 1920×1080）。

用法：python tools/make_cover.py
输出：交付/转场卡_完整/封面_竖版.png、封面_横版.png
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent.parent.parent / "软创" / "交付" / "转场卡_完整"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
REG = r"C:\Windows\Fonts\msyh.ttc"

PURPLE = (109, 74, 160)
INK = (31, 35, 48)
BODY = (91, 102, 117)
MUTED = (138, 148, 163)
WHITE = (255, 255, 255)
BG_TOP = (247, 244, 252)
BG_BOTTOM = (253, 252, 255)

TITLE = "应变"
SUB = "让计划跟得上变化"
PARTS = [
    ("01", "基础功能", "生成 · 偏好 · 加站 · 撤销"),
    ("02", "应变", "到站 · 天气 · 迟到"),
]


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def gradient(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), BG_TOP)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)],
                  fill=tuple(int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3)))
    glow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glow).ellipse([w * 0.05, -h * 0.15, w * 0.95, h * 0.45], fill=85)
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    return Image.composite(Image.new("RGB", (w, h), (230, 221, 246)), img, glow)


def cover_portrait() -> Image.Image:
    W, H = 1080, 1920
    img = gradient(W, H)
    draw = ImageDraw.Draw(img)

    m = 96
    draw.text((m, 150), "应变 · 演示视频", font=font(BOLD, 30), fill=PURPLE)

    draw.text((m - 6, 430), TITLE, font=font(BOLD, 210), fill=INK)
    draw.text((m, 690), SUB, font=font(REG, 58), fill=BODY)

    draw.line([(m, 830), (W - m, 830)], fill=(226, 219, 240), width=2)

    y = 900
    for num, name, desc in PARTS:
        draw.text((m, y), num, font=font(BOLD, 30), fill=(150, 120, 190))
        draw.text((m + 70, y - 8), name, font=font(BOLD, 44), fill=INK)
        draw.text((m + 70, y + 50), desc, font=font(REG, 32), fill=MUTED)
        y += 150

    draw.line([(m, 1290), (W - m, 1290)], fill=(226, 219, 240), width=2)
    draw.text((m, 1340), "不是攻略，是一张能改的行程图", font=font(REG, 36), fill=MUTED)

    draw.text((m, H - 200), "2026 · 演示视频", font=font(REG, 28), fill=MUTED)
    return img


def cover_landscape() -> Image.Image:
    W, H = 1920, 1080
    img = gradient(W, H)
    draw = ImageDraw.Draw(img)

    m = 140
    draw.text((m, 120), "应变 · 演示视频", font=font(BOLD, 30), fill=PURPLE)

    draw.text((m - 8, 250), TITLE, font=font(BOLD, 230), fill=INK)
    draw.text((m, 530), SUB, font=font(REG, 62), fill=BODY)

    draw.line([(m, 660), (m + 620, 660)], fill=(226, 219, 240), width=2)

    y = 720
    for num, name, desc in PARTS:
        draw.text((m, y), num, font=font(BOLD, 28), fill=(150, 120, 190))
        draw.text((m + 64, y - 8), name, font=font(BOLD, 40), fill=INK)
        desc_x = m + 64 + draw.textlength(name, font=font(BOLD, 40)) + 28
        draw.text((desc_x, y + 2), desc, font=font(REG, 30), fill=MUTED)
        y += 84

    # 右侧：一张"行程卡"示意
    x0, y0, x1, y1 = 1150, 190, 1790, 900
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([x0, y0 + 16, x1, y1 + 16], 44, fill=(80, 60, 130, 26))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    rgba = img.convert("RGBA")
    rgba.alpha_composite(shadow)
    img = rgba.convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([x0, y0, x1, y1], 44, fill=WHITE)

    rows = [("09:30", "出发", True), ("10:20", "老街漫步", False), ("14:50", "河边散步", False), ("16:10", "日落点", True)]
    ry = y0 + 90
    for i, (clock, name, accent) in enumerate(rows):
        color = PURPLE if accent else (200, 192, 216)
        if i < len(rows) - 1:
            draw.line([(x0 + 92, ry + 34), (x0 + 92, ry + 116)], fill=(234, 229, 244), width=3)
        draw.ellipse([x0 + 78, ry + 18, x0 + 106, ry + 46], fill=color)
        draw.text((x0 + 136, ry + 10), clock, font=font(BOLD, 30), fill=INK)
        draw.text((x0 + 136, ry + 52), name, font=font(REG, 26), fill=MUTED)
        ry += 116

    draw.rounded_rectangle([x0 + 78, ry + 10, x1 - 78, ry + 78], 39, fill=PURPLE)
    label = "采用方案 B"
    lw = draw.textlength(label, font=font(BOLD, 28))
    draw.text((x0 + (x1 - x0 - lw) / 2, ry + 30), label, font=font(BOLD, 28), fill=WHITE)

    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / "封面_竖版.png"
    cover_portrait().save(p)
    l = OUT / "封面_横版.png"
    cover_landscape().save(l)
    print("已生成", p)
    print("已生成", l)


if __name__ == "__main__":
    main()

