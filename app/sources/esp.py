"""Client for the EskomSePush (ESP) API, version 3.1.

What I checked, and where it came from (I could not open ESP's own Postman page from here, so
this is from ESP's published OpenAPI file for 3.1 and from other people's projects that use it):
- Every request is a GET to https://developer.sepush.co.za/business/3.1/<path> with the token in a
  header called `token`.
- Paths I use: /status, /areas_search?text=..., /area?id=..., /schedule?id=...
- The free plan gives 50 credits a day. A schedule call costs 2 credits (per other users' notes).
  I do not know the exact cost of the other calls, so I count them as 1 and trust the quota
  headers when they say less is left.
- The quota comes back in response headers (x-ratelimit-limit, x-ratelimit-remaining,
  x-ratelimit-used, x-ratelimit-reset). I did not find a separate "allowance" path in the 3.1
  file, so `allowance()` reports what the last response said and costs nothing.

The token comes from ESP_TOKEN in your local .env. Nothing here runs unless you call it.
"""

import time
from datetime import UTC, datetime

import httpx

from app.config import ESP_TOKEN

BASE_URL = "https://developer.sepush.co.za/business/3.1"
DAILY_BUDGET = 50
# Credits per call. Schedule is 2 (reported by other users). The rest are my guess of 1.
COSTS = {"/status": 1, "/areas_search": 1, "/area": 1, "/schedule": 2}
# How long an answer is reused before we spend credits again, in seconds.
CACHE_SECONDS = {"/status": 600, "/areas_search": 86400, "/area": 86400, "/schedule": 3600}


class EspBudgetError(Exception):
    """Raised when a call would go over today's credit budget. No request is sent."""


class EspClient:
    """Talks to ESP. Pass a custom httpx client in tests so no real call is made."""

    def __init__(
        self,
        token: str | None = ESP_TOKEN,
        http: httpx.Client | None = None,
        daily_budget: int = DAILY_BUDGET,
        clock=time.time,
    ):
        if not token:
            raise ValueError("ESP_TOKEN is missing. Put it in your local .env file.")
        self._http = http or httpx.Client(timeout=10)
        self._headers = {"token": token}
        self._budget = daily_budget
        self._clock = clock
        self._day = self._today()
        self._spent = 0
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._last_quota: dict = {"limit": None, "remaining": None, "used": None, "resets_at": None}

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), UTC).strftime("%Y-%m-%d")

    def credits_left_today(self) -> int:
        """Credits this client may still spend today, by its own count and ESP's last answer."""
        if self._today() != self._day:
            self._day, self._spent = self._today(), 0
        left = self._budget - self._spent
        remaining = self._last_quota["remaining"]
        if remaining is not None:
            left = min(left, remaining)
        return max(left, 0)

    def allowance(self) -> dict:
        """What the last response said about the quota, plus our own count. Costs no credits."""
        return {**self._last_quota, "budget": self._budget, "credits_left": self.credits_left_today()}

    def _get(self, path: str, params: dict | None = None) -> dict:
        """Return the JSON for a path. Uses the cache first, then the budget, then the network."""
        key = (path, tuple(sorted((params or {}).items())))
        hit = self._cache.get(key)
        if hit and self._clock() < hit[0]:
            return hit[1]  # type: ignore[return-value]

        cost = COSTS[path]
        if self.credits_left_today() < cost:
            raise EspBudgetError(
                f"{path} costs {cost} credit(s) and only {self.credits_left_today()} are left today"
            )
        response = self._http.get(f"{BASE_URL}{path}", headers=self._headers, params=params)
        self._spent += cost  # a rejected request may still count with ESP, so count it
        self._last_quota = self.quota_from(response)
        response.raise_for_status()
        data = response.json()
        self._cache[key] = (self._clock() + CACHE_SECONDS[path], data)
        return data

    @staticmethod
    def quota_from(response: httpx.Response) -> dict:
        """Read the credit quota from the response headers. Missing or odd values become None."""

        def number(name: str):
            try:
                return int(response.headers[name])
            except (KeyError, ValueError):
                return None

        return {
            "limit": number("x-ratelimit-limit"),
            "remaining": number("x-ratelimit-remaining"),
            "used": number("x-ratelimit-used"),
            "resets_at": response.headers.get("x-ratelimit-reset"),
        }

    def get_status(self) -> tuple[dict, dict]:
        """National and municipal loadshedding status, plus the quota. Cached for 10 minutes."""
        data = self._get("/status")
        return data["status"], self._last_quota

    def search_areas(self, text: str) -> list[dict]:
        """Search ESP areas by name. Each has id, name and region. Cached for a day."""
        return self._get("/areas_search", {"text": text}).get("areas", [])

    def get_area(self, area_id: str) -> dict:
        """Name, province, municipality and schedules for one area. Cached for a day."""
        return self._get("/area", {"id": area_id})

    def get_schedule(self, area_id: str) -> dict:
        """Upcoming loadshedding events for one area. Costs 2 credits. Cached for an hour."""
        return self._get("/schedule", {"id": area_id})


if __name__ == "__main__":
    client = EspClient()
    status, quota = client.get_status()
    print("Eskom stage:", status["eskom"]["stage"])
    print("Quota:", quota)
