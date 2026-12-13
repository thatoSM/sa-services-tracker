# SA Services Status Tracker

A website that shows which services are down in South Africa (electricity, water, internet and
more) on a map. Anyone can read it. People report problems, and an incident only gets more
trusted when different accounts back it up.

The website says "confirmed by N people". It never says "official", because these are reports
from the public.

## What it uses

FastAPI, SQLAlchemy 2 with Alembic, PostgreSQL with PostGIS, httpx, pytest, Leaflet with
OpenStreetMap, Docker, GitHub Actions and Terraform (AWS).

## How the rules work

- **Stages only move forward.** An incident goes reported, confirmed, fixing, resolved. The only
  code that changes a stage is `advance_stage()` in `app/incidents.py`. It updates the incident and
  adds an `IncidentUpdate` row in one transaction.
- **One update per account per incident.** The database enforces a unique
  `(incident_id, user_id)` pair on `IncidentUpdate`.
- **Confidence is the number of distinct accounts** that updated an incident.
- **Secrets stay in a local `.env` file** that git ignores. `tests/test_repo_hygiene.py` checks it.

Not built yet: login, report submission from the website, and per-account and per-IP rate limits.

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
| `/incidents/<id>` | One incident and its history |
| `/lite` | Plain page, no map or scripts, for slow or costly data |
| `/api/incidents` | The same data as JSON |
| `/health` | Returns `{"status": "ok"}` |

## Deploying

The Terraform code in `infra/terraform` describes a small AWS server. It has never been applied
by the people who wrote it. Read `infra/README.md` before you run anything.

## Measured numbers

These are left blank on purpose. Fill each one in after you measure it yourself, and write the
date, the machine and the command next to it. Do not copy a number from somewhere else.

| What | Value | How to measure |
|---|---|---|
| `/lite` page size | _TBD_ | `(Invoke-WebRequest http://localhost:8000/lite).RawContentLength` |
| `/` page size (HTML only) | _TBD_ | `(Invoke-WebRequest http://localhost:8000/).RawContentLength` |
| Map assets size (Leaflet js and css) | _TBD_ | Browser developer tools, Network tab, reload `/`, read "transferred" |
| `/api/incidents` response time | _TBD_ | `Measure-Command { Invoke-WebRequest http://localhost:8000/api/incidents }`, repeat 20 times |
| Test suite time | _TBD_ | `Measure-Command { pytest -q }` |
| Docker image size | _TBD_ | `docker build -t sa-services-tracker .` then `docker images sa-services-tracker` |
| Monthly AWS cost | _TBD_ | AWS Billing console after one full month |
