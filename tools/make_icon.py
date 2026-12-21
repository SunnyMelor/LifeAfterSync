from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def rounded(draw: ImageDraw.ImageDraw, box, radius: int, **kwargs) -> None:
    draw.rounded_rectangle(box, radius=radius, **kwargs)


def make_icon(size: int = 256) -> Image.Image:
    scale = 4
    s = size * scale
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # 背景：蓝色圆角方块，轻微上下渐变
    rounded(draw, (12 * scale, 12 * scale, 244 * scale, 244 * scale), 48 * scale, fill="#1E5DD3")
    for i in range(244 - 16):
        t = i / (244 - 16)
        r = int(30 + 14 * t)
        g = int(93 + 30 * t)
        b = int(211 + 25 * t)
        y = (16 + i) * scale
        draw.rounded_rectangle(
            (16 * scale, y, 240 * scale, y + scale),
            radius=0,
            fill=(r, g, b, 255),
        )
    # 修复四角渐变溢出：重新画圆角遮罩
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (16 * scale, 16 * scale, 240 * scale, 240 * scale), radius=44 * scale, fill=255
    )
    image.putalpha(mask)

    # 后面的窗口
    rounded(
        draw,
        (50 * scale, 62 * scale, 160 * scale, 160 * scale),
        radius=14 * scale,
        fill=(255, 255, 255, 255),
    )
    rounded(
        draw,
        (58 * scale, 78 * scale, 152 * scale, 150 * scale),
        radius=6 * scale,
        fill="#A9C8FA",
    )
    # 前面的窗口（部分遮挡）
    rounded(
        draw,
        (96 * scale, 92 * scale, 208 * scale, 196 * scale),
        radius=14 * scale,
        fill="#FFFFFF",
        outline="#123E95",
        width=5 * scale,
    )
    rounded(
        draw,
        (105 * scale, 110 * scale, 199 * scale, 185 * scale),
        radius=6 * scale,
        fill="#163F8F",
    )
    # 两个窗口之间的同步箭头（黄绿色小徽标）
    draw.ellipse(
        (112 * scale, 106 * scale, 194 * scale, 188 * scale),
        fill="#FFEE99",
    )
    # 在徽标里画双向箭头
    ink = "#133C8E"
    w = 8 * scale
    draw.line((132 * scale, 148 * scale, 174 * scale, 148 * scale), fill=ink, width=w)
    draw.polygon(
        [
            (176 * scale, 148 * scale),
            (160 * scale, 134 * scale),
            (160 * scale, 162 * scale),
        ],
        fill=ink,
    )
    draw.line((176 * scale, 164 * scale, 134 * scale, 164 * scale), fill=ink, width=w)
    draw.polygon(
        [
            (132 * scale, 164 * scale),
            (148 * scale, 150 * scale),
            (148 * scale, 178 * scale),
        ],
        fill=ink,
    )
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    assets = root / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    icon = make_icon(256)
    icon.save(assets / "app.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    icon.save(assets / "app_icon_preview.png")
    print(assets / "app.ico")


if __name__ == "__main__":
    main()

