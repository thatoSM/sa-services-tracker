"""Two forecasters for one suburb and one day: a baseline and a small model.

Both see only outages that STARTED BEFORE the `as_of` day, so a forecast never uses the future.

Baseline (what the live site's "typical time to fix" does): the suburb's all-time average rate and
the suburb's median duration, and the most common start block across all suburbs.
Model: recent history counts for more (half-life 60 days), the rate depends on weekday versus
weekend, the window is the suburb's own favourite block, and the duration is the median length of
that suburb's outages in the predicted block.
"""

import math
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from forecast.data import BLOCKS, Outage

HALF_LIFE_DAYS = 60
SHRINK_DAYS = (
    20  # how many days of evidence it takes to trust a weekday-specific rate over the overall one
)
MIN_IN_BLOCK = 5  # fewer outages than this in a block and we use the suburb's overall median


@dataclass(frozen=True)
class Forecast:
    probability: float  # chance at least one outage starts that day
    block: int  # the 4-hour block most likely to see it start
    hours: float  # expected length if one happens


def _midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day)


class History:
    """Everything known before `as_of`, grouped by suburb."""

    def __init__(self, outages: list[Outage], first_day: date, as_of: date):
        self.first_day, self.as_of = first_day, as_of
        cutoff = _midnight(as_of)
        self.by_suburb: dict[str, list[Outage]] = {}
        for outage in outages:
            if outage.start < cutoff:
                self.by_suburb.setdefault(outage.suburb, []).append(outage)
        self.days = max((as_of - first_day).days, 1)
        everything = [o for group in self.by_suburb.values() for o in group]
        counts = [0] * BLOCKS
        for o in everything:
            counts[o.block] += 1
        self.global_block = max(range(BLOCKS), key=lambda b: (counts[b], -b))


def baseline(history: History, suburb: str) -> Forecast:
    past = history.by_suburb.get(suburb, [])
    rate = len(past) / history.days
    hours = statistics.median(o.hours for o in past) if past else 2.0
    return Forecast(1 - math.exp(-rate), history.global_block, hours)


def model(history: History, suburb: str, day: date) -> Forecast:
    past = history.by_suburb.get(suburb, [])
    if not past:
        return baseline(history, suburb)
    decay = math.log(2) / HALF_LIFE_DAYS
    weekend = day.weekday() >= 5
    # Decayed number of starts, and decayed number of days, for each kind of day.
    starts = {True: 0.0, False: 0.0}
    weight = {True: 0.0, False: 0.0}
    for offset in range(history.days):
        d = history.first_day + timedelta(days=offset)
        weight[d.weekday() >= 5] += math.exp(-decay * (history.as_of - d).days)
    block_share = [0.5] * BLOCKS  # half a pseudo-outage in every block so none is ever zero
    for o in past:
        w = math.exp(-decay * (history.as_of - o.day).days)
        starts[o.day.weekday() >= 5] += w
        block_share[o.block] += w
    overall = (starts[True] + starts[False]) / max(weight[True] + weight[False], 1e-9)
    rate = (starts[weekend] + SHRINK_DAYS * overall) / (weight[weekend] + SHRINK_DAYS)
    block = max(range(BLOCKS), key=lambda b: (block_share[b], -b))
    in_block = [o.hours for o in past if o.block == block][-20:]
    pool = in_block if len(in_block) >= MIN_IN_BLOCK else [o.hours for o in past]
    return Forecast(1 - math.exp(-rate), block, statistics.median(pool))
