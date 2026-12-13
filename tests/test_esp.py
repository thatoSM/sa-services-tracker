import httpx
import pytest

from app.sources.esp import BASE_URL, EspBudgetError, EspClient


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def make_client(handler, **kwargs) -> EspClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return EspClient(token="fake-token", http=http, **kwargs)


def ok(json, remaining="49"):
    return httpx.Response(
        200,
        json=json,
        headers={
            "x-ratelimit-limit": "50",
            "x-ratelimit-remaining": remaining,
            "x-ratelimit-used": "1",
            "x-ratelimit-reset": "2026-12-14T00:00:00Z",
        },
    )


def test_status_sends_token_and_reads_quota_as_numbers():
    def handler(request):
        assert request.headers["token"] == "fake-token"
        assert str(request.url).startswith(f"{BASE_URL}/status")
        return ok({"status": {"eskom": {"stage": "2"}}})

    status, quota = make_client(handler).get_status()
    assert status["eskom"]["stage"] == "2"
    assert quota["remaining"] == 49 and quota["limit"] == 50


def test_search_areas_sends_text():
    def handler(request):
        assert request.url.path.endswith("/areas_search")
        assert request.url.params["text"] == "sandton"
        return ok({"areas": [{"id": "x", "name": "Sandton", "region": "Johannesburg"}]})

    assert make_client(handler).search_areas("sandton")[0]["name"] == "Sandton"


def test_area_and_schedule_paths_and_ids():
    seen = []

    def handler(request):
        seen.append((request.url.path.rsplit("/", 1)[1], request.url.params["id"]))
        return ok({"name": "x"})

    client = make_client(handler)
    client.get_area("eskde-10")
    client.get_schedule("eskde-10")
    assert seen == [("area", "eskde-10"), ("schedule", "eskde-10")]


def test_same_call_is_cached_and_costs_nothing_the_second_time():
    calls = []

    def handler(request):
        calls.append(1)
        return ok({"status": {}})

    client = make_client(handler, clock=Clock())
    client.get_status()
    client.get_status()
    assert len(calls) == 1
    assert client.credits_left_today() == 49


def test_cache_expires():
    calls = []
    clock = Clock()

    def handler(request):
        calls.append(1)
        return ok({"status": {}})

    client = make_client(handler, clock=clock)
    client.get_status()
    clock.now += 601
    client.get_status()
    assert len(calls) == 2


def test_budget_stops_calls_before_they_are_sent():
    calls = []

    def handler(request):
        calls.append(1)
        return ok({"name": "x"})

    client = make_client(handler, daily_budget=3, clock=Clock())
    client.get_schedule("a")  # 2 credits
    with pytest.raises(EspBudgetError):
        client.get_schedule("b")  # needs 2, only 1 left
    assert len(calls) == 1
    client.get_area("a")  # 1 credit is still fine
    assert client.credits_left_today() == 0


def test_budget_resets_the_next_day():
    clock = Clock()
    client = make_client(lambda r: ok({"status": {}}), daily_budget=1, clock=clock)
    client.get_status()
    assert client.credits_left_today() == 0
    clock.now += 86400
    assert client.credits_left_today() == 1


def test_esp_saying_fewer_credits_are_left_wins_over_our_count():
    client = make_client(lambda r: ok({"status": {}}, remaining="0"), clock=Clock())
    client.get_status()
    assert client.credits_left_today() == 0
    with pytest.raises(EspBudgetError):
        client.search_areas("x")


def test_allowance_costs_nothing_and_reports_the_last_quota():
    calls = []

    def handler(request):
        calls.append(1)
        return ok({"status": {}})

    client = make_client(handler, clock=Clock())
    assert client.allowance()["remaining"] is None
    client.get_status()
    info = client.allowance()
    assert info["remaining"] == 49 and info["budget"] == 50 and len(calls) == 1


def test_odd_quota_headers_become_none():
    response = httpx.Response(200, headers={"x-ratelimit-remaining": "abc"})
    assert EspClient.quota_from(response)["remaining"] is None


def test_http_errors_fail_loudly_and_are_not_cached():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429)

    client = make_client(handler, clock=Clock())
    with pytest.raises(httpx.HTTPStatusError):
        client.get_status()
    with pytest.raises(httpx.HTTPStatusError):
        client.get_status()
    assert len(calls) == 2


def test_missing_token_is_rejected():
    with pytest.raises(ValueError):
        EspClient(token=None)
