"""Try different clustering settings on made-up outages and print how well each one groups them.

    python scripts/tune_clustering.py

It needs a PostGIS database (BENCH_DATABASE_URL or TEST_DATABASE_URL) and it WIPES that database.
It runs the real CLUSTER_SQL from app/clustering.py, so the answer is for the real code.

The data is made up. There are no real users yet, so this finds settings that are sensible, not
settings that are proven. The numbers and the reasoning are written up in docs/TUNING.md.

How a score is worked out: every pair of reports is either "same real outage" or "different
real outages". A setting is judged on how often it agrees with that truth.
- precision: of the pairs it put together, how many really belonged together.
- recall: of the pairs that belonged together, how many it put together.
- f1: one number that is low if either of the other two is low.
"""

import math
import os
import random
import sys
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

BASE = (-26.1076, 28.0567)  # Sandton
RADII = [500, 1000, 1500, 2000, 3000, 5000]
GAPS_HOURS = [2, 4, 6, 8, 12]
RUNS = 150  # random worlds per scenario
START = datetime(2026, 1, 1, 8, 0)


def offset(latitude: float, longitude: float, north_m: float, east_m: float) -> tuple[float, float]:
    """Move a point by some metres. Good enough for distances of a few kilometres."""
    return (
        latitude + north_m / 111_320,
        longitude + east_m / (111_320 * math.cos(math.radians(latitude))),
    )


def scatter(rng, centre, spread_m):
    return offset(*centre, rng.gauss(0, spread_m), rng.gauss(0, spread_m))


def world(rng, kind: str) -> list[tuple[int, datetime, tuple[float, float]]]:
    """One made-up suburb. Returns (true outage number, time, place) for every report."""
    reports = []

    def outage(number, centre, start, hours, how_many, spread=600):
        for _ in range(how_many):
            when = start + timedelta(hours=rng.uniform(0, hours))
            reports.append((number, when, scatter(rng, centre, spread)))

    if kind == "one short outage":  # a normal fault: reports over 1 to 3 hours
        outage(0, BASE, START, rng.uniform(1, 3), rng.randint(3, 8))
    elif kind == "one long outage":  # a big fault: a few reports spread over 6 to 14 hours
        outage(0, BASE, START, rng.uniform(6, 14), rng.randint(5, 9))
    elif kind == "two outages, same time, 3 to 6 km apart":
        outage(0, BASE, START, 2, rng.randint(3, 6))
        outage(1, offset(*BASE, rng.uniform(3000, 6000), 0), START, 2, rng.randint(3, 6))
    elif kind == "same place, next outage 10 to 30 hours later":
        outage(0, BASE, START, 2, rng.randint(3, 6))
        later = START + timedelta(hours=rng.uniform(10, 30))
        outage(1, BASE, later, 2, rng.randint(3, 6))
    else:
        raise ValueError(kind)
    return reports


SCENARIOS = [
    "one short outage",
    "one long outage",
    "two outages, same time, 3 to 6 km apart",
    "same place, next outage 10 to 30 hours later",
]


def main() -> None:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app.clustering import CLUSTER_SQL
    from app.db import Base
    from app.geo import point
    from app.models import Report, Service, User

    url = os.getenv("BENCH_DATABASE_URL") or os.getenv("TEST_DATABASE_URL")
    if not url:
        raise SystemExit("Set TEST_DATABASE_URL (a throwaway PostGIS database) first.")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.create_all(engine)

    rng = random.Random(7)
    # tally[(radius, gap)][scenario] = [together_right, together_wrong, apart_wrong, apart_right]
    tally = {(r, g): {s: [0, 0, 0, 0] for s in SCENARIOS} for r in RADII for g in GAPS_HOURS}

    with sessionmaker(bind=engine)() as session:
        session.add(User(id="u", email="u@example.invalid", verified_at=START))
        service = Service(name="Power", category="electricity", source="crowd")
        session.add(service)
        session.commit()
        service_id = service.id

        for scenario in SCENARIOS:
            for _ in range(RUNS):
                session.query(Report).delete()
                truth = {}
                for number, when, place in world(rng, scenario):
                    report = Report(
                        service_id=service_id,
                        user_id="u",
                        description="made up",
                        reporter_hash="x",
                        location=point(*place),
                        created_at=when,
                    )
                    session.add(report)
                    session.flush()
                    truth[report.id] = number
                session.commit()
                for radius in RADII:
                    for gap in GAPS_HOURS:
                        rows = session.execute(
                            CLUSTER_SQL,
                            {
                                "service_id": service_id,
                                "area_id": None,
                                "since": START - timedelta(days=1),
                                "gap_seconds": gap * 3600,
                                "radius": radius,
                            },
                        ).all()
                        found = {r.id: (r.session_no, r.cluster_no) for r in rows}
                        counts = tally[(radius, gap)][scenario]
                        for a, b in combinations(truth, 2):
                            same_truth = truth[a] == truth[b]
                            same_found = found[a] == found[b]
                            if same_truth and same_found:
                                counts[0] += 1
                            elif same_found:
                                counts[1] += 1
                            elif same_truth:
                                counts[2] += 1
                            else:
                                counts[3] += 1

    print(f"{RUNS} made-up suburbs per scenario. f1 per scenario, then the overall score.\n")
    header = f"{'radius':>6} {'gap':>4} " + " ".join(f"{i + 1:>6}" for i in range(len(SCENARIOS)))
    print(header + "   overall")
    for i, name in enumerate(SCENARIOS):
        print(f"  {i + 1} = {name}")
    print()
    best = None
    for (radius, gap), per in tally.items():
        scores = []
        for scenario in SCENARIOS:
            tp, fp, fn, _ = per[scenario]
            precision = tp / (tp + fp) if tp + fp else 1.0
            recall = tp / (tp + fn) if tp + fn else 1.0
            scores.append(2 * precision * recall / (precision + recall) if precision + recall else 0)
        overall = sum(scores) / len(scores)
        worst = min(scores)
        print(
            f"{radius:>6} {gap:>3}h "
            + " ".join(f"{s:>6.3f}" for s in scores)
            + f"   {overall:.3f} (worst {worst:.3f})"
        )
        if best is None or worst > best[0]:
            best = (worst, radius, gap)
    print(f"\nBest worst-case scenario: radius {best[1]}, gap {best[2]}h (worst f1 {best[0]:.3f}).")

    Base.metadata.drop_all(engine)


if __name__ == "__main__":
    main()
