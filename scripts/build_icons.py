"""Regenerate the bundled application icons with Pillow. The app itself uses Tk."""

from pathlib import Path

from PIL import Image, ImageDraw

OUTPUT = Path(__file__).resolve().parents[1] / "assets"
SCALE = 10


def bounds(*points):
    return tuple(round(n * SCALE) for n in points)


def build(output=OUTPUT):
    output.mkdir(parents=True, exist_ok=True)
    icon = Image.new("RGBA", (128 * SCALE, 128 * SCALE))
    draw = ImageDraw.Draw(icon)
    mint, ink = "#56e1bc", "#082b28"
    draw.rounded_rectangle(bounds(0, 0, 128, 128), radius=34 * SCALE, fill=mint)
    for outline in [(23, 23, 105, 105), (45, 23, 83, 105)]:
        draw.ellipse(bounds(*outline), outline=ink, width=6 * SCALE)
    draw.line(bounds(26, 64, 102, 64), fill=ink, width=6 * SCALE)
    draw.ellipse(bounds(81, 22, 108, 49), fill=mint)
    draw.ellipse(bounds(86, 27, 103, 44), fill=ink)
    icon.resize((64, 64), Image.Resampling.LANCZOS).save(output / "app.png")
    icon.save(output / "app.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    build()
