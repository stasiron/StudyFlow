"""Grafiki kreatora instalacji (Inno Setup, WizardStyle=modern) z ikony StudyFlow.

Uruchom raz po zmianie ikony:  uv run --with pillow scripts/make_wizard_images.py
Wynik: installer/images/wizard*.bmp (lewy pas na stronie powitania i zakończenia, 164×314 + HiDPI)
i wizard-small*.bmp (ikona w prawym górnym rogu pozostałych stron, 55×55 + HiDPI).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ICON = ROOT / "studyflow" / "static" / "icon.png"
OUT = ROOT / "installer" / "images"
TOP, BOTTOM = (79, 95, 224), (106, 87, 232)  # --accent i --accent-2 z panelu
FONT = Path("C:/Windows/Fonts/segoeuib.ttf")
FONT_LIGHT = Path("C:/Windows/Fonts/segoeui.ttf")


def gradient(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        t = y / max(h - 1, 1)
        c = tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM))
        for x in range(w):
            px[x, y] = c
    return img


def big(scale: float) -> Image.Image:
    w, h = round(164 * scale), round(314 * scale)
    img = gradient(w, h)
    icon = Image.open(ICON).convert("RGBA")
    size = round(84 * scale)
    plate = Image.new("RGBA", (size + round(24 * scale),) * 2, (0, 0, 0, 0))
    d = ImageDraw.Draw(plate)
    d.rounded_rectangle([0, 0, plate.width - 1, plate.height - 1], radius=round(22 * scale), fill=(255, 255, 255, 255))
    plate.alpha_composite(icon.resize((size, size), Image.LANCZOS), (round(12 * scale), round(12 * scale)))
    img.paste(plate, ((w - plate.width) // 2, round(78 * scale)), plate)
    d = ImageDraw.Draw(img)
    title = ImageFont.truetype(str(FONT), round(21 * scale))
    sub = ImageFont.truetype(str(FONT_LIGHT), round(11.5 * scale))
    y = round(78 * scale) + plate.height + round(18 * scale)
    for text, font, fill, gap in (("StudyFlow", title, (255, 255, 255), 6), ("nauka z nagrań zajęć", sub, (226, 229, 255), 0)):
        tw = d.textlength(text, font=font)
        d.text(((w - tw) / 2, y), text, font=font, fill=fill)
        y += font.size + round(gap * scale)
    return img


def small(scale: float) -> Image.Image:
    s = round(55 * scale)
    img = Image.new("RGB", (s, s), (255, 255, 255))
    icon = Image.open(ICON).convert("RGBA").resize((s, s), Image.LANCZOS)
    img.paste(icon, (0, 0), icon)
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for scale, suffix in ((1, ""), (1.5, "-150"), (2, "-200")):
        big(scale).save(OUT / f"wizard{suffix}.bmp")
        small(scale).save(OUT / f"wizard-small{suffix}.bmp")
    print("Zapisano grafiki w", OUT)


if __name__ == "__main__":
    main()
