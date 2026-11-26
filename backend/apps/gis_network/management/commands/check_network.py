"""Phase 1 gate checks for built corridor networks.

    python manage.py check_network            (every built corridor)
    python manage.py check_network --corridor nh10

Exits with an error if any check fails. The reference distances in the corridor specs are approximate ranges;
see each spec's "reference_km.note".
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from apps.gis_network.models import Corridor, CorridorSection, RoadEdge
from apps.gis_network.network_build.spec import load_spec
from apps.gis_network.routing import nearest_vertex, shortest_path

MIN_CONNECTIVITY = 0.99
MIN_SECTION_REF_SHARE = 0.9
MIN_SECTION_COVERAGE = 0.9
MIN_ALTERNATE_REF_SHARE = 0.3


class Command(BaseCommand):
    help = "Check built corridor networks against the Phase 1 gate."

    def add_arguments(self, parser):
        parser.add_argument("--corridor", action="append", help="Corridor slug (repeatable); default: all built")

    def handle(self, *args, **opts):
        corridors = Corridor.objects.exclude(built_at=None).order_by("slug")
        if opts["corridor"]:
            corridors = corridors.filter(slug__in=opts["corridor"])
        if not corridors:
            raise CommandError("No built corridors. Run: python manage.py build_network --all")
        self.failures = 0
        for corridor in corridors:
            self.check_corridor(corridor)
        if self.failures:
            raise CommandError(f"{self.failures} check(s) failed")
        self.stdout.write(self.style.SUCCESS("All network checks passed."))

    def result(self, ok: bool, label: str, detail: str):
        if ok:
            self.stdout.write(self.style.SUCCESS(f"  [PASS] {label}: {detail}"))
        else:
            self.failures += 1
            self.stdout.write(self.style.ERROR(f"  [FAIL] {label}: {detail}"))

    def check_corridor(self, corridor: Corridor):
        spec = load_spec(corridor.slug)
        info = corridor.build_info
        built = timezone.localtime(corridor.built_at)
        self.stdout.write(f"\n== {corridor.name} ({corridor.slug}), built {built:%Y-%m-%d %H:%M} ==")
        self.stdout.write(
            f"  {info['edges']} edges, {info['vertices']} vertices, {info['total_length_km']} km, "
            f"{info['sections']} sections, {info['bridges']} bridges, grades on {info.get('edges_with_slope', 0)} edges"
        )

        share = info.get("connectivity_share", 0)
        self.result(
            share >= MIN_CONNECTIVITY, "connectivity",
            f"main network holds {share:.2%} of road length outside clip-edge artifacts "
            f"(interior islands {info.get('interior_island_km')} km, clip-edge islands {info.get('clip_edge_island_km')} km)",
        )
        self.check_sections(corridor)
        if spec.checks:
            self.check_routes(corridor, spec.checks)

    def check_sections(self, corridor):
        with connection.cursor() as cur:
            cur.execute(
                f"""SELECT s.slug, count(e.id),
                           COALESCE(sum(e.length_m) FILTER (WHERE ';' || e.ref || ';' LIKE '%%;' || s.route_ref || ';%%')
                                    / NULLIF(sum(e.length_m), 0), 0)
                    FROM {CorridorSection._meta.db_table} s LEFT JOIN {RoadEdge._meta.db_table} e ON e.section_id = s.id
                    WHERE s.corridor_id = %s GROUP BY s.slug ORDER BY s.slug""",
                [corridor.id],
            )
            rows = cur.fetchall()
        empty = [slug for slug, n, _ in rows if n == 0]
        off_ref = [f"{slug} ({share:.0%})" for slug, n, share in rows if n and share < MIN_SECTION_REF_SHARE]
        self.result(not empty, "sections have edges", f"{len(rows)} sections" + (f"; empty: {', '.join(empty)}" if empty else ""))
        self.result(
            not off_ref, "sections follow their highway",
            f"every section is ≥{MIN_SECTION_REF_SHARE:.0%} on its ref" if not off_ref else "low: " + ", ".join(off_ref),
        )

    def check_routes(self, corridor, checks):
        o = nearest_vertex(corridor.id, checks.origin.lon, checks.origin.lat)
        d = nearest_vertex(corridor.id, checks.destination.lon, checks.destination.lat)
        label = f"{checks.origin.name} → {checks.destination.name}"
        if not o or not d:
            self.result(False, label, "origin or destination is not within 2 km of the network")
            return
        route = shortest_path(corridor.id, o[0], d[0])
        if not route:
            self.result(False, label, "no route")
            return
        lo, hi = checks.reference_km_min, checks.reference_km_max
        self.result(
            lo <= route.length_km <= hi, f"{label} distance",
            f"{route.length_km:.1f} km (reference range {lo:.0f}–{hi:.0f} km, approximate), "
            f"ETA {route.duration_min / 60:.1f} h, computed in {route.compute_ms:.0f} ms",
        )
        share = route.ref_share(checks.main_ref)
        self.result(share >= checks.main_ref_share_min, f"{label} uses {checks.main_ref}", f"{share:.0%} of the route")

        on_sections = RoadEdge.objects.filter(id__in=route.edge_ids, section__isnull=False)
        covered = sum(e.length_m for e in on_sections) / 1000 / route.length_km
        self.result(covered >= MIN_SECTION_COVERAGE, f"{label} covered by sections", f"{covered:.0%} of the route")

        for closure in checks.closures:
            sections = list(CorridorSection.objects.filter(corridor=corridor, slug__in=closure.block_sections))
            missing = set(closure.block_sections) - {s.slug for s in sections}
            if missing:
                self.result(False, closure.name, f"unknown sections {sorted(missing)}")
                continue
            blocked = [s.id for s in sections]
            # Start from the nearest point with an open road (a truck at Sevoke takes NH17 when NH10 is shut).
            o2 = nearest_vertex(corridor.id, checks.origin.lon, checks.origin.lat, blocked_section_ids=blocked)
            d2 = nearest_vertex(corridor.id, checks.destination.lon, checks.destination.lat, blocked_section_ids=blocked)
            detour = shortest_path(corridor.id, o2[0], d2[0], blocked_section_ids=blocked) if o2 and d2 else None
            if not detour:
                self.result(False, closure.name, "no alternate route")
                continue
            alt_share = detour.ref_share(closure.expect_ref)
            self.result(
                alt_share >= MIN_ALTERNATE_REF_SHARE, closure.name,
                f"detour {detour.length_km:.1f} km (+{detour.length_km - route.length_km:.1f} km), "
                f"ETA {detour.duration_min / 60:.1f} h, {alt_share:.0%} on {closure.expect_ref}, "
                f"computed in {detour.compute_ms:.0f} ms",
            )
