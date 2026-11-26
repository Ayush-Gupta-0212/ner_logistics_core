# pipeline/

Offline data preparation. These steps run once per corridor, never during a demo.

| Phase | What lands here |
|---|---|
| P1 | Corridor + alternates polygons (GeoJSON), Overpass queries for the road network, notes on hand-fixed OSM data |
| P1 | DEM slope raster, made once with `gdaldem slope` (OSGeo4W) |
| P6 | Landslide inventory merge, static feature building, model training notebook and model card |

Repeatable steps are Django management commands (for example `python manage.py build_network --corridor nh10`),
so they run the same on every laptop. Raw downloads go to `data/`, which git ignores.
