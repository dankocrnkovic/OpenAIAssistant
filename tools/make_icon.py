"""Draw the integration icon: a white house with sound bars on a violet rounded square.

The OpenAI glyph (tools/icon_source.png, white on transparency) sits in a
small white badge in the corner, to say which service the integration uses
without the icon looking like OpenAI's own. Writes brand/icon.png (256 px)
and brand/icon@2x.png (512 px); the same icon serves the light and the dark
theme. Needs Pillow.
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
GLYPH = ROOT / "tools" / "icon_source.png"
BRAND = ROOT / "custom_components" / "openai_assistant" / "brand"

S = 2048  # supersampled canvas
TOP, BOTTOM = (103, 74, 224), (52, 30, 150)
ACCENT = (78, 52, 186, 255)
RING = (60, 36, 160)
WHITE = (255, 255, 255, 255)


def _background() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        color = tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOTTOM, strict=True))
        gd.line([(0, y), (S, y)], fill=(*color, 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=255)
    img.paste(grad, (0, 0), mask)
    return img


def _house(d: ImageDraw.ImageDraw, cx: int, cy: int, w: int) -> None:
    """Roof triangle over the body."""
    h = int(w * 0.95)
    roof_h = int(h * 0.45)
    left, right, top = cx - w // 2, cx + w // 2, cy - h // 2
    d.polygon(
        [(cx, top), (right + w * 0.08, top + roof_h), (left - w * 0.08, top + roof_h)],
        fill=WHITE,
    )
    d.rectangle([left + w * 0.12, top + roof_h - 2, right - w * 0.12, top + h], fill=WHITE)


def _sound_bars(d: ImageDraw.ImageDraw, cx: int, cy: int) -> None:
    bar_w = int(S * 0.035)
    step = int(S * 0.07)
    for i, height in enumerate((0.08, 0.16, 0.22, 0.16, 0.08)):
        x = cx + (i - 2) * step
        hh = int(S * height)
        d.rounded_rectangle(
            [x - bar_w // 2, cy - hh // 2, x + bar_w // 2, cy + hh // 2],
            radius=bar_w // 2,
            fill=ACCENT,
        )


def _badge(img: Image.Image) -> None:
    """White disc with the dark OpenAI glyph, ringed in the background colour."""
    d = ImageDraw.Draw(img)
    r = int(S * 0.20)
    cx = cy = int(S * 0.76)
    ring = int(S * 0.025)
    d.ellipse([cx - r - ring, cy - r - ring, cx + r + ring, cy + r + ring], fill=(*RING, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)
    size = int(r * 1.35)
    alpha = Image.open(GLYPH).convert("RGBA").getchannel("A").resize((size, size), Image.LANCZOS)
    glyph = Image.new("RGBA", (size, size), (20, 20, 20, 255))
    glyph.putalpha(alpha)
    img.alpha_composite(glyph, (cx - size // 2, cy - size // 2))


def draw() -> Image.Image:
    img = _background()
    d = ImageDraw.Draw(img)
    _house(d, int(S * 0.44), int(S * 0.46), int(S * 0.50))
    _sound_bars(d, int(S * 0.44), int(S * 0.56))
    _badge(img)
    return img


def main() -> None:
    img = draw()
    BRAND.mkdir(parents=True, exist_ok=True)
    img.resize((256, 256), Image.LANCZOS).save(BRAND / "icon.png", optimize=True)
    img.resize((512, 512), Image.LANCZOS).save(BRAND / "icon@2x.png", optimize=True)


if __name__ == "__main__":
    main()
