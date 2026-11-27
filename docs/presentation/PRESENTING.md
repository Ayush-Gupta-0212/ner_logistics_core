# How to present the NER Logistics Control Tower

This guide covers:
- the evening-before setup;
- a 15-minute running order;
- a click-by-click script for the live demo, with fallbacks;
- the questions a professor is likely to ask, with short answers you can give in your own words.

The slides are in [NER-Control-Tower.pptx](NER-Control-Tower.pptx). For the second half, where you explain the Django backend, use [DJANGO_BACKEND.md](DJANGO_BACKEND.md): it has a request walkthrough, a code tour and Django-specific Q&A. Every slide has speaker notes (PowerPoint: **View → Notes**, or Presenter View on the second screen).

---

## 1. The evening before (20 minutes)

1. **Edit slide 1.** Replace "Your name · Registration number" with your details. That is the only text you need to change.
2. **Start everything.** Double-click `scripts\start-dev.cmd`. Windows Terminal opens with five tabs: backend, worker, beat, simulator and frontend. Wait about 20 seconds.
3. **Clean slate.** In the `backend` folder run:
   ```powershell
   .\.venv\Scripts\python.exe manage.py demo_reset
   ```
   It opens every road, removes old incidents and reloads normal traffic. Run it again just before you present.
4. **Open the Control Tower.** Go to http://localhost:5173 in Chrome or Edge and press **F11** for full screen.
   - Click **Control-room sign in** (top right).
   - Use the `DEMO_CONTROL_USER` / `DEMO_CONTROL_PASSWORD` from `.env`.
   - The sign-in lasts for the browser tab, so do it in the same tab you will present from.
5. **Preflight.** Run `.\.venv\Scripts\python.exe manage.py demo_preflight`. It checks every service, the data, the trained model, the demo users, a clean starting state and the map cache, and says how to fix anything that isn't ready. It should end with **Ready to present**.
6. **Rehearse once.** Choose **Monsoon Night on NH-10**, press **Start**, then press **N** six times. Press **R** to reset at the end.
7. **Check the projector**, if you can. If the map looks washed out, press **P** for the projector theme.
8. **Charge the laptop.** Turn off notifications (Focus Assist) and Windows Update restarts for the day.

**Internet is not needed.** The map background and terrain are cached on the laptop: run `manage.py warm_basemap` once while online, which takes a few minutes and about 90 MB. Everything else runs on the laptop. Slides 5–10 also show every demo step as screenshots.

---

## 2. Running order (about 15 minutes + questions)

| Time | Slides | What happens |
|---|---|---|
| 0:00 | 1–3 | Who you are, the problem, what the system does |
| 3:00 | 4 | Introduce the demo storyline, then **switch to the browser** |
| 3:30 | Live demo | Seven scenario steps (section 3 below), about 5 minutes |
| 8:30 | Field app | Optional 2-minute field-app demo (section 3b) |
| 10:30 | 5–10 | Back to slides: rerouting, vehicle-aware, risk, accessibility, field app, two-report rule |
| 12:30 | 11–17 | **The Django backend:** architecture, apps, one click through every layer, models, live updates, routing performance, data (talk track in [DJANGO_BACKEND.md](DJANGO_BACKEND.md)) |
| 18:00 | 18–19 | Real vs simulated, what comes next |
| 18:30 | 20 | Thank you, questions (keep the browser ready to show answers) |

If you have only 10 minutes:
- skip slides 5–8 (the demo already showed them);
- skip the field-app demo and show slides 9–10 instead;
- then go to slide 11 and, for the backend, show slides 13–15 at least.
Switch between PowerPoint and the browser with **Alt+Tab**. Keep only those two windows open.

---

## 3. Live demo script

Before you start, the browser should be on http://localhost:5173, full screen, signed in, with no scenario running (bottom bar shows **Demo scenario … Start**).

**Click on the map once** before using keys, so a dropdown doesn't have focus.

