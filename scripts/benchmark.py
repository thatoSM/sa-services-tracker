"""Measure the tracker and print the numbers.

    python scripts/benchmark.py                 # print a table
    python scripts/benchmark.py --write-readme  # also update the Measured numbers section

It needs a PostGIS database. It uses BENCH_DATABASE_URL, or TEST_DATABASE_URL if that is not set,
and it WIPES that database first, so never point it at data you care about.

What it measures, and what it does not:
- Latency is measured in-process (the app is called directly, with the real database and real
  templates, but no network). Real visitors add network time on top.
- It runs on whatever machine you run it on. The numbers in the README say which machine.
- The data is made up with a fixed random seed, so two runs build the same database.
"""

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

README = ROOT / "README.md"
START_MARK = "<!-- benchmark:start -->"
END_MARK = "<!-- benchmark:end -->"

REQUESTS_PER_ENDPOINT = 200
WARMUP = 10

SIZES = {"areas": 30, "services": 90, "users": 200, "incidents": 3000, "reports": 1000}


def percentile(sorted_values: list[float], fraction: float) -> float:
    """The value below which `fraction` of the numbers fall (nearest-rank method)."""
    if not sorted_values:
        raise ValueError("no values")
    rank = max(1, round(fraction * len(sorted_values)))
    return sorted_values[rank - 1]


def run_tests_with_coverage() -> dict:
    """Run the test suite once with coverage and read back how many tests and how much coverage."""
    json_path = ROOT / ".benchmark-coverage.json"
    started = time.perf_counter()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--cov=app",
            f"--cov-report=json:{json_path}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    seconds = time.perf_counter() - started
    summary = re.search(r"(\d+) passed", result.stdout)
    failed = re.search(r"(\d+) failed", result.stdout)
    if result.returncode != 0 or not summary or failed:
        sys.stderr.write(result.stdout[-3000:])
        raise SystemExit("The tests did not all pass, so the benchmark would be meaningless.")
    coverage = json.loads(json_path.read_text())["totals"]["percent_covered"]
    json_path.unlink()
    return {
        "tests": int(summary.group(1)),
        "coverage_percent": round(coverage, 1),
        "seconds": round(seconds, 1),
    }


def seed(engine) -> dict:
    """Wipe the database and fill it with made-up data. Returns ids the benchmark needs."""
    from sqlalchemy import text
    from sqlalchemy.orm import sessionmaker

    from app.db import Base
    from app.geo import point
    from app.models import Area, Incident, IncidentUpdate, Report, Service, User, utc_now

    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.create_all(engine)

    rng = random.Random(42)
    now = utc_now().replace(tzinfo=None)
    municipalities = [f"Municipality {n}" for n in range(1, 6)]

    with sessionmaker(bind=engine)() as session:
        users = [
            User(id=f"u{n}", email=f"u{n}@example.invalid", verified_at=now)
            for n in range(SIZES["users"])
        ]
        users.append(
            User(id="clerk", email="clerk@example.invalid", role="municipality", verified_at=now)
        )
        session.add_all(users)

        areas = [
            Area(
                name=f"Suburb {n}",
                municipality=rng.choice(municipalities),
                location=point(rng.uniform(-34.0, -23.0), rng.uniform(17.0, 32.0)),
            )
            for n in range(SIZES["areas"])
        ]
        session.add_all(areas)
        session.flush()

        categories = ["electricity", "water", "network", "municipal"]
        services = [
            Service(
                name=f"Service {n}",
                category=categories[n % 4],
                source="crowd",
                area_id=areas[n % len(areas)].id,
            )
            for n in range(SIZES["services"])
        ]
        session.add_all(services)
        session.flush()

        incidents = []
        for _ in range(SIZES["incidents"]):
            stage = rng.choice([1, 2, 2, 3, 4, 4, 4])
            started = now - timedelta(minutes=rng.randint(10, 90 * 24 * 60))
            ended = started + timedelta(minutes=rng.randint(20, 600)) if stage == 4 else None
            incidents.append(
                Incident(
                    service_id=rng.choice(services).id,
                    title="Made-up outage",
                    stage=stage,
                    started_at=started,
                    ended_at=ended,
                )
            )
        session.add_all(incidents)
        session.flush()

        for incident in incidents:
            if incident.stage > 1:
                for user in rng.sample(users[: SIZES["users"]], rng.randint(1, 4)):
                    session.add(
                        IncidentUpdate(
                            incident_id=incident.id,
                            user_id=user.id,
                            from_stage=1,
                            to_stage=incident.stage,
                            created_at=incident.started_at,
                        )
                    )
        for _ in range(SIZES["reports"]):
            incident = rng.choice(incidents)
            session.add(
                Report(
                    service_id=incident.service_id,
                    incident_id=incident.id,
                    user_id="u1",
                    description="Made-up report",
                    reporter_hash="x",
                    location=point(rng.uniform(-34.0, -23.0), rng.uniform(17.0, 32.0)),
                    created_at=now,
                )
            )
        session.commit()
        open_incident = next(i.id for i in incidents if i.stage < 4)
        return {"incident_id": open_incident, "area_id": areas[0].id}


