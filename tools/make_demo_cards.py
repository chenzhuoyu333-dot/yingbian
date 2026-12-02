"""生成演示视频的完整转场页：两个部分封面 + 过渡页 + 7 段功能卡。

用法：python tools/make_demo_cards.py
输出：交付/转场卡_完整/*.png（1080×1920）
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
OUT = Path(__file__).resolve().parent.parent.parent / "软创" / "交付" / "转场卡_完整"

BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
REG = r"C:\Windows\Fonts\msyh.ttc"

PURPLE = (109, 74, 160)
PURPLE_DIM = (150, 120, 190)
INK = (31, 35, 48)
BODY = (91, 102, 117)
MUTED = (138, 148, 163)
CARD = (255, 255, 255)
BG_TOP = (247, 244, 252)
BG_BOTTOM = (253, 252, 255)
CHIP_BG = (239, 233, 248)
LINE = (236, 232, 244)

# ─────────────────────────── 内容 ───────────────────────────

PART1 = {
    "no": "PART 01 / 02",
    "title": "基础功能",
    "sub": "把行程排出来，也改得动",
    "items": ["生成计划全过程", "偏好显示", "自主加站", "撤销"],
}

PART2 = {
    "no": "PART 02 / 02",
    "title": "应变",
    "sub": "自己发现变化，自己给出改法",
    "items": ["自动定位，到站才提示", "天气变了，给两套方案", "迟到了，只改一段"],
}

BRIDGE = {
    "title": ["应变，", "自主变化体现在哪里？"],
    "sub": "不是弹出提醒，而是自己判断、自己给改法",
    "rows": [
        ("行踪", "站进围栏不算到，停够才算", "→ 到站才提示打卡"),
        ("天气", "两个户外点受影响", "→ 两套方案任选"),
        ("迟到", "只改受影响的那一段", "→ 不推倒重来"),
    ],
    "foot": "接下来三段，都是它自己判断、自己改的",
}

# (文件名, 标题, 副标题, 你会看到)
PART1_STEPS = [
    ("01_生成计划", "一句话排出一整天", "日期、出发点、一句偏好\n从空白到可执行的节点", "偏好 → 生成 → 节点落位"),
    ("02_偏好", "偏好不是摆设", "勾了兴趣、说了口味\n挑地点时真的按它来", "口味偏好 → 换了餐厅"),
    ("03_自主加站", "想加一站，随时加", "搜一个地点，插到顺路的位置\n后面全部自动顺延", "加一站 → 时间轴重排"),
    ("04_撤销", "改错了，一键退回", "每次改动都有版本\n不满意就退回上一版", "撤销 → 节点恢复原样"),
]

PART2_STEPS = [
    ("07_到站定位", "到没到，它自己看", "后台自动定位你的行踪\n站进围栏不算到，停够才算", "停留 2/2 分钟 → 确认打卡"),
    ("08_天气改方案", "下雨了，方案自己变", "两个户外点受影响\nA 保时间 / B 保体验", "影响面板 → 两套方案 → 采用"),
    ("09_迟到改方案", "晚了 90 分钟", "只改受影响的那一段\n不推倒重来", "落后提醒 → 跳过或顺延这一段"),
]


# ─────────────────────────── 基础绘制 ───────────────────────────

def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    for raw in text.split("\n"):
        if not raw:
            lines.append("")
            continue
        current = ""
        for ch in raw:
            if draw.textlength(current + ch, font=f) <= width:
                current += ch
            else:
                lines.append(current)
                current = ch
        lines.append(current)
    return lines


def gradient_bg() -> Image.Image:
    img = Image.new("RGB", (W, H), BG_TOP)
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        color = tuple(int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3))
        draw.line([(0, y), (W, y)], fill=color)
    glow = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(glow)
    gd.ellipse([W * 0.05, -H * 0.15, W * 0.95, H * 0.4], fill=80)
    glow = glow.filter(ImageFilter.GaussianBlur(130))
    tint = Image.new("RGB", (W, H), (231, 222, 246))
    return Image.composite(tint, img, glow)


def status_bar(draw: ImageDraw.ImageDraw) -> None:
    draw.text((84, 66), "10:18", font=font(REG, 30), fill=INK)
    x = W - 250
    for i in range(4):
        draw.rounded_rectangle([x + i * 16, 96 - i * 5, x + i * 16 + 9, 96], 3, fill=INK)
    x += 78
    draw.arc([x, 74, x + 34, 108], 300, 60, fill=INK, width=4)
    draw.arc([x + 8, 82, x + 26, 100], 300, 60, fill=INK, width=4)
    x += 56
    draw.rounded_rectangle([x, 76, x + 52, 100], 6, outline=INK, width=3)
    draw.rounded_rectangle([x + 4, 80, x + 34, 96], 3, fill=INK)
    draw.rounded_rectangle([x + 54, 84, x + 58, 92], 2, fill=INK)


def bottom_nav(draw: ImageDraw.ImageDraw) -> None:
    top = H - 250
    draw.rectangle([0, top, W, H], fill=(255, 255, 255))
    draw.line([(0, top), (W, top)], fill=(232, 229, 240), width=2)
    draw.rounded_rectangle([W * 0.5 - 300, top + 26, W * 0.5 - 120, top + 92], 33, fill=(238, 232, 248))

    hx, hy = W * 0.5 - 210, top + 56
    draw.line([(hx - 16, hy - 26), (hx - 16, hy + 26)], fill=PURPLE, width=4)
    for dy in (-18, 0, 18):
        draw.ellipse([hx - 22, hy + dy - 6, hx - 10, hy + dy + 6], fill=PURPLE)
        draw.rounded_rectangle([hx - 4, hy + dy - 4, hx + 24, hy + dy + 4], 4, fill=PURPLE)

    bx, by = W * 0.5, top + 52
    draw.arc([bx - 17, by - 26, bx + 17, by + 12], 200, 340, fill=MUTED, width=5)
    draw.line([(bx - 17, by + 4), (bx + 17, by + 4)], fill=MUTED, width=5)
    draw.line([(bx - 17, by + 4), (bx - 17, by - 6)], fill=MUTED, width=5)
    draw.line([(bx + 17, by + 4), (bx + 17, by - 6)], fill=MUTED, width=5)
    draw.ellipse([bx - 4, by + 8, bx + 4, by + 16], fill=MUTED)

    px, py = W * 0.5 + 210, top + 52
    draw.ellipse([px - 12, py - 26, px + 12, py - 2], fill=MUTED)
    draw.arc([px - 22, py - 6, px + 22, py + 40], 180, 360, fill=MUTED, width=6)

    for text, cx, color in [("行程", W * 0.5 - 210, PURPLE), ("通知", W * 0.5, MUTED), ("我的", W * 0.5 + 210, MUTED)]:
        tw = draw.textlength(text, font=font(REG, 28))
        draw.text((cx - tw / 2, top + 106), text, font=font(REG, 28), fill=color)


def base_page() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = gradient_bg()
    draw = ImageDraw.Draw(img)
    status_bar(draw)
    brand = "应变 · 演示"
    bw = draw.textlength(brand, font=font(REG, 28))
    draw.text((W - 84 - bw, 168), brand, font=font(REG, 28), fill=MUTED)
    return img, draw


def add_card(img: Image.Image, box: tuple[int, int, int, int], radius: int = 56):
    """加一张带柔和阴影的白卡，返回新的 (img, draw)。"""
    x0, y0, x1, y1 = box
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([x0, y0 + 14, x1, y1 + 14], radius, fill=(80, 60, 130, 24))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    rgba = img.convert("RGBA")
    rgba.alpha_composite(shadow)
    img = rgba.convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(box, radius, fill=CARD)
    return img, draw


# ─────────────────────────── 三种页面 ───────────────────────────

def page_section(img: Image.Image, draw: ImageDraw.ImageDraw, spec: dict) -> None:
    draw.text((84, 168), spec["no"], font=font(BOLD, 28), fill=PURPLE)

    y = 420
    draw.text((84, y), spec["title"], font=font(BOLD, 108), fill=INK)
    y += 150
    draw.text((84, y), spec["sub"], font=font(REG, 38), fill=BODY)

    y += 96
    draw.line([(84, y), (W - 84, y)], fill=LINE, width=2)
    y += 56

    for i, item in enumerate(spec["items"], start=1):
        draw.text((84, y), f"0{i}", font=font(BOLD, 30), fill=PURPLE_DIM)
        draw.text((84 + 86, y - 6), item, font=font(BOLD, 40), fill=INK)
        y += 96

    # 两部分进度条
    bar_y = 1420
    half = (W - 168 - 24) / 2
    active = 0 if spec["title"] == "基础功能" else 1
    for i in range(2):
        bx = 84 + i * (half + 24)
        filled = i <= active
        draw.rounded_rectangle([bx, bar_y, bx + half, bar_y + 10], 5,
                               fill=PURPLE if filled else (226, 220, 238))
        label = "01 基础功能" if i == 0 else "02 应变"
        draw.text((bx, bar_y + 30), label, font=font(REG, 26),
                  fill=INK if filled else MUTED)

    bottom_nav(draw)


def page_bridge(img: Image.Image, draw: ImageDraw.ImageDraw):
    draw.text((84, 168), "从基础功能，到应变", font=font(REG, 28), fill=MUTED)

    y = 300
    for line in BRIDGE["title"]:
        draw.text((84, y), line, font=font(BOLD, 84), fill=INK)
        y += 118

    y += 24
    draw.text((84, y), BRIDGE["sub"], font=font(REG, 34), fill=BODY)

    # 三行说明，用一张白卡承载
    x0, y0, x1, y1 = 84, y + 92, W - 84, y + 92 + 700
    img, draw = add_card(img, (x0, y0, x1, y1), 48)

    row_y = y0 + 64
    for i, (label, desc, result) in enumerate(BRIDGE["rows"], start=1):
        draw.ellipse([x0 + 56, row_y + 6, x0 + 56 + 44, row_y + 50], fill=CHIP_BG)
        num = f"{i}"
        nw = draw.textlength(num, font=font(BOLD, 26))
        draw.text((x0 + 56 + 22 - nw / 2, row_y + 14), num, font=font(BOLD, 26), fill=PURPLE)
        draw.text((x0 + 128, row_y), label, font=font(BOLD, 40), fill=INK)
        draw.text((x0 + 128, row_y + 56), desc, font=font(REG, 30), fill=BODY)
        draw.text((x0 + 128, row_y + 100), result, font=font(BOLD, 30), fill=PURPLE)
        row_y += 196

    draw.text((84, y1 + 56), BRIDGE["foot"], font=font(REG, 30), fill=MUTED)
    bottom_nav(draw)
    return img, draw


def page_step(img: Image.Image, draw: ImageDraw.ImageDraw, part: int, step: int, total: int,
              title: str, subtitle: str, hint: str):
    draw.text((84, 168), f"第 {step} 段 / 共 {total} 段", font=font(REG, 28), fill=MUTED)

    x0, y0, x1, y1 = 84, 340, W - 84, 1180
    img, draw = add_card(img, (x0, y0, x1, y1), 56)

    pad = 76
    text_w = x1 - x0 - pad * 2
    chip = f"PART {part} · {step:02d}"
    tfont = font(BOLD, 76)
    sfont = font(REG, 36)
    hfont = font(BOLD, 34)

    total_h = 52 + 40 + len(wrap(draw, title, tfont, text_w)) * 99 + 26 + \
        len(wrap(draw, subtitle, sfont, text_w)) * 56 + 46 + 40 + 34 + len(wrap(draw, hint, hfont, text_w)) * 48
    cy = y0 + (y1 - y0 - total_h) // 2

    cw = draw.textlength(chip, font=font(BOLD, 26)) + 44
    draw.rounded_rectangle([x0 + pad, cy, x0 + pad + cw, cy + 52], 26, fill=CHIP_BG)
    draw.text((x0 + pad + 22, cy + 11), chip, font=font(BOLD, 26), fill=PURPLE)
    cy += 92

    for line in wrap(draw, title, tfont, text_w):
        draw.text((x0 + pad, cy), line, font=tfont, fill=INK)
        cy += 99
    cy += 26

    for line in wrap(draw, subtitle, sfont, text_w):
        draw.text((x0 + pad, cy), line, font=sfont, fill=BODY)
        cy += 56
    cy += 46

    draw.line([(x0 + pad, cy), (x1 - pad, cy)], fill=LINE, width=2)
    cy += 40

    draw.text((x0 + pad, cy), "你会看到", font=font(REG, 26), fill=MUTED)
    cy += 34
    for line in wrap(draw, hint, hfont, text_w):
        draw.text((x0 + pad, cy), line, font=hfont, fill=PURPLE)
        cy += 48

    # 本部分的进度点
    dots_y = 1270
    gap = 40
    start_x = W / 2 - (total - 1) * gap / 2
    for i in range(total):
        cx = start_x + i * gap
        color = PURPLE if i + 1 == step else (218, 212, 232)
        draw.ellipse([cx - 7, dots_y - 7, cx + 7, dots_y + 7], fill=color)

    bottom_nav(draw)
    return img, draw


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    img, draw = base_page()
    page_section(img, draw, PART1)
    img.save(OUT / "00_第一部分.png")

    for i, (name, title, subtitle, hint) in enumerate(PART1_STEPS, start=1):
        img, draw = base_page()
        img, draw = page_step(img, draw, 1, i, len(PART1_STEPS), title, subtitle, hint)
        img.save(OUT / f"{name}.png")

    img, draw = base_page()
    img, draw = page_bridge(img, draw)
    img.save(OUT / "05_过渡_应变在哪.png")

    img, draw = base_page()
    page_section(img, draw, PART2)
    img.save(OUT / "06_第二部分.png")

    for i, (name, title, subtitle, hint) in enumerate(PART2_STEPS, start=1):
        img, draw = base_page()
        img, draw = page_step(img, draw, 2, i, len(PART2_STEPS), title, subtitle, hint)
        img.save(OUT / f"{name}.png")

    for p in sorted(OUT.glob("*.png")):
        print("已生成", p.name)


if __name__ == "__main__":
    main()