| Step | You do | Point at | Say (in your own words) |
|---|---|---|---|
| 0 | Nothing yet | KPI strip (top), map, alert feed (left) | "This is the control tower. Every line is a real road from OpenStreetMap, coloured by status. The dots are trucks; their colour is the cargo." |
| 1 | Pick **Monsoon Night on NH-10**, press **Start** | 16 trucks appear, banner "SCENARIO · SIMULATED DATA" | "Evening on NH-10, the road from Siliguri to Gangtok. 16 convoys, every section open. The trucks are simulated, and the screen says so." |
| 2 | Press **N** | Red glow on three gorge sections, amber on others; alert "Risk model: 3 section(s) now HIGH" | "Heavy rain is forecast. Our trained model flags the gorge sections, before anything has failed. Melli – Rangpo is one of them, and that's where the slide comes next." Then **click Melli – Rangpo**: "It explains why: 175 mm of rain in three days, steep grades, a winding road. It's advisory: it never closes a road by itself." |
| 3 | Press **N** | Amber marker near Melli; alert "Field report: landslide … (unverified)"; the road is still teal | "An officer reports a landslide from the field app. One unverified report is not enough to close a national highway, so the control room is alerted but the road stays open." **Click the amber marker** to show the Incident panel: confidence below the line, one report. |
| 4 | Press **N** | Marker turns red; Melli – Rangpo turns red; KPI "LAST REROUTE: 10 truck(s) in 0.6 s" (9 or 10, under a second) | "A second, independent officer confirms it. Now it's verified, the road closes, and every truck whose route crossed it is rerouted at once, from its next junction, in under a second. Trucks inside the closed stretch turn back the way they came." |
| 5 | Press **N** | Amber dashed section on the detour; "holding" alerts | "The detour has a Bailey bridge limited to 10 tonnes. Light trucks keep going. Heavy trucks get a different route, or wait at a staging point with the reason, instead of driving into a dead end." **Click a holding truck** in the alerts to show its panel. |
| 6 | Press **N** | Alerts "resumed" and "back on a faster road via Melli – Rangpo"; KPI "Delay avoided" jumps | "Crews clear one lane. Held trucks resume, and trucks on long detours switch back to the shorter road automatically." |
| 7 | Press **N** | Marker disappears; every section open again | "The road reopens and the disruption is closed. From hours of phone calls to one screen." |
| End | Press **R** | Back to normal traffic | Switch back to PowerPoint (**Alt+Tab**). |

### 3b. Field app demo (optional, about 2 minutes)

**Set up beforehand:** open a second tab at http://localhost:5173/field and sign in.
- Use **officer1** with the `DEMO_FIELD_PASSWORD` from `.env`. If that isn't set, use the control-room password.
- `manage.py seed_demo` creates the users.

Press **F12 → Ctrl+Shift+M** for a phone-sized view, or just make the window narrow.

1. Tick **Simulate offline**. The badge turns grey: "Offline".
2. Tap **Landslide**, keep **Blocked**, then tap the map on the road between Melli and Rangpo. Optionally add a note. Press **Save report**. It shows "Queued · will send when online".
   Say: "No signal on the mountain. The report waits on the phone, even if the app is closed."
3. Untick **Simulate offline**. "My reports" changes to "Received · awaiting verification".
4. Switch to the Control Tower tab. An amber marker and an alert show the unverified report. Click the marker, then **Verify: block**. The road turns red and the trucks reroute. Say: "The control room can confirm it, or a second officer can."
5. Back in the field tab, open **Driver**, choose a truck and switch to **हिं**. Reroute alerts for that truck arrive in Hindi.

