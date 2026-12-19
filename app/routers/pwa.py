"""The files that make the site installable and usable offline: manifest, service worker, fallback."""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from app.web import BASE_DIR, templates

router = APIRouter()

MANIFEST = {
    "name": "SA Services Status Tracker",
    "short_name": "SA Status",
    "description": "Which services are down near you. Reports come from the public and are not official.",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#ffffff",
    "theme_color": "#1b3a57",
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
    ],
    "shortcuts": [
        {"name": "Report a problem", "url": "/report"},
        {"name": "Low-data version", "url": "/lite"},
    ],
}


@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest() -> JSONResponse:
    return JSONResponse(MANIFEST, media_type="application/manifest+json")


@router.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    """Served from the site root so it may control every page. Never cached, so updates arrive."""
    return FileResponse(
        BASE_DIR / "static" / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@router.get("/offline", response_class=HTMLResponse, include_in_schema=False)
def offline_page(request: Request):
    """Shown when there is no signal and the page was never saved on this phone."""
    return templates.TemplateResponse(request, "offline.html", {"user": None})
