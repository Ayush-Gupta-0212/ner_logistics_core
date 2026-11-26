# How to present the NER Logistics Control Tower

This guide covers:
- the evening-before setup;
- a 15-minute running order;
- a click-by-click script for the live demo, with fallbacks;
- the questions a professor is likely to ask, with short answers you can give in your own words.

The slides are in [NER-Control-Tower.pptx](NER-Control-Tower.pptx). Every slide has speaker notes (PowerPoint: **View → Notes**, or Presenter View on the second screen).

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
5. **Rehearse once.** Choose **Monsoon Night on NH-10**, press **Start**, then press **N** six times. Press **R** to reset at the end.
6. **Check the projector**, if you can. If the map looks washed out, press **P** for the projector theme.
7. **Charge the laptop.** Turn off notifications (Focus Assist) and Windows Update restarts for the day.

**Internet:** the map background and terrain shading load from the internet. Everything else (roads, routing, trucks, scenario) runs on your laptop. If the venue Wi-Fi is bad, use your phone's hotspot. If there is no internet at all, the roads and trucks still show on a plain dark background. Slides 5–7 also show every demo step as screenshots.

---

## 2. Running order (about 15 minutes + questions)

| Time | Slides | What happens |
|---|---|---|
| 0:00 | 1–3 | Who you are, the problem, what the system does |
| 3:00 | 4 | Introduce the demo storyline, then **switch to the browser** |
| 3:30 | Live demo | Six scenario steps (section 3 below), about 5 minutes |
| 8:30 | 5–7 | Back to slides: recap of the demo moments (rerouting, vehicle-aware, risk) |
| 10:00 | 8–11 | How it is built: architecture, Django, routing performance, data |
| 13:00 | 12–13 | Real vs simulated, what comes next |
| 14:00 | 14 | Thank you, questions (keep the browser ready to show answers) |

If you have only 10 minutes, skip slides 5–7 (the demo already showed them) and go from the demo straight to slide 8.

Switch between PowerPoint and the browser with **Alt+Tab**. Keep only those two windows open.

---

## 3. Live demo script

Before you start, the browser should be on http://localhost:5173, full screen, signed in, with no scenario running (bottom bar shows **Demo scenario … Start**).

**Click on the map once** before using keys, so a dropdown doesn't have focus.

| Step | You do | Point at | Say (in your own words) |
|---|---|---|---|
| 0 | Nothing yet | KPI strip (top), map, alert feed (left) | "This is the control tower. Every line is a real road from OpenStreetMap, coloured by status. The dots are trucks; their colour is the cargo." |
| 1 | Pick **Monsoon Night on NH-10**, press **Start** | 16 trucks appear, banner "SCENARIO · SIMULATED DATA" | "Evening on NH-10, the road from Siliguri to Gangtok. 16 convoys, every section open. The trucks are simulated, and the screen says so." |
| 2 | Press **N** | Orange/red glow on the gorge sections; alert "Risk model: 8 sections HIGH" | "Heavy rain is forecast. The risk score rises on the gorge sections, before anything has failed." Then **click a glowing section**: "It explains why: 175 mm of rain in three days, steep grades, saturated soil. It's advisory: it never closes a road by itself." |
| 3 | Press **N** | Melli – Rangpo turns red; alerts list rerouted trucks; KPI "LAST REROUTE: 10 truck(s) in 0.5 s" | "A field officer reports a landslide between Melli and Rangpo. Every truck whose route crossed it is rerouted at once, from its next junction, in under a second. Trucks already inside the closed stretch turn back the way they came." |
| 4 | Press **N** | Amber dashed section on the detour; "holding" alerts | "The detour has a Bailey bridge limited to 10 tonnes. Light trucks keep going. Heavy trucks get a different route, or wait at a staging point with the reason, instead of driving into a dead end." **Click a holding truck** in the alerts to show its panel. |
| 5 | Press **N** | Alerts "resumed" and "back on a faster road via Melli – Rangpo"; KPI "Delay avoided" jumps | "Crews clear one lane. Held trucks resume, and trucks on long detours switch back to the shorter road automatically." |
| 6 | Press **N** | Every section open again | "The road reopens. From hours of phone calls to one screen." |
| End | Press **R** | Back to normal traffic | Switch back to PowerPoint (**Alt+Tab**). |

