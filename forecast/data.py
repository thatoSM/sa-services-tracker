"""Made-up outage history, so the forecasting code can be built and tested before real data exists.

Each suburb gets its own hidden habits: how often outages start, which 4-hour part of the day they
favour, whether weekends are quieter, and how long they last. Some days are "bad spells" (storms)
where outages are three times as likely. The model cannot see the hidden habits, only the history.
"""

import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

BLOCKS = 6  # the day is cut into six 4-hour blocks: 0 is 00:00-04:00, 5 is 20:00-24:00
BLOCK_HOURS = 24 // BLOCKS


@dataclass(frozen=True)
class Outage:
    suburb: str
    start: datetime
    hours: float

    @property
    def block(self) -> int:
        return self.start.hour // BLOCK_HOURS

    @property
    def day(self) -> date:
        return self.start.date()


def _poisson(rng: random.Random, mean: float) -> int:
    """Knuth's method. Fine for the small means used here."""
    limit, k, p = math.exp(-mean), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def make_synthetic(
    seed: int = 7, suburbs: int = 12, days: int = 540, first_day: date = date(2025, 1, 1)
) -> list[Outage]:
    """Return made-up outages for `suburbs` suburbs over `days` days, in time order."""
    rng = random.Random(seed)
    storms = {d for d in range(days) if rng.random() < 0.03}
    storm_days = {d + extra for d in storms for extra in range(3)}  # a storm lasts three days
    outages: list[Outage] = []
    for number in range(suburbs):
        name = f"suburb-{number + 1:02d}"
        rate = rng.uniform(0.15, 0.55)  # outage starts per ordinary day
        favourite = rng.randrange(BLOCKS)
        pull = rng.uniform(0.35, 0.65)  # how strongly outages favour that block
        weekend = rng.uniform(0.4, 1.0)  # weekend rate as a share of the weekday rate
        typical = rng.uniform(1.0, 3.5)  # typical length in hours
        weights = [pull if b == favourite else (1 - pull) / (BLOCKS - 1) for b in range(BLOCKS)]
        for index in range(days):
            day = first_day + timedelta(days=index)
            mean = (
                rate * (weekend if day.weekday() >= 5 else 1.0) * (3 if index in storm_days else 1)
            )
            for _ in range(_poisson(rng, mean)):
                block = rng.choices(range(BLOCKS), weights)[0]
                hour = block * BLOCK_HOURS + rng.random() * BLOCK_HOURS
                hours = max(0.25, rng.lognormvariate(math.log(typical), 0.6))
                if block == 5:
                    hours *= 1.3  # evening outages run longer
                start = datetime(day.year, day.month, day.day) + timedelta(hours=hour)
                outages.append(Outage(name, start, round(hours, 2)))
    outages.sort(key=lambda o: (o.start, o.suburb))
    return outages
