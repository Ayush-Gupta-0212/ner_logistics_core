"""Seed dumps of the built networks: lets a laptop load the corridors in seconds without Overpass or the DEM."""

import os
import time
from pathlib import Path

from django.conf import settings
from django.db import connection

from apps.accessibility.models import Place
from apps.risk_engine.models import LandslideEvent

from ..models import Bridge, Corridor, CorridorSection, RoadEdge, RoadVertex
from .tools import PipelineError, db_params, pg_tool, run

# Parent tables first; restore truncates them all together. Places (P7) and the landslide inventory (P6) ride along
# so a laptop restored from the seed has everything the demo uses, without Overpass or NASA downloads.
MODELS = [Corridor, CorridorSection, Bridge, RoadVertex, RoadEdge, Place, LandslideEvent]
DEFAULT_PATH = Path(settings.DATA_DIR) / "seed" / "network.dump"


def _env():
    return {**os.environ, "PGPASSWORD": db_params()["password"]}


def _conn_args():
    db = db_params()
    return ["--host", db["host"], "--port", db["port"], "--username", db["user"], "--dbname", db["name"]]


def dump(path: Path = DEFAULT_PATH) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    tables = [arg for m in MODELS for arg in ("--table", m._meta.db_table)]
    started = time.perf_counter()
    run([pg_tool("pg_dump"), *_conn_args(), "--format=custom", "--data-only", "--no-owner", *tables, "--file", path],
        env=_env())
    return {"path": str(path), "mb": round(path.stat().st_size / 1e6, 1), "seconds": round(time.perf_counter() - started, 1)}


def restore(path: Path = DEFAULT_PATH) -> dict:
    if not path.exists():
        raise PipelineError(f"No seed at {path}. Run dump_network on a machine with a built network, or build_network.")
    started = time.perf_counter()
    with connection.cursor() as cur:
        cur.execute("TRUNCATE " + ", ".join(m._meta.db_table for m in MODELS) + " CASCADE")
    connection.close()  # pg_restore uses its own connection; make sure ours holds no locks
    run([pg_tool("pg_restore"), *_conn_args(), "--data-only", "--disable-triggers", "--single-transaction", path],
        env=_env())
    with connection.cursor() as cur:
        # Identity sequences aren't part of a data-only table dump; move them past the restored ids.
        for model in (Corridor, CorridorSection, Bridge, Place, LandslideEvent):
            table = model._meta.db_table
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), COALESCE(max(id), 1)) FROM {table}")
        cur.execute(f"ANALYZE {RoadEdge._meta.db_table}")
        cur.execute(f"ANALYZE {RoadVertex._meta.db_table}")
    return {
        "seconds": round(time.perf_counter() - started, 1),
        "corridors": Corridor.objects.count(),
        "edges": RoadEdge.objects.count(),
    }