**Extras if you have time or are asked:**
- **Route planner** (right panel, "Planner" tab): pick two towns and a vehicle, then **Plan route**. Show "computed in … ms", then try a 25 t tanker against a car.
- **T**: 3D terrain. **1 / 2 / 3**: camera bookmarks. **?**: the "About this demo" card. It lists what is real and what is simulated, which is handy when someone asks.
- **Swagger API docs:** http://localhost:8000/api/docs/. **Django admin:** http://localhost:8000/admin/.

### If something goes wrong

| Problem | Fix |
|---|---|
| N does nothing | Click on the map first (a dropdown had the focus). Check you are signed in (top right shows `● control`). |
| "Couldn't reach the backend" | The backend tab in Windows Terminal stopped. Close all tabs and run `scripts\start-dev.cmd` again. |
| Trucks don't move | The simulator tab stopped. Restart it, or run `start-dev.cmd` again. |
| Map background is blank | No internet. Carry on: roads and trucks still show. Or use slides 5–7. |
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
| Rerouting after the landslide | 10 trucks in about 0.5–0.9 s, none left without a route |
| One lane reopened | 3 held trucks resume; 7 trucks drop their detours (about 20 h saved) |
| Automated tests | 31 backend tests (pytest + Hypothesis property tests) |

---

## 5. Likely questions and answers

### About the project

**Q: What problem does this solve?**
In the North-East, a handful of hill highways carry everything: NH-10 to Sikkim, NH-6 and NH-27 to Silchar. Monsoon landslides close them, and today the news travels by phone. This gives one live picture of which roads are open. It reroutes trucks the moment a road closes, considering their weight, and warns when a section is likely to fail.

**Q: Who would use it?**
- District control rooms and highway agencies (NHIDCL, BRO, state PWD), to see and set road status.
- Logistics operators moving essentials such as fuel, rice and medicine, to reroute trucks.
- Field officers, to report incidents from the road. That is the field app, the next phase.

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
31 automated tests with pytest. They cover:
- status changes, rerouting, isolation (no route at all) and bridge limits;
- the API with permissions, WebSocket events, and the simulator.

There are also property-based tests with Hypothesis:
- one generates random sets of closed sections and checks that a route never uses a closed road;
- another checks our in-memory router finds routes exactly as fast as pgRouting's.

A `check_network` command validates every network build against known distances.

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

### About the risk model

**Q: Is the risk model machine learning?**
Not yet, and we say so. Version 0 is a transparent formula: a logistic function of rainfall in the last 72 hours, forecast rainfall, soil moisture, slope, bendiness and relief. Every score comes with its reasons. The plan is an XGBoost model trained on dated landslide records and past rainfall. We will only ship it if it beats this formula on held-out years.

**Q: What if the model is wrong?**
It is advisory only and never closes a road. A wrong "high" means an unnecessary warning; a wrong "low" is caught by field reports. Only the control room or verified field reports change road status.

### About data and limits

**Q: Where does the data come from, and is it licensed?**
- Roads: OpenStreetMap, under the ODbL licence (attribution shown).
- Terrain: Copernicus DEM GLO-30, under the ESA/EU licence (attribution shown).
- Weather: the Open-Meteo API, free for non-commercial use.

**Q: How accurate are the travel times?**
They come from assumed truck speeds per road class, adjusted for slope and bends. Sevoke → Gangtok comes out at about 3.9 hours, which is realistic for a loaded truck. Calibrating against real GPS traces is future work.

**Q: What are the limitations?**
- Trucks are simulated.
- The risk score is a heuristic.
- The field app for officers is still being built (its backend is done).
- The map background needs internet.

**Q: What would you do next?**
- Finish the offline field app, so officers can report with photo and GPS without signal.
- An ML risk model.
- An accessibility view showing which villages and health centres are cut off.
- Offline maps for demos.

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
```

To regenerate the screenshots and the slides after changing the app, run these from the project root:

```powershell
.\backend\.venv\Scripts\python.exe scripts\demo_screenshots.py
.\backend\.venv\Scripts\python.exe tools\deck\prepare_images.py
node tools\deck\build_deck.js
```
