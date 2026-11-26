"""End-to-end run of the "Monsoon Night on NH-10" demo in Microsoft Edge, checking every step (Phase 8: the demo is
a test).

    backend\\.venv\\Scripts\\python.exe scripts\\e2e_demo.py

Needs the demo running (scripts\\start-dev.cmd) and the demo users (manage.py seed_demo). Drives the Control Tower
exactly as a presenter would (Start, then the Next button), checks the system's state after each step through the
API and the screen, resets at the end, and fails on browser errors.
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP, API = "http://localhost:5173", "http://127.0.0.1:8000"


def get(path):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as res:
        return json.loads(res.read())


def token(user, password):
    req = urllib.request.Request(f"{API}/api/auth/token/", data=json.dumps({"username": user, "password": password}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read())


def sections():
    return {f["properties"]["slug"]: f["properties"] for f in get("/api/network/sections/?corridor=nh10")["features"]}


def check(ok, message):
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        sys.exit(1)


def wait_for(predicate, timeout=15.0, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


def main():
    load_dotenv(ROOT / ".env")
    user = os.environ.get("DEMO_CONTROL_USER", "control")
    tokens = token(user, os.environ["DEMO_CONTROL_PASSWORD"])
    subprocess.run([str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe"), "manage.py", "demo_reset"],
                   cwd=ROOT / "backend", check=True, capture_output=True)
    time.sleep(4)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("sessionStorage.setItem('ner.auth', " + json.dumps(json.dumps(
            {"access": tokens["access"], "refresh": tokens["refresh"], "username": user})) + ")")
        page.goto(APP)
        page.wait_for_selector("text=TRUCKS LIVE", timeout=30_000)
        page.wait_for_timeout(3000)
        nxt = page.locator("button[title='Next step (N)']")

        page.get_by_role("button", name="Start").click()
        page.wait_for_selector("text=SCENARIO · SIMULATED DATA", timeout=20_000)
        check(wait_for(lambda: len(get("/api/snapshot/")["trips"]) >= 12), "1 evening: scenario fleet on the road")
        check(all(s["status"] == "OPEN" for s in sections().values()), "1 evening: every section open")

        nxt.click()
        check(wait_for(lambda: any(s["risk_level"] == "HIGH" for s in sections().values())), "2 rain: sections flagged HIGH risk")
        check(sections()["nh10-s04"]["risk_level"] == "HIGH", "2 rain: Melli - Rangpo is among them")

        nxt.click()
        check(wait_for(lambda: [d["status"] for d in get("/api/disruptions/")] == ["REPORTED"]), "3 first report: disruption REPORTED")
        check(sections()["nh10-s04"]["status"] == "OPEN", "3 first report: road still open (one report is not enough)")
        page.wait_for_selector("text=/Field report: landslide/", timeout=10_000)

        nxt.click()
        check(wait_for(lambda: sections()["nh10-s04"]["status"] == "BLOCKED"), "4 corroborated: Melli - Rangpo BLOCKED")
        check(get("/api/disruptions/")[0]["verified_via"] == "CORROBORATION", "4 corroborated: verified by two reports")
        page.wait_for_selector("text=LAST REROUTE", timeout=15_000)
        check(wait_for(lambda: any(t["state"] in ("REROUTED", "HOLDING") for t in get("/api/snapshot/")["trips"])),
              "4 corroborated: trucks rerouted")

        nxt.click()
        bridge = lambda: sections()["nh717a-s04"]  # noqa: E731
        check(wait_for(lambda: bridge()["status"] == "RESTRICTED" and bridge()["max_weight_t"] == 10), "5 bridge: 10 t limit on the detour")

        nxt.click()
        check(wait_for(lambda: sections()["nh10-s04"]["status"] == "RESTRICTED" and sections()["nh10-s04"]["one_lane"]),
              "6 one lane: Melli - Rangpo one lane")

        nxt.click()
        check(wait_for(lambda: sections()["nh10-s04"]["status"] == "OPEN"), "7 reopened: Melli - Rangpo open")
        check(get("/api/disruptions/") == [], "7 reopened: disruption closed")

        page.locator("button[title='Reset (R)']").click()
        check(wait_for(lambda: all(s["status"] == "OPEN" for s in sections().values())), "reset: every section open again")
        check(wait_for(lambda: not get("/api/scenarios/")["active"]), "reset: no scenario running")
        check(not errors, f"no browser errors ({len(errors)})" + (f": {errors[:3]}" if errors else ""))
        browser.close()
    print("Demo scenario passed end to end.")


if __name__ == "__main__":
    main()
