import httpx

from app.config import ESP_TOKEN

BASE_URL = "https://developer.sepush.co.za/business/3.1"
HEADERS = {"token": ESP_TOKEN}


def _get(path: str, params: dict | None = None) -> httpx.Response:
    """Send a GET request to the ESP API and fail loudly on errors."""
    response = httpx.get(f"{BASE_URL}{path}", headers=HEADERS, params=params, timeout=10)
    response.raise_for_status()
    return response


def quota_from(response: httpx.Response) -> dict:
    """Read the API credit quota from the response headers."""
    return {
        "limit": response.headers.get("x-ratelimit-limit"),
        "remaining": response.headers.get("x-ratelimit-remaining"),
        "resets_at": response.headers.get("x-ratelimit-reset"),
    }


def get_status() -> tuple[dict, dict]:
    """Return national and municipal loadshedding status plus quota. Costs 1 credit."""
    response = _get("/status")
    return response.json()["status"], quota_from(response)


def search_areas(text: str) -> list[dict]:
    """Search ESP areas by name. Costs 1 credit."""
    return _get("/areas_search", {"text": text}).json()["areas"]


if __name__ == "__main__":
    status, quota = get_status()
    print("Eskom stage:", status["eskom"]["stage"])
    print("Quota:", quota)