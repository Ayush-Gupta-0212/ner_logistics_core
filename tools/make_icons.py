"""Draw the field app icons (frontend/public/icons): a road winding through hills, in the app's status colours.

    backend\\.venv\\Scripts\\python.exe tools\\make_icons.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "icons"
BG, HILL, TEAL, AMBER, ROSE = (2, 6, 23), (30, 41, 59), (45, 212, 191), (245, 158, 11), (225, 29, 72)


def draw(size: int, safe: float) -> Image.Image:
    s = 4  # draw big, then downsample for smooth edges
    big = size * s
    img = Image.new("RGB", (big, big), BG)
    d = ImageDraw.Draw(img)
    m = big * (1 - safe) / 2  # keep the drawing inside the safe zone (maskable icons are cropped to a circle)

    def p(x, y):
        return (m + x * (big - 2 * m), m + y * (big - 2 * m))

    d.polygon([p(0.0, 0.78), p(0.28, 0.38), p(0.5, 0.62), p(0.72, 0.30), p(1.0, 0.78)], fill=HILL)
    road = [p(0.12, 0.92), p(0.30, 0.74), p(0.24, 0.58), p(0.46, 0.50), p(0.58, 0.36), p(0.80, 0.30), p(0.90, 0.12)]
    w = int(big * safe * 0.075)
    d.line(road[:3], fill=TEAL, width=w, joint="curve")
    d.line(road[2:5], fill=AMBER, width=w, joint="curve")
    d.line(road[4:], fill=ROSE, width=w, joint="curve")
    r = big * safe * 0.07
    for (x, y), c in ((road[0], TEAL), (road[-1], ROSE)):
        d.ellipse([x - r, y - r, x + r, y + r], fill=c)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    draw(192, 0.86).save(OUT / "field-192.png")
    draw(512, 0.86).save(OUT / "field-512.png")
    draw(512, 0.62).save(OUT / "field-512-maskable.png")
    print("icons in", OUT)


if __name__ == "__main__":
    main()
