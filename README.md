# NER Logistics Control Tower (SIH26002)

AI-based smart logistics and accessibility intelligence platform for India's North Eastern Region:
live road status, dynamic rerouting (in-memory corridor graphs, p95 under 30 ms), a trained landslide-risk model with explanations, an offline-first field app in English and Hindi, and an accessibility view of who is cut off from a hospital.

Pilot corridors: **NH-10 Sevoke–Gangtok** (hero corridor for the demo) and **NH-27/NH-6 Guwahati–Silchar**.
The full architecture review and phased build plan is in [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md).

## Stack

Everything runs directly on Windows. **No Docker.**

| Layer | Tech |
|---|---|
| API | Django 5.2 LTS, DRF, djangorestframework-gis, drf-spectacular, SimpleJWT |
| Realtime | Django Channels + Memurai (Redis-compatible), served by Uvicorn (ASGI) |
| Jobs | Celery + Celery Beat (Memurai as the broker) |
| Spatial DB | PostgreSQL 17 + PostGIS 3.7 + pgRouting 4.0 (PostGIS Windows bundle) |
| GeoDjango libraries | GDAL 3.13 / GEOS 3.15 / PROJ from OSGeo4W |
| Frontend | React 19 + Vite + Tailwind 4 + MapLibre GL |
| Data pipeline | osm2pgrouting (PostGIS bundle), gdaldem (OSGeo4W), Overpass API |

## One-time setup (Windows, about an hour)

Do the steps in order. After each install you can double-click **`scripts\check-setup.cmd`**: it lists what is
in place and how to fix what isn't.

