"""Routing latency benchmark (Phase 2 gate: p95 < 100 ms).

    python manage.py bench_routing --pairs 200 [--corridor nh10] [--write docs/benchmarks/routing.md]

Picks random origin/destination pairs on the corridor's sectioned highways (seeded, so runs are comparable),
plans a 16 t truck route for each under current road status, and reports compute time percentiles.
"""

import platform
import random
import statistics
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from apps.gis_network.models import Corridor, RoadEdge, RoadVertex
from apps.gis_network.routing import plan_route

TARGET_P95_MS = 100


def percentile(values, p):
    values = sorted(values)
    k = (len(values) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


class Command(BaseCommand):
    help = "Benchmark route planning latency on the built corridors."

    def add_arguments(self, parser):
        parser.add_argument("--corridor", action="append")
        parser.add_argument("--pairs", type=int, default=200)
        parser.add_argument("--seed", type=int, default=26002)
        parser.add_argument("--write", type=Path, help="Write a markdown report (e.g. ../docs/benchmarks/routing.md)")

    def handle(self, *args, **opts):
        corridors = Corridor.objects.exclude(built_at=None).order_by("slug")
        if opts["corridor"]:
            corridors = corridors.filter(slug__in=opts["corridor"])
        if not corridors:
            raise CommandError("No built corridors")
        rng = random.Random(opts["seed"])
        lines, failed = [], False
        for corridor in corridors:
            with connection.cursor() as cur:
                cur.execute(
                    f"""SELECT DISTINCT ST_X(v.geom), ST_Y(v.geom) FROM {RoadVertex._meta.db_table} v
                        JOIN {RoadEdge._meta.db_table} e ON e.source = v.id
                        WHERE e.corridor_id = %s AND e.section_id IS NOT NULL ORDER BY 1, 2""",
                    [corridor.id],
                )
                points = cur.fetchall()
            times, km, statuses = [], [], {}
            plan_route(corridor, points[0], points[-1])  # warm-up
            for _ in range(opts["pairs"]):
                a, b = rng.sample(points, 2)
                plan = plan_route(corridor, a, b)
                times.append(plan.compute_ms)
                statuses[plan.status] = statuses.get(plan.status, 0) + 1
                if plan.routes:
                    km.append(plan.routes[0].distance_km)
            p50, p95, worst = percentile(times, 50), percentile(times, 95), max(times)
            ok = p95 < TARGET_P95_MS
            failed |= not ok
            line = (f"| {corridor.slug} | {corridor.build_info.get('edges')} | {len(times)} | "
                    f"{statistics.mean(km) if km else 0:.0f} | {p50:.0f} | {p95:.0f} | {worst:.0f} | "
                    f"{'PASS' if ok else 'FAIL'} |")
            lines.append(line)
            style = self.style.SUCCESS if ok else self.style.ERROR
            self.stdout.write(style(f"{corridor.slug}: p50 {p50:.0f} ms, p95 {p95:.0f} ms, max {worst:.0f} ms "
                                    f"over {len(times)} routes (avg {statistics.mean(km) if km else 0:.0f} km) {statuses}"))

        if opts["write"]:
            report = [
                "# Routing benchmark",
                "",
                f"Run {timezone.localtime():%Y-%m-%d %H:%M} on {platform.node()} ({platform.processor() or platform.machine()}), "
                f"`python manage.py bench_routing --pairs {opts['pairs']} --seed {opts['seed']}`.",
                f"Random origin/destination pairs on sectioned highways; 16 t truck; current road status. Target p95 < {TARGET_P95_MS} ms.",
                "",
                "| Corridor | Edges | Routes | Avg km | p50 ms | p95 ms | Max ms | Gate |",
                "|---|---|---|---|---|---|---|---|",
                *lines,
                "",
                "## Notes",
                "",
                "- Route planning narrows the graph in stages: national/state highways in a bounding box (long trips), then",
                "  secondary/tertiary roads too, then the whole corridor, with village roads only near the trip's ends. Most",
                "  trips resolve in the first stage; the slow tail is trips that fall back to the corridor-wide graph.",
                "- Profiling (2026-11-26): on NH-27, Dijkstra itself is ~5 ms; the rest is pgRouting loading the edge set",
                "  (~8k rows) and describing the route. A narrow routing-only edge table cut only ~10 ms, so it was not adopted.",
                "- Next steps if NH-27 must meet the gate: better first-stage connectivity (fewer fallbacks), or an in-memory",
                "  graph per corridor (e.g. SciPy csgraph) patched on status events, keeping pgRouting as the source of truth.",
                "",
            ]
            opts["write"].parent.mkdir(parents=True, exist_ok=True)
            opts["write"].write_text("\n".join(report), encoding="utf-8")
            self.stdout.write(f"Wrote {opts['write']}")
        if failed:
            raise CommandError(f"p95 is above {TARGET_P95_MS} ms")
