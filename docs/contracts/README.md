# Contracts

The backend, control tower and field PWA are built in parallel against these contracts. Change them here first,
tell the team, then change the code. **They freeze on Day 8** (MVP dry run). After that, only additive changes.

| File | What it defines |
|---|---|
| [ws-events.md](ws-events.md) | WebSocket rooms, the message envelope and every event type |
| [fixtures/sections.nh10.geojson](fixtures/sections.nh10.geojson) | Fake NH-10 Sevoke–Gangtok sections in the `GET /api/network/sections/` shape |
| [fixtures/sections.nh27.geojson](fixtures/sections.nh27.geojson) | Fake Guwahati–Silchar sections: NH-27 via Haflong and the NH-6 alternate via Shillong |
| `openapi.yaml` | Generated from the code by drf-spectacular once endpoints exist (see below) |

Fixture geometry and chainage are approximate and all values are made up (`"simulated": true`). They exist so the
frontend can build layers and panels before Phase 1 loads the real network.

## REST endpoints (all under `/api/`)

| Endpoint | Purpose | Phase |
|---|---|---|
| `GET health/` | DB, PostGIS, pgRouting and Redis status | P0 (exists) |
| `GET network/sections/?bbox=&corridor=` | GeoJSON sections with `status`, `restriction`, `risk` | P2 |
| `POST network/sections/{id}/status/` | Control-room status change (goes through `apply_status_event`) | P2 |
| `GET routes/?from=lon,lat&to=lon,lat&vehicle=TRUCK_16T&alternatives=3` | Routes with `geom`, `distance_km`, `eta_min`, `segments`, `compute_ms`, `warnings` | P2 |
| `GET/POST fleet/trips/` | Trip list and creation | P4 |
| `GET snapshot/` | Full live state plus the latest `seq`, for WebSocket resync | P4 |
| `POST incidents/` · `PUT incidents/{client_uuid}/photo/` | Idempotent offline sync (batch-capable) | P5 |
| `GET disruptions/` · `POST disruptions/{id}/verify/` · `POST disruptions/{id}/clear/` | Verification workflow | P5 |
| `GET risk/sections/?at=` · `GET risk/sections/{id}/explain/` | Risk now or forecast (+72 h), plus top factors | P6 |
| `GET accessibility/summary/` · `GET accessibility/isochrone/?facility=&minutes=` | Cut-off counts, before/after polygons | P7 |
| `POST scenarios/{name}/start/` · `step/` · `reset/` | Presenter controls | P8 |

## Generating openapi.yaml

From the `backend` folder, after the Windows setup in the main README is complete:

```powershell
.\.venv\Scripts\python.exe manage.py spectacular --file ..\docs\contracts\openapi.yaml
```
