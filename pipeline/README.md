# pipeline/

Offline data preparation. These steps run once per corridor, never during a demo.

| Path | What it is |
|---|---|
| `corridors/<slug>.json` | Corridor spec: guide highways, buffer, road classes, landmarks (sections) and gate checks (P1) |
| `osm2pgrouting/mapconfig.xml` | Road classes osm2pgrouting imports (P1) |
| *(P6)* | Landslide inventory merge, static feature building, model training notebook and model card |

`python manage.py build_network --corridor <slug>` works through these steps, caching every download in `data/`:

1. **Guide roads.** Overpass returns the corridor's national highways (by `ref`), and the clip area is a
   buffer around them.
2. **Roads.** Overpass returns all roads of the chosen classes in the clip area, fetched in 0.5° tiles and
   then merged.
3. **Import.** osm2pgrouting loads them into the `osm_staging` schema, and they're copied into the project
   tables with per-corridor id offsets.
4. **Tags.** The tags osm2pgrouting drops (ref, bridge, maxweight, maxspeed) are read back from the .osm
   file.
5. **Islands.** Islands are pruned. Connectivity is measured excluding islands created by the clip edge.
6. **Elevation.** The Copernicus GLO-30 DEM is clipped once into `data/dem/` and gives vertex elevations and
   edge grades.
7. **Bendiness.** Heading change per km is computed for each edge.
8. **Travel times.** Hill-adjusted truck travel times are calculated (`network_build/costs.py`).
9. **Bridges.** Bridges are created or updated, and inspection data on them is kept.
10. **Sections.** Sections are built between consecutive landmarks along each highway. Section ids stay
    stable across rebuilds.

Repeatable steps are Django management commands (for example `python manage.py build_network --corridor nh10`),
so they run the same on every laptop. Raw downloads go to `data/`, which git ignores.
