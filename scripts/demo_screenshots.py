"""Walk the "Monsoon Night on NH-10" demo in Microsoft Edge and save full-HD screenshots of every step.

    backend\\.venv\\Scripts\\python.exe scripts\\demo_screenshots.py [--out docs\\presentation\\screenshots]

Needs the demo running (scripts\\start-dev.cmd) and the control-room user from .env (manage.py seed_demo).
Uses the Edge that ships with Windows through Playwright, so no browser download is needed.
"""

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = "http://localhost:5173"
API = "http://127.0.0.1:8000"
SCENARIO = "monsoon-night-nh10"


def post(path, body=None, token=None):
    req = urllib.request.Request(f"{API}{path}", data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read() or b"null")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "presentation" / "screenshots"))
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    load_dotenv(ROOT / ".env")
    user = os.environ.get("DEMO_CONTROL_USER", "control")
    password = os.environ.get("DEMO_CONTROL_PASSWORD")
    if not password:
        sys.exit("Set DEMO_CONTROL_PASSWORD in .env (and run manage.py seed_demo)")
    tokens = post("/api/auth/token/", {"username": user, "password": password})
    auth = json.dumps({"access": tokens["access"], "refresh": tokens["refresh"], "username": user})
    post(f"/api/scenarios/{SCENARIO}/reset/", token=tokens["access"])
    time.sleep(4)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", args=["--use-angle=default", "--enable-gpu"])
        page = browser.new_page(viewport={"width": args.width, "height": args.height})
        page.add_init_script(f"sessionStorage.setItem('ner.auth', {json.dumps(auth)})")
        shots = []

        def shot(name, wait=0.0):
            if wait:
                page.wait_for_timeout(wait * 1000)
            path = out / f"{name}.png"
            page.screenshot(path=str(path))
            shots.append(path.name)
            print("saved", path)

        def click_text(text, exact=False):
            page.get_by_text(text, exact=exact).first.click()

        page.goto(APP)
        page.wait_for_selector("text=TRUCKS LIVE", timeout=30_000)
        shot("01-control-tower", wait=6)

        page.get_by_role("button", name="Plan route").click()
        shot("02-route-planner", wait=3)
        page.get_by_role("button", name="Clear").click()

        page.get_by_role("button", name="Start").click()
        shot("03-scenario-start", wait=9)

        steps = ["04-heavy-rain-risk", "04b-first-report", "05-landslide-reroute", "06-bridge-limit", "07-one-lane-reopen",
                 "08-fully-reopened"]
        for name in steps:
            page.locator("button[title='Next step (N)']").click()
            shot(name, wait=8)

        # Detail panels: a section (risk factors and control-room buttons) and a truck (reroutes, delay avoided).
        page.get_by_text("Melli – Rangpo: blocked", exact=False).first.click()
        shot("09-section-detail", wait=3)
        page.locator("text=/rerouted \\(\\+/").first.click()
        shot("10-truck-detail", wait=3)

        page.keyboard.press("Escape")
        page.mouse.click(args.width // 2, args.height // 2)
        page.keyboard.press("2")  # gorge camera bookmark
        page.keyboard.press("t")
        shot("11-terrain-3d", wait=7)
        page.keyboard.press("t")
        page.keyboard.press("p")
        shot("12-projector-theme", wait=3)
        page.keyboard.press("p")

        # Accessibility: villages and hospitals, and one hospital's reach before / now.
        access = json.loads(urllib.request.urlopen(f"{API}/api/accessibility/?corridor=nh10", timeout=30).read())
        hospital = next((x for x in access["places"] if x["kind"] == "HOSPITAL" and "Singtam" in x["name"]),
                        next(x for x in access["places"] if x["kind"] == "HOSPITAL"))
        page.mouse.click(args.width // 2, args.height // 2)
        page.keyboard.press("a")
        page.evaluate("id => window.__nerStore.getState().select({ kind: 'place', id })", hospital["id"])
        shot("14-accessibility", wait=5)
        page.keyboard.press("a")

        page.goto(f"{API}/api/docs/")
        shot("13-api-docs", wait=4)
        browser.close()

    post(f"/api/scenarios/{SCENARIO}/reset/", token=tokens["access"])
    print(f"{len(shots)} screenshots in {out}")


if __name__ == "__main__":
    main()
