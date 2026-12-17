"""Write the brand icons from tools/icon_source.png (a white glyph on transparency).

dark_icon.png is the white glyph (for the dark theme); icon.png is the same
glyph in near-black (for the light theme). Needs Pillow.
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "icon_source.png"
BRAND = ROOT / "custom_components" / "openai_assistant" / "brand"


def main() -> None:
    white = Image.open(SOURCE).convert("RGBA")
    BRAND.mkdir(parents=True, exist_ok=True)
    white.save(BRAND / "dark_icon.png", optimize=True)
    alpha = white.getchannel("A")
    dark = Image.new("RGBA", white.size, (33, 33, 33, 255))
    dark.putalpha(alpha)
    dark.save(BRAND / "icon.png", optimize=True)


if __name__ == "__main__":
    main()
