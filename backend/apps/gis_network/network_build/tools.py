"""Finding and running the external tools the pipeline uses (osm2pgrouting, pg_dump, GDAL command-line tools)."""

import os
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.db import connection


class PipelineError(RuntimeError):
    pass


def _exe(name: str) -> str:
    return f"{name}.exe" if os.name == "nt" else name


def pg_tool(name: str) -> Path:
    """psql, pg_dump, pg_restore or osm2pgrouting from PG_BIN, PATH, or a standard Windows install."""
    exe = _exe(name)
    candidates = []
    if settings.PG_BIN:
        candidates.append(Path(settings.PG_BIN) / exe)
    if found := shutil.which(name):
        candidates.append(Path(found))
    if os.name == "nt":
        candidates += sorted(Path(r"C:\Program Files\PostgreSQL").glob(f"*/bin/{exe}"), reverse=True)
    for path in candidates:
        if path.exists():
            return path
    raise PipelineError(f"{exe} not found. Install PostgreSQL + the PostGIS bundle, or set PG_BIN in .env.")


def gdal_tool(name: str) -> Path:
    """gdal_translate / gdalbuildvrt from OSGeo4W (Windows) or PATH."""
    exe = _exe(name)
    candidates = [Path(settings.OSGEO4W_ROOT) / "bin" / exe]
    if found := shutil.which(name):
        candidates.append(Path(found))
    for path in candidates:
        if path.exists():
            return path
    raise PipelineError(f"{exe} not found. Install OSGeo4W with GDAL (README step 4), or put GDAL on PATH.")


def gdal_env() -> dict:
    """Environment for OSGeo4W command-line tools (same values as OSGeo4W's etc\\ini\\*.bat)."""
    env = dict(os.environ)
    root = Path(settings.OSGEO4W_ROOT)
    if root.is_dir():
        env["PATH"] = str(root / "bin") + os.pathsep + env.get("PATH", "")
        for var, path in (
            ("GDAL_DATA", root / "apps" / "gdal" / "share" / "gdal"),
            ("PROJ_DATA", root / "share" / "proj"),
            ("CURL_CA_BUNDLE", root / "bin" / "curl-ca-bundle.crt"),
        ):
            if path.exists():
                env[var] = str(path)
    env.setdefault("GDAL_HTTP_MAX_RETRY", "4")
    env.setdefault("GDAL_HTTP_RETRY_DELAY", "5")
    return env


def db_params() -> dict:
    """Connection details of the database Django is using right now (the test database during pytest)."""
    s = connection.settings_dict
    return {
        "name": s["NAME"],
        "user": s["USER"],
        "password": s["PASSWORD"] or "",
        "host": s["HOST"] or "localhost",
        "port": str(s["PORT"] or 5432),
    }


def run(cmd, *, env=None, cwd=None) -> subprocess.CompletedProcess:
    proc = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env=env, cwd=cwd)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").strip().splitlines()[-15:])
        raise PipelineError(f"{Path(str(cmd[0])).name} exited with {proc.returncode}:\n{tail}")
    return proc
