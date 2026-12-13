"""Backtest the outage forecaster on SYNTHETIC data and print the numbers.

    python scripts/forecast_backtest.py                 # print a table
    python scripts/forecast_backtest.py --write-readme  # also update the README section

Everything here uses made-up outages. The banner says so on purpose, and so does the README.
This script does not touch the database and does not import anything from app/.
"""

import argparse
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from forecast import SYNTHETIC_WARNING  # noqa: E402
from forecast.backtest import FOLD_DAYS, INITIAL_TRAIN_DAYS, THRESHOLD, Result, run  # noqa: E402
from forecast.data import make_synthetic  # noqa: E402

README = ROOT / "README.md"
START_MARK = "<!-- forecast:start -->"
END_MARK = "<!-- forecast:end -->"
SEED, SUBURBS, DAYS = 7, 12, 540
FIRST_DAY = date(2025, 1, 1)


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def build_report(result: Result, outages: int) -> str:
    m, b = result.model, result.baseline
    last = FIRST_DAY + timedelta(days=DAYS - 1)
    checks = {
        "recall of outage days": (m.recall or 0) > (b.recall or 0),
        "precision of outage days": (m.precision or 0) > (b.precision or 0),
        "Brier score": m.brier_score < b.brier_score,
        "start window": m.window_accuracy > b.window_accuracy,
        "duration error (MAE)": m.mae < b.mae,
    }
    wins = [name for name, better in checks.items() if better]
    losses = [name for name, better in checks.items() if not better]
    verdict = (
        "**Verdict, computed from the numbers above:** the model is better than the baseline on "
        + (", ".join(wins) or "nothing")
        + ", and is not better on "
        + (", ".join(losses) or "nothing")
        + '. A "not better" can also be a tie or noise.'
    )
    lines = [
        f"**{SYNTHETIC_WARNING}**",
        "",
        f"Generator seed {SEED}: {SUBURBS} made-up suburbs, {DAYS} days from {FIRST_DAY} to {last}, "
        f"{outages} made-up outages. Walk-forward test: the first {INITIAL_TRAIN_DAYS} days are only "
        f"for learning, then {len(result.folds)} test stretches of up to {FOLD_DAYS} days, each "
        f"predicted using only the days before it. {m.days} suburb-days were tested; an outage "
        f'started on {pct(result.base_rate)} of them. "Yes, outage today" means a predicted '
        f"chance of {THRESHOLD:.0%} or more (chosen before running, not tuned).",
        "",
        "| What | Baseline (suburb averages) | Model | Better is |",
        "|---|---|---|---|",
        f'| Precision of "outage today" | {pct(b.precision)} | {pct(m.precision)} | higher |',
        f'| Recall of "outage today" | {pct(b.recall)} | {pct(m.recall)} | higher |',
        f"| Brier score of the daily chance | {b.brier_score:.4f} | {m.brier_score:.4f} | lower |",
        f"| Right 4-hour window (chance is {pct(result.window_chance)}) | "
        f"{pct(b.window_accuracy)} | {pct(m.window_accuracy)} | higher |",
        f"| Duration error, MAE in hours | {b.mae:.2f} | {m.mae:.2f} | lower |",
        "",
        verdict,
        "",
        "The baseline is what the live site does today: the suburb's overall rate, the most common "
        "window in the whole city, and the suburb's median length. Duration is scored only on days "
        "that really had an outage. These figures are for made-up data and only show the code works.",
    ]
    return "\n".join(lines)


def write_readme(report: str) -> None:
    text = README.read_text()
    pattern = re.compile(re.escape(START_MARK) + r".*?" + re.escape(END_MARK), re.S)
    if not pattern.search(text):
        sys.exit("README has no forecast markers. Add them first.")
    README.write_text(pattern.sub(lambda _: f"{START_MARK}\n{report}\n{END_MARK}", text))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write-readme", action="store_true")
    args = parser.parse_args()

    outages = make_synthetic(SEED, SUBURBS, DAYS, FIRST_DAY)
    result = run(outages, FIRST_DAY, FIRST_DAY + timedelta(days=DAYS - 1))
    report = build_report(result, len(outages))
    banner = "=" * 78
    print(f"{banner}\n{SYNTHETIC_WARNING}\n{banner}\n")
    print(report)
    if args.write_readme:
        write_readme(report)
        print("\nREADME updated.")


if __name__ == "__main__":
    main()
