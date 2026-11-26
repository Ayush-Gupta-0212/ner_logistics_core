"""Make slide-sized JPEGs and crops from docs/presentation/screenshots (run before build_deck.js).

    backend\\.venv\\Scripts\\python.exe tools\\deck\\prepare_images.py
"""

from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE.parents[1] / "docs" / "presentation" / "screenshots"
OUT = HERE / "img"

FULL = ["01-control-tower", "03-scenario-start", "04-heavy-rain-risk", "05-landslide-reroute", "06-bridge-limit",
        "07-one-lane-reopen", "08-fully-reopened", "13-api-docs", "ct-disruption-panel", "14-accessibility"]
# Phone screenshots from scripts/e2e_field.py (412 x 915 at 2x)
PHONE = ["field-02-report-offline", "field-03-queued", "field-05-verified", "field-06-driver-hindi"]
CROPS = {
    # name: (source, (left, top, right, bottom)) in 1920x1080 screenshot pixels
    "hero": ("05-landslide-reroute", (690, 78, 1432, 940)),
    "closing": ("07-one-lane-reopen", (710, 78, 1449, 940)),
    "panel-risk": ("09-section-detail", (1556, 104, 1908, 640)),
    "panel-route": ("02-route-planner", (1556, 104, 1908, 420)),
    "alerts-reroute": ("05-landslide-reroute", (12, 104, 332, 620)),
}


def save(image: Image.Image, name: str, width: int):
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
    image.convert("RGB").save(OUT / f"{name}.jpg", "JPEG", quality=88, optimize=True)


def main():
    OUT.mkdir(exist_ok=True)
    for name in FULL:
        save(Image.open(SHOTS / f"{name}.png"), name, 1920)
    for name in PHONE:
        save(Image.open(SHOTS / f"{name}.png"), name, 700)
    for name, (source, box) in CROPS.items():
        save(Image.open(SHOTS / f"{source}.png").crop(box), name, 1400)
    print(f"{len(FULL) + len(PHONE) + len(CROPS)} images in {OUT}")


if __name__ == "__main__":
    main()
