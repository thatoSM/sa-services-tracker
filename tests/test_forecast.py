"""Tests for the outage forecasting experiment. They need no database."""

import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from forecast import SYNTHETIC_WARNING
from forecast.backtest import THRESHOLD, Tally, fold_starts, run
from forecast.data import Outage, make_synthetic
from forecast.model import Forecast, History, baseline, model

ROOT = Path(__file__).resolve().parent.parent
FIRST = date(2025, 1, 1)


def test_synthetic_data_is_repeatable_and_in_time_order():
    a = make_synthetic(seed=3, suburbs=4, days=120)
    b = make_synthetic(seed=3, suburbs=4, days=120)
    assert a == b and a
    assert [o.start for o in a] == sorted(o.start for o in a)
    assert make_synthetic(seed=4, suburbs=4, days=120) != a
    assert all(o.hours >= 0.25 for o in a)


def test_folds_move_forward_and_never_overlap():
    starts = fold_starts(FIRST, FIRST + timedelta(days=539))
    assert starts[0] == FIRST + timedelta(days=270)
    assert starts == sorted(starts) and len(set(starts)) == len(starts)
    result = run(make_synthetic(days=540), FIRST, FIRST + timedelta(days=539))
    for (s1, e1), (s2, _) in zip(result.folds, result.folds[1:]):
        assert e1 < s2  # a test stretch ends before the next starts
    assert result.folds[0][0] > FIRST + timedelta(days=269)  # learning comes before testing


def outage(day: date, hour: int, hours: float = 2.0, suburb: str = "a") -> Outage:
    return Outage(suburb, datetime(day.year, day.month, day.day, hour), hours)


def test_a_forecast_never_uses_outages_from_the_future():
    as_of = FIRST + timedelta(days=100)
    past = [outage(FIRST + timedelta(days=d), 6) for d in range(0, 100, 3)]
    future_noise = [outage(as_of + timedelta(days=d), 22, 9.0) for d in range(0, 30)]
    clean = History(past, FIRST, as_of)
    peeked = History(past + future_noise, FIRST, as_of)
    assert model(clean, "a", as_of) == model(peeked, "a", as_of)
    assert baseline(clean, "a") == baseline(peeked, "a")


def test_outage_that_starts_on_the_as_of_day_is_not_yet_known():
    as_of = FIRST + timedelta(days=50)
    history = History([outage(as_of, 10)], FIRST, as_of)
    assert history.by_suburb == {}


def test_model_finds_the_favourite_window_and_baseline_cannot():
    as_of = FIRST + timedelta(days=200)
    # Suburb a always starts at 18:00 (block 4). Suburb b always starts at 02:00 (block 0).
    outages = [outage(FIRST + timedelta(days=d), 18, suburb="a") for d in range(0, 200, 2)]
    outages += [outage(FIRST + timedelta(days=d), 2, suburb="b") for d in range(1, 200, 2)]
    history = History(sorted(outages, key=lambda o: o.start), FIRST, as_of)
    assert model(history, "a", as_of).block == 4
    assert model(history, "b", as_of).block == 0
    assert baseline(history, "a").block == baseline(history, "b").block  # one block for everyone


def test_precision_and_recall_arithmetic():
    tally = Tally()
    yes, no = Forecast(THRESHOLD + 0.1, 0, 1.0), Forecast(THRESHOLD - 0.1, 0, 1.0)
    happened = outage(FIRST, 1)
    tally.add(yes, happened)  # true positive
    tally.add(yes, None)  # false positive
    tally.add(no, happened)  # false negative
    tally.add(no, None)  # true negative
    assert (tally.tp, tally.fp, tally.fn, tally.tn) == (1, 1, 1, 1)
    assert tally.precision == 0.5 and tally.recall == 0.5
    assert tally.days == 4


def test_mae_and_window_accuracy_only_count_days_with_an_outage():
    tally = Tally()
    tally.add(Forecast(0.5, 0, 3.0), outage(FIRST, 1, hours=2.0))  # right block, off by 1 hour
    tally.add(Forecast(0.5, 5, 5.0), outage(FIRST, 1, hours=2.0))  # wrong block, off by 3
    tally.add(Forecast(0.9, 0, 9.0), None)  # no outage: not counted in either
    assert tally.mae == 2.0
    assert tally.window_accuracy == 0.5


def test_precision_is_none_when_nothing_was_predicted():
    tally = Tally()
    tally.add(Forecast(0.0, 0, 1.0), None)
    assert tally.precision is None and tally.recall is None


def test_whole_backtest_runs_and_numbers_are_sane():
    result = run(make_synthetic(days=540), FIRST, FIRST + timedelta(days=539))
    assert result.model.days == result.baseline.days > 1000
    assert 0 < result.base_rate < 1
    for tally in (result.model, result.baseline):
        assert 0 <= tally.brier_score <= 1 and tally.mae > 0
        assert 0 <= tally.window_accuracy <= 1


def test_the_script_prints_the_synthetic_warning_first():
    done = subprocess.run(
        [sys.executable, "scripts/forecast_backtest.py"], cwd=ROOT, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    head = done.stdout.splitlines()[1]
    assert head == SYNTHETIC_WARNING
    assert "Verdict, computed from the numbers above" in done.stdout


def test_readme_labels_the_section_as_synthetic_and_matches_the_script():
    readme = (ROOT / "README.md").read_text()
    section = readme.split("<!-- forecast:start -->")[1].split("<!-- forecast:end -->")[0]
    assert SYNTHETIC_WARNING in section
    head = readme.split("## Outage prediction")[1][:600]
    assert "made-up data" in head and "does not use this code" in head
    done = subprocess.run(
        [sys.executable, "scripts/forecast_backtest.py"], cwd=ROOT, capture_output=True, text=True
    )
    assert section.strip() in done.stdout  # the README table is not stale


def test_the_live_site_never_imports_the_forecast_package():
    for path in (ROOT / "app").rglob("*.py"):
        assert not re.search(r"^\s*(from|import)\s+forecast\b", path.read_text(), re.M), path
    assert "forecast" not in (ROOT / "Dockerfile").read_text()
