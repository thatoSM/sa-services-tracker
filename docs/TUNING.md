# Tuning the clustering and trust numbers

This page says why each number is what it is, how it was checked, and what is still a guess.
There are no real users yet, so every check below uses made-up data. These numbers are sensible
starting points, not proven ones. Re-check them when real reports exist.

## Clustering (`app/clustering.py`)

Reports about the same service in the same suburb become one incident when they are close in
time (`CLUSTER_GAP`) and close on the map (`CLUSTER_RADIUS`, chained).

| Number | Value | Why |
|---|---|---|
| `CLUSTER_RADIUS` | 2000 map units, about 1.7 km on the ground | Joins reports from one neighbourhood, keeps places 3 km or more apart separate. |
| `CLUSTER_GAP` | 6 hours | A big fault can go hours between reports and is still one outage. A new outage the next day is a new incident. |

### How it was checked

`python scripts/tune_clustering.py` builds made-up suburbs with a known right answer and runs the
real clustering query with 6 radii and 5 gaps (150 suburbs per scenario, fixed random seed). It
scores each setting by how many pairs of reports it put together or apart correctly (f1, 1.0 is
perfect). The four scenarios:

1. one short outage, reports over 1 to 3 hours
2. one long outage, reports spread over 6 to 14 hours
3. two outages at the same time, 3 to 6 km apart
4. the same place hit again 10 to 30 hours later

Worst-scenario f1 (the number that matters, because a setting is only as good as its worst case):

| radius \ gap | 4 h | 6 h | 8 h | 12 h |
|---|---|---|---|---|
| 1000 | 0.750 | 0.750 | 0.750 | 0.735 |
| 1500 | 0.937 | 0.949 | 0.949 | 0.892 |
| **2000** | 0.952 | **0.964** | 0.964 | 0.931 |
| 3000 | 0.858 | 0.858 | 0.858 | 0.858 |
| 5000 | 0.655 | 0.655 | 0.655 | 0.655 |

What this showed:

- 2000 and 6 hours had the best worst case (0.964). They stay as they are.
- Radius matters most. Below 1500 one outage is split into several incidents. Above 3000 two
  outages in the same suburb merge. Anything from 1500 to 2000 is fine; 2000 had the edge.
- Gap: 6 and 8 hours score the same in the worst case, 8 is a hair better on long outages
  (0.999 against 0.990 in scenario 2) but 12 hours starts to glue the next day's outage onto
  yesterday's (scenario 4 drops to 0.93). 6 hours keeps more margin on that side, and a later
  report from the same outage still joins an open incident, so a short split costs little.

Limits of this check: the made-up reports scatter evenly around one centre with a spread of
600 m. Real reports cluster on towns and roads, and real outages are not round. The reports per
outage (3 to 9) are also a guess.

## Trust (`app/trust.py`)

Confidence is the sum of each distinct verified person's weight. A weight is 0.2 for a brand-new
account, plus up to 0.4 for age (full after 30 days), plus up to 0.4 for past reports that
someone else backed (full after 5). A municipality account is 1.0, automatic checks are 0.
Levels: low under 1.5, high from 3.5, medium in between.

An incident has four stage changes after "reported" and each account updates once, so at most
four people can ever count. That limit is what the levels have to be judged against.
(Earlier notes spoke of "ten new accounts adding up to 2.0". That cannot happen, four is the
most. The real number for four brand-new accounts is 0.8.)

`python scripts/tune_trust.py` prints what each kind of group reaches:

| Who updated the incident | Score | Level |
|---|---|---|
| 4 brand-new accounts (the cheap fake) | 0.8 | low |
| 4 accounts that waited 30 days, no record | 2.4 | medium |
| 4 accounts with no wait but 5 backed reports each | 2.4 | medium |
| 4 accounts, 30 days and 2 backed reports each | 3.04 | medium |
| 4 accounts, 30 days and 5 backed reports each | 4.0 | high |
| 2 trusted residents | 2.0 | medium |
| 3 trusted residents | 3.0 | medium |
| 1 municipality and 2 trusted residents | 3.0 | medium |

Decision: the numbers stay as they are. Reasons:

- Anything looser would let patient fake accounts reach "high" more cheaply. The rule is that
  waiting alone, or a record alone, must never be enough for "high". `tests/test_tuning.py`
  checks this, so a later tweak that breaks it fails the tests.
- "High" needs three or four people with a real record. That is rare, and meant to be rare.
- Cost of the choice: honest early users cannot produce "high" for the first month. The count
  "confirmed by N people" is always shown next to the level, so nobody is left without
  information.

Known weakness, not fixed: four accounts that wait 30 days reach "medium" with no record. That
costs the attacker four verified email addresses and a month. A second weakness is accounts
that back each other's reports to build a record. Fixing either needs real data on how people
behave, so it stays on the list for after launch.

## Re-running

```powershell
python scripts/tune_clustering.py   # needs TEST_DATABASE_URL, wipes that database
python scripts/tune_trust.py        # no database needed
```
