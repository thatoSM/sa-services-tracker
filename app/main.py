from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import config
from app.routers import api, areas, auth, municipalities, pages, push, pwa, reports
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


app = FastAPI(
    title="SA Services Status Tracker",
    description=(
        "Open read API. Everything under /api is public, needs no key and can be read from any "
        "website. It is built from reports by the public, so it is not an official source."
    ),
    lifespan=lifespan,
)

# Anyone may read from any website, but no cookies are sent and nothing but GET is allowed.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_credentials=False
)


@app.middleware("http")
async def cache_open_data(request: Request, call_next):
    """Let browsers and proxies reuse open-data answers for 30 seconds."""
    response = await call_next(request)
    if request.method == "GET" and request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "public, max-age=30"
    return response


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(api.router)
app.include_router(auth.router)
app.include_router(areas.router)
app.include_router(municipalities.router)
app.include_router(reports.router)
app.include_router(pwa.router)
app.include_router(pages.router)
app.include_router(push.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Return ok so we can tell the app is running."""
    return {"status": "ok"}
