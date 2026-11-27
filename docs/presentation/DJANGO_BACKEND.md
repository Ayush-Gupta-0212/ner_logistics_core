# Explaining the Django backend

This is for the second half of the presentation, after the website demo. It covers:
- how the backend is organised;
- what happens inside Django when someone clicks a button;
- every Django feature the project uses, with the file to open for each;
- a 10-minute code tour, and the questions a professor is likely to ask.

Slides 11–17 of the deck go with this part: slide 13 is the request walkthrough (section 6), slide 14 the models (section 5) and slide 15 the live updates (section 9). All paths are relative to `backend/`. Open the project in VS Code before you start, so each file is one click away.

---

## 1. The backend in one minute (say this first)

> "The backend is a **Django 5.2** project with **seven apps**, each responsible for one part of the problem.
> - It exposes a **REST API** with **Django REST Framework**. The API is documented automatically at `/api/docs`.
> - It pushes **live updates over WebSockets** with **Django Channels**.
> - The database is **PostgreSQL with PostGIS**, so models can store points and road lines (**GeoDjango**).
> - Hourly jobs run in **Celery**, and the truck simulator runs as its own Django **management command**.
> - Business rules live in **service functions**, not in the views. For example, every road-status change goes through one function, whether it comes from the API, the admin, a field report or the demo scenario.
> - There are **48 automated tests**."

---

## 2. The big picture

```mermaid
flowchart LR
  B[Browser: React Control Tower<br/>and /field app] -- "REST (JSON) /api/..." --> U
  B <-- "WebSocket /ws/..." --> U
  subgraph U[Uvicorn: Django as an ASGI app]
    V[DRF views] --> S[Service functions]
    C[Channels consumers]
  end
  S --> DB[(PostgreSQL + PostGIS + pgRouting)]
  S -- "publish after commit" --> R[(Redis)]
  R --> C
  W[Celery worker + beat<br/>hourly weather and risk] --> DB
  W <--> R
  SIM[Simulator<br/>manage.py run_simulator] --> DB
  SIM <--> R
```

**Four processes run Django code**, all started by `scripts\start-dev.cmd`:

| Process | Command | Job |
|---|---|---|
| Web server | `uvicorn config.asgi:application` | Serves the REST API, the admin and the WebSockets |
| Celery worker | `celery -A config worker --pool=solo` | Runs background tasks |
| Celery beat | `celery -A config beat` | Schedules the hourly risk refresh |
| Simulator | `python manage.py run_simulator` | Moves the simulated trucks every second and reroutes them |

**Redis** is used three ways, each with its own database number (see `config/settings/base.py`):
- `/0`: the Channels layer, the message bus for WebSockets;
- `/1`: the Celery broker and results;
- `/2`: the Django cache, also used to share live fleet state between the simulator and the API.

---

## 3. Project layout

```
backend/
  manage.py                     defaults to config.settings.dev
  pytest.ini                    tests use config.settings.test
  config/
    settings/base.py            all real settings
    settings/dev.py             DEBUG = True
    settings/test.py            in-memory channel layer, eager Celery, fast password hashing
    urls.py                     root URL map (includes each app's urls.py)
    asgi.py                     HTTP -> Django, WebSocket -> Channels; warms the routing graphs
    routing.py                  WebSocket URL map
    celery.py                   the Celery app (reads CELERY_* settings)
  apps/
    core/            health check, realtime events, WebSocket consumers, map cache, demo commands
    accounts/        custom User model with roles, permission class, demo users
    gis_network/     corridors, sections, roads, bridges, road status, routing
    telemetry/       trips, the truck simulator, the scenario engine
    incidents/       field reports, disruptions, verification
    risk_engine/     weather, risk scoring (heuristic + trained model), landslide history
    accessibility/   villages, hospitals, who is cut off
  tests/                        48 pytest tests
```