Afterwards run `manage.py demo_reset`, because these reports are real data, not part of the scenario.
**Extras if you have time or are asked:**
- **A** turns on villages and hospitals. Click a hospital to see who it can reach within 90 minutes, normally (dashed) and now (cyan). The KPI `cut off · longer trip to hospital` counts villages that lose access when roads close.
- **Route planner** (right panel, "Planner" tab): pick two towns and a vehicle, then **Plan route**. Show "computed in … ms", then try a 25 t tanker against a car.
- **T**: 3D terrain. **1 / 2 / 3**: camera bookmarks. **?**: the "About this demo" card. It lists what is real and what is simulated, which is handy when someone asks.
- **Swagger API docs:** http://localhost:8000/api/docs/. **Django admin:** http://localhost:8000/admin/.

### If something goes wrong

| Problem | Fix |
|---|---|
| N does nothing | Click on the map first (a dropdown had the focus). Check you are signed in (top right shows `● control`). |
| "Couldn't reach the backend" | The backend tab in Windows Terminal stopped. Close all tabs and run `scripts\start-dev.cmd` again. |
| Trucks don't move | The simulator tab stopped. Restart it, or run `start-dev.cmd` again. |
| Map background is blank | No internet. Carry on: roads and trucks still show. Or use slides 5–10. |
| Anything weird mid-demo | Press **R**, run `manage.py demo_reset`, or go back to the slides. Slides 5–7 cover the demo. |

---

## 4. Key numbers (all measured by the project)

| What | Number |
|---|---|
| Road network | 84,782 road segments, 1,896 bridges, 28 named sections, 2 corridors |
| Corridors | NH-10 Sevoke – Gangtok (hero); NH-6 / NH-27 Guwahati – Silchar |
| Sevoke → Gangtok | 89 km, 97% on NH-10, about 3.9 h for a truck |
| Teesta gorge closed | Detour 174 km via NH-717A (+84 km), about 8.1 h |
| Route compute time (p95) | NH-10 12 ms, NH-27 29 ms (was 56 ms and 145 ms with pgRouting) |
| Rerouting after the landslide is verified | 9–10 trucks (depends on where they are) in about 0.5–0.9 s, none left without a route |
| One lane reopened | 3 held trucks resume; 7 trucks drop their detours (about 20 h saved) |
| Automated tests | 48 backend tests (pytest + Hypothesis property tests), plus an end-to-end field-app test in Edge (scripts/e2e_field.py) |
| Field app | Reports offline, survives an app restart with no network, syncs exactly once, English and Hindi |
| Risk model (held-out 2015–2017) | Flags 24% of landslide days in its top 3% of section-days, against 6% for the hand-set formula and 3% for random. PR-AUC 0.020 vs 0.011 |
| Training data | 611 dated landslides (NASA Global Landslide Catalog), 65,912 section-days, 184 with a landslide |
| Accessibility | 969 villages and health facilities. Drive time to the nearest hospital recomputed in about 70 ms after a status change |
| End-to-end tests | `scripts/e2e_demo.py` walks the whole scenario in Edge and checks each step; `scripts/e2e_field.py` covers the field app |

---

## 5. Likely questions and answers

### About the project

**Q: What problem does this solve?**
In the North-East, a handful of hill highways carry everything: NH-10 to Sikkim, NH-6 and NH-27 to Silchar. Monsoon landslides close them, and today the news travels by phone. This gives one live picture of which roads are open. It reroutes trucks the moment a road closes, considering their weight, and warns when a section is likely to fail.

**Q: Who would use it?**
- District control rooms and highway agencies (NHIDCL, BRO, state PWD), to see and set road status.
- Logistics operators moving essentials such as fuel, rice and medicine, to reroute trucks.
- Field officers, to report incidents from the road with the offline field app at `/field`.
- Drivers, to get reroute alerts in their own language.

**Q: What is real and what is simulated?**
- **Real:** the road network (OpenStreetMap), terrain (Copernicus 30 m elevation model), the routing, and live rainfall and soil moisture (Open-Meteo).
- **Simulated:** the trucks and their GPS positions, the scenario's rain, landslide and bridge limit, and the dead zones.

