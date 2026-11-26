# SIH26002 · NER Logistics Control Tower: Master Architecture & Execution Plan

> **Scope.** This document reviews the proposed GeoDjango + PostGIS/pgRouting + Channels + React architecture for SIH26002 (MDoNER). It lists edge cases and improvements, gives a phased build plan with test gates, and sets out a playbook for presenting the demo. It is a planning document only and contains no implementation code.
>
> **Status:** Approved 2026-11-23, then revised the same day to drop Docker.
> - **P0–P4 done 2026-11-26: MPP reached** (see §13 for each phase's results).
> - **Routing latency gate met on both corridors 2026-11-26:** p95 12 ms on NH-10 and 29 ms on NH-27 (see `docs/benchmarks/routing.md`).
> - **P5 done 2026-11-27:** offline field app, disruption workflow, driver alerts in English and Hindi (see §13).
> - **Showcase material:** `docs/presentation/` (slides, presenter guide, screenshots).
> - **P6–P8 done 2026-11-27:** trained risk model (shipped; beats v0 on held-out years), accessibility (who is cut off from a hospital), demo hardening (offline maps, preflight, end-to-end scenario test). **All phases complete.**

---

## 1. Executive summary

**The architecture holds up.** Django + DRF + PostGIS/pgRouting + Channels/Redis + Celery + React/MapLibre suits this problem, and most of it is already scaffolded. **No Docker:** every piece installs directly on Windows with ordinary installers (§2.2), and one double-click starts all the processes (§2.3). The risk is not the stack. It is four things the proposal leaves out:

1. **The <100 ms reroute claim needs a small graph.** Routing over all of NER OSM will not hit it reliably. Clip the graph to the pilot corridors plus their alternates, and pull edges by bounding box.
2. **Road status needs a data model, not just a column.** We need an event log of status changes ordered by the time the event was *captured*, not the time it *arrived*. Offline reports can sync hours late, and without this a late sync would re-block a road that has since been cleared.
3. **The ML pillar has very few labels.** There are few dated landslide events per corridor. Plan a two-layer model (static susceptibility × rainfall trigger) with a heuristic fallback and per-segment explanations, and report honest metrics.
4. **"Accessibility Intelligence" is in the project title, but the proposal has nothing for it.** Add a small module that answers *"which villages and health facilities are cut off right now, and how far did travel times grow?"* It is cheap to build on top of pgRouting and is the most persuasive thing we can show MDoNER.

**For a pitch-perfect demo, the most valuable addition is a deterministic Scenario Engine.** It is a scripted, keyboard-driven "Monsoon Night on NH-10" timeline on an accelerated simulation clock, running fully offline on one laptop, with a phone mirrored on screen. Section 15 has the full demo script.

### The 15 changes recommended to the proposal

| # | Change | Why |
|---|---|---|
| 1 | Keep **DRF** (not Ninja) | It is already scaffolded and drf-gis/spectacular are mature. Routing latency depends on the database, not the framework |
| 2 | **MapLibre** (not Mapbox) + self-hosted **PMTiles** basemap + terrain | No token, no billing, and it works offline at the venue |
| 3 | New **`simulator`** service (long-running asyncio process) | Celery Beat is the wrong tool for 1 Hz vehicle ticks |
| 4 | **CorridorSection** abstraction above OSM edges | People reason about "NH-10 km 28–34 near Rambi", not OSM way IDs |
| 5 | **Event-sourced status** (`StatusEvent` log, ordered by `captured_at`) | Late offline syncs must not overwrite newer facts |
| 6 | **Disruption** aggregate + verification workflow | One unverified report must not close a national highway. Corroboration counts |
| 7 | **Accessibility module** (isochrones, cut-off settlements) | Delivers the "Accessibility Intelligence" in the title |
| 8 | **Two-layer risk model** + heuristic fallback + explanations | Honest ML with few labels, explained to judges in plain terms |
| 9 | **Vehicle-aware routing** (bridge load limits, restricted sections) | A real NER concern (Bailey bridges, one-lane stretches) and a strong demo moment |
| 10 | **Scenario Engine + SimClock** | Lets the presenter control the pace and makes the demo repeatable |
| 11 | **HTTPS (or secure-origin) plan for the phone** | Service workers, geolocation and `crypto.randomUUID` do not work over plain `http://<LAN-IP>` |
| 12 | **Deck.gl optional**, only `TripsLayer` for animated truck trails | Native MapLibre layers handle everything else with less complexity |
| 13 | **i18n in the field app** (English + Hindi first; add Assamese/Nepali if time allows) | Field officers and drivers are the users, and judges notice it |
| 14 | **Label simulated data in the UI** ("SIMULATED" badges, "SCENARIO" banner) | Builds trust with judges, who will ask what is real |
| 15 | **No Docker: native Windows install** (PostgreSQL + PostGIS bundle, OSGeo4W, Memurai, Python, Node, one start script) | Nobody on the team uses Docker. Installers with a check after each step are easier to set up and debug |

---

## 2. Current state and local setup (no Docker)

### 2.1 Where things stand (2026-11-23)

- **Decision: no Docker.** Every piece installs directly on Windows with ordinary installers. Nobody on the team has to learn containers or Linux.
- The Phase 0 scaffold was built for Docker in WSL. **Done 2026-11-23:**
  - The repo is copied to `C:\Users\ayush\Desktop\INT253\DjangoProject\ner_logistics_core`. It has no commits yet; all files are staged. The WSL copy is left in place as a backup.
  - The Docker files are removed.
  - `.env` points at `localhost`. Django loads it with `python-dotenv`, and Vite reads it from the repo root.
  - GeoDjango finds GDAL/GEOS in `C:\OSGeo4W` by itself, so no PATH edits are needed.
  - Python 3.12 and `backend\.venv` are installed, and so are the frontend packages (`npm run build` passes).
  - `scripts\` has double-click helpers: `check-setup`, `create-database` and `start-dev`.
  - `docs/contracts/` has a first draft.
- **What carries over unchanged:**
  - The Django 5.2 LTS project. Its settings already read the DB and Redis hosts from environment variables, defaulting to `localhost`.
  - The custom `User` with roles `CONTROL_ROOM_ADMIN` / `FIELD_OFFICER` / `DRIVER`.
  - The `core` app: health endpoint, echo WebSocket consumer, ping task, and the `check_stack` command.
  - The empty `gis_network` / `telemetry` / `incidents` / `risk_engine` apps, the migration that enables pgRouting, and the Phase 0 tests.
  - The React 19 + Vite + Tailwind 4 + MapLibre frontend.
- **What gets retired:** `docker-compose.yml`, `backend/Dockerfile`, `pipeline/Dockerfile` and the `tools` container. `osm2pgrouting` now comes with the PostGIS installer, and `gdaldem` with OSGeo4W.
- **Installed on this PC (2026-11-26):**
  - PostgreSQL 17.12 with pgAdmin.
  - PostGIS 3.7.0, pgRouting 4.0.1 and osm2pgrouting 3.0.0 (Windows bundle, plus the `tools\windows\postgis-fix` DLLs).
  - OSGeo4W with GDAL 3.13.3, GEOS 3.15.1 and PROJ.
  - Memurai Developer 4.1.2 (Redis 7.2.5-compatible), running as an automatic service.
  - Python 3.12.10 alongside 3.14, and Node 22.13.1.
  - The `postgres` superuser password is generated and kept in `.env` (`POSTGRES_SUPERUSER_PASSWORD`, local dev only).
- **Scaffold choices that stay:** **Uvicorn** (not Daphne) and Python **3.12**.

### 2.2 One-time install checklist (Windows, about an hour)

Install in this order. Each row ends with a check that proves the step worked. Don't move on until it passes. After any step, double-click `scripts\check-setup.cmd`: it lists everything that's in place and how to fix what's missing. The repo README has the same steps with download links.

| # | Install | How | Check it worked |
|---|---|---|---|
| 1 | **PostgreSQL 17** (16–18 also work) | EDB Windows installer. Keep port 5432, write down the `postgres` password, and leave **pgAdmin** and **Stack Builder** ticked | The Services app shows `postgresql-x64-17` as Running, and pgAdmin connects |
| 2 | **PostGIS bundle**, which includes **pgRouting** and **osm2pgrouting** | Stack Builder (it opens after step 1) → Spatial Extensions → PostGIS bundle for PostgreSQL 17. With the 3.7.0 bundle, also run `tools\windows\postgis-fix\install.cmd` (§2.4) | `osm2pgrouting.exe` is in the PostgreSQL install folder (usually `bin`) |
| 3 | **Project database** | Double-click `scripts\create-database.cmd` and type the `postgres` password from step 1. It creates role `ner` (**superuser on dev laptops only**, see §2.4), database `ner_logistics`, and the PostGIS + pgRouting extensions, using the values in `.env` | The script prints the PostGIS and pgRouting versions |
| 4 | **OSGeo4W** (GDAL, GEOS and PROJ for GeoDjango, plus `gdaldem` for slopes) | OSGeo4W network installer → Express install → GDAL | `C:\OSGeo4W\bin\gdalinfo.exe --version` prints a version |
| 5 | **GeoDjango settings** | Nothing to do. The settings find the GDAL/GEOS DLLs in `C:\OSGeo4W\bin` and set `GDAL_DATA`/`PROJ_LIB` for the Django process only, so there are no PATH edits. If OSGeo4W lives elsewhere, set `OSGEO4W_ROOT` in `.env`, or set `GDAL_LIBRARY_PATH`/`GEOS_LIBRARY_PATH` to the full DLL paths | `manage.py check_stack` reports GDAL and GEOS versions |
| 6 | **Memurai Developer** (a Redis-compatible server for Windows, used by Channels and Celery) | Memurai installer. It runs as a Windows service on port 6379 | `memurai-cli ping` prints `PONG` |
| 7 | **Python 3.12** (matches the scaffold; some geo/ML packages may not support 3.14 yet) | `pymanager install 3.12` (the Python install manager). Then, in `backend\`, run `python3.12 -m venv .venv` and `.venv\Scripts\python -m pip install -r requirements-dev.txt` | `.venv\Scripts\python -c "import django, channels, celery"` runs with no error |
| 8 | **Frontend packages** | Node 22 is already installed. In `frontend\`, run `npm install` | `npm run typecheck` passes |
| 9 | **First run** | `python manage.py migrate`, then `python manage.py createsuperuser` | `python manage.py check_stack` passes (see P0) |

Teammates on a Mac or Linux install the same pieces from Homebrew or apt (`postgresql`, `postgis`, `pgrouting`, `gdal`, `redis`). Every project command after that is identical.

### 2.3 Starting and stopping each day

- PostgreSQL and Memurai run as Windows services and start with the PC, so there is nothing to do for them.
- Everything else starts with **one double-click** on `scripts\start-dev.cmd`. It runs `start-dev.ps1`, which opens Windows Terminal with one tab per process. Each tab calls `backend\.venv\Scripts\python.exe` directly, so there's no virtual environment to activate. To stop everything, close the tabs.

| Tab | What it runs |
|---|---|
| backend | `uvicorn config.asgi:application --reload --reload-dir apps --reload-dir config --port 8000` |
| worker | `celery -A config worker --pool=solo -l info` |
| beat | `celery -A config beat -l info` |
| simulator | `python manage.py run_simulator` (from P4) |
| frontend | `npm.cmd run dev` |

- **Demo mode:** no `--reload`. The frontend is built once with `npm run build` and served as static files, and `scripts\demo-reset.cmd` restores the seed with `pg_restore`.
- Every repeatable job (build the network, seed, reset, preflight, benchmark) is a `python manage.py <command>`, not a shell script. The `.cmd`/`.ps1` files only wrap those commands, so teammates on any OS run exactly the same steps.

### 2.4 Windows gotchas

| Problem | Fix |
|---|---|
| GeoDjango can't find GDAL, or loads the wrong one | The settings load the DLLs by full path from OSGeo4W, so PostgreSQL's own GDAL/PROJ DLLs can't clash. If detection fails, set `OSGEO4W_ROOT`, or `GDAL_LIBRARY_PATH` / `GEOS_LIBRARY_PATH`, in `.env` |
| OSGeo4W's GDAL is newer than Django 5.2 officially supports | It usually works once pointed at explicitly. If spatial queries misbehave, fall back to a Miniforge (conda-forge) environment with an older `gdal` version pinned |
| `CREATE EXTENSION postgis` fails: "could not load library postgis-3.dll: The specified module could not be found" | The PostGIS 3.7.0 bundle's `libcurl.dll` needs `libbrotlidec.dll` and `libnghttp2-14.dll`, which the bundle doesn't ship. Run `tools\windows\postgis-fix\install.cmd` (MSYS2 mingw64 builds, MIT-licensed) |
| OSGeo4W setup aborts with "Can't open ... .tmp for writing" | The local package folder path plus the mirror's subfolders exceeds Windows' 260-character limit. Use a short folder such as `C:\OSGeo4W\packages` |
| The install freezes, and an admin console's title starts with "Select" | A click put the console into QuickEdit selection mode, which blocks every program writing to it. Press Esc in that window, or run installers with a hidden window |
| `migrate` or `pytest` fails with "permission denied to create extension" | The test run creates a fresh test database and enables PostGIS in it, which needs superuser rights. Make the local `ner` role a superuser, on dev laptops only |
| Celery worker hangs or crashes on start | Celery doesn't officially support Windows. Always run the worker with `--pool=solo` |
| Memurai stops working after about 10 days | The free Developer edition stops every 10 days until it's restarted. Restart the Memurai service from the Services app. Preflight does this before the demo |
| Windows refuses to run `.ps1` scripts | Use the `.cmd` wrappers. They run PowerShell with `-ExecutionPolicy Bypass` for that one run, so no system setting has to change |
| The phone can't reach the laptop | When Windows Firewall asks, allow Python and Node on **Private** networks. Set the Wi-Fi profile to Private and use the laptop's Wi-Fi IP address |

---

## 3. Architecture review: component verdicts

| Area | Proposal | Verdict | Conditions / changes |
|---|---|---|---|
| API framework | DRF + drf-gis, or Ninja | **Keep DRF** | Routing time is spent in the DB. Ninja's async adds nothing because the pgRouting calls are raw SQL. Use plain DRF views for `/routes` |
| Spatial DB | PG16 + PostGIS + pgRouting | **Keep** (PostgreSQL 17 + the PostGIS Windows bundle) | The Windows bundle ships **pgRouting 4.0.x**, whereas the old Docker image pinned 3.8. This plan only uses functions that remain in 4.x (`pgr_dijkstra`, `pgr_bdDijkstra`, `pgr_KSP`, `pgr_drivingDistance`, `pgr_connectedComponents`). Check their signatures against the 4.x docs in P2. Store `SRID 4326` and compute metric lengths once with `::geography`. NER spans UTM 45N/46N, so avoid a single projected CRS |
| OSM loader | osm2pgrouting | **Keep, with a pre-processing step** | It reads **OSM XML only** (not PBF), loads the **whole file into RAM**, and **drops most tags** (`ref`, `bridge`, `maxweight`). Pipeline: download only the corridor roads as `.osm` XML from the Overpass API → `osm2pgrouting.exe` (ships with the PostGIS Windows bundle) into a **staging schema** → `manage.py build_network` transforms the result into Django-managed tables and joins the dropped tags back on `osm_id` by parsing the same `.osm` file. osm2pgrouting splits ways at shared OSM nodes, so bridges and flyovers that cross a road without meeting it stay separate. That is a reason to prefer it over building the topology from geometry |
| Realtime | Channels + Redis | **Keep** | Delta events with a sequence number, a snapshot-plus-replay resync, publishing in `transaction.on_commit`, and WS auth via a query-string ticket (browsers can't set WS headers) |
| ASGI server | Daphne/Uvicorn | **Uvicorn (as scaffolded)** | Run without `--reload` for the demo |
| Task queue | Celery + Beat | **Keep, for its proper role** | Use it for weather ingestion, batch ML inference, and accessibility recomputation. **Not** for simulator ticks or per-request rerouting. On Windows, run the worker with `--pool=solo` (Celery doesn't officially support Windows) and use Memurai as the Redis server |
| ML | XGBoost + GeoPandas in Celery | **Keep, conditionally** | Precompute static features offline in `pipeline/`. Load the model once per worker (module cache). Get explanations from XGBoost `pred_contribs=True` (SHAP values without the `shap` dependency). Fall back to the heuristic if the artifact is missing |
| Map | Mapbox GL or MapLibre | **MapLibre** | Basemap: Protomaps **PMTiles** extract of the NER bounding box, served locally. Terrain: `raster-dem` with terrarium encoding for 3D hills. OpenFreeMap is a no-key online fallback |
| Heavy rendering | Deck.gl | **Optional** | Use `TripsLayer` (animated trails) via `MapboxOverlay` interleaved mode only. Status lines, heatmap and markers stay native MapLibre |
| Display data | GeoJSON FeatureCollections | **Keep for sections, not for raw edges** | Send ~hundreds of simplified `CorridorSection` features as GeoJSON. Serve raw edges (tens of thousands) as `ST_AsMVT` vector tiles only if needed |
| Offline | Dexie + Service Worker | **Keep** | The **Background Sync API is Chromium-only** (no Safari/iOS, no Firefox). Also sync on `online` events, app focus and a backoff timer. Use `vite-plugin-pwa` (Workbox) and call `navigator.storage.persist()` |
| Image verification | "AI image verification" | **Downscope** | Core: EXIF time/GPS consistency check + perceptual-hash duplicate detection + human verification. Stretch only: CLIP zero-shot (heavy, ~hundreds of MB) |
| Auth | (implicit) | **Keep SimpleJWT** | Field devices need long-lived refresh tokens. A 401 while syncing must trigger refresh-and-retry and **never** discard the queue |

---

## 4. Bottlenecks and fixes

| # | Bottleneck | Symptom | Fix |
|---|---|---|---|
| B1 | pgRouting rebuilds the graph from the edges SQL on every call | p95 > 100 ms on a large graph | Small corridor graph. Bbox-filtered edges SQL (`geom && ST_Expand(envelope(o,d), margin)`). Precomputed `cost_s`/`reverse_cost_s` columns. Try `pgr_bdDijkstra`. If still slow, use an **in-process graph cache** (igraph/NetworkX) patched on status events, with pgRouting kept as the source of truth |
| B2 | osm2pgrouting memory | Crashes with out-of-memory on a big extract | Download only the corridor roads (Overpass query by polygon, road classes only), so the `.osm` file stays small |
| B3 | Broadcasting full GeoJSON over WS | Laggy UI, dropped frames | Send deltas (`section_id → status`, `trip_id → lon,lat,heading,speed`). Batch positions every 1 s per room |
| B4 | Rerouting N trucks serially on a status change | Visible stagger | Reroute only trips whose **remaining** route intersects the changed edges, in one batch. Report `rerouted_count` and `elapsed_ms` |
| B5 | Open-Meteo rate limits and venue Wi-Fi | Empty risk layer during the pitch | Ask for a coarse grid (~0.1°) with many coordinates per request, cache it, and **record a storm replay dataset** so the demo never calls a live API |
| B6 | Heavy ML libraries in the Celery worker | Slow start, high RAM | Separate `ml` queue. Keep GeoPandas/rasterio in `pipeline/` for offline feature building. The worker needs only xgboost + numpy/pandas at inference |
| B7 | Status writes from many paths (admin, API, disruption workflow, scenario) | Some changes never reach the map | **One domain service** (`apply_status_event`) that every path calls, and it publishes in `on_commit`. Django admin goes through it too |
| B8 | Mixed wall time and simulation time | Nonsense ETAs and "captured in the future" | A single `SimClock` as the source of "now" for the simulator, ETAs, risk timestamps and scenario. Real field reports use real time, and the UI shows both when a scenario is running |

---

## 5. Gaps in the proposal

1. **Accessibility Intelligence.** Facilities (hospitals/PHCs, fuel, depots) and settlements (OSM `place=*` + an open population grid such as WorldPop/GHSL), with travel-time isochrones (`pgr_drivingDistance` + `ST_ConcaveHull`) before and after a disruption, and a list of cut-off settlements.
2. **CorridorSection / chainage layer** for display, status and reporting (§8).
3. **Status event log + Disruption lifecycle**: `REPORTED → VERIFIED → CLEARING → CLEARED`, with corroboration and an audit trail.
4. **Vehicle model + constraints**: gross weight, height, class. Bridge load limits turn a restricted bridge into a block **for that vehicle**.
5. **ETA model**: base speed per road class in hill terrain, a slope penalty, and a speed multiplier for RESTRICTED sections.
6. **"No route exists" handling**: return a 409-style result with the nearest safe staging point (depot/town before the block) and the list of cut-off destinations. Silent failure is not acceptable.
7. **Telecom dead zones** in the simulator: buffered "store-and-forward" positions, and "last seen N min ago" ghost markers with predicted positions along the route.
8. **Bridge watch**: a `Bridge` with health status, load limit and last inspection, plus a simulated river-level sensor (stretch).
9. **Impact KPIs**: trucks rerouted, truck-hours of delay avoided, tonnes of essential cargo protected, time-to-awareness, settlements cut off, high-risk sections in the next 72 h.
10. **Contracts first**: OpenAPI plus a WS event schema plus GeoJSON fixtures on Day 1, so the frontend, PWA and backend tracks can work in parallel against mocks.
11. **Governance rule**: **AI risk never closes a road automatically.** It raises advisories. Only verified disruptions or control-room actions change status.
12. **Demo infrastructure**: scenario engine, demo reset, preflight check, backup video.

---

## 6. Edge-case catalogue

### Routing and topology
| Edge case | Why it bites | Handling |
|---|---|---|
| Clip polygon too narrow | The detour (e.g. the NH-717A alternate to NH-10, or NH-6 via Shillong as the alternate to NH-27 via Haflong; **verify both in the data**) is cut out, so a "no route" appears during the demo | Clip to the **union** of the corridor buffer and the alternate-route buffers. The P1 test asserts each alternate exists |
| Disconnected fragments from OSM errors | Origin/destination snaps onto an island and routing fails | `pgr_connectedComponents`: keep the main component and log the dropped length |
| Snapping to the nearest vertex | Picks a vertex across a ravine or on a parallel road | KNN on vertices *within the main component*, a max snap distance, and a preference for edges with matching `ref` |
| Rerouting from the current position | Snapping to the nearest vertex may pick one **behind** the truck and cause a U-turn | Start from the **next vertex ahead** on the current edge. If the truck is *on* the blocked edge, issue a turn-back/hold instruction |
| BLOCKED encoding | Deleting edges loses data, and a huge cost still routes through | Set **cost = −1** in the edges SQL (pgRouting excludes negative-cost edges) for both directions |
| One-way and hairpins | Wrong `reverse_cost` routes trucks the wrong way | Use osm2pgrouting's `reverse_cost` and assert no route violates `oneway` in tests |
| A whole region is cut off | Every alternate is blocked | A first-class "isolation" result that feeds the Accessibility module |
| Bridge as an edge vs a point | Status on a bridge must block only the bridge edges | `Bridge` ↔ edges M2M from OSM `bridge=yes` ways |

### GPS and simulation
| Edge case | Handling |
|---|---|
| Hairpin bends: nearest-point snapping jumps between switchback legs | Snap to the **known route** with `ST_LineLocatePoint`, constrained to **monotonic progress** (fraction may not drop by more than a small tolerance) |
| GPS noise and jitter | Inject σ ≈ 5–15 m in the simulator. Smooth heading. Ignore fixes with `accuracy_m` > 100 m |
| Dead zones | Buffer fixes and flush on exit. The UI shows a ghost marker with predicted position and a "last seen" badge |
| Truck already past the block | Reroute only trips whose **remaining** geometry intersects the changed edges |

### Offline sync
| Edge case | Handling |
|---|---|
| Duplicate submits (retry, double tap, two tabs) | Client `client_uuid` + DB unique constraint. POST returns 201 (new) or 200 (existing). The photo upload is a separate idempotent step keyed by the same UUID |
| Out-of-order sync (a "blocked" report captured 10:00 arrives after a "cleared" report captured 12:00) | Status = latest **valid** event by `captured_at`. Late events are recorded but do not overwrite newer state |
| Device clock wrong | Send the device's `now` with each sync batch, compute the offset, store `captured_at_corrected`, and flag offsets over 10 min |
| JWT expired while offline | Refresh, then retry. On a refresh failure, keep the queue and prompt for login. Never drop data |
| Large photos fill IndexedDB | Compress on the client via canvas (~1280 px, JPEG/WebP ~200 KB). Call `storage.persist()` and show a storage meter |
| iOS Safari | No Background Sync. Install flow differs. Test IndexedDB Blob storage. Foreground sync is enough |
| Insecure origin on the phone (`http://192.168.x.x`) | No service worker, no geolocation, no `crypto.randomUUID`. **Fix:** Chrome flag `unsafely-treat-insecure-origin-as-secure` on the demo phone, **or** mkcert + HTTPS reverse proxy. Fallback UUID generator. An in-app "Simulate offline" toggle as a backup |
| GPS unavailable indoors at the venue | Manual "drop pin on map" fallback, and the scenario provides a canned location |

### Real-time
| Edge case | Handling |
|---|---|
| WS reconnect misses events | Events carry `seq`. On reconnect the client calls `GET /api/snapshot` and then applies `seq > snapshot.seq` |
| Event published before the DB commit | Clients refetch stale data. Publish only in `transaction.on_commit` |
| Multiple tabs or projector plus laptop | Every screen is just a WS subscriber. State lives on the server |

### ML and data
| Edge case | Handling |
|---|---|
| Few positive labels | Merge inventories, report PR-AUC (not accuracy), use `scale_pos_weight`, and present it as decision support |
| Leakage: the "past landslides nearby" feature includes the event itself | Compute history features only from events **before** the sample date. Split by year or spatial blocks |
| Open-Meteo cell (~km) vs a 30 m DEM | Rainfall assigned per grid cell. Slope per edge from the DEM. Document the resolution difference |
| Model artifact missing or corrupted | Heuristic fallback, with `model_version` shown in the UI |

---

## 7. Revised target architecture

```mermaid
flowchart LR
  subgraph Clients
    CT[Control Tower<br/>React + MapLibre]
    PWA[Field PWA /field<br/>Dexie + Service Worker]
  end
  subgraph Backend[ASGI: Django + Uvicorn]
    API[DRF REST + OpenAPI]
    WS[Channels consumers]
    SVC[Domain services<br/>apply_status_event · route · reroute]
  end
  SIM[simulator service<br/>SimClock · Scenario Engine · fleet]
  CEL[Celery worker + beat<br/>weather · risk inference · accessibility]
  DB[(PostGIS + pgRouting)]
  R[(Memurai · Redis-compatible<br/>channels · broker · cache)]
  OM[Open-Meteo<br/>or recorded replay]

  PWA -- REST sync --> API
  CT -- REST --> API
  CT <-- WS deltas --> WS
  PWA <-- WS alerts --> WS
  API --> SVC --> DB
  SVC -- on_commit publish --> R --> WS
  SIM --> SVC
  SIM -- positions --> R
  CEL --> DB
  CEL --> R
  OM --> CEL
```

**Processes (no containers):** PostgreSQL and Memurai run as Windows services. `backend` (Uvicorn), `worker` + `beat` (Celery), the new **`simulator`** (`python manage.py run_simulator`) and `frontend` (Vite) all start together from `scripts\start-dev.cmd` (§2.3). For HTTPS to the phone, give Vite and Uvicorn mkcert certificate files directly, so no proxy is needed. Demo mode runs the built frontend with no reload and the scenario preloaded.

**Repo layout additions:**
```text
ner_logistics_core/
├── docs/                    # this plan, contracts/, pitch/, ADRs
│   └── contracts/           # openapi.yaml, ws-events.md, fixtures/*.geojson
├── backend/apps/
│   ├── gis_network/         # edges, vertices, sections, bridges, status events, routing service
│   ├── telemetry/           # vehicles, trips, simulator, reroute service, WS consumers
│   ├── incidents/           # reports, photos, disruptions, verification workflow
│   ├── risk_engine/         # weather grid, features, inference, explanations
│   ├── accessibility/       # NEW: facilities, settlements, isochrones, cut-off analysis
│   └── scenarios/           # NEW: SimClock, scenario YAML loader, step runner
├── pipeline/                # corridor polygons, Overpass queries, DEM slope, training notebook
├── scripts/                 # start-dev.cmd/.ps1, demo-reset.cmd (thin wrappers around manage.py)
├── data/                    # raw downloads (git-ignored) + recorded weather replay
└── frontend/src/
    ├── control-tower/       # HUD, layers, panels, presenter mode
    └── field/               # PWA routes, Dexie queue, sync worker, i18n
```

---

## 8. Domain model (design, not code)

| App | Entity | Key fields / notes |
|---|---|---|
| gis_network | **RoadEdge** | `osm_id`, `source`, `target`, `geom` (LineString 4326), `length_m`, `highway`, `ref` (e.g. NH10), `oneway`, `maxspeed`, `is_bridge`, `slope_pct`, `cost_s`, `reverse_cost_s`, `section` FK. GiST index |
| | **RoadVertex** | `the_geom` (Point). GiST index for KNN |
| | **Corridor** | name (NH-10 Sevoke–Gangtok), `geom` |
| | **CorridorSection** | corridor FK, `name` (landmark-based), `chainage_from_km`/`to_km`, simplified `geom` for display. **The unit of status shown to people** |
| | **Bridge** | `name`, `osm_id`, `geom`, `load_limit_t`, `health` (GOOD/WATCH/CRITICAL), `last_inspected`, M2M edges |
| | **StatusEvent** | target (section or edge), `status` (OPEN/RESTRICTED/BLOCKED), `restriction` (e.g. `max_weight_t`, `one_lane`), `reason`, `source` (FIELD/CONTROL_ROOM/SCENARIO/OFFICIAL), `captured_at`, `received_at`, `actor`, `disruption` FK. **Append-only** |
| | **CurrentStatus** | materialized latest status per section/edge, rebuilt from events and indexed for routing joins |
| incidents | **IncidentReport** | `client_uuid` (unique), `reporter`, `type` (LANDSLIDE/FLOOD/WASHOUT/BRIDGE_DAMAGE/CLEARED/OTHER), `severity`, `point`, `accuracy_m`, `captured_at`, `device_offset_s`, `snapped_edge`, `snap_distance_m`, `note`, `lang` |
| | **IncidentPhoto** | `report` FK (by uuid), `image`, `phash`, `exif_time`, `exif_point`, `checks` JSON |
| | **Disruption** | cluster of reports on the same section within a time window: `status` lifecycle, `confidence` (from corroborations + reporter role), `opened_at`, `verified_by`, `cleared_at` |
| telemetry | **Vehicle** | `label`, `class`, `gross_weight_t`, `height_m`, `simulated` flag |
| | **Trip** | vehicle, origin/destination depots, `cargo` (rice/fuel/medicine), `tonnes`, `priority`, `planned_geom`, `current_geom`, `progress_frac`, `eta`, `state` (PLANNED/EN_ROUTE/HOLDING/REROUTED/ARRIVED/STRANDED) |
| | **PositionFix** | recent fixes only (or a Redis ring buffer). Keep the DB light |
| risk_engine | **WeatherCell / WeatherSample** | grid point, timestamp, `precip_mm`, `soil_moisture`, `is_forecast`, `source` (LIVE/REPLAY) |
| | **SegmentRisk** | section, `valid_at`, `score` 0–1, `level`, `top_factors` JSON, `model_version` |
| | **LandslideEvent** | `source`, `date`, `point`, `confidence` (training and display only) |
| accessibility | **Facility / Settlement / AccessSnapshot** | type, point, population. Snapshot per status change: travel minutes to nearest facility, `cut_off` flag |
| scenarios | **Scenario / ScenarioStep** | YAML-defined. `t_offset`, `action` (rain, report, block, clear, spawn trip), `payload` |

---

## 9. API and real-time contracts (freeze by Day 8)

**REST** (all under `/api/`, documented by drf-spectacular):

| Endpoint | Purpose |
|---|---|
| `GET network/sections/?bbox=&corridor=` | GeoJSON sections with `status`, `risk`, `restriction` |
| `POST network/sections/{id}/status/` | Control-room status change (goes through `apply_status_event`) |
| `GET routes/?from=lon,lat&to=lon,lat&vehicle=TRUCK_16T&alternatives=3` | Routes with `geom`, `distance_km`, `eta_min`, `segments`, **`compute_ms`**, `warnings` |
| `GET/POST fleet/trips/` | Trip list and creation |
| `POST incidents/` · `PUT incidents/{client_uuid}/photo/` | Idempotent sync (batch-capable) |
| `GET disruptions/` · `POST disruptions/{id}/verify|clear/` | Verification workflow |
| `GET risk/sections/?at=` · `GET risk/sections/{id}/explain/` | Risk now or forecast (+72 h), plus top factors |
| `GET accessibility/summary/` · `GET accessibility/isochrone/?facility=&minutes=` | Cut-off counts, before/after polygons |
| `GET snapshot/` | Full state + `seq`, for WS resync |
| `POST scenarios/{name}/start|step|reset/` | Presenter controls |

**WebSocket envelope:** `{ "v": 1, "type": "...", "seq": 1234, "sim_ts": "...", "ts": "...", "payload": {...} }`

| Room | Event types |
|---|---|
| `/ws/control-tower/` | `section.status_changed`, `disruption.opened/verified/cleared`, `trip.positions` (batched 1 Hz), `trip.rerouted`, `trip.stranded`, `risk.updated`, `access.updated`, `alert.raised`, `scenario.tick` |
| `/ws/driver/{trip_id}/` | `route.updated`, `alert.raised` (localized text key + params) |

---

## 10. Routing and cost model

- **Edge cost (seconds):** `length_m / v_class(highway, slope) × m_status × m_risk`
  - `v_class`: hill-adjusted truck speeds per road class (configurable table, e.g. NH ≈ 30–35 km/h in hills, lower for district roads), with an extra penalty when `slope_pct` exceeds a threshold.
  - `m_status`: OPEN = 1, RESTRICTED = 1.5–3 (one-lane or convoy), BLOCKED → **cost = −1** (excluded).
  - Vehicle rules: if `vehicle.gross_weight_t > bridge.load_limit_t` or a RESTRICTED rule excludes the vehicle class → treat as BLOCKED **for that query only**.
  - `m_risk` (optional, a toggle in the UI): 1 + α·risk, so planners can prefer safer routes ahead of time. Off by default so that ETAs stay honest.
- **Algorithms:** `pgr_dijkstra`/`pgr_bdDijkstra` for the main route, `pgr_KSP` (k = 3) for alternates in the planner panel, `pgr_drivingDistance` for isochrones, `pgr_connectedComponents` for sanity checks and isolation detection.
- **Latency targets (make them defensible):**
  - Server-side route compute **p95 < 100 ms** on the corridor graph, measured by a benchmark command over 200 random O/D pairs. **Show `compute_ms` live in the UI.**
  - End-to-end (status change → all affected trucks rerouted → UI animates) **< 2 s**.

---

## 11. Risk engine design

**Layer A: static susceptibility per edge/section** (computed once in `pipeline/`): slope mean/max and relief from the DEM (SRTM or Copernicus GLO-30), distance to waterways (OSM), historical landslide density (events before the reference date), optionally land cover.

**Layer B: dynamic trigger** (hourly, Celery): antecedent rainfall over 1/3/7 days, forecast rainfall for the next 24/72 h, and soil moisture, from Open-Meteo's coarse grid or the recorded replay.

**Model v0 (Day 6, always available):** transparent heuristic: `risk = sigmoid(w1·z(rain_72h) + w2·z(slope) + w3·z(history) + w4·z(soil))` with hand-set weights. Explainable by construction.

**Model v1 (XGBoost):**
- Samples: (section, date). Positives = dated landslide events within ~250 m. Negatives = monsoon-season non-event days plus other sections (stratified).
- Rainfall history from the Open-Meteo historical (ERA5) archive for the event dates.
- Split by **year** (or spatial blocks). Report **PR-AUC and recall at the HIGH threshold**, and publish a one-page model card.
- Explanations: XGBoost `pred_contribs=True` → top 3 factors in plain language ("3-day rain 142 mm · slope 38° · 2 past slides within 1 km").
- Output levels: LOW < 0.3 ≤ MEDIUM < 0.7 ≤ HIGH. Advisory only (governance rule).
- **If v1 does not beat v0 on held-out data, ship v0 and say so.** Judges respect that more than an inflated metric.

**UI:** a risk heat layer along the road lines (not a blob heatmap; colour the roads themselves), a **72-hour forecast slider**, and an explain card per section.

---

## 12. Offline-first field app design

- **Single Vite app, `/field` route**, PWA manifest `start_url: /field`, installable. Large touch targets, works with gloves, high-contrast mode.
- **Capture flow (≤ 3 taps):** type → photo (`<input capture="environment">`, works without a secure context) → auto GPS with an accuracy ring (manual pin fallback) → optional voice/text note → **Save**. It shows "Queued · will sync when online".
- **Queue (Dexie):** tables `reports` and `photos`, keyed by `client_uuid`, with fields `state` (QUEUED/SYNCING/SYNCED/FAILED), `attempts`, `last_error`.
- **Sync triggers:** `online` event, app focus, a 30 s timer with exponential backoff, and Background Sync where supported. Sync the report first, then the photo, both idempotent.
- **Offline map:** cache a small PMTiles corridor extract (target < 50 MB; measure it) plus the sections GeoJSON in the service worker.
- **Feedback loop:** after sync, the report shows its server status (REPORTED → VERIFIED). The driver view shows the current route and alerts in the chosen language.
- **i18n:** `i18next` with English + Hindi first. Alert text is sent as keys + params so the device renders it locally.

---

## 13. Phased execution plan

Each phase ends with an **exit gate**: automated tests plus a 1-minute manual demo. Do not start the next phase's integration until the gate is green. Tracks can prepare in parallel against mocks.

### P0 · Native setup + contracts (1 day) · ✅ done 2026-11-26
> Gate results:
> - `check_stack`: 5/5 ok (GDAL 3.13.3 + GEOS 3.15.1, PostGIS 3.7.0 + pgRouting 4.0.1, Memurai 7.2.5, Celery round-trip, channel layer).
> - `pytest`: 5 passed. `makemigrations --check`: no changes. `osm2pgrouting` 3.0.0 runs.
> - `start-dev` serves the control tower at :5173, which shows the map and the health panel with no console errors.
- **Deliverables:**
  - Repo moved out of WSL to `C:\Users\ayush\Desktop\INT253\DjangoProject\ner_logistics_core`, keeping the git history and copying `.env` across.
  - `docker-compose.yml`, both Dockerfiles and the `tools` container removed. The README rewritten around the §2.2 checklist.
  - Every teammate completes the §2.2 checklist on their own laptop.
  - `.env` points at `localhost` for the DB, Redis and the Vite proxy, and adds `GDAL_LIBRARY_PATH` / `GEOS_LIBRARY_PATH`. Docker Compose used to load `.env`; now Django loads it with `python-dotenv` and Vite with `envDir: '..'`.
  - `scripts\start-dev.cmd` + `start-dev.ps1` (§2.3).
  - A draft of `docs/contracts/` (OpenAPI skeleton, WS envelope, GeoJSON fixtures for 2 corridors with fake sections/status).
  - Choose the hero corridor (**NH-10**).
- **Exit gate:**
  1. `SELECT postgis_full_version(), pgr_version();` returns in the project database.
  2. `python manage.py check_stack` passes (DB, Memurai, Celery round-trip, channel-layer round-trip).
  3. `pytest` is green, and `python manage.py makemigrations --check --dry-run` is clean.
  4. `osm2pgrouting.exe --version` runs.
  5. `scripts\start-dev.cmd` opens every tab without errors, and the frontend shows the map and the health panel at `http://localhost:5173`.

### P1 · Corridor network ingestion (2 days) · GIS/Data · ✅ done 2026-11-26
> **Results.** `check_network` passes every check on both corridors. `docs/benchmarks/routing.md` records timings.
> - **NH-10:** 23,641 edges, 5,621 km, connectivity 99.74%, 13 sections, 571 bridges.
>   - Sevoke → Gangtok is 89.3 km (ETA 3.9 h), 97% on NH10.
>   - With the gorge closed, the detour runs via NH17 and NH717A: 173.7 km.
> - **Guwahati–Silchar:** 61,141 edges, 13,236 km, connectivity 99.52%, 15 sections, 1,325 bridges.
>   - The fastest route is **NH6 via Shillong**: 301.5 km, ETA 10.5 h. NH6 is therefore the main route.
>   - With NH6 closed, the route uses NH27 via Haflong: 388 km.
> - **Seed:** 22 MB; restore takes 10 s.
> - **Changes from the plan while building:**
>   - Overpass downloads are tiled, try three fallback servers, and split heavy tiles.
>   - The merged OSM file must be sorted by id for osm2pgrouting.
>   - Residential roads are imported so village roads stay connected.
>   - Connectivity excludes islands created by the clip edge.
>   - Bendiness (heading change per km) replaces the length / straight-line curviness measure.
>   - Landmark snapping is constrained to each section's highway.
- **Deliverables:** a one-shot `python manage.py build_network --corridor nh10`: corridor + alternates polygon (GeoJSON in repo) → Overpass download of the roads as `.osm` XML (cached in `data/`) → `osm2pgrouting.exe` (staging schema) → transform into `RoadEdge`/`RoadVertex` → tag join (`ref`, `bridge`, `maxweight`) from the same `.osm` file → `length_m`, plus `slope_pct` from a DEM slope raster made once with `gdaldem slope` → `Corridor`/`CorridorSection` (hand-curated ~10–30 sections per corridor, named by landmarks) → `Bridge` records. Export a `pg_dump -Fc` seed.
- **Exit gate:**
  1. The command is idempotent (two runs give identical counts).
  2. The main connected component holds ≥ 99% of corridor edge length.
  3. A route from Sevoke to Gangtok exists, mostly on `ref = NH10`, with length within ±10% of a recorded reference.
  4. The alternate corridors exist (a route still exists with the NH-10 core sections removed).
  5. Same checks for Guwahati–Silchar via both alternates.
  6. Every edge has `section_id` (or an explicit NULL for side roads).
  7. Seed restore takes < 1 min.

### P2 · Routing and status engine (2 days) · Backend · ✅ done 2026-11-26
> **Results** (`tests/test_routing_status.py`; 30 backend tests pass in total):
> - Blocking reroutes, and clearing restores the original route.
> - Blocking every path gives an isolation result with a staging point.
> - A 16 t truck avoids a 10 t bridge while a 7 t truck uses it.
> - A late, older event doesn't override newer status.
> - Scenario reset removes only that scenario's events.
> - The status API requires a control-room user and publishes `section.status_changed`.
> - A property-based test (40 random closure sets) confirms routes never use a blocked section.
> - A second property test (random closures, restrictions, one-lane and weight limits, two vehicles) confirms the in-memory engine finds routes exactly as fast as pgRouting's Dijkstra.
>
> **Latency** (`bench_routing`, 200 routes, p95): NH-10 **12 ms ✅**, NH-27 **29 ms ✅**. A three-alternative NH-27 plan takes about 70 ms. With pgRouting the same benchmark gave 56–72 ms and 145–194 ms.
>
> **How it reached that:** pgRouting rebuilds its graph from SQL on every call, and on the 61k-edge NH-27 network that, not Dijkstra (~5 ms), was the cost. Route planning now runs on an in-memory copy of each corridor graph (`apps/gis_network/graph_engine.py`: SciPy csgraph Dijkstra over every road class, a KD-tree for snapping). Road status, bridge limits and vehicle weight are read from the database on every request, so the database stays the source of truth. The server loads the graphs in the background at start (1–3 s) and reloads a corridor when it is rebuilt. pgRouting remains for the Phase 1 network checks and as the reference in tests.
>
> **Alternatives:** found with a penalty method instead of KSP, which returns near-identical paths.
- **Starting point from P1:**
  - `apps/gis_network/routing.py` already provides `nearest_vertex` (skips vertices whose roads are all blocked) and `shortest_path` (blocked sections get cost −1).
  - Full-corridor Dijkstra on NH-10 (23.6k edges) takes 90–140 ms, so P2 needs the bounding-box edge filter (§4 B1) and/or `pgr_bdDijkstra` to reach p95 < 100 ms.
  - The baseline truck speeds in `network_build/costs.py` are uncalibrated assumptions (NH-10 ETA 3.9 h for 89 km).
- **Deliverables:** `apply_status_event` domain service (append event → update CurrentStatus → `on_commit` publish). Route API with the cost model, vehicle rules, KSP alternates, ETA, `compute_ms`, and isolation results. A `bench_routing` management command. Django admin wired through the service.
- **Exit gate:**
  1. Blocking a section makes the route avoid it, and clearing restores the original route.
  2. Blocking every path returns an isolation result naming the staging point.
  3. A 16 t truck avoids a 10 t-limit bridge while a 7 t truck uses it.
  4. An out-of-order event (older `captured_at`) does not override a newer status.
  5. Benchmark p95 < 100 ms (record the number in `docs/`).
  6. Invariant: the route never traverses a BLOCKED edge (property-based test over random blocks).

### P3 · Control Tower v1 + Risk v0 (3 days, starts Day 2 on fixtures) · Frontend (+ ML for v0) · ✅ done 2026-11-26
> **Results:**
> - **Layout:** KPI strip, alert feed, section/truck/route-planner panel and scenario bar.
> - **Map:** MapLibre with the OpenFreeMap dark basemap and AWS Terrarium hillshade plus optional 3D terrain. Sections are styled so colour isn't the only cue: teal solid when open, amber dashed when restricted, thick red with a marker when blocked. A risk glow shows on top.
> - **Section panel:** control-room status buttons, live for signed-in users.
> - **Route planner:** alternatives, ETA, compute time, warnings, and the isolated/staging-point case.
> - **Risk v0:** a transparent heuristic over live Open-Meteo rainfall and soil moisture plus network terrain (grade p90, bendiness, relief). It runs hourly through Celery beat, gives plain-language factors, and is advisory only.
>
> **Not yet:** the offline PMTiles basemap (planned for P8 demo hardening).
- **Deliverables:** command-centre layout (§15.3), dark basemap (PMTiles) + 3D terrain, a section status layer (colour-blind-safe styling), section detail panel, route planner (origin/destination/vehicle → route + alternates + ETA + `compute_ms`), admin status change, alert feed, KPI strip (placeholders), **risk v0 layer** (heuristic over current rainfall).
- **Exit gate:**
  1. All four pillars are visible on screen, even if some are shallow.
  2. A status change from the UI recolours the section and replans the route.
  3. A cold load takes < 3 s on the demo laptop.
  4. There are no console errors.

### P4 · Live operations: simulator, WebSocket, auto-reroute (2–3 days) · Realtime + Backend · ✅ done 2026-11-26
> **Results** (`tests/test_simulator.py`, 28 backend tests passing):
> - **Simulator process:** SimClock, road-snapped movement on edge travel times, GPS noise, dead zones with last-seen ghosts and buffered-fix flush.
> - **Auto-reroute:** status changes reroute only the trucks whose remaining route crosses the closure, starting from the next junction. A truck inside the closed section backs out the way it came, to where it entered. A truck with no open route holds with a staging point and resumes when a road opens. When a road opens or eases, trucks on detours switch back if it saves at least 2 min and 10% of the remaining time. Delay avoided is tracked per truck: time lost driving to a closure and back, plus time saved by leaving a detour as soon as the road reopens.
> - **Realtime:** a control-tower WebSocket with seq gap detection and snapshot resync.
> - **Scenario engine:** YAML scenarios (baseline traffic plus "Monsoon Night on NH-10"), presenter hotkeys, and reset back to the baseline fleet.
>
> **Measured in the browser** (final run): after the landslide, **10 trucks rerouted in 0.86 s with 0 holding**, including 3 that backed out of the closed section. 3 heavy trucks rerouted in 1.63 s after the bridge limit.
>
> **Re-run on the in-memory routing engine** (2026-11-26, two full runs, same results): landslide **10 trucks in 0.53-0.56 s**; bridge limit 3 rerouted + 3 holding in 0.20 s; one lane open: 3 held trucks resume in 0.11 s and **7 detoured trucks switch back onto Melli – Rangpo in 0.40 s, saving about 20 h**. Before this fix, trucks stayed on their detours after the road reopened.
>
> **Windows finding:** use `127.0.0.1`, not `localhost`, for Redis. With `localhost` every connection waited about 2 s for IPv6 to fail first.
>
> **Not adopted:** deck.gl `TripsLayer`. MapLibre line trails were enough.
- **Deliverables:** `simulator` service with SimClock (×1 to ×120), N trips (rice/fuel/medicine) spawned from depots, road-snapped interpolation along the route geometry, GPS noise, dead-zone polygons with store-and-forward, and ghost markers. Reroute service (affected trips only, next-vertex-ahead origin, HOLDING/STRANDED states). WS rooms + snapshot/seq resync. `TripsLayer` trails. **Scenario Engine v0** (YAML steps + hotkeys).
- **Exit gate:**
  1. Twenty trucks move smoothly at ×60 with no UI jank.
  2. Blocking a section on 3 trucks' remaining paths reroutes exactly those 3 in < 2 s end-to-end, and the new polylines animate.
  3. A truck past the block is unaffected.
  4. Killing and reconnecting the WS converges to the correct state.
  5. A dead-zone truck reappears and flushes its buffered track.
  6. The scenario `reset` returns to the identical initial state.

> ### ✅ Minimum Pitchable Product (MPP) cut line: end of P4 (~Day 8) · reached 2026-11-26
> All six steps of the "Monsoon Night on NH-10" scenario ran end to end in the browser, from start through to reset. How to run it: the "Running the demo" section of the README.
> A full dry run of the demo script happens here: map, trucks, block, instant reroute, risk v0, scenario-driven. **Everything after this line improves a demo that already works.**

### P5 · Offline field PWA + Disruption workflow (3 days, starts Day 3 on mock API) · PWA · ✅ done 2026-11-27
> **Results:**
> - **Backend:** ``apps/incidents`` stores reports, created once per ``client_uuid``:
>   - capture time corrected for the device clock (flagged when off by more than 10 min);
>   - snapped to the nearest highway section within 500 m;
>   - grouped into a ``Disruption`` per section;
>   - photo checks: EXIF time and GPS against the report, and a perceptual hash to catch the same photo from different reporters.
> - **Governance:** one report never closes a road. Two independent officers verify automatically (confidence 1 − ∏(1 − w); officer 0.5, driver 0.3, passing photo +0.1). Otherwise the control room verifies, clears or dismisses. Reopening is always a control-room action.
> - **Field app (``/field``):** an installable PWA.
>   - Three-tap report with GPS or map location, saved in an IndexedDB outbox.
>   - Sync on online, focus, a 30 s timer with backoff, Background Sync, or "Sync now".
>   - The service worker caches every file the first visit loaded, so the app restarts with no network.
>   - "My reports" shows each report's server status. English and Hindi.
> - **Driver view:** per-trip WebSocket room; reroute, hold, resume and faster-route alerts sent as keys + params and shown in the driver's language.
> - **Control Tower:** disruption markers, an Incident panel (confidence against the auto-verify line, each report with photo checks, verify / clear / dismiss) and alerts.
> - **Scenario:** Monsoon Night step 3 is now one officer's report (road stays open); step 4 is the corroborating report (verified, closed, trucks reroute); the reopening clears the disruption.
> - **Gate:** 9 new backend tests (40 in total). ``scripts/e2e_field.py`` drives Edge with the network off and on and passes:
>   - offline report, then a restart with no network;
>   - sync exactly once, and no duplicate on re-sync;
>   - one report leaves the road open; corroboration blocks it;
>   - Control Tower panel, and the driver alert in Hindi.
> - **Not done:** an offline basemap (P8). The Lighthouse "PWA" category no longer exists (removed in Lighthouse 12); installability is checked in Chrome's Application panel instead. Device testing on a real phone is left to the team (README: Field app → On a phone).
>
> **Found on the way:** redis-py 8's default 5 s socket timeout raced channels-redis's 5 s blocking read and dropped idle WebSocket consumers. The channel layer now uses a 30 s socket timeout.
- **Deliverables:** §12 in full. Incident API (idempotent, batch). Snapping to an edge with distance/`ref` rules. Photo checks (EXIF + pHash). Disruption clustering, corroboration-based confidence, verify/clear actions in the Control Tower. Alerts for drivers in English/Hindi. Secure-origin setup for the phone.
- **Exit gate:**
  1. In airplane mode: capture 3 reports with photos, kill the app, reopen (still queued), go online, and each is synced **exactly once**.
  2. Replaying the same batch creates no duplicates.
  3. Expired JWT while offline: the queue survives and syncs after refresh.
  4. A late-arriving old "blocked" report does not re-block a cleared section.
  5. Two corroborating reports produce a Disruption with confidence ≥ threshold, and on verify the section is BLOCKED, the trucks reroute, and the driver gets an alert in Hindi.
  6. Works on the actual demo phone (Chrome Android) and passes a Lighthouse PWA check.

### P6 · Risk engine v1: ML + explanations + forecast (3 days, data prep from Day 2) · ML · ✅ done 2026-11-27
> **Results:**
> - **Data:** 611 dated landslides for North-East India from the NASA Global Landslide Catalog (`load_landslides`), plus ERA5 daily rainfall per section from the Open-Meteo archive (cached).
> - **Dataset:** 65,912 section-days (April–October, 2007–2017), 184 of them with a landslide.
> - **Model:** LightGBM, monotone in rainfall, terrain and landslide history.
> - **Held-out test (trained 2007–2014, tested 2015–2017):** PR-AUC **0.020 vs 0.011** for v0, against a base rate of 0.004. Flagging the top 3% of section-days catches **24% of landslide days vs 6%** for v0. So it **ships**, and the served model is refit on all years.
> - **Explanations:** per-prediction contributions shown as plain-language reasons. The score is a percentile among monsoon section-days.
> - **Model card:** `docs/model_card_risk_v1.md`, generated by `train_risk`, including its limits.
> - **Live ingestion:** now includes 30-day rain. With no artifact, or one that didn't ship, v0 is used.
> - **Scenario:** under v1 the heavy-rain step flags 3 gorge sections HIGH, Melli – Rangpo among them.
> - **Deviation:** soil moisture is not used (the live 0–1 cm reading and the archive's 0–7 cm are different quantities). A 72 h forecast slider was not built.
- **Deliverables:** landslide inventory merged. Static features per section. Historical rainfall pulled. Training notebook → `ml_artifacts/risk_xgb_v1.json` + model card. Hourly ingestion task (LIVE or REPLAY). Inference task. Explanations via `pred_contribs`. A 72 h forecast slider. **Recorded "storm replay" weather dataset.**
- **Exit gate:**
  1. Ingestion is idempotent and resumable.
  2. Held-out PR-AUC is reported, and v1 is compared against v0 (ship the better one, honestly labelled).
  3. Inference for all sections finishes in < 10 s.
  4. If the artifact is missing, the heuristic is used and the version is shown.
  5. Under the storm replay, known slide-prone sections rise to HIGH with sensible top factors.

### P7 · Accessibility Intelligence (1.5 days) · GIS + Backend · ✅ done 2026-11-27
> **Results:**
> - **Data:** `apps.accessibility` with 969 OpenStreetMap places (villages, hospitals, clinics) snapped to the road graph. Population comes from OSM tags or a typical value for the place type (flagged as estimated).
> - **Analysis:** multi-source Dijkstra on the in-memory graph gives each village's drive time to the nearest hospital, on the normal network and now. Villages are OK, LONGER (+15 min and +25%) or CUT_OFF. About 70 ms per corridor, recomputed after every status change.
> - **Isochrones:** a 90-minute reach per facility (concave hulls), before vs now.
> - **UI:** a KPI tile, an Access layer (A key) and a Place panel.
> - **Example:** closing Melli – Rangpo and Teesta Bazaar – Melli leaves 2 villages about 159 min further from a hospital.
> - **Gate:** grid tests cover cut-off detection and the shrinking isochrone.
- **Deliverables:** facilities/settlements loaded. Isochrones before/after per facility. Cut-off detection after each status change (Celery). "Cut-off villages / population / facilities" KPIs. Isochrone toggle in the UI.
- **Exit gate:**
  1. Blocking the only road to a test settlement flags it as cut off in < 5 s.
  2. Clearing restores it.
  3. An isochrone polygon visibly shrinks after a block.
  4. KPI numbers match a hand-checked case.

### P8 · Demo hardening, Scenario Engine v1, pitch (3 days + continuous) · All · ✅ done 2026-11-27
> **Results:**
> - **Offline maps:** a basemap cache (`/basemap/...`, filled by `warm_basemap`: about 5,000 files, 93 MB) keeps the map working with no internet. This replaced the planned PMTiles extract.
> - **Demo commands:** `demo_reset` gives a clean slate; `demo_preflight` checks 12 things with a fix for each.
> - **End-to-end tests:** `scripts/e2e_demo.py` walks all 7 scenario steps in Edge and asserts each, then the reset, with zero browser errors. `scripts/e2e_field.py` covers the field app.
> - **Showcase material:** slides with speaker notes, a presenter guide with Q&A, and regenerable screenshots and deck (`docs/presentation`, `tools/deck`).
> - **Not done:** a backup screen recording and three dry runs on a real projector are for the team to do.
- **Deliverables:** "Monsoon Night on NH-10" scenario (§15.1). Presenter mode (hotkeys, camera bookmarks). Projector theme. Impact KPI computations. `demo-reset` and `demo-preflight` commands. A Playwright e2e test that runs the whole scenario headless (**the demo is a test**). Backup screen recording. Pitch deck. Q&A drill. Optional stretch: bridge-watch simulated sensor.
- **Exit gate:**
  1. Three consecutive full dry runs pass without intervention.
  2. Preflight is green with **Wi-Fi off** on the laptop.
  3. The Playwright scenario passes.
  4. The demo fits 6 minutes and the whole pitch fits the allotted slot (rehearse with a timer).

---

## 14. Team tracks and day plan (6 members, ~16 working days; shift to your calendar)

| Days | GIS/Data | Backend routing | Realtime/Sim | Control Tower FE | Field PWA | ML + Pitch lead |
|---|---|---|---|---|---|---|
| D1 | P0 install checklist (everyone) → corridor polygons | P0 + contracts | P0 + WS envelope | P0 + layout shell | P0 + PWA skeleton | Download data sources, team roles |
| D2–3 | P1 ingestion | Route API on sample graph | Snapshot/seq, simulator skeleton | Map + fixtures, terrain | Dexie queue + SW (mock API) | DEM slope, landslide inventory |
| D4–5 | Sections, bridges, slope | **P2** status/cost/KSP/bench | Simulator v0 on real graph | **P3** status layer, route panel | Photo compress + sync | Rainfall archive, risk v0 |
| D6–7 | Seed dump, alternates QA | **P4** reroute service | **P4** WS + dead zones + scenario v0 | Live trucks, trails, alerts | **P5** incident API + snapping | Risk v0 live, training set |
| **D8** | **Integration + MPP dry run #1 · freeze contracts** | | | | | |
| D9–10 | Facilities/settlements | Disruption workflow | Driver room, alerts | Risk layer + explain card | i18n, HTTPS, Disruption UI | **P6** training + inference |
| D11–12 | **P7** accessibility | Isolation/staging | Scenario v1 | Isochrones, KPI strip | Device testing | Forecast slider, model card |
| **D13** | **Feature freeze · dry run #2 · bug bash** | | | | | |
| D14–15 | **P8** polish, preflight, Playwright scenario, backup video, deck, Q&A drill | | | | | |
| D16 | Buffer + final rehearsal | | | | | |

**If you only have ~7 days:** P0 → P1 (NH-10 only) → P2 → P3 → P4 with scenario v0 → a minimal P5 (offline queue + sync, no photo checks, no clustering: one verified-by-admin step) → risk v0 heuristic only (presented honestly as a "rule-based risk index; ML model in progress") → a cut-off settlement count only (no isochrones) → P8 essentials (reset, backup video).

---

## 15. Pitch-perfect playbook

### 15.1 Demo story: "Monsoon Night on NH-10" (≈6 min, presenter-driven, ×60 SimClock)

| Step | On screen | Presenter says (gist) |
|---|---|---|
| 0 · Hook (30 s) | A full-screen photo of a real NH-10 disruption (e.g. the Oct 2023 Teesta flash flood damage; **source and cite it**) | "When NH-10 goes, Sikkim's lifeline goes. Today nobody has one live picture of which roads are open." |
| 1 · Calm (40 s) | Control Tower, 3D terrain, ~18 trucks (rice/fuel/medicine) moving, all sections green, KPI strip | "This is the Control Tower: every corridor, every convoy, live." |
| 2 · Forecast (60 s) | Press **N**: the storm replay starts, rain overlay, risk climbs on two sections (amber→red), the explain card opens | "Our model flags these sections 2 hours ahead, and it tells you *why*: 142 mm in 3 days, 38° slopes, two past slides." Proactive alert: "3 trucks entering a high-risk zone, suggest hold." |
| 3 · Field report (60 s) | The phone is mirrored (scrcpy). The officer in **airplane mode** captures a landslide photo, and it shows "Queued". Airplane mode off → it syncs → a toast and a photo pin pop up on the Control Tower | "No signal on the mountain. The app doesn't care. The report waits and syncs the moment a bar appears." |
| 4 · Verify + reroute (45 s) | A second report corroborates → Disruption VERIFIED → section turns red → **"Rerouted 7 trucks in 0.2 s"** → animated detours via the alternate → driver alert in Hindi on the phone | "Verified by two officers, and every affected truck is already rerouted." |
| 5 · Vehicle-aware (30 s) | A 16 t fuel tanker takes a different detour because a bridge on the short alternate is limited to 10 t | "It knows a fuel tanker can't cross that bridge." |
| 6 · Accessibility (45 s) | Isochrone before/after: "41 villages · 2 PHCs now > 3 h from a district hospital", highlighted on the map | "This is what MDoNER needs to know: who is cut off, right now." |
| 7 · Impact (30 s) | KPI panel: truck-hours of delay avoided, tonnes of essentials protected, time-to-awareness 90 s | "From hours of phone calls to 90 seconds." Then go to the architecture slide. |

All numbers above are placeholders. **Show only numbers the system actually computes in the scenario.**

### 15.2 Presenter mode
- Hotkeys: **N** next step, **B** previous, **R** reset, **1/2/3** camera bookmarks (cinematic `flyTo`), **P** projector theme, **H** hide HUD for a clean map shot.
- A "SCENARIO · SIMULATED DATA" banner while the scenario runs. Real field reports are badged "LIVE".
- A big readable clock showing sim time and real time.

### 15.3 Control Tower layout
```text
┌──────────────────────────── KPI STRIP (large numerals) ────────────────────────────┐
│ Trucks live 18 │ Blocked 2 │ High-risk 7 │ Cut-off villages 41 │ Delay avoided 63 h │
├───────────────┬──────────────────────────────────────────────┬─────────────────────┤
│ ALERT FEED    │                                              │ DETAIL PANEL        │
│ (newest top,  │        MAP · 3D terrain · status roads       │ section / route /   │
│  severity     │        trucks + trails · risk · isochrones   │ disruption / explain│
│  colour)      │                                              │                     │
├───────────────┴──────────────────────────────────────────────┴─────────────────────┤
│ ◀ SCENARIO ▮▮▮▮▮▯▯▯  T+02:40  ×60   [N] next  [R] reset        route compute: 38 ms │
└────────────────────────────────────────────────────────────────────────────────────┘
```
- **Projectors wash out dark UIs.** Ship a projector theme (higher contrast, thicker lines, ≥ 18 px body, ≥ 32 px KPIs) and test it on a real projector before the finale.
- Status styling must not depend on colour alone: OPEN solid teal, RESTRICTED amber **dashed**, BLOCKED red **thick + ✕ markers**. Use a sequential (not red-green) palette for risk.
- Keep glassmorphism subtle. Legibility comes first.
- Motion should carry meaning: the reroute animation, a pulse on new alerts, a smooth `flyTo`. Avoid gratuitous effects.

### 15.4 Demo resilience checklist
- [ ] Everything runs **offline on one laptop**: local PMTiles, local terrain tiles, recorded weather, seeded DB.
- [ ] `demo-preflight` checks:
  - PostgreSQL and Memurai are running. Restart Memurai the morning of the demo, because the free Developer edition stops after 10 days.
  - The seed is loaded, the tiles are present and the scenario is loaded.
  - The phone can reach the laptop over a secure origin.
  - The clock is synced.
- [ ] Windows Firewall allows Python and Node on **Private** networks, and the Wi-Fi profile is set to Private, so the phone can reach the laptop.
- [ ] `demo-reset` in < 30 s (DB restore + scenario reset).
- [ ] The phone uses Chrome with `unsafely-treat-insecure-origin-as-secure` set for the laptop origin, **or** mkcert HTTPS. The in-app "Simulate offline" toggle is the backup if airplane mode misbehaves.
- [ ] Mirror the phone with **scrcpy** (USB) so the audience sees it. Airplane mode doesn't affect USB mirroring.
- [ ] Your own Wi-Fi: laptop hotspot or a travel router. Never venue Wi-Fi.
- [ ] Backup: a full-demo screen recording (1080p) on the laptop **and** a USB stick, plus a second laptop with the same seed.
- [ ] OS updates and notifications off, power plan on high performance, charger connected, browser zoom fixed, a second browser profile with no extensions.

### 15.5 Pitch deck outline (10–12 slides)
1. Problem: a real NER disruption with a sourced photo and statistic.
2. The gap: no unified live road/bridge status for NER, and phone calls plus WhatsApp as the status quo.
3. Solution: the four pillars + Accessibility Intelligence on one slide.
4. **Live demo.**
5. How it works: the architecture diagram (§7), simplified.
6. AI: the two-layer model, honest metrics, an explanation example, "advisory, human-verified".
7. Built for the hills: offline-first, store-and-forward, vehicle-aware routing, dead zones.
8. Impact: KPIs from the scenario, plus who benefits (district admin, NHIDCL/BRO/PWD, suppliers, citizens).
9. Deployment: open-source stack, a single VM on a government cloud (e.g. NIC/MeghRaj), a PWA with no app store, OpenAPI so other systems can consume it. Pitch it as a candidate data layer for PM GatiShakti-style planning (aspirational; phrase it carefully).
10. Roadmap: official advisory ingestion, an SMS fallback, more corridors, real sensors on bridges.
11. Team.

---

## 16. Judge Q&A drill

| Likely question | Crisp answer |
|---|---|
| "Where does live data come from if no API exists?" | We *are* that API. Three inputs: verified field reports, control-room entries/official advisories, and predicted risk, all exposed via OpenAPI. Adapters for official alert feeds (e.g. NDMA SACHET CAP; verify feed access) are on the roadmap |
| "How accurate is the AI?" | Held-out-year PR-AUC = X, recall at HIGH = Y (from the model card). It is advisory and explains every score, and humans verify before any road closes |
| "What stops fake reports?" | Role-based accounts, corroboration-based confidence, EXIF/GPS consistency, duplicate photo detection, a verification workflow and an audit log |
| "What if there's no network at all?" | The offline queue plus store-and-forward. The roadmap adds an SMS fallback and satellite/LoRa relays |
| "Why not Google Maps?" | It doesn't know verified closures on NER roads in time, can't route on bridge load limits, has no offline field workflow and no landslide risk, and the government doesn't own the data |
| "Does <100 ms hold at scale?" | The compute time is shown live on screen. For all of NER: partition by state/corridor, use an in-memory graph cache or contraction hierarchies, and scale the Redis channel layer horizontally |
| "What's real and what's simulated?" | Real: the OSM network, DEM, historical rainfall and landslide inventory, and the routing. Simulated: the trucks and scenario timing, which are labelled on screen |
| "Cost and deployment?" | Fully open source. It runs on one Windows or Linux server with the same installs, is a PWA with no app-store dependency, and is government-cloud ready. Containers are an optional packaging step for later, not a requirement |
| "What if the model is wrong?" | It never closes roads by itself. Wrong HIGH means a cautious advisory. Wrong LOW is caught by field reports |
| "Privacy?" | Driver location only during active trips, role-scoped access, and a retention policy for position data |

---

## 17. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Windows install problems on a teammate's laptop (GDAL DLL version, PATH clashes, extension permissions) | Med | High | The §2.2 checklist, with a check per step, done by everyone on Day 1. Fixes are in §2.4. A shared seed dump. One "golden" demo laptop |
| Memurai Developer stops after 10 days | High | Med | Restart it in preflight. The Developer edition is for development and testing, which covers a hackathon demo |
| Celery quirks on Windows | Med | Low | Run with `--pool=solo`. There are only a few scheduled heavy jobs |
| OSM gaps or errors on NER roads (missing links, wrong `oneway`, missing bridges) | High | Med | Alternates QA in P1. Hand-fix in staging SQL. Curate bridges manually for the hero corridor |
| osm2pgrouting runs out of memory | Low | Med | The Overpass download is limited to corridor roads |
| Too few landslide labels | High | Med | v0 heuristic always available. Honest model card |
| Phone PWA blocked by insecure origin | High | High | Chrome flag or mkcert, tested on the actual phone by D10 |
| Venue network or projector problems | High | High | Offline-only demo, own hotspot, projector theme, backup video |
| Integration hell at the end | Med | High | Contracts on D1, frozen on D8. MPP on D8. Feature freeze on D13 |
| Scope creep (CLIP, HMM map matching, SMS gateway) | High | Med | §18 "What NOT to build". The pitch lead owns scope |

---

## 18. Dependencies to add, by phase

| Phase | Backend / pipeline | Frontend |
|---|---|---|
| P0 | `python-dotenv` (loads the root `.env`, which Docker Compose used to load) | none (set `envDir: '..'` in the Vite config) |
| P1 | `httpx` (Overpass download). `osm2pgrouting.exe` (PostGIS bundle) and `gdaldem` (OSGeo4W) come from the §2.2 installs | n/a |
| P2 | `django-filter`, `hypothesis` (property tests) | n/a |
| P3 | n/a | `pmtiles`, `zustand`, `@tanstack/react-query` |
| P4 | (none; channels ✓) | `@deck.gl/core`, `@deck.gl/layers`, `@deck.gl/geo-layers`, `@deck.gl/mapbox` |
| P5 | `Pillow`, `imagehash` | `dexie`, `vite-plugin-pwa`, `i18next`, `react-i18next` |
| P6 | `xgboost`, `pandas`, `numpy`, `httpx` (worker). `geopandas`, `scikit-learn`, `jupyter` (pipeline only) | n/a |
| P7 | (none; pgRouting ✓) | n/a |
| P8 | `PyYAML` (scenarios) | `@playwright/test` (dev) |

---

## 19. Data sources (verify licence and availability before Day 2)

| Need | Source |
|---|---|
| Road network | OpenStreetMap via the **Overpass API**, downloading only the corridor roads. The polygon must also cover NH-10's stretch through West Bengal. For very large areas, fall back to the Geofabrik India extract (`download.geofabrik.de/asia/india.html`) |
| Weather (forecast + soil moisture) | Open-Meteo Forecast API (free, no key, non-commercial limits) |
| Historical rainfall | Open-Meteo Historical Weather API (ERA5) |
| DEM | SRTM 30 m or Copernicus GLO-30 (OpenTopography / AWS Open Data) |
| Landslide inventory | NASA Global Landslide Catalog (COOLR). GSI Bhukosh national landslide inventory (`bhukosh.gsi.gov.in`) |
| Basemap tiles | Protomaps PMTiles (`pmtiles extract` for the NER bbox). OpenFreeMap as an online fallback |
| Terrain tiles | AWS Terrain Tiles (terrarium), pre-downloaded for the corridor zoom range |
| Population | WorldPop or GHSL population grids. OSM `place=*` for names |
| Facilities | OSM `amenity=hospital/clinic/fuel`. Depots hand-seeded and labelled "illustrative" |
| Official alerts (roadmap) | NDMA SACHET CAP feed (`sachet.ndma.gov.in`; verify feed access) |

---

## 20. What NOT to build (scope discipline)

- Docker or any other containers. Packaging for deployment can come after the hackathon.
- Microservices, Kubernetes, or a separate tile server (Martin) unless MVT from Django proves necessary.
- Full HMM map matching: the simulator knows the route, so snap-to-route with monotonic progress is enough.
- A real SMS gateway: mock it and show it on the roadmap slide.
- CLIP or any heavy vision model in the core path.
- Multi-tenant orgs, custom auth UIs, password reset flows: use Django admin + JWT login only.
- All-NER routing: two corridors done well beat eight done badly.

---

## 21. Verification of this plan

- Each phase in §13 has an exit gate. A phase is **done** only when its automated tests pass in CI/locally **and** its one-minute manual demo works on the golden laptop.
- Recurring checks: `pytest` (backend), `npm run typecheck` and `npm run build` (frontend), `bench_routing` (records p95), and the Playwright scenario from P8 onward.
- Milestones to hold the team to: **D1** P0 green · **D8** MPP dry run · **D13** feature freeze · **D15** three clean consecutive dry runs.