**Why seven apps?** Each Django app owns its models, URLs, admin and commands, so the boundaries are clear. For example, `incidents` doesn't change road status itself; it calls `gis_network`'s service. This is Django's "apps are reusable units" idea applied inside one project.

---

## 4. Settings (`config/settings/base.py`)

What to point at:

| Setting | What it does here |
|---|---|
| `INSTALLED_APPS` | Django contrib apps, including **`django.contrib.gis`** (GeoDjango) and `django.contrib.postgres`; third-party **`rest_framework`**, `rest_framework_gis`, **`drf_spectacular`** (OpenAPI docs), `corsheaders` and **`channels`**; then our 7 apps |
| `DATABASES` | Engine **`django.contrib.gis.db.backends.postgis`**. `CONN_MAX_AGE = 300` keeps connections open between requests, because opening one costs about 200 ms on Windows |
| `AUTH_USER_MODEL = "accounts.User"` | Our own User model, so we can add a `role` field |
| `CHANNEL_LAYERS` | Redis channel layer for WebSockets. The socket timeout is raised to 30 s; that fixed a real bug where idle WebSockets dropped |
| `CACHES` | Redis cache |
| `CELERY_*` + `CELERY_BEAT_SCHEDULE` | Broker and results in Redis; `risk_engine.refresh` runs every 3600 s |
| `REST_FRAMEWORK` | Authentication: **JWT** (for the apps) plus session (for the admin). The default permission is `IsAuthenticated`, so endpoints are private unless they say otherwise |
| `SIMPLE_JWT` | Access token 30 min, refresh token 30 days (field phones may be offline for days) |
| `TIME_ZONE = "Asia/Kolkata"`, `USE_TZ = True` | Times are stored in UTC and shown in IST |
| `MEDIA_ROOT` | Uploaded field-report photos |
| Top of the file | Reads `.env` with python-dotenv, and finds the GDAL/GEOS libraries GeoDjango needs on Windows |

**Settings are split** into `base.py`, `dev.py` and `test.py`:
- `dev.py` only turns DEBUG on.
- `test.py` replaces Redis with an in-memory channel layer, runs Celery tasks immediately (`CELERY_TASK_ALWAYS_EAGER`), and uses a fast password hasher.

Secrets such as the DB password and `SECRET_KEY` come from environment variables, never from code.

---

## 5. Models and the database (ORM + GeoDjango)

```mermaid
erDiagram
  Corridor ||--o{ CorridorSection : has
  Corridor ||--o{ RoadEdge : has
  Corridor ||--o{ RoadVertex : has
  Corridor ||--o{ Bridge : has
  CorridorSection ||--o{ RoadEdge : groups
  Bridge ||--o{ RoadEdge : "is on"
  CorridorSection ||--o{ StatusEvent : "log of"
  CorridorSection ||--o| SectionStatus : "current"
  CorridorSection ||--o{ Disruption : has
  Disruption ||--o{ IncidentReport : groups
  User ||--o{ IncidentReport : reports
  Corridor ||--o{ Trip : has
  CorridorSection ||--o{ WeatherSample : has
  CorridorSection ||--o{ SectionRisk : has
  Corridor ||--o{ Place : has
```