1. **PostgreSQL 17.** Download the Windows installer from
   [enterprisedb.com/downloads/postgres-postgresql-downloads](https://www.enterprisedb.com/downloads/postgres-postgresql-downloads).
   Keep port **5432**, choose a password for the `postgres` superuser and write it down, and leave **pgAdmin** and
   **Stack Builder** ticked.
2. **PostGIS bundle** (includes pgRouting and osm2pgrouting). When Stack Builder opens at the end of step 1, pick
   your PostgreSQL 17 server, then **Spatial Extensions → PostGIS Bundle**, and accept the defaults.
   With the **PostGIS 3.7.0** bundle, also double-click `tools\windows\postgis-fix\install.cmd`: that bundle ships a
   `libcurl.dll` that needs three DLLs it doesn't include, so PostGIS won't load without them (details in that folder).
3. **Project database.** Put the `postgres` password from step 1 in `.env` as `POSTGRES_SUPERUSER_PASSWORD`
   (or leave it empty to be asked), then double-click `scripts\create-database.cmd`. It creates the `ner` role and
   the `ner_logistics` database from `.env` and enables PostGIS and pgRouting. It's safe to run again.
   (On dev laptops the `ner` role is a superuser, because the test run creates its own database with PostGIS.)
4. **OSGeo4W** (GDAL, GEOS and PROJ for GeoDjango). Download `osgeo4w-setup.exe` from
   [trac.osgeo.org/osgeo4w](https://trac.osgeo.org/osgeo4w/), choose **Express Install**, tick **GDAL**, and keep
   the default folder `C:\OSGeo4W`.
5. **Nothing to configure for GeoDjango.** Django finds GDAL and GEOS in `C:\OSGeo4W` by itself. If you installed
   OSGeo4W somewhere else, set `OSGEO4W_ROOT` in `.env`.
6. **Memurai Developer** (Redis for Windows). Download it from [memurai.com/get-memurai](https://www.memurai.com/get-memurai)
   and install with defaults. It runs as a Windows service on port 6379. The free Developer edition stops every
   10 days; restart the **Memurai** service in the Services app when that happens.
7. **Python 3.12 environment** (skip on a PC that already has `backend\.venv`):
   ```powershell
   pymanager install 3.12
   cd backend
   python3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```
   Without the Python install manager, install Python 3.12 from python.org and use `py -3.12 -m venv .venv`.
8. **Frontend packages:** in the `frontend` folder run `npm.cmd install` (Node 22).
9. **First run**, from the `backend` folder:
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py createsuperuser
   ```

Teammates on a Mac or Linux install the same pieces from Homebrew or apt (`postgresql`, `postgis`, `pgrouting`,
`gdal`, `redis`). Every project command after that is the same.

## Every day

PostgreSQL and Memurai start with Windows. For everything else, double-click **`scripts\start-dev.cmd`**. It opens
Windows Terminal with one tab each for **backend** (Uvicorn), **worker** and **beat** (Celery) and **frontend** (Vite).
Close the tabs to stop.

- Control tower: http://localhost:5173
- API docs (OpenAPI/Swagger): http://localhost:8000/api/docs/
- Health: http://localhost:8000/api/health/
- Admin: http://localhost:8000/admin/

## Phase 0 checks

Run these from the `backend` folder, with `scripts\start-dev.cmd` running (the Celery check needs the worker tab).

```powershell
# GDAL/GEOS, PostGIS + pgRouting, Memurai, Celery worker round-trip, channel layer round-trip
.\.venv\Scripts\python.exe manage.py check_stack

# Migrations are in sync with models
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run

# Test suite (health, geography distance, pgr_dijkstra closure, WebSocket echo, Celery task)
.\.venv\Scripts\python.exe -m pytest
```

`scripts\check-setup.cmd` also confirms that `osm2pgrouting.exe` (needed in Phase 1) is installed.

## Road network (Phase 1)

Each pilot corridor is described in `pipeline/corridors/<slug>.json`:
- the national highways it follows, and the buffer around them that sets the download area;
- the road classes to import;
- landmark towns along each highway, which define the named sections such as "Melli – Rangpo";
- the gate checks: origin and destination, an approximate reference distance, and closures that must still leave
  a detour.

From the `backend` folder:

```powershell
# Fastest: load the prebuilt networks from data\seed\network.dump (seconds, no internet)
.\.venv\Scripts\python.exe manage.py restore_network

# Or build from scratch: OSM via Overpass + Copernicus DEM (first run downloads ~10 min; reruns reuse data\ offline)
.\.venv\Scripts\python.exe manage.py build_network --all

# Phase 1 gate: connectivity, sections, main route vs reference distance, closure detours
.\.venv\Scripts\python.exe manage.py check_network

# Save the built networks for teammates and the demo laptop
.\.venv\Scripts\python.exe manage.py dump_network
```

`data\` is git-ignored, so share `data\seed\network.dump` some other way (shared drive, or a release attachment).
Add `--refresh` to `build_network` to re-download newer OSM data.

Data: road network © OpenStreetMap contributors (ODbL). Elevation: Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and
© Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.

## Running the demo (MVP: "Monsoon Night on NH-10")

1. One-time setup:
   - `.\.venv\Scripts\python.exe manage.py seed_demo` creates the control-room user from `DEMO_CONTROL_USER` /
     `DEMO_CONTROL_PASSWORD` in `.env`, plus the field users (see Field app below).
   - `.\.venv\Scripts\python.exe manage.py compute_risk` scores today's risk from live rainfall.
2. Double-click `scripts\start-dev.cmd`. It opens tabs for the backend, worker, beat, **simulator** and frontend.
3. Open http://localhost:5173, choose **Control-room sign in** (top right), then **Start** in the bottom bar.
4. Step through with **N**. **R** resets everything the scenario created.

| Step | What happens |
|---|---|
| 1 | 16 simulated convoys run on NH-10 and every section is open |
| 2 | The IMD heavy-rain warning comes in and the gorge sections go HIGH risk, with reasons |
| 3 | A field officer reports a landslide near Melli. One unverified report doesn't close the road; the control room is alerted |
| 4 | A second officer confirms it: verified, Melli – Rangpo closes, and affected trucks reroute in about 1 s. Trucks already on that stretch back out the way they came |
| 5 | A Bailey bridge on the detour is limited to 10 t, so heavy trucks reroute or hold while light trucks continue |
| 6 | One lane is cleared: held trucks resume, and trucks on detours switch back to the faster road |
| 7 | The road fully reopens and the disruption is closed |

`manage.py demo_reset` puts everything back to a clean start (all roads open, no incidents, baseline traffic).
The full presenter guide, with a click-by-click script and likely questions, is
[docs/presentation/PRESENTING.md](docs/presentation/PRESENTING.md). The slides are
[docs/presentation/NER-Control-Tower.pptx](docs/presentation/NER-Control-Tower.pptx).

## Field app (Phase 5)

http://localhost:5173/field is an installable, offline-first web app for field officers and drivers:
- **Report:** type, photo and location (GPS, or tap the map). It works with no signal: reports wait on the device
  (IndexedDB) and sync exactly once when the network returns.
- **My reports:** each report's journey: queued, sent, awaiting verification, verified, cleared.
- **Driver:** pick a truck and get its reroute and hold alerts live, in English or Hindi.

`manage.py seed_demo` creates the users:
- `officer1` and `officer2` (field officers) and `driver1`;
- their password is `DEMO_FIELD_PASSWORD` from `.env`, or the control-room password if that isn't set.

One report never closes a road. Two independent officers verify a disruption automatically; otherwise the control
room verifies, clears or dismisses it in the Control Tower's **Incident** panel.

**On a phone:**
1. Run `npm.cmd run dev:lan` in `frontend` (instead of `npm run dev`) and allow Node through Windows Firewall on
   Private networks.
2. Open `http://<laptop-IP>:5173/field` in Chrome on the same Wi-Fi.
3. Browsers only allow offline apps, GPS and Background Sync on secure origins. Over plain http, add the address
   to `chrome://flags/#unsafely-treat-insecure-origin-as-secure` and relaunch Chrome. Alternatively, connect the
   phone by USB and run `adb reverse tcp:5173 tcp:5173`, so the phone can use `http://localhost:5173/field`.

`scripts\e2e_field.py` runs the whole Phase 5 gate in Edge:
- an offline report, a restart with no network, sync exactly once, and no duplicate on re-sync;
- the two-report rule, the Control Tower panel, and the Hindi driver alert.
**Presenter keys:**

| Key | Action |
|---|---|
| **N** | Next step |
| **R** | Reset |
| **1 / 2 / 3** | Camera bookmarks |
| **T** | 3D terrain |
| **K** | Risk layer |
| **P** | Projector theme (higher contrast) |
| **H** | Hide panels |
| **Esc** | Clear the selection |

You can also click a section to see its status, risk factors and control-room buttons; click a truck to see its ETA, reroutes and delay avoided; and use the route planner tab for any two towns and vehicle weight.

Trucks, scenario rainfall and incidents are **simulated** and labelled so on screen. The road network, terrain,
routing and live rainfall (Open-Meteo) are real.

## Risk model (Phase 6)

The risk layer uses a trained model, shipped only because it beat the hand-set v0 formula on held-out years. The trained
model is committed in `pipeline/models/`, so nothing needs downloading. To retrain:

```powershell
.\.venv\Scripts\python.exe manage.py load_landslides   # NASA Global Landslide Catalog, North-East India
.\.venv\Scripts\python.exe manage.py train_risk        # ERA5 rainfall per section (cached), LightGBM, model card
```

The results, method and limits are in [docs/model_card_risk_v1.md](docs/model_card_risk_v1.md). On 2015–2017, flagging
the top 3% of section-days catches 24% of landslide days, against 6% for v0. The score is advisory and never changes
road status.

## Accessibility (Phase 7)

`manage.py load_places` loads villages, hospitals and clinics near each corridor from OpenStreetMap (also in the network
seed). After every road status change the Control Tower shows:
- how many villages are **cut off** from any hospital;
- how many face a **much longer trip**.

Press **A** for the villages layer, and click a hospital to see its 90-minute reach before and after a closure.

API: `GET /api/accessibility/?corridor=nh10` and `GET /api/accessibility/isochrone/<place_id>/?minutes=90`.

## Before a demo (Phase 8)

```powershell
.\.venv\Scripts\python.exe manage.py warm_basemap      # once, online: the map works without internet (about 90 MB)
.\.venv\Scripts\python.exe manage.py demo_reset        # every road open, no incidents, baseline traffic
.\.venv\Scripts\python.exe manage.py demo_preflight    # every service, data, model, users, clean state, maps
```

From the project root, two scripts drive Microsoft Edge through Playwright (`pip install -r backend\requirements-dev.txt`; no browser download needed):
- `scripts\e2e_demo.py` runs the whole Monsoon Night scenario and checks each step;
- `scripts\e2e_field.py` runs the field-app gate.

`scripts\demo_screenshots.py` and `tools\deck` regenerate the screenshots and slides.
## Windows troubleshooting

| Problem | Fix |
|---|---|
| "Could not find the GDAL library" | Install OSGeo4W (step 4). If it lives outside `C:\OSGeo4W`, set `OSGEO4W_ROOT` in `.env`, or set `GDAL_LIBRARY_PATH` / `GEOS_LIBRARY_PATH` to the full DLL paths |
| `could not load library ".../postgis-3.dll": The specified module could not be found` | Run `tools\windows\postgis-fix\install.cmd`, then `scripts\create-database.cmd` again |
| OSGeo4W setup fails with "Can't open ... .tmp for writing" | Its package folder path is too long for Windows (260 characters). Choose a short local package folder such as `C:\OSGeo4W\packages` |
| "permission denied to create extension" in `migrate` or `pytest` | Run `scripts\create-database.cmd` again; it makes the dev `ner` role a superuser |
| Redis/channel checks fail | Start or restart the **Memurai** service (Services app) |
| Everything realtime is slow (seconds per action) | Use `127.0.0.1`, not `localhost`, in `REDIS_URL`. On Windows, `localhost` tries IPv6 first and Memurai listens on IPv4 only, which costs about 2 s per connection |
| Celery check times out | The **worker** tab must be running. It uses `--pool=solo`, because Celery doesn't officially support Windows |
| Windows blocks `.ps1` scripts | Use the `.cmd` files; they bypass the execution policy for that one run only |
| Phone can't reach the laptop | Allow Python and Node on **Private** networks when Windows Firewall asks, and set the Wi-Fi profile to Private |

## Layout

```
backend/
  config/            settings (base/dev/test), asgi, celery, ws routing
  apps/core/         health endpoint, echo consumer, ping task, check_stack command
  apps/accounts/     custom User with roles (control-room admin, field officer, driver)
  apps/gis_network/  road network + routing (Phase 1–2)
  apps/telemetry/    trips, fleet simulator, live rerouting (Phase 4)
  apps/incidents/    offline-synced field reports (Phase 5)
  apps/risk_engine/  weather ingestion, risk v0 heuristic and the trained v1 model (Phase 6)
  apps/accessibility/ villages, hospitals, who is cut off, isochrones (Phase 7)
frontend/            control tower UI (and the /field PWA from Phase 5)
pipeline/            corridor polygons, Overpass queries, DEM slope, training notebook
scripts/             double-click helpers: check-setup, create-database, start-dev
tools/windows/       Windows-only fixes (PostGIS 3.7.0 bundle DLLs)
docs/                master plan and API/WebSocket contracts
data/                raw downloads (git-ignored)
```