The screen labels all of it. Press **?** in the app to show the list.

**Q: Why not just use Google Maps?**
- It doesn't know about a landslide reported by an officer ten minutes ago.
- It can't route a 25-tonne tanker around a 10-tonne bridge.
- It doesn't explain disruption risk.
- The government doesn't own the data.

This system is built around verified local status and vehicle constraints.

### About Django and the backend

**Q: Why Django?**
- It ships with a mature ORM, migrations, an admin and authentication.
- GeoDjango adds spatial fields and queries on top of PostGIS.
- Django REST Framework gives the API.
- Channels adds WebSockets, so the whole backend is one framework.

**Q: How is the project organised?**
Six apps, each with one job:
- `gis_network`: roads, sections, bridges, status and routing.
- `telemetry`: trips, the simulator and scenarios.
- `incidents`: field reports and disruptions.
- `risk_engine`: weather and risk.
- `accounts`: the custom User model with roles.
- `core`: health checks and the realtime layer.

**Q: How do live updates reach the browser?**
1. When road status changes, a domain service writes a `StatusEvent`.
2. After the database transaction commits (`transaction.on_commit`), it publishes an event to a Redis channel layer group.
3. Every browser is connected over a WebSocket (Django Channels on Uvicorn, an ASGI server) and receives it.

Each event carries a sequence number. If a browser sees a gap, it reloads a snapshot from `GET /api/snapshot/` and carries on.

**Q: What is ASGI and why not WSGI?**
WSGI handles one request and one response. ASGI also supports long-lived connections like WebSockets. Uvicorn runs Django as an ASGI app, so the same server handles the REST API and the live WebSocket feed.

**Q: What does Celery do here, and what does Redis do?**
- **Celery beat** runs scheduled jobs: every hour it fetches rainfall and soil moisture and re-scores the risk of every section. The **worker** runs them outside web requests.
- **Redis** (Memurai on Windows) has three uses: the Channels message bus, the Celery job queue, and a cache shared between the API and the simulator.

**Q: How does authentication work?**
JWT tokens (SimpleJWT). A custom `User` model has a `role`: control-room admin, field officer or driver. Only control-room users can change road status or run scenarios; DRF permission classes enforce it. Viewing the map is open to anyone.

**Q: Did you write raw SQL or use the ORM?**
Mostly the ORM. A few hot paths use raw SQL with PostGIS functions where the ORM would be slower or can't express it: nearest-road snapping, bulk network import, and spatial joins. All of it uses parameters (no string-formatted user input).

**Q: How do you make sure a late message doesn't overwrite newer information?**
Road status is an append-only event log. The current status is the event with the latest **captured_at**, meaning when it was observed, not when it arrived. A report from 10:00 that syncs at 13:00 can't overwrite a "cleared" report from 12:00. There is a test for exactly this.

**Q: How did you test it?**
48 automated tests with pytest. They cover:
- status changes, rerouting, isolation (no route at all) and bridge limits;
- field reports: duplicates, the two-report rule, late reports, wrong phone clocks and photo checks;
- the API with permissions, WebSocket events, and the simulator.

There are also property-based tests with Hypothesis:
- one generates random sets of closed sections and checks that a route never uses a closed road;
- another checks our in-memory router finds routes exactly as fast as pgRouting's.

A `check_network` command validates every network build against known distances.

`scripts/e2e_field.py` drives the real Edge browser with the network switched off and on. It checks the whole field-app flow and the Hindi driver alert.

### About routing and performance

**Q: How does routing work?**
- The road network is a graph: junctions are nodes and road segments are edges, weighted by travel time.
- Travel time comes from road class, slope and bends.
- We run Dijkstra's shortest-path algorithm. Closed sections are removed, restricted sections are slower, and edges a vehicle is too heavy for are removed for that vehicle.
- Alternatives come from penalising the first route's edges and searching again.

