# Routing benchmark

Run 2026-11-26 21:49 on Ayush (AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD), `python manage.py bench_routing --pairs 100 --seed 26002`.
Random origin/destination pairs on sectioned highways; 16 t truck; current road status. Target p95 < 100 ms.

| Corridor | Edges | Routes | Avg km | p50 ms | p95 ms | Max ms | Gate |
|---|---|---|---|---|---|---|---|
| nh10 | 23641 | 100 | 59 | 42 | 56 | 92 | PASS |
| nh27 | 61141 | 100 | 156 | 74 | 145 | 236 | FAIL |

## Notes

- Route planning narrows the graph in stages: national/state highways in a bounding box (long trips), then
  secondary/tertiary roads too, then the whole corridor, with village roads only near the trip's ends. Most
  trips resolve in the first stage; the slow tail is trips that fall back to the corridor-wide graph.
- Profiling (2026-11-26): on NH-27, Dijkstra itself is ~5 ms; the rest is pgRouting loading the edge set
  (~8k rows) and describing the route. A narrow routing-only edge table cut only ~10 ms, so it was not adopted.
- Next steps if NH-27 must meet the gate: better first-stage connectivity (fewer fallbacks), or an in-memory
  graph per corridor (e.g. SciPy csgraph) patched on status events, keeping pgRouting as the source of truth.
