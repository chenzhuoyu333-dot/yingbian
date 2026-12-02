"""生成演示视频的分段转场卡（1080×1920，和手机录屏同尺寸）。

用法：python tools/make_title_cards.py
输出：交付/转场卡/*.png

设计：沿用 App 的浅紫底 + 白色圆角卡 + 紫色强调，做成"像 App 一屏"的转场页，
      每段视频开头放 1.2–1.5 秒，再接录屏。
"""

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
OUT = Path(__file__).resolve().parent.parent.parent / "软创" / "交付" / "转场卡"

BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
REG = r"C:\Windows\Fonts\msyh.ttc"

PURPLE = (109, 74, 160)
INK = (31, 35, 48)
BODY = (91, 102, 117)
MUTED = (138, 148, 163)
CARD = (255, 255, 255)
BG_TOP = (247, 244, 252)
BG_BOTTOM = (253, 252, 255)
CHIP_BG = (239, 233, 248)
LINE = (236, 232, 244)

# (文件名, 第几段, 标题, 副标题, 你会看到)
CARDS = [
    ("00_封面", "", "应变", "让计划跟得上变化", "一张能改的行程图"),
    ("01_生成行程", "第 1 段", "一句话生成行程", "日期、出发点、一句偏好\n一键排出可执行的节点", "偏好 → 生成 → 12 个节点"),
    ("02_到站打卡", "第 2 段", "到站，它知道", "进围栏不算到，站够时间才算\n不是离得近就弹", "停留 2/2 分钟 → 确认打卡"),
    ("03_偏好美食", "第 3 段", "说一句想吃什么", "地点全部来自高德检索\n模型只负责听懂你想怎么玩", "一句话 → 换掉一站"),
    ("04_降雨方案", "第 4 段", "下雨了，谁说了算？", "15:00 起中雨，两个户外点受影响\nA 保时间 / B 保体验", "影响面板 → 两套方案 → 采用"),
    ("05_撤销", "第 5 段", "改错了能退", "采用之后不满意\n一键退回上一版", "撤销 → 节点恢复原样"),
    ("06_晚点方案", "第 6 段", "晚了 12 分钟", "只改受影响的那一段\n不推倒重来", "落后提醒 → 两套改法"),
]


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
    gd.ellipse([W * 0.1, -H * 0.12, W * 0.9, H * 0.35], fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    tint = Image.new("RGB", (W, H), (232, 224, 246))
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

    # 选中态：行程（紫色胶囊底）
    draw.rounded_rectangle([W * 0.5 - 300, top + 26, W * 0.5 - 120, top + 92], 33, fill=(238, 232, 248))

    # 行程：时间轴图标（竖线 + 三个节点 + 三条短横线），小尺寸下比房子清楚
    hx, hy = W * 0.5 - 210, top + 56
    draw.line([(hx - 16, hy - 26), (hx - 16, hy + 26)], fill=PURPLE, width=4)
    for dy in (-18, 0, 18):
        draw.ellipse([hx - 22, hy + dy - 6, hx - 10, hy + dy + 6], fill=PURPLE)
        draw.rounded_rectangle([hx - 4, hy + dy - 4, hx + 24, hy + dy + 4], 4, fill=PURPLE)

    # 铃铛
    bx, by = W * 0.5, top + 52
    draw.arc([bx - 17, by - 26, bx + 17, by + 12], 200, 340, fill=MUTED, width=5)
    draw.line([(bx - 17, by + 4), (bx + 17, by + 4)], fill=MUTED, width=5)
    draw.line([(bx - 17, by + 4), (bx - 17, by - 6)], fill=MUTED, width=5)
    draw.line([(bx + 17, by + 4), (bx + 17, by - 6)], fill=MUTED, width=5)
    draw.ellipse([bx - 4, by + 8, bx + 4, by + 16], fill=MUTED)

    # 人形
    px, py = W * 0.5 + 210, top + 52
    draw.ellipse([px - 12, py - 26, px + 12, py - 2], fill=MUTED)
    draw.arc([px - 22, py - 6, px + 22, py + 40], 180, 360, fill=MUTED, width=6)

    for text, cx, color in [("行程", W * 0.5 - 210, PURPLE), ("通知", W * 0.5, MUTED), ("我的", W * 0.5 + 210, MUTED)]:
        tw = draw.textlength(text, font=font(REG, 28))
        draw.text((cx - tw / 2, top + 106), text, font=font(REG, 28), fill=color)


def card_image(name: str, index: str, title: str, subtitle: str, hint: str) -> Image.Image:
    img = gradient_bg()
    draw = ImageDraw.Draw(img)
    status_bar(draw)

    if index:
        draw.text((84, 168), f"{index} / 共 6 段", font=font(REG, 28), fill=MUTED)
    brand = "应变 · 演示"
    bw = draw.textlength(brand, font=font(REG, 28))
    draw.text((W - 84 - bw, 168), brand, font=font(REG, 28), fill=MUTED)

    # 卡片
    x0, y0, x1, y1 = 84, 340, W - 84, 1180
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([x0, y0 + 14, x1, y1 + 14], 56, fill=(80, 60, 130, 24))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    img = Image.alpha_composite(img.convert("RGBA"), shadow).convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([x0, y0, x1, y1], 56, fill=CARD)

    pad = 76
    text_w = x1 - x0 - pad * 2

    # 量一遍高度（先排版再整体垂直居中，避免卡片下半截空一块）
    chips = index.split("第")[1].split("段")[0].strip() if index else ""
    entries = []
    if chips:
        entries.append(("chip", f"STEP 0{chips}", font(BOLD, 26), PURPLE, 52, 0))
    title_size = 92 if not index else 76
    tfont = font(BOLD, title_size)
    entries.append(("text", title, tfont, INK, int(title_size * 1.3), 40 if chips else 0))
    sfont = font(REG, 36)
    entries.append(("text", subtitle, sfont, BODY, 56, 26))
    entries.append(("line", "", None, None, 0, 46))
    entries.append(("text", "你会看到", font(REG, 26), MUTED, 40, 34))
    entries.append(("text", hint, font(BOLD, 34), PURPLE, 48, 2))

    total = 0
    for kind, text, f, _color, line_h, extra in entries:
        if kind == "chip":
            total += 52 + extra
        elif kind == "line":
            total += extra
        else:
            total += len(wrap(draw, text, f, text_w)) * line_h + extra

    cy = y0 + (y1 - y0 - total) // 2
    for kind, text, f, color, line_h, extra in entries:
        cy += extra
        if kind == "chip":
            cw = draw.textlength(text, font=f) + 44
            draw.rounded_rectangle([x0 + pad, cy, x0 + pad + cw, cy + 52], 26, fill=CHIP_BG)
            draw.text((x0 + pad + 22, cy + 11), text, font=f, fill=PURPLE)
            cy += 52
        elif kind == "line":
            draw.line([(x0 + pad, cy), (x1 - pad, cy)], fill=LINE, width=2)
        else:
            for line in wrap(draw, text, f, text_w):
                draw.text((x0 + pad, cy), line, font=f, fill=color)
                cy += line_h

    # 进度圆点
    dots_y = 1270
    total_dots = 6
    gap = 40
    start_x = W / 2 - (total_dots - 1) * gap / 2
    active = int(chips) if chips else 0
    for i in range(total_dots):
        cx = start_x + i * gap
        color = PURPLE if i + 1 == active else (218, 212, 232)
        draw.ellipse([cx - 7, dots_y - 7, cx + 7, dots_y + 7], fill=color)

    bottom_nav(draw)
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, index, title, subtitle, hint in CARDS:
        img = card_image(name, index, title, subtitle, hint)
        path = OUT / f"{name}.png"
        img.save(path, "PNG")
        print("已生成", path)


if __name__ == "__main__":
    main()


