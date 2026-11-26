# Routing benchmark

Run 2026-11-26 22:34 on Ayush (AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD), `python manage.py bench_routing --pairs 200 --seed 26002`.
Random origin/destination pairs on sectioned highways; 16 t truck; current road status. Target p95 < 100 ms.

| Corridor | Edges | Routes | Avg km | p50 ms | p95 ms | Max ms | Gate |
|---|---|---|---|---|---|---|---|
| nh10 | 23641 | 200 | 55 | 10 | 12 | 64 | PASS |
| nh27 | 61141 | 200 | 159 | 24 | 29 | 80 | PASS |

## Notes

- Routes are planned on an in-memory copy of each corridor graph (`apps/gis_network/graph_engine.py`, SciPy
  csgraph Dijkstra over the whole corridor, every road class). Road status, bridge limits and the vehicle's
  weight are applied on every request from the database, so a status change counts on the very next route.
- Times are per request after the graph is loaded. The server loads every corridor in the background at
  start (about 1 s for NH-10, 2-3 s for NH-27), and reloads a corridor when it is rebuilt.
- History: with pgRouting the same benchmark gave NH-10 p95 56 ms and NH-27 p95 145-194 ms. pgRouting
  rebuilds its graph from SQL on every call, and on the 61k-edge NH-27 network that, not Dijkstra (~5 ms),
  was the cost. pgRouting stays in use for the Phase 1 network checks, and a property test
  (`test_engine_matches_pgrouting`) checks that both find equally fast routes under random road status.
