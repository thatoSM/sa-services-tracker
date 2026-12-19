"""Print what confidence level different groups of people would reach with the current trust numbers.

    python scripts/tune_trust.py

It needs no database. It uses the real weight_for and level_for from app/trust.py, so the table
changes when the numbers in app/trust.py change. The reasoning is in docs/TUNING.md.

An incident has four stage changes after "reported" (logged, fault finding, technicians fixing,
restored) and each account may update once, so at most four people can ever count.
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NOW = datetime(2026, 1, 1)


def main() -> None:
    from app import trust
    from app.models import User

    def person(days: float, confirmed: int, role: str = "resident") -> float:
        user = User(id="x", email="x@example.invalid", role=role, verified_at=NOW - timedelta(days=days))
        return trust.weight_for(user, confirmed, NOW)

    groups = {
        "4 brand-new accounts (the cheap fake)": [person(0, 0)] * 4,
        "4 accounts waited 30 days, no record": [person(30, 0)] * 4,
        "4 accounts, no wait, 5 confirmed reports each": [person(0, 5)] * 4,
        "4 accounts waited 30 days, 2 confirmed reports each": [person(30, 2)] * 4,
        "4 accounts waited 30 days, 5 confirmed reports each": [person(30, 5)] * 4,
        "2 trusted residents": [person(60, 9)] * 2,
        "3 trusted residents": [person(60, 9)] * 3,
        "1 municipality + 2 trusted residents": [person(0, 0, "municipality")] + [person(60, 9)] * 2,
        "1 new resident + 1 trusted resident": [person(0, 0), person(60, 9)],
    }
    print(f"low below {trust.LOW_BELOW}, high from {trust.HIGH_FROM}\n")
    for name, weights in groups.items():
        score = round(sum(weights), 2)
        print(f"{name:<55} score {score:<5} level {trust.level_for(score, len(weights))}")

    print("\nThe most that one account can ever weigh:", person(10_000, 10_000))
    print("The most that four residents can reach:", round(4 * person(10_000, 10_000), 2))


if __name__ == "__main__":
    main()
