from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routers import api, auth, pages, reports
from app.web import BASE_DIR

app = FastAPI(title="SA Services Status Tracker")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(api.router)
app.include_router(auth.router)
app.include_router(reports.router)
app.include_router(pages.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Return ok so we can tell the app is running."""
    return {"status": "ok"}
