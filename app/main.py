from fastapi import FastAPI

app = FastAPI(title="SA Services Status Tracker")


@app.get("/health")
def health() -> dict[str, str]:
    """Return ok so we can tell the app is running."""
    return {"status": "ok"}
