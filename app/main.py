from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import config
from app.routers import api, areas, auth, municipalities, pages, reports
from app.web import BASE_DIR


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Start the status-page poller when the site starts, if it is switched on."""
    scheduler = None
    if config.POLLER_ENABLED:
        from apscheduler.schedulers.background import BackgroundScheduler

        from app.poller import run_once

        scheduler = BackgroundScheduler()
        scheduler.add_job(run_once, "interval", minutes=config.POLL_MINUTES, max_instances=1)
        scheduler.start()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(title="SA Services Status Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(api.router)
app.include_router(auth.router)
app.include_router(areas.router)
app.include_router(municipalities.router)
app.include_router(reports.router)
app.include_router(pages.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Return ok so we can tell the app is running."""
    return {"status": "ok"}
