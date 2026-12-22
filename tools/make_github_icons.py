"""从 GitHub 官方 Mark 生成页脚用的 18px 双主题 GitHub 图标。

源图：https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png
（已保存为 assets/github-mark-source.png，黑白版，白色背景在生成时转成透明）。
只重新着色，不改变图形。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "assets" / "github-mark-source.png"
SIZE = 18
# 与 lifeafter_sync.ui 色板中的 muted / accent_text / card 颜色对应。
COLORS = {
    "light": {"": "#5C6070", "-hover": "#5F42E4"},
    "dark": {"": "#9BA3B4", "-hover": "#B29AFF"},
}


def _alpha_mask() -> Image.Image:
    image = Image.open(SOURCE).convert("RGB")
    gray = ImageOps.grayscale(image)
    low = gray.getextrema()[0]
    scale = 255.0 / max(1, 255 - low)
    mask = gray.point(lambda value: max(0, min(255, round((255 - value) * scale))))
    bbox = mask.getbbox()
    if bbox is None:
        raise RuntimeError("GitHub mark source is empty")
    mask = mask.crop(bbox)
    max_content = SIZE - 2
    width, height = mask.size
    ratio = max_content / max(width, height)
    resized = mask.resize(
        (max(1, round(width * ratio)), max(1, round(height * ratio))), Image.Resampling.LANCZOS
    )
    canvas = Image.new("L", (SIZE, SIZE), 0)
    canvas.paste(resized, ((SIZE - resized.width) // 2, (SIZE - resized.height) // 2))
    return canvas


def main() -> None:
    mask = _alpha_mask()
    for theme, variants in COLORS.items():
        for suffix, color in variants.items():
            rgb = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
            image = Image.new("RGBA", (SIZE, SIZE), (*rgb, 0))
            image.putalpha(mask)
            target = ROOT / "assets" / f"github-mark-{theme}{suffix}.png"
            image.save(target, optimize=True)
            print(f"wrote {target.name} {image.size}")


if __name__ == "__main__":
    main()
