"""End-to-end check of the field app and disruption workflow (Phase 5 gate), in Microsoft Edge via Playwright.

    backend\\.venv\\Scripts\\python.exe scripts\\e2e_field.py [--shots docs\\presentation\\screenshots]

Needs the demo running (scripts\\start-dev.cmd) and the demo users (manage.py seed_demo). It resets the demo
first and again at the end. Steps:
  1. officer1 opens /field online (the service worker caches the app);
  2. the network goes off; officer1 reports a landslide on NH-10 Melli - Rangpo with GPS; it is queued;
  3. the app is closed and reopened with no network: it loads from the cache and the report is still queued;
  4. the network comes back: the report syncs once and shows "awaiting verification"; the road stays open;
  5. officer2 reports the same slide: corroborated, verified, the section is BLOCKED;
  6. the Control Tower shows the disruption with both reports;
  7. a driver on the Monsoon Night scenario gets the reroute alert in Hindi.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = "http://localhost:5173"
API = "http://127.0.0.1:8000"
PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"


def call(method, path, body=None, token=None):
    req = urllib.request.Request(f"{API}{path}", method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read() or b"null")


def token(user, password):
    return call("POST", "/api/auth/token/", {"username": user, "password": password})


def demo_reset():
    subprocess.run([str(PY), "manage.py", "demo_reset"], cwd=ROOT / "backend", check=True, capture_output=True)


def section_point(slug):
    fc = call("GET", "/api/network/sections/?corridor=nh10")
    feature = next(f for f in fc["features"] if f["properties"]["slug"] == slug)
    line = max(feature["geometry"]["coordinates"], key=len)
    lon, lat = line[len(line) // 2]
    return feature["properties"]["id"], lon, lat


def check(condition, message):
    print(("PASS " if condition else "FAIL ") + message)
    if not condition:
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", default=str(ROOT / "docs" / "presentation" / "screenshots"))
    args = parser.parse_args()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    load_dotenv(ROOT / ".env")
    control_pw = os.environ["DEMO_CONTROL_PASSWORD"]
    field_pw = os.environ.get("DEMO_FIELD_PASSWORD") or control_pw
    control_user = os.environ.get("DEMO_CONTROL_USER", "control")

    demo_reset()
    time.sleep(3)
    section_id, lon, lat = section_point("nh10-s04")
    officer1 = token("officer1", field_pw)
    officer2 = token("officer2", field_pw)
    control = token(control_user, control_pw)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        ctx = browser.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                  geolocation={"latitude": lat, "longitude": lon, "accuracy": 18}, permissions=["geolocation"])
        auth = json.dumps({"access": officer1["access"], "refresh": officer1["refresh"], "username": "officer1"})
        ctx.add_init_script(f"if (!localStorage.getItem('ner.field.auth')) localStorage.setItem('ner.field.auth', {json.dumps(auth)});"
                            "if (!localStorage.getItem('ner.field.lang')) localStorage.setItem('ner.field.lang', 'en');")

        def shot(page, name):
            page.screenshot(path=str(shots / f"{name}.png"))
            print("  saved", name)

        # 1. Online first visit: the service worker installs and caches the app.
        page = ctx.new_page()
        page.goto(f"{APP}/field")
        page.wait_for_selector("text=What happened?", timeout=30_000)
        page.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=30_000)
        page.wait_for_timeout(10_000)  # let the worker cache everything this visit loaded
        check(True, "field app loaded online and the service worker controls it")
        shot(page, "field-01-form")

        # 2. Network off; report with GPS.
        ctx.set_offline(True)
        page.wait_for_selector("text=Offline", timeout=10_000)
        page.get_by_role("button", name="Landslide").click()
        page.get_by_role("button", name="Use GPS").click()
        page.wait_for_selector("text=± 18 m", timeout=10_000)
        page.fill("textarea", "Debris across both lanes near Melli")
        shot(page, "field-02-report-offline")
        page.get_by_role("button", name="Save report").click()
        page.wait_for_selector("text=Queued · will send when online", timeout=10_000)
        check(True, "report saved offline and queued")
        shot(page, "field-03-queued")

        # 3. Close the app and reopen it with no network at all.
        page.close()
        page = ctx.new_page()
        logs = []
        page.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
        page.on("requestfailed", lambda r: logs.append(f"FAILED {r.url}"))
        page.goto(f"{APP}/field")
        try:
            page.wait_for_selector("text=What happened?", timeout=30_000)
        except Exception:
            page.screenshot(path=str(shots / "failure.png"))
            print("\n".join(logs[-25:]))
            raise
        page.get_by_role("button", name="My reports").click()
        page.wait_for_selector("text=Queued · will send when online", timeout=10_000)
        check(True, "app reopened from the cache with no network; report still queued")
        before = call("GET", "/api/disruptions/")
        check(before == [], "server has nothing yet")

        # 4. Network back: the report syncs once; one report never closes the road.
        ctx.set_offline(False)
        page.wait_for_timeout(1500)
        if page.url.endswith("/field") and not page.locator("text=My reports").count():
            page.goto(f"{APP}/field")
        try:
            page.get_by_role("button", name="My reports").click(timeout=5_000)
        except Exception:
            pass
        page.wait_for_selector("text=Received · awaiting verification", timeout=40_000)
        disruptions = call("GET", "/api/disruptions/")
        check(len(disruptions) == 1 and len(disruptions[0]["reports"]) == 1, "synced exactly once (1 disruption, 1 report)")
        sections = call("GET", "/api/network/sections/?corridor=nh10")["features"]
        status = next(f["properties"]["status"] for f in sections if f["id"] == section_id)
        check(status == "OPEN", "a single report leaves the road OPEN (governance)")
        shot(page, "field-04-synced")

        # Replay safety: the same batch again creates nothing.
        page.get_by_role("button", name="Sync now").click()
        page.wait_for_timeout(2000)
        check(len(call("GET", "/api/disruptions/")[0]["reports"]) == 1, "re-sync creates no duplicate")

        # 5. A second officer corroborates.
        call("POST", "/api/incidents/", {"device_now": datetime.now(timezone.utc).isoformat(), "reports": [{
            "client_uuid": str(uuid.uuid4()), "type": "LANDSLIDE", "impact": "BLOCKED", "lon": lon + 0.0004, "lat": lat,
            "accuracy_m": 25, "captured_at": datetime.now(timezone.utc).isoformat(), "note": "Confirmed, slide still active"}]},
            token=officer2["access"])
        d = call("GET", "/api/disruptions/")[0]
        check(d["status"] == "VERIFIED" and d["verified_via"] == "CORROBORATION", "two officers: verified by corroboration")
        sections = call("GET", "/api/network/sections/?corridor=nh10")["features"]
        check(next(f["properties"]["status"] for f in sections if f["id"] == section_id) == "BLOCKED", "section is BLOCKED")
        page.get_by_role("button", name="Sync now").click()
        page.wait_for_selector("text=Verified · road status updated", timeout=20_000)
        shot(page, "field-05-verified")

        # 6. Control Tower view of the disruption.
        tower = browser.new_context(viewport={"width": 1920, "height": 1080})
        tower.add_init_script("sessionStorage.setItem('ner.auth', " + json.dumps(json.dumps(
            {"access": control["access"], "refresh": control["refresh"], "username": control_user})) + ")")
        tp = tower.new_page()
        tp.goto(APP)
        tp.wait_for_selector("text=TRUCKS LIVE", timeout=30_000)
        tp.wait_for_timeout(5000)
        tp.evaluate("id => window.__nerStore?.getState().select({ kind: 'disruption', id })", d["id"])
        tp.wait_for_timeout(500)
        if not tp.locator("text=Confidence").count():
            tp.get_by_role("button", name="incident").click()
        tp.wait_for_selector("text=Confidence", timeout=10_000)
        tp.wait_for_timeout(2500)
        shot(tp, "ct-disruption-panel")
        check(True, "Control Tower shows the verified disruption")
        tower.close()

        # 7. Driver alert in Hindi during the Monsoon Night scenario.
        demo_reset()
        time.sleep(3)
        call("POST", "/api/scenarios/monsoon-night-nh10/start/", token=control["access"])
        time.sleep(8)
        trips = call("GET", "/api/fleet/trips/")["trips"]
        driver_trip = next((t for t in trips if t["label"] == "WB-73 H 7713"), trips[0])
        page.evaluate("() => localStorage.setItem('ner.field.lang', 'hi')")
        page.evaluate(f"() => localStorage.setItem('ner.field.trip', '{driver_trip['trip_id']}')")
        page.reload()
        page.get_by_role("button", name="चालक").click()
        page.wait_for_selector("text=पहुँचने का समय", timeout=20_000)  # the trip card (ETA label in Hindi)
        for _ in range(3):  # rain, first report, corroboration -> block -> reroute
            call("POST", "/api/scenarios/monsoon-night-nh10/step/", token=control["access"])
            time.sleep(5)
        page.wait_for_selector("text=/सड़क|रुकें|खुल/", timeout=30_000)
        check(True, f"driver of {driver_trip['label']} got the reroute alert in Hindi")
        shot(page, "field-06-driver-hindi")
        call("POST", "/api/scenarios/monsoon-night-nh10/reset/", token=control["access"])
        browser.close()

    demo_reset()
    print("All Phase 5 checks passed.")


if __name__ == "__main__":
    main()
