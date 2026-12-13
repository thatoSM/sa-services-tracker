"""Walk-forward backtest: train on the past, test on the next stretch, then move forward.

Time-based splits only. Each fold's model is built from outages that started before the fold's
first test day, and tested on the days after. Nothing is shuffled.

For every (suburb, day) in a test stretch we check three things:
- Will an outage start that day? Scored by precision, recall and the Brier score.
- In which 4-hour block does the first one start? Scored by how often the block is right.
- How long does it last? Scored by mean absolute error in hours (MAE), only on days that really
  had an outage.
The threshold for "yes, predict an outage" is fixed at THRESHOLD before running anything.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from forecast.data import BLOCKS, Outage
from forecast.model import Forecast, History, baseline, model

THRESHOLD = 0.4  # fixed in advance, not tuned on the test data
INITIAL_TRAIN_DAYS = 270
FOLD_DAYS = 45


@dataclass
class Tally:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    brier: float = 0.0
    window_right: int = 0
    window_total: int = 0
    abs_error: float = 0.0
    duration_total: int = 0

    def add(self, forecast: Forecast, first: Outage | None) -> None:
        happened = first is not None
        predicted = forecast.probability >= THRESHOLD
        self.tp += predicted and happened
        self.fp += predicted and not happened
        self.fn += (not predicted) and happened
        self.tn += (not predicted) and not happened
        self.brier += (forecast.probability - happened) ** 2
        if first is not None:
            self.window_total += 1
            self.window_right += forecast.block == first.block
            self.duration_total += 1
            self.abs_error += abs(forecast.hours - first.hours)

    @property
    def days(self) -> int:
        return self.tp + self.fp + self.fn + self.tn

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def brier_score(self) -> float:
        return self.brier / self.days

    @property
    def window_accuracy(self) -> float:
        return self.window_right / self.window_total

    @property
    def mae(self) -> float:
        return self.abs_error / self.duration_total


@dataclass
class Result:
    model: Tally = field(default_factory=Tally)
    baseline: Tally = field(default_factory=Tally)
    folds: list[tuple[date, date]] = field(default_factory=list)
    base_rate: float = 0.0
    window_chance: float = 1 / BLOCKS


def fold_starts(first_day: date, last_day: date) -> list[date]:
    """First test day of each fold. Each fold tests FOLD_DAYS days; the last may be shorter."""
    starts, day = [], first_day + timedelta(days=INITIAL_TRAIN_DAYS)
    while day <= last_day:
        starts.append(day)
        day += timedelta(days=FOLD_DAYS)
    return starts


def run(outages: list[Outage], first_day: date, last_day: date) -> Result:
    result = Result()
    suburbs = sorted({o.suburb for o in outages})
    first_outage: dict[tuple[str, date], Outage] = {}
    for o in outages:  # outages are in time order, so the first one stored is the first that day
        first_outage.setdefault((o.suburb, o.day), o)
    for start in fold_starts(first_day, last_day):
        end = min(start + timedelta(days=FOLD_DAYS - 1), last_day)
        history = History(outages, first_day, as_of=start)
        result.folds.append((start, end))
        day = start
        while day <= end:
            for suburb in suburbs:
                truth = first_outage.get((suburb, day))
                result.model.add(model(history, suburb, day), truth)
                result.baseline.add(baseline(history, suburb), truth)
            day += timedelta(days=1)
    result.base_rate = (result.model.tp + result.model.fn) / result.model.days
    return result