**Q: You said 145 ms became 29 ms. How?**
First we used pgRouting inside PostgreSQL. Profiling showed Dijkstra took 5 ms; the time went into rebuilding the graph from SQL on every request. Now each server process keeps every corridor's graph in memory, as a SciPy sparse matrix, and applies live status per request. We kept pgRouting as the reference, and a property test checks both always agree.

**Q: When a road closes, do you reroute every truck?**
No. First, only trucks whose remaining route crosses the closed section are rerouted, starting from their next junction so nobody U-turns mid-road. Trucks already on the closed road back out the way they came. Trucks with no possible route hold at the nearest reachable point. Then, when a road reopens, trucks on long detours are re-planned and switch back only if it saves at least 2 minutes and 10% of their time, so they don't flip-flop.

**Q: Will it scale to all of North-East India?**
- The network is split by corridor, and each graph sits in memory: about 100 MB for the 61k-segment corridor.
- More corridors means more graphs, which can be spread across processes or servers.
- The WebSocket layer scales horizontally through Redis.
- For much larger networks we would use contraction hierarchies, a precomputed speed-up for shortest paths.

### About the field app

**Q: How does the app work without signal?**
- It is a Progressive Web App. A service worker stores the app's files and the road data on the phone, so it opens with no network.
- A saved report goes into the phone's own database (IndexedDB) and waits there, even if the app is closed.
- The report is sent automatically when the browser comes online, when the app comes back to the screen, every 30 seconds while it keeps failing (backing off to 5 minutes), or via Background Sync on Chrome.

**Q: What if the same report is sent twice, for example when the network drops mid-upload?**
The phone gives every report its own ID (a UUID) before saving it. The server has a unique constraint on that ID, so a resend returns the existing report instead of creating a new one. The end-to-end test checks this.

**Q: What if the phone's clock is wrong?**
With each batch the phone sends its current time. The server measures the difference and corrects every report's time. If the clock is off by more than 10 minutes, the report is flagged.

**Q: What stops fake or mistaken reports?**
- One report never closes a road. A disruption is verified only by two independent officers or by the control room, and the control room can dismiss it.
- Officers count more than drivers.
- A photo adds weight only if its camera time and GPS match the report. A copy of another reporter's photo (caught with a perceptual hash) doesn't count as independent.
- Every status change is an event with who and when, so there is an audit trail.

**Q: Why is it in Hindi?**
Drivers and many field staff are more comfortable in Hindi. Alerts travel from the server as a message key plus values, for example "detour, section = Melli – Rangpo, +196 min". Each phone shows them in its own language, so adding Assamese or Nepali is just a new dictionary.

**Q: Does it work on a real phone?**
Yes, in Chrome on Android over the same Wi-Fi.
- Run `npm.cmd run dev:lan` in `frontend` and open `http://<laptop-IP>:5173/field`.
- For the offline features over plain http, Chrome needs the flag `chrome://flags/#unsafely-treat-insecure-origin-as-secure` with that address, because browsers only allow offline apps on secure origins.
### About the risk model

**Q: Is the risk model machine learning?**
Yes. It uses gradient-boosted trees (LightGBM) trained on real data:
- **Labels:** 611 dated landslides in North-East India from NASA's Global Landslide Catalog (2007–2017), matched to our road sections.
- **Rainfall:** 11 years of daily ERA5 rainfall at each section, from the Open-Meteo archive.
- **Inputs:** rain in the last 72 hours and the last 30 days, the next day's rain (the forecast), and the section's slope, bends and relief. Also the landslides recorded nearby before that day.
- **Monotone constraints:** more rain or steeper slopes can only push risk up. That keeps it physically sensible with so few examples.

**Q: How good is it?**
We trained on 2007–2014 and tested on 2015–2017, which the model never saw. Flagging the top 3% of section-days, it catches 24% of the days with a recorded landslide. Our hand-set formula catches 6%, and random flagging would catch 3%. Its PR-AUC is 0.020 against 0.011, with a base rate of 0.004.

