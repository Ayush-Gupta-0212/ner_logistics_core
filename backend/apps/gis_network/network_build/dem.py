"""Elevation and road grade from the Copernicus GLO-30 DEM.

The corridor's extent is clipped once from the public 1-degree COG tiles (GDAL reads only the parts it needs over
HTTP) into data/dem/<corridor>.tif. Vertex elevations are sampled from that file, and each edge gets the average
grade between its ends. GLO-30 is a surface model (it includes tree canopy), so grades on short edges are noisy;
edges shorter than MIN_EDGE_M get no grade.

Copernicus DEM: (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS
by the European Union and ESA.
"""

import math
from pathlib import Path

from django.conf import settings
from django.contrib.gis.gdal import GDALRaster

from ..models import RoadEdge, RoadVertex
from .tools import gdal_env, gdal_tool, run

MIN_EDGE_M = 50
MAX_GRADE_PCT = 30
PAD_DEG = 0.01


def tile_names(west, south, east, north):
    names = []
    for lat in range(math.floor(south), math.floor(north) + 1):
        for lon in range(math.floor(west), math.floor(east) + 1):
            ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
            names.append(f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM")
    return names


def ensure_dem(slug: str, extent, *, refresh=False, log=print) -> Path:
    """Clip the DEM for an extent (xmin, ymin, xmax, ymax) to data/dem/<slug>.tif, reusing an existing clip."""
    out = Path(settings.DATA_DIR) / "dem" / f"{slug}.tif"
    if out.exists() and not refresh:
        log(f"  using cached DEM {out.name} ({out.stat().st_size / 1e6:.1f} MB)")
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    xmin, ymin, xmax, ymax = extent
    xmin, ymin, xmax, ymax = xmin - PAD_DEG, ymin - PAD_DEG, xmax + PAD_DEG, ymax + PAD_DEG
    names = tile_names(xmin, ymin, xmax, ymax)
    log(f"  clipping Copernicus GLO-30 DEM from {len(names)} tile(s); this downloads only the needed blocks...")
    vrt, tmp = out.with_suffix(".vrt"), out.with_name(out.stem + ".part.tif")
    env = gdal_env()
    urls = ["/vsicurl/" + settings.DEM_TILE_URL.format(name=n) for n in names]
    run([gdal_tool("gdalbuildvrt"), "-q", "-overwrite", vrt, *urls], env=env)
    run(
        [gdal_tool("gdal_translate"), "-q", "-projwin", xmin, ymax, xmax, ymin,
         "-co", "COMPRESS=DEFLATE", "-co", "PREDICTOR=3", "-co", "TILED=YES", vrt, tmp],
        env=env,
    )
    tmp.replace(out)
    vrt.unlink(missing_ok=True)
    log(f"  saved {out.name} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


def apply_elevations(cur, corridor, dem_path: Path, *, log=print) -> dict:
    """Sample vertex elevations from the DEM, then set each edge's average grade. Runs inside the build transaction."""
    raster = GDALRaster(str(dem_path))
    x0, dx, _, y0, _, dy = raster.geotransform
    band = raster.bands[0]
    nodata = band.nodata_value
    width, height = raster.width, raster.height

    cur.execute(f"SELECT id, ST_X(geom), ST_Y(geom) FROM {RoadVertex._meta.db_table} WHERE corridor_id = %s", [corridor.id])
    rows = cur.fetchall()
    samples = []
    for vid, lon, lat in rows:
        px, py = int((lon - x0) / dx), int((lat - y0) / dy)
        if 0 <= px < width and 0 <= py < height:
            z = band.data(offset=(px, py), size=(1, 1))[0]
            if nodata is None or z != nodata:
                samples.append((vid, float(z)))

    cur.execute("CREATE TEMP TABLE tmp_elevation (id bigint PRIMARY KEY, z double precision) ON COMMIT DROP")
    cur.executemany("INSERT INTO tmp_elevation VALUES (%s, %s)", samples)
    vertex, edge = RoadVertex._meta.db_table, RoadEdge._meta.db_table
    cur.execute(f"UPDATE {vertex} v SET elevation_m = t.z FROM tmp_elevation t WHERE v.id = t.id")
    cur.execute(
        f"""UPDATE {edge} e
            SET slope_pct = LEAST(abs(vt.elevation_m - vs.elevation_m) / e.length_m * 100, {MAX_GRADE_PCT})
            FROM {vertex} vs, {vertex} vt
            WHERE e.corridor_id = %s AND vs.id = e.source AND vt.id = e.target AND e.length_m >= {MIN_EDGE_M}
              AND vs.elevation_m IS NOT NULL AND vt.elevation_m IS NOT NULL""",
        [corridor.id],
    )
    graded = cur.rowcount
    cur.execute(f"SELECT min(elevation_m), max(elevation_m) FROM {vertex} WHERE corridor_id = %s", [corridor.id])
    zmin, zmax = cur.fetchone()
    log(f"  elevations for {len(samples)}/{len(rows)} vertices ({zmin:.0f}–{zmax:.0f} m); grades on {graded} edges")
    return {"file": str(dem_path), "vertices_sampled": len(samples), "vertices": len(rows),
            "edges_graded": graded, "elevation_range_m": [round(zmin), round(zmax)]}