| App | Models | Notes |
|---|---|---|
| `accounts` | `User` | `AbstractUser` plus `role` (`TextChoices`: control-room admin, field officer, driver) |
| `gis_network` | `Corridor`, `CorridorSection`, `Bridge`, `RoadVertex`, `RoadEdge`, `StatusEvent`, `SectionStatus` | About 85,000 road edges with `LineStringField`, vertices with `PointField`, sections with `MultiLineStringField` |
| `telemetry` | `Trip` | `PointField` origin and destination, a `State` enum, reroutes and delay avoided |
| `incidents` | `IncidentReport`, `Disruption` | `UUIDField(unique=True)` (the device's ID), `ImageField` photo, `JSONField` photo checks |
| `risk_engine` | `WeatherSample`, `SectionRisk`, `LandslideEvent` | Rain inputs, risk scores with reasons (`JSONField`), and the NASA landslide history |
| `accessibility` | `Place` | Villages and hospitals from OpenStreetMap, snapped to the road graph |

**Django features to mention while showing `apps/gis_network/models.py`:**
- **GeoDjango fields:** `PointField`, `LineStringField`, `MultiLineStringField` (all `srid=4326`, i.e. GPS latitude/longitude). Django creates PostGIS geometry columns with spatial (GiST) indexes.
- **`TextChoices` enums** for status values, for example `RoadStatus.OPEN / RESTRICTED / BLOCKED`.
- **Relationships:**
  - `ForeignKey` with `on_delete=CASCADE` (deleting a corridor deletes its sections) or `SET_NULL` (deleting a section keeps its road edges);
  - `OneToOneField(primary_key=True)` for `SectionStatus`, which gives exactly one current status per section.
- **`Meta` options:** `UniqueConstraint` (one section slug per corridor; one report per device UUID), `Index`, a partial **`GistIndex`** with a `condition`, and `ordering`.
- **Event log pattern:**
  - `StatusEvent` is **append-only**: every status change is a new row with `captured_at` (when it was observed) and `received_at` (when it arrived).
  - `SectionStatus` holds the *current* status: the event with the latest `captured_at`.
  - So a report that syncs hours late can't overwrite newer information, and there is a full audit trail.

### Migrations

There are 13 migration files in `apps/*/migrations/`. Interesting ones to show:
- **`gis_network/0001_enable_pgrouting.py`** uses `CreateExtension("postgis")` and `CreateExtension("pgrouting")`. A migration can install database extensions.
- **`core/0001_realtime_seq.py`** uses `RunSQL` to create a PostgreSQL **sequence** that numbers every live event.
- **`gis_network/0006_edge_routing_filters.py`** adds columns and fills them with `RunSQL` (a data migration).
- **`incidents/0001_initial.py`** is a normal auto-generated migration.

Check they are in sync with `python manage.py makemigrations --check --dry-run`; it prints "No changes detected".

---

## 6. What happens when the control room clicks "Block"

This is the best way to explain the backend: follow one click through every layer.

```mermaid
sequenceDiagram
  participant UI as Control Tower (React)
  participant DRF as DRF view set_section_status
  participant SVC as apply_status_event (service)
  participant DB as PostgreSQL
  participant R as Redis channel layer
  participant WS as ControlTowerConsumer
  participant SIM as Simulator process
  UI->>DRF: POST /api/network/sections/12/status/ {status: BLOCKED} + JWT
  DRF->>DRF: JWTAuthentication -> request.user; IsControlRoom permission; StatusInput serializer validates
  DRF->>SVC: apply_status_event(section, BLOCKED, source=CONTROL_ROOM, actor=user)
  SVC->>DB: BEGIN; INSERT StatusEvent; SELECT ... FOR UPDATE section; UPDATE SectionStatus; COMMIT
  SVC-->>R: on_commit: publish "section.status_changed" (with seq number)
  R-->>WS: group "control_tower"
  WS-->>UI: JSON event to every open browser (section turns red)
  SIM->>DB: every second: has any status changed? yes
  SIM->>SIM: reroute affected trucks (in-memory routing, ~10 ms each)
  SIM-->>R: publish trip.rerouted / alert.raised
  R-->>UI: trucks change route on every screen
```

Step by step, with the files:

1. **URL routing.** `config/urls.py` has `path("api/", include("apps.gis_network.urls"))`, and `apps/gis_network/urls.py` maps `network/sections/<int:pk>/status/` to the view.
2. **The view** is `set_section_status` in `apps/gis_network/api.py`. It is a DRF **function-based view** with decorators:
   - `@api_view(["POST"])` allows only POST and parses JSON into `request.data`;
   - `@permission_classes([IsControlRoom])` uses our permission class (`apps/accounts/permissions.py`), so a field officer gets **403**;
   - `get_object_or_404(...)` returns **404** for an unknown section.
3. **Validation.** The `StatusInput` **serializer** checks the fields: status is one of the choices; the weight limit is 0.5–100. If anything is wrong, `is_valid(raise_exception=True)` returns a **400** with the errors.
4. **The service.** `apply_status_event` in `apps/gis_network/services.py`:
   - runs inside **`@transaction.atomic`**;
   - inserts a `StatusEvent`;
   - **locks the section row with `select_for_update()`**, so two reports at the same moment queue up instead of racing;
   - recomputes `SectionStatus` from the event with the latest `captured_at`.
5. **Publish after commit.** `publish_on_commit` in `apps/core/realtime.py` calls `transaction.on_commit(...)`. Browsers are told only after the data is really saved, so a browser that refetches never sees old data.
6. **WebSocket.** `publish` sends a message envelope `{v, type, seq, ts, payload}` to the Redis **group** `control_tower`. Every `ControlTowerConsumer` (`apps/core/consumers.py`) in that group forwards it to its browser.
   - `seq` comes from the PostgreSQL sequence.
   - If a browser sees a gap in the numbers, it reloads a snapshot from `GET /api/snapshot/`.
7. **The simulator**, a separate process, compares a status signature every second. It reroutes only the trucks whose road ahead closed, and publishes the new routes the same way.

**The same service is used by four callers:** the REST API, the Django admin (`StatusEventAdmin.save_model`), field reports once they are verified, and the demo scenario. That is why the admin and the scenario can't bypass the rules.

---

## 7. The REST API (Django REST Framework)

All views are DRF function-based views with `@api_view`, in each app's `api.py`. They are documented automatically by **drf-spectacular**: show **http://localhost:8000/api/docs/** (Swagger UI).

| Area | Endpoints | Who can call |
|---|---|---|
| Auth | `POST /api/auth/token/`, `POST /api/auth/token/refresh/` (SimpleJWT) | anyone |
| Health | `GET /api/health/` (database + Redis status) | anyone |
| Network | `GET corridors/`, `GET network/sections/` (GeoJSON), `POST network/sections/<id>/status/`, `GET routes/`, `GET vehicles/`, `GET snapshot/` | reads: anyone; status change: control room |
| Fleet and scenario | `GET fleet/trips/`, `GET fleet/trips/<id>/route/`, `POST fleet/speed/`, `GET scenarios/`, `POST scenarios/<name>/start|step|reset/` | reads: anyone; actions: control room |
| Field reports | `POST incidents/` (a batch), `PUT incidents/<uuid>/photo/` (multipart upload), `GET incidents/mine/`, `GET me/` | signed-in users |
| Disruptions | `GET disruptions/`, `POST disruptions/<id>/verify|clear|dismiss/` | reads: anyone; actions: control room |
| Accessibility | `GET accessibility/?corridor=`, `GET accessibility/isochrone/<id>/` | anyone |

**DRF features to name:**
- **Serializers for input validation.** See `BatchInput` with a nested `ReportInput(many=True)` and a custom `validate_reports()` in `apps/incidents/api.py`.
- **Exceptions become HTTP status codes:** `ValidationError` → 400, `PermissionDenied` → 403, `get_object_or_404` → 404.
- **Parsers:** `@parser_classes([MultiPartParser, FormParser])` for the photo upload.
- **`AllowAny`** on public read endpoints overrides the default `IsAuthenticated`.
- **Idempotency:** `POST /api/incidents/` can be sent twice safely. Every report carries a device-made `client_uuid` with a unique constraint; a duplicate returns the existing record with `created: false`.

**Why function-based views and not ViewSets?** Most endpoints aren't plain CRUD on one model. They run business logic: plan a route, verify a disruption, run a scenario step. A short function with explicit decorators is easier to read than overriding ViewSet methods. For simple CRUD, a `ModelViewSet` with a router would be the better choice.

---

## 8. Authentication and permissions

- **Custom user model** (`apps/accounts/models.py`): `class User(AbstractUser)` with `role = CharField(choices=Role.choices)`.
  - `AUTH_USER_MODEL` points to it.
  - It was set up in the first migration, because swapping the user model later is very hard in Django.
- **JWT login:** the frontend posts the username and password to `/api/auth/token/` and gets an **access** token (30 min) and a **refresh** token (30 days). It sends `Authorization: Bearer <access>` on each request. On a 401 it refreshes once and retries (`frontend/src/api.ts`).
- **Session auth** is also enabled, so the **Django admin** login works as usual.
- **Authorization:**
  - DRF's default is `IsAuthenticated`;
  - public reads use `AllowAny`;
  - control-room actions use our class `IsControlRoom`, which checks `user.role == CONTROL_ROOM_ADMIN` or a superuser.
- **Object-level check:** only the reporter (or the control room) can upload a report's photo (`upload_photo` in `apps/incidents/api.py`).
- **Demo users** are created by `python manage.py seed_demo` from `.env`: control, officer1, officer2, driver1.

---

## 9. Real-time with Django Channels (ASGI)

- **`config/asgi.py`:**
  - `ProtocolTypeRouter` sends `"http"` to normal Django and `"websocket"` through `AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter(...)))`.
  - It also starts a background thread that loads the routing graphs into memory, so the first route request is fast.
- **`config/routing.py`:** `ws/echo/`, `ws/control-tower/`, and `ws/driver/<int:trip_id>/`.
- **`apps/core/consumers.py`:**
  - `ControlTowerConsumer` (an `AsyncJsonWebsocketConsumer`) does `group_add("control_tower")` on connect and forwards every `broadcast` message.
  - `DriverConsumer` joins one truck's group, so a driver only gets their own alerts, as message keys plus values that the phone translates to English or Hindi.
- **Sending from normal (synchronous) code:** `async_to_sync(channel_layer.group_send)(group, {...})` in `apps/core/realtime.py`. The simulator uses the same call.
- **Why ASGI?** WSGI handles one request and one response. A WebSocket stays open for minutes. ASGI (served by Uvicorn) handles both on one server.

---

## 10. Background work: Celery and a management command

- **`config/celery.py`** creates the Celery app, reads `CELERY_*` settings and **autodiscovers** `tasks.py` in every app.
- Tasks use `@shared_task`:
  - `core.ping`, a health check used by the tests and the preflight;
  - **`risk_engine.refresh`**, which fetches live rainfall from Open-Meteo and re-scores every road section.
- **Celery beat** runs `risk_engine.refresh` every hour (`CELERY_BEAT_SCHEDULE`). If the internet is down, it re-scores with the last known weather.
- **The simulator is not a Celery task.** It is a loop that ticks every second and keeps trucks in memory, which suits a **management command** better (`apps/telemetry/management/commands/run_simulator.py`). It talks to the rest of the system through:
  - the **cache** (`apps/telemetry/state.py`: the API reads live positions from it, and commands such as "load scenario" are passed through it);
  - the **channel layer** (to push events).
  - It calls `close_old_connections()` every tick, as long-running Django processes should.

---

## 11. Management commands (`apps/*/management/commands/`)

Each is a class `Command(BaseCommand)` with `add_arguments()` and `handle()`; it raises `CommandError` for user errors.

| Command | What it does |
|---|---|
| `build_network`, `check_network`, `dump_network`, `restore_network` | Build the road network from OpenStreetMap and the elevation model, validate it, and save/load a seed dump (restore takes 10 s) |
| `bench_routing` | Routing speed benchmark (p95 per corridor) |
| `run_simulator` | The truck simulator process |
| `seed_demo`, `demo_reset`, `demo_preflight` | Demo users, clean slate, and a 12-point readiness check |
| `compute_risk`, `load_landslides`, `train_risk` | Score risk now; import NASA landslides; train and evaluate the ML model and write its model card |
| `load_places` | Villages and hospitals from OpenStreetMap |
| `warm_basemap` | Download the map for offline use |
| `check_stack` | Check every dependency: GDAL, PostGIS, pgRouting, Redis, Celery, the channel layer |

---

## 12. Django admin

http://localhost:8000/admin/: sign in as the control-room user.
- **Users:** a custom `UserAdmin` with a "Platform role" section in the form and a filter by role.
- **Status events:** `StatusEventAdmin.save_model` calls `apply_status_event`, so a status added in the admin is published to every screen like any other. Events can't be edited (`has_change_permission = False`), because the log is append-only.
- **Section status** is read-only (it is derived from the events).
- **Disruptions and field reports** use `GISModelAdmin`, so the point shows on a map. Reports appear inline under their disruption.
- **Sections, bridges and places** have list filters and search. Edits that would break derived data are blocked: section geometry and chainage are read-only.

Say this: "The admin goes through the same service as the API, so it can't break the rules."

---

## 13. Where the ORM is used, and where raw SQL is

- **ORM for normal data work:**
  - `filter`, `exclude`, `select_related` (avoids N+1 queries), `values_list`;
  - `bulk_create` (loading 900+ places in one query), `update_or_create` (re-importing landslides);
  - `select_for_update` (locking), `get_or_create`.
- **Raw SQL, with parameters (never string-formatted user input), where PostGIS or pgRouting functions are needed:**
  - nearest road with the KNN operator `geom <-> point`;
  - `ST_DWithin(..::geography, ..)` for distances in metres;
  - `ST_ConcaveHull` for isochrone shapes;
  - `pgr_dijkstra` for the network checks.
  - Django's `connection.cursor()` runs these.
- **Routing itself runs in memory** (`apps/gis_network/graph_engine.py`, using SciPy). The graph is loaded once from the database through the ORM and raw SQL, then live road status is read on every request.
  - This took the 95th-percentile route time from 145 ms to 29 ms.
  - pgRouting is kept as the reference, and a test checks both give equally fast routes.

---

## 14. Transactions and concurrency

- `@transaction.atomic` on every service that writes several rows: `apply_status_event`, `verify`, `close`, `attach_photo`.
- `select_for_update()` serialises two reports for the same section that arrive at the same moment.
- **Duplicate-safe creates:** the unique constraint on `client_uuid` plus `try/except IntegrityError`. If two copies of a report arrive at once, one inserts and the other returns the existing row.
- `transaction.on_commit` publishes live events only after the data is saved.

---

## 15. Testing (`tests/`, pytest + pytest-django)

Run with `.\.venv\Scripts\python.exe -m pytest`. It should report **48 passed**.

| File | What it proves |
|---|---|
| `test_phase0_stack.py` | Health endpoint; PostGIS distances in metres; pgRouting skips closed roads; **WebSocket round trip** (`channels.testing.WebsocketCommunicator`); Celery task |
| `test_network_build.py` | Parsing OpenStreetMap tags; building a mini corridor end to end |
| `test_routing_status.py` | Blocking reroutes and opening restores; isolation; bridge weight limits; late events don't override newer ones; API permissions and the WebSocket event; **property-based tests with Hypothesis** (random closures never route through a closed road; the in-memory router matches pgRouting) |
| `test_simulator.py` | Only affected trucks reroute; trucks hold, then resume; trucks back out of a closed section; dead zones; reopened roads bring trucks back |
| `test_incidents.py` | Replayed batches create no duplicates; one report doesn't close a road and two do; same reporter twice isn't corroboration; late reports; wrong phone clocks; photo upload and duplicate-photo detection; control-room permissions |
| `test_risk_v1.py` | Heuristic fallback; scoring and explanations with a trained model |
| `test_accessibility.py` | Cut-off villages; isochrones shrink when roads close |

**Testing techniques:**
- **Fixtures:**
  - `mini`, a real tiny road network built with osm2pgrouting from `tests/fixtures/mini.osm`;
  - `grid`, a synthetic 6×6 road grid.
- `APIClient().force_authenticate(user)` tests the API as a given user.
- `settings` and `tmp_path` fixtures point uploads and model files at temporary folders.
- **End to end:** `scripts/e2e_demo.py` and `scripts/e2e_field.py` drive the real Edge browser through Playwright.

---

## 16. A 10-minute code tour (in this order)

| # | Open | Say |
|---|---|---|
| 1 | `config/settings/base.py` | "GeoDjango and PostGIS, DRF, Channels and Celery, all configured here. Secrets come from `.env`." |
| 2 | `apps/gis_network/models.py` | "Roads are GeoDjango models. Status is an append-only event log; the current status is derived from it." |
| 3 | `apps/gis_network/api.py`, `set_section_status` | "A DRF view: a permission class, serializer validation, then one call to the service." |
| 4 | `apps/gis_network/services.py`, `apply_status_event` | "One atomic transaction with a row lock. Ordered by observation time, then published after commit." |
| 5 | `apps/core/realtime.py`, `consumers.py`, `config/asgi.py` | "How the change reaches every browser through Channels and Redis." |
| 6 | `apps/incidents/services.py`, `refresh_disruption` / `verify` | "The rule that one report never closes a road; two independent officers do." |
| 7 | `apps/telemetry/simulator.py`, `check_status` | "The simulator reroutes only affected trucks, from their next junction." |
| 8 | `tests/test_routing_status.py` (the Hypothesis test) | "Property-based test: random closures, and the route never uses a closed road." |
| 9 | Browser: `/api/docs/` and `/admin/` | "Swagger docs generated from the code; the admin uses the same service." |

---

## 17. Questions the professor may ask (Django-focused)

**Q: Is this MVT? Where are the templates?**
Django is used as an **API backend**: views return JSON through DRF, and the UI is a separate React app. Templates are still used by the Django admin. MVT and DRF are the same Django underneath: URLconf → view → model.

**Q: Why DRF instead of plain Django views returning `JsonResponse`?**
DRF gives authentication classes (JWT), permission classes, serializers for validation with good error messages, content parsing (JSON, multipart), and automatic OpenAPI documentation. Writing those by hand would be repetitive and error-prone.

**Q: What is a serializer, compared with a Django form?**
Both validate input. A form is built for HTML forms; a serializer works with JSON and nested data, for example a batch of reports where each report is validated by `ReportInput`. It can also turn model objects into JSON.

**Q: Why put logic in `services.py` instead of models or views?**
- The same operation is called from several places: the API, the admin, the simulator, scenarios and field reports.
- Putting it in one function keeps the rules in one place.
- Views stay thin: they authenticate, validate, call the service and return.

**Q: Did you use Django signals?**
No, on purpose. Signals are implicit: you can't see from the calling code what will run. Explicit service calls are easier to follow and test. Where something must run after the database commit, `transaction.on_commit` is used.

**Q: How do you avoid N+1 queries?**
- `select_related` for foreign keys, for example a report's section, and a disruption's section and corridor;
- `values_list` when only a few fields are needed;
- `bulk_create` for imports;
- raw SQL for heavy spatial aggregates.

**Q: How do migrations work here? Did you write any by hand?**
Most are generated by `makemigrations`. Some are hand-written: one enables the PostGIS and pgRouting extensions (`CreateExtension`), one creates a PostgreSQL sequence (`RunSQL`), and one fills new columns with SQL. `makemigrations --check` confirms the models and migrations match.

**Q: What is GeoDjango?**
Django's GIS framework (`django.contrib.gis`). It adds geometry fields such as `PointField`, spatial lookups, and PostGIS integration, using the GDAL and GEOS libraries. We store GPS coordinates (SRID 4326) and measure in metres by casting to `geography` in PostGIS.

**Q: How does authentication work, and what about CSRF?**
The apps use JWT in the `Authorization` header. CSRF attacks rely on cookies the browser sends automatically, and a header token isn't sent automatically, so JWT requests aren't exposed to CSRF. Session login (for the admin) still has Django's CSRF protection through `CsrfViewMiddleware`.

**Q: Why a custom user model?**
To add the `role` field. Django recommends setting a custom user model at the start, because changing `AUTH_USER_MODEL` after the first migration is very hard.

**Q: What is ASGI, and what does Channels add?**
ASGI is the async successor to WSGI. It supports long-lived connections like WebSockets. Channels adds:
- **consumers**, which are like views but for WebSocket connections;
- **routing** for `ws://` URLs;
- a **channel layer** (Redis), so any process can send a message to a group of connected clients. Our simulator runs in another process and still pushes updates to every browser.

**Q: How do you make sure clients don't miss events?**
Every event has a sequence number from a PostgreSQL sequence. A client that sees a gap, or reconnects, reloads `GET /api/snapshot/` and carries on from there. Events are published only after the transaction commits.

**Q: Why Celery, and why is the simulator not a Celery task?**
Celery is for scheduled or background jobs that start and finish: the hourly weather and risk refresh. The simulator is a never-ending loop that holds state in memory and ticks every second, so it is a management command running as its own process.

**Q: How do you handle two requests changing the same thing at once?**
- `transaction.atomic` plus `select_for_update()` lock the section row;
- unique constraints plus catching `IntegrityError` handle duplicate reports;
- the event log orders by when something was *observed*, so arrival order doesn't matter.

**Q: How do you handle errors?**
- DRF turns `ValidationError` into 400, authentication failures into 401, `PermissionDenied` into 403, and `get_object_or_404` into 404.
- `/api/health/` returns 503 if the database or Redis is down.
- The simulator logs and continues if one tick fails, so the demo doesn't crash.

**Q: How would you deploy this to production?**
1. Gunicorn with Uvicorn workers (or Daphne) behind Nginx, with HTTPS.
2. `DEBUG=0`, a real `SECRET_KEY` and `ALLOWED_HOSTS` from environment variables.
3. `collectstatic`, with static and media files served by Nginx or object storage.
4. Managed PostgreSQL/PostGIS and Redis.
5. Celery worker and beat as system services.
6. A ticket-based login for WebSockets, and rate limiting on the login endpoint.

Everything runs on one virtual machine (for example a government cloud).

**Q: How is security handled?**
- Secrets in environment variables; DEBUG off by default.
- Role-based permissions on every write.
- Parameterised SQL.
- `AllowedHostsOriginValidator` on WebSockets.
- Uploaded photos re-encoded, which strips GPS metadata, and size-limited.
- The map cache rejects `..` paths.
- Long refresh tokens only because field devices need them.

**Q: How did you test it?**
- 48 pytest tests, including property-based tests with Hypothesis, WebSocket tests with Channels' test communicator, and API tests with DRF's `APIClient`.
- Two end-to-end tests drive a real browser through the demo and the offline field app.

**Q: What would you improve in the Django code?**
- Move the repeated "control room only" action endpoints into DRF ViewSets with `@action`.
- Add WebSocket authentication.
- Add a few class-based API views with pagination for long lists (for example `GET disruptions/?status=all`).
- Add type checking with mypy and django-stubs.

---

## 18. Numbers to remember

- **Size:** 7 Django apps, 15 models, 13 migrations, about 25 API endpoints, 3 WebSocket routes, 15 management commands, 48 tests.
- **Routing:** route planning p95 is 12 ms on NH-10 and 29 ms on NH-27 (85,000 road segments in total). Rerouting after a landslide takes under 1 s.
- **Risk model:** trained on 611 NASA-recorded landslides and 11 years of rainfall. On held-out years it catches 24% of landslide days, against 6% for the hand-written formula.
- **Accessibility:** 969 villages and health facilities, with drive time to the nearest hospital recomputed in about 70 ms.
