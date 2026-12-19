# SA Services Status Tracker

A website that shows which services are down in South Africa (electricity, water, internet and
more) on a map. Anyone can read it. People report problems, and an incident only gets more
trusted when different accounts back it up.

The website says "confirmed by N people". It never says "official", because these are reports
from the public.

## What makes it different

Each of the four ideas below says what the code does today and what is still planned.

1. **Reports grouped into incidents, with confidence from distinct verified people.**
   Done: reports are grouped with PostGIS `ST_ClusterDBSCAN` by service, area (suburb) and
   time: reports of one service that are within about 2 km of each other and no more than 6
   hours apart join one incident, and a restored incident is never reopened. The number on
   the page, "confirmed by N people", counts distinct verified accounts that moved the
   incident forward. Next to it the page shows a low, medium or high confidence level that
   weighs each person by how long their account has been verified and how many of their past
   reports others later backed up. Ten brand-new accounts cannot reach "high". It never says
   "official". Not done: the 2 km and 6 hour limits are my guesses, not tuned on real data.
2. **An estimated time to fix, from past outages.**
   Done: the median time past incidents of the same service (or category) took to resolve,
   shown only when there are at least 3 to learn from. Planned: a machine-learning model
   later. Today there is no ML.
3. **A repair-progress lifecycle that one log can serve a whole street.**
   Done: signed-in verified people move an incident forward through five stages (reported,
   logged, fault finding, technicians fixing, restored) with `advance_stage()`. Each update can
   carry the utility's own reference number and say how the person knows (saw it, a message
   from the utility, the utility's website). The incident page lists the reference numbers
   people have entered so neighbours can quote them. A "Has it been logged?" panel on each
   incident says whether anyone has logged it and how to report it, with a tap-to-call link
   for the Eskom contact centre on electricity incidents. Not done: incidents are tied to a
   suburb, not a street, nothing checks a reference number with the utility, and I have
   not filled in municipality phone numbers because I have not checked them.
4. **A public record, with a free open API and a low-data page.**
   Done: reliability per suburb, a response scorecard per municipality, an open read API
   with no key, and a plain `/lite` page with no scripts. Note: the lite page lists every
   open incident, so it grows with them.

## What it uses

FastAPI, SQLAlchemy 2 with Alembic, PostgreSQL with PostGIS, httpx, pytest, Leaflet with
OpenStreetMap, Docker, GitHub Actions and Terraform (AWS).

## How the rules work

- **Stages only move forward.** An incident goes reported, logged, fault finding, technicians fixing, restored. The only
  code that changes a stage is `advance_stage()` in `app/incidents.py`. It updates the incident and
  adds an `IncidentUpdate` row in one transaction.
- **One update per account per incident.** The database enforces a unique
  `(incident_id, user_id)` pair on `IncidentUpdate`.
- **"Confirmed by N people" is the number of distinct verified accounts** that updated an incident. The confidence level (low, medium, high) adds trust weights from `app/trust.py`.
- **Secrets stay in a local `.env` file** that git ignores. `tests/test_repo_hygiene.py` checks it.

- **Sign-in is by emailed link.** There are no passwords. An account is verified after it uses a link once.
- **Confidence counts distinct verified people.** Automatic status checks never count as people.
- **Rate limits** apply to sign-in links, reports and stage updates, per account and per IP address (IPs are stored hashed).

## Run it on your machine (PowerShell)

1. Start the database: `docker compose up -d db`
2. Create your settings file: `Copy-Item .env.example .env`
3. Install: `python -m venv venv`, then `.\venv\Scripts\Activate.ps1`, then
   `pip install -r requirements.txt -r requirements-dev.txt`
4. Build the tables and add demo data: `alembic upgrade head`, then `python -m app.seed`
5. Start the site: `uvicorn app.main:app --reload`, then open http://localhost:8000
6. Run the tests: `pytest -q`
7. Check the code style: `ruff check .`

## Pages

| Address | What it is |
|---|---|
| `/` | Map and list of open incidents |
| `/incidents/<id>` | One incident, its history, a restoration estimate and the update form |
| `/report` | Report a problem (sign-in needed) |
| `/areas`, `/areas/<id>` | Reliability record per suburb, last 90 days |
| `/municipalities` | Response scorecard per municipality |
| `/signin` | Ask for a sign-in link |
| `/lite` | Plain page, no map or scripts, for slow or costly data |
| `/manifest.webmanifest`, `/sw.js`, `/offline` | Make the site installable and usable offline, see `docs/OFFLINE.md` |
| `/docs` | Interactive description of the open API |
| `/health` | Returns `{"status": "ok"}` |

## Open read API

Everything under `/api` is public, needs no key, and can be read from any website
(`GET` only, no cookies). Answers may be cached for 30 seconds. It comes from public
reports, so it is not an official source. Examples in PowerShell:

```powershell
Invoke-RestMethod "http://localhost:8000/api/incidents?category=electricity&limit=10"
Invoke-RestMethod "http://localhost:8000/api/incidents?stage=restored&since=2026-01-01T00:00:00"
Invoke-RestMethod http://localhost:8000/api/services
Invoke-RestMethod http://localhost:8000/api/areas
Invoke-RestMethod http://localhost:8000/api/municipalities
Invoke-RestMethod "http://localhost:8000/api/reports?service_id=1"
```

Lists take `limit` (1 to 500) and `offset`. Reports never include who sent them.

## Running the status-page poller and admin commands

```powershell
python -m app.admin add-statuspage "GitHub" https://www.githubstatus.com online
python -m app.poller                      # one check by hand
# set POLLER_ENABLED=true in .env to check every few minutes while the site runs
python -m app.admin set-role you@example.com municipality
python -m app.admin set-municipality "Sandton" "City of Johannesburg"
```