def measure(engine, ids: dict) -> tuple[list[dict], dict]:
    """Time each endpoint. Returns the timings and the sizes of the pages."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.main import app
    from app.web import get_db

    factory = sessionmaker(bind=engine)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    client = TestClient(app)
    paths = [
        "/api/incidents?limit=50",
        f"/api/incidents/{ids['incident_id']}",
        "/api/services",
        "/api/areas",
        "/api/municipalities",
        "/api/reports?limit=50",
        "/",
        "/lite",
        "/areas",
        "/municipalities",
        f"/incidents/{ids['incident_id']}",
    ]
    timings = []
    for path in paths:
        for _ in range(WARMUP):
            client.get(path)
        durations = []
        for _ in range(REQUESTS_PER_ENDPOINT):
            started = time.perf_counter()
            response = client.get(path)
            durations.append((time.perf_counter() - started) * 1000)
            if response.status_code != 200:
                raise SystemExit(f"{path} answered {response.status_code}")
        durations.sort()
        timings.append(
            {
                "path": path,
                "p50_ms": round(percentile(durations, 0.5), 1),
                "p95_ms": round(percentile(durations, 0.95), 1),
            }
        )

    sizes = {
        "lite_bytes": len(client.get("/lite").content),
        "home_html_bytes": len(client.get("/").content),
        "leaflet_bytes": sum(
            (ROOT / "app/static/vendor/leaflet" / name).stat().st_size
            for name in ("leaflet.js", "leaflet.css")
        ),
    }
    app.dependency_overrides.clear()
    return timings, sizes


def machine_description() -> str:
    where = "GitHub Actions runner" if os.getenv("GITHUB_ACTIONS") else "local machine"
    return f"{where}, Python {sys.version.split()[0]}, {os.cpu_count()} CPUs"


def render_markdown(results: dict) -> str:
    """The text that goes into the README."""
    t, s, q = results["timings"], results["sizes"], results["tests"]
    lines = [
        f"Measured by `scripts/benchmark.py` on a {results['machine']}, on {results['date']}, "
        f"with {SIZES['incidents']} made-up incidents, {SIZES['reports']} reports and "
        f"{SIZES['areas']} areas in PostGIS. Latency is the app answering in-process with the real "
        f"database and real pages, {REQUESTS_PER_ENDPOINT} requests per page, no network, so real "
        "visitors will see more. Re-run it to refresh these numbers.",
        "",
        "| What | p50 | p95 |",
        "|---|---|---|",
    ]
    lines += [f"| `GET {row['path']}` | {row['p50_ms']} ms | {row['p95_ms']} ms |" for row in t]
    lines += [
        "",
        "| What | Value |",
        "|---|---|",
        f"| Tests | {q['tests']} passing |",
        f"| Line coverage of `app/` | {q['coverage_percent']}% |",
        f"| Test suite time (with coverage) | {q['seconds']} s |",
        f"| `/lite` page size | {s['lite_bytes']} bytes |",
        f"| `/` page size (HTML only) | {s['home_html_bytes']} bytes |",
        f"| Leaflet js + css (self-hosted) | {s['leaflet_bytes']} bytes |",
        "",
        "Not measured by this script, so still blank: Docker image size and monthly AWS cost "
        "(the Terraform has never been applied).",
    ]
    return "\n".join(lines)


def write_readme(markdown: str) -> None:
    text = README.read_text()
    if START_MARK not in text or END_MARK not in text:
        raise SystemExit(f"README.md needs the lines {START_MARK} and {END_MARK}.")
    before, rest = text.split(START_MARK, 1)
    _, after = rest.split(END_MARK, 1)
    README.write_text(f"{before}{START_MARK}\n{markdown}\n{END_MARK}{after}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--write-readme", action="store_true", help="update the README section")
    parser.add_argument("--skip-tests", action="store_true", help="do not run the test suite")
    args = parser.parse_args()

    url = os.getenv("BENCH_DATABASE_URL") or os.getenv("TEST_DATABASE_URL")
    if not url:
        raise SystemExit(
            "Set BENCH_DATABASE_URL or TEST_DATABASE_URL to a PostGIS database. It will be wiped."
        )
    from datetime import date

    from sqlalchemy import create_engine

    tests = {"tests": 0, "coverage_percent": 0.0, "seconds": 0.0}
    if not args.skip_tests:
        tests = run_tests_with_coverage()  # first, because the tests wipe the database too

    engine = create_engine(url)
    ids = seed(engine)
    timings, sizes = measure(engine, ids)
    results = {
        "machine": machine_description(),
        "date": date.today().isoformat(),
        "timings": timings,
        "sizes": sizes,
        "tests": tests,
    }
    markdown = render_markdown(results)
    print(markdown)

    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as handle:
            handle.write("## Benchmark\n\n" + markdown + "\n")
    if args.write_readme:
        write_readme(markdown)
        print("\nREADME.md updated.")


if __name__ == "__main__":
    main()
