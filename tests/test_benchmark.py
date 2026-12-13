import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "benchmark.py"
spec = importlib.util.spec_from_file_location("benchmark", SCRIPT)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


def test_percentile_uses_nearest_rank():
    values = list(range(1, 101))  # 1 to 100
    assert benchmark.percentile(values, 0.5) == 50
    assert benchmark.percentile(values, 0.95) == 95
    assert benchmark.percentile([7], 0.95) == 7


def test_percentile_of_nothing_is_an_error():
    with pytest.raises(ValueError):
        benchmark.percentile([], 0.5)


RESULTS = {
    "machine": "test machine",
    "date": "2026-01-01",
    "timings": [{"path": "/api/x", "p50_ms": 1.5, "p95_ms": 2.5}],
    "sizes": {"lite_bytes": 10, "home_html_bytes": 20, "leaflet_bytes": 30},
    "tests": {"tests": 5, "coverage_percent": 80.0, "seconds": 1.2},
}


def test_markdown_contains_every_number_and_says_where_it_came_from():
    text = benchmark.render_markdown(RESULTS)
    for expected in [
        "test machine",
        "2026-01-01",
        "`GET /api/x` | 1.5 ms | 2.5 ms",
        "5 passing",
        "80.0%",
        "10 bytes",
    ]:
        assert expected in text
    assert "no network" in text


def test_write_readme_replaces_only_the_marked_part(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text(f"before\n{benchmark.START_MARK}\nold\n{benchmark.END_MARK}\nafter\n")
    monkeypatch.setattr(benchmark, "README", readme)
    benchmark.write_readme("new numbers")
    assert (
        readme.read_text()
        == f"before\n{benchmark.START_MARK}\nnew numbers\n{benchmark.END_MARK}\nafter\n"
    )


def test_write_readme_refuses_when_markers_are_missing(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text("no markers here")
    monkeypatch.setattr(benchmark, "README", readme)
    with pytest.raises(SystemExit):
        benchmark.write_readme("x")


def test_the_real_readme_has_the_markers():
    text = (SCRIPT.parent.parent / "README.md").read_text()
    assert benchmark.START_MARK in text and benchmark.END_MARK in text
