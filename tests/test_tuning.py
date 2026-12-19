"""Guards on the trust numbers and the tuning scripts, so a later tweak cannot quietly weaken them."""

import importlib.util
from pathlib import Path

from app import trust

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# An incident has four stage changes after "reported" and each account updates once, so at most
# four people can ever count towards it.
MOST_PEOPLE = 4


def test_a_weight_never_goes_above_one():
    assert trust.BASE_WEIGHT + trust.AGE_BONUS + trust.HISTORY_BONUS <= trust.MUNICIPALITY_WEIGHT


def test_brand_new_accounts_alone_can_never_pass_low():
    assert MOST_PEOPLE * trust.BASE_WEIGHT < trust.LOW_BELOW


def test_waiting_alone_can_never_reach_high():
    """Four accounts that only waited the full time must still need a record to reach high."""
    assert MOST_PEOPLE * (trust.BASE_WEIGHT + trust.AGE_BONUS) < trust.HIGH_FROM


def test_a_record_alone_without_waiting_can_never_reach_high():
    assert MOST_PEOPLE * (trust.BASE_WEIGHT + trust.HISTORY_BONUS) < trust.HIGH_FROM


def test_high_is_reachable_by_trusted_people():
    assert MOST_PEOPLE * trust.MUNICIPALITY_WEIGHT >= trust.HIGH_FROM


def test_levels_are_in_order():
    assert 0 < trust.LOW_BELOW < trust.HIGH_FROM


def test_offset_moves_a_point_by_about_the_right_distance():
    tune = load("tune_clustering")
    lat, lon = tune.offset(-26.0, 28.0, 1000, 0)
    assert abs((lat - -26.0) * 111_320 - 1000) < 1
    assert lon == 28.0


def test_every_tuning_scenario_can_be_built_and_has_reports():
    import random

    tune = load("tune_clustering")
    rng = random.Random(1)
    for scenario in tune.SCENARIOS:
        reports = tune.world(rng, scenario)
        assert len(reports) >= 3