## Outage prediction (experiment, synthetic data only)

> **This is a stretch experiment on made-up data.** There is no real outage history yet, so
> everything below uses outages invented by a random generator (`forecast/data.py`). The numbers do
> not say how well real outages can be predicted. The live site does not use this code: nothing in
> `app/` imports it, it is not in the Docker image, and no page, endpoint or table changed.

What it tries to do: for each suburb and day, guess whether an outage will start, in which 4-hour
window, and how long it will last, then compare with the plain baseline (suburb averages and median
length, like the site's "typical time to fix"). The test is walk-forward in time: learn from the
past, test on the next stretch, move forward. Nothing is shuffled and the future is never seen.

Run it: `python scripts/forecast_backtest.py` (add `--write-readme` to refresh the table). It needs
no database. CI runs it and shows the result in the job summary. Once the site has real incidents,
the plan is to feed them in and re-run, and I will not trust any number until then.

<!-- forecast:start -->
**SYNTHETIC DATA. These outages were made up by a random generator, not recorded anywhere. The numbers below show that the code works and how a method behaves on a pattern I planted. They say nothing about how well real outages can be predicted.**

Generator seed 7: 12 made-up suburbs, 540 days from 2025-01-01 to 2026-06-24, 2505 made-up outages. Walk-forward test: the first 270 days are only for learning, then 6 test stretches of up to 45 days, each predicted using only the days before it. 3240 suburb-days were tested; an outage started on 29.6% of them. "Yes, outage today" means a predicted chance of 40% or more (chosen before running, not tuned).

| What | Baseline (suburb averages) | Model | Better is |
|---|---|---|---|
| Precision of "outage today" | 38.3% | 37.7% | higher |
| Recall of "outage today" | 41.3% | 35.9% | higher |
| Brier score of the daily chance | 0.1996 | 0.2004 | lower |
| Right 4-hour window (chance is 16.7%) | 23.8% | 43.1% | higher |
| Duration error, MAE in hours | 1.27 | 1.31 | lower |

**Verdict, computed from the numbers above:** the model is better than the baseline on start window, and is not better on recall of outage days, precision of outage days, Brier score, duration error (MAE). A "not better" can also be a tie or noise.

The baseline is what the live site does today: the suburb's overall rate, the most common window in the whole city, and the suburb's median length. Duration is scored only on days that really had an outage. These figures are for made-up data and only show the code works.
<!-- forecast:end -->

## Push alerts

Free, opt-in browser alerts when an incident in a followed suburb changes stage. Off until you set keys. See [docs/PUSH_ALERTS.md](docs/PUSH_ALERTS.md).

## Deploying

**Start with [`LAUNCH.md`](LAUNCH.md)**: the free path (Neon, Render, Brevo), the settings list, a one-command key check (`python -m app.verify`) and teardown.

The short ordered checklist is [`docs/DEPLOY_CHECKLIST.md`](docs/DEPLOY_CHECKLIST.md). The full first-timer guide (Neon, ESP token, email key, AWS, costs, tear down) is in [`DEPLOY.md`](DEPLOY.md). None of it has been run end to end yet.

The Terraform code in `infra/terraform` describes a small AWS server. It has never been applied
by the people who wrote it. Read `infra/README.md` before you run anything.

## Later ideas

Anything that costs money is in [`BACKLOG.md`](BACKLOG.md) with its cost and benefit, nothing there is bought or switched on.

Why the clustering and trust numbers are what they are, and how they were checked, is in [`docs/TUNING.md`](docs/TUNING.md).

Parked ideas for after v1 is deployed are in [`docs/V2_BACKLOG.md`](docs/V2_BACKLOG.md). None of them are built.

## Measured numbers

Run `python scripts/benchmark.py` to measure the site. It needs a PostGIS database
(`TEST_DATABASE_URL`) and **wipes it**. Add `--write-readme` to refresh this section. CI runs it
on every pull request and shows the table in the job summary.

<!-- benchmark:start -->
Measured by `scripts/benchmark.py` on a GitHub Actions runner, Python 3.13.18, 4 CPUs, on 2026-12-19, with 3000 made-up incidents, 1000 reports and 30 areas in PostGIS. Latency is the app answering in-process with the real database and real pages, 200 requests per page, no network, so real visitors will see more. Re-run it to refresh these numbers.

| What | p50 | p95 |
|---|---|---|
| `GET /api/incidents?limit=50` | 21.8 ms | 24.5 ms |
| `GET /api/incidents/1` | 13.2 ms | 14.8 ms |
| `GET /api/services` | 5.6 ms | 6.0 ms |
| `GET /api/areas` | 62.6 ms | 64.4 ms |
| `GET /api/municipalities` | 29.3 ms | 84.8 ms |
| `GET /api/reports?limit=50` | 6.1 ms | 6.7 ms |
| `GET /` | 30.5 ms | 32.4 ms |
| `GET /lite` | 29.1 ms | 31.7 ms |
| `GET /areas` | 63.5 ms | 65.4 ms |
| `GET /municipalities` | 30.2 ms | 88.3 ms |
| `GET /incidents/1` | 13.9 ms | 15.6 ms |

| What | Value |
|---|---|
| Tests | 269 passing |
| Line coverage of `app/` | 89.0% |
| Test suite time (with coverage) | 24.8 s |
| `/lite` page size | 21720 bytes |
| `/` page size (HTML only) | 43073 bytes |
| Leaflet js + css (self-hosted) | 162358 bytes |

Not measured by this script, so still blank: Docker image size and monthly AWS cost (the Terraform has never been applied).

These numbers were copied from the `benchmark` job of pull request 33's CI run (job 155745715865), not measured on a personal computer.
<!-- benchmark:end -->
