import httpx
import pytest

from app.sources.esp import EspClient


def make_client(handler) -> EspClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return EspClient(token="fake-token", http=http)


def test_get_status_returns_status_and_quota():
    def handler(request):
        assert request.headers["token"] == "fake-token"
        return httpx.Response(
            200,
            json={"status": {"eskom": {"stage": "2"}}},
            headers={"x-ratelimit-limit": "50", "x-ratelimit-remaining": "49"},
        )

    status, quota = make_client(handler).get_status()
    assert status["eskom"]["stage"] == "2"
    assert quota["remaining"] == "49"


def test_search_areas_sends_text():
    def handler(request):
        assert request.url.params["text"] == "sandton"
        return httpx.Response(200, json={"areas": [{"id": "x", "name": "Sandton"}]})

    assert make_client(handler).search_areas("sandton")[0]["name"] == "Sandton"


def test_http_errors_fail_loudly():
    client = make_client(lambda request: httpx.Response(429))
    with pytest.raises(httpx.HTTPStatusError):
        client.get_status()


def test_missing_token_is_rejected():
    with pytest.raises(ValueError):
        EspClient(token=None)