Absolute numbers are modest because landslides are rare and the catalog only has reported ones. We say so in ``docs/model_card_risk_v1.md``. The rule was to ship the model only if it beat the formula; it did.

**Q: How does it explain a score?**
LightGBM gives each prediction's contribution per input (SHAP values for trees). The panel shows the top three in plain words, for example "rain 175 mm in 72 h · steep grades · winding road". The score itself is a percentile: 0.97 means "riskier than 97% of monsoon days on record".

**Q: What if the model is wrong?**
It is advisory only and never closes a road. A wrong "high" means an unnecessary warning; a wrong "low" is caught by field reports. Only the control room or verified field reports change road status.

### About accessibility

**Q: How do you know who is cut off?**
- Villages and health facilities come from OpenStreetMap: 969 near our corridors, each snapped to the nearest road.
- After every road status change, one search from all hospitals at once (multi-source Dijkstra on the in-memory graph) gives every village its drive time to the nearest hospital. This is done on the normal network and on today's.
- A village is **cut off** if a hospital was reachable and now none is. It has a **longer trip** if it takes at least 15 minutes and 25% more.
- It takes about 70 ms per corridor.

**Q: Where do the population numbers come from?**
From OpenStreetMap when the village has a population tag. Otherwise we use a typical value for its type (for example 600 for a village), and the panel says "typical for its size". A census or WorldPop population grid would be the next step.
### About data and limits

**Q: Where does the data come from, and is it licensed?**
- Roads: OpenStreetMap, under the ODbL licence (attribution shown).
- Terrain: Copernicus DEM GLO-30, under the ESA/EU licence (attribution shown).
- Weather: the Open-Meteo API, free for non-commercial use.

**Q: How accurate are the travel times?**
They come from assumed truck speeds per road class, adjusted for slope and bends. Sevoke → Gangtok comes out at about 3.9 hours, which is realistic for a loaded truck. Calibrating against real GPS traces is future work.

**Q: What are the limitations?**
- Trucks are simulated.
- The risk model is trained on thin, report-based labels (see its model card).

**Q: What would you do next?** (the field app is done)
- A pilot with real officers and phones on one corridor.
- More landslide data (GSI Bhukosh) and a retrained model.
- More corridors.

### Questions about you

**Q: What was the hardest part?**
Pick one you can tell well:
- the routing speed problem and how profiling showed the real bottleneck;
- making late or offline reports safe, ordering by capture time;
- importing the road network on Windows: osm2pgrouting silently dropped roads until the input was sorted.

**Q: What did you learn?**
Measure before optimising: the slow part was not where we expected. Also, a demo is only convincing if it is honest about what is simulated.

---

## 6. Commands you might need

Run these from the `backend` folder:

```powershell
# Reset the demo to a clean start
.\.venv\Scripts\python.exe manage.py demo_reset

# Run all tests
.\.venv\Scripts\python.exe -m pytest

# Routing benchmark (prints p95 per corridor)
.\.venv\Scripts\python.exe manage.py bench_routing --pairs 100

# Network checks (distances and detours)
.\.venv\Scripts\python.exe manage.py check_network

# Is everything ready to present?
.\.venv\Scripts\python.exe manage.py demo_preflight

# Cache the map for offline use (once, online)
.\.venv\Scripts\python.exe manage.py warm_basemap

# Walk the whole demo in Edge and check every step (from the project root)
..\backend\.venv\Scripts\python.exe ..\scripts\e2e_demo.py
```

To regenerate the screenshots and the slides after changing the app, run these from the project root:

```powershell
.\backend\.venv\Scripts\python.exe scripts\demo_screenshots.py
.\backend\.venv\Scripts\python.exe tools\deck\prepare_images.py
node tools\deck\build_deck.js
```
