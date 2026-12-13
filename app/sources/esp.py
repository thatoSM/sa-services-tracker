"""Client for the EskomSePush (ESP) API. Every call costs API credits."""

import httpx

from app.config import ESP_TOKEN

BASE_URL = "https://developer.sepush.co.za/business/3.1"


class EspClient:
    """Talks to ESP. Pass a custom httpx client in tests so no real call is made."""

    def __init__(self, token: str | None = ESP_TOKEN, http: httpx.Client | None = None):
        if not token:
            raise ValueError("ESP_TOKEN is missing. Put it in your local .env file.")
        self._http = http or httpx.Client(timeout=10)
        self._headers = {"token": token}

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        """Send a GET request and fail loudly on errors."""
        response = self._http.get(f"{BASE_URL}{path}", headers=self._headers, params=params)
        response.raise_for_status()
        return response

    @staticmethod
    def quota_from(response: httpx.Response) -> dict:
        """Read the API credit quota from the response headers."""
        return {
            "limit": response.headers.get("x-ratelimit-limit"),
            "remaining": response.headers.get("x-ratelimit-remaining"),
            "resets_at": response.headers.get("x-ratelimit-reset"),
        }

    def get_status(self) -> tuple[dict, dict]:
        """Return national and municipal loadshedding status plus quota. Costs 1 credit."""
        response = self._get("/status")
        return response.json()["status"], self.quota_from(response)

    def search_areas(self, text: str) -> list[dict]:
        """Search ESP areas by name. Costs 1 credit."""
        return self._get("/areas_search", {"text": text}).json()["areas"]


if __name__ == "__main__":
    status, quota = EspClient().get_status()
    print("Eskom stage:", status["eskom"]["stage"])
    print("Quota:", quota)
