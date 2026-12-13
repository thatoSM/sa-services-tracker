import json
import logging

import httpx
import pytest

from app import config, mail

LINK = "http://localhost:8000/auth/verify?token=abc&x=1"


@pytest.fixture(autouse=True)
def no_providers(monkeypatch):
    monkeypatch.setattr(config, "BREVO_API_KEY", None)
    monkeypatch.setattr(config, "SMTP_HOST", None)
    monkeypatch.setattr(config, "MAIL_FROM", "me@example.com")


def brevo_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_brevo_request_has_the_documented_shape(monkeypatch):
    monkeypatch.setattr(config, "BREVO_API_KEY", "secret-key")
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers["api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "<1@x>"})

    assert mail.send_sign_in_link("a@b.co", LINK, http=brevo_client(handler)) is True
    assert seen["url"] == "https://api.brevo.com/v3/smtp/email"
    assert seen["key"] == "secret-key"
    body = seen["body"]
    assert body["sender"]["email"] == "me@example.com"
    assert body["to"] == [{"email": "a@b.co"}]
    assert body["subject"] and LINK in body["textContent"]
    assert "&amp;x=1" in body["htmlContent"]  # the link is escaped inside the html


def test_brevo_failure_is_logged_without_the_key_or_link(monkeypatch, caplog):
    monkeypatch.setattr(config, "BREVO_API_KEY", "secret-key")
    with caplog.at_level(logging.ERROR, logger="tracker.mail"):
        sent = mail.send_sign_in_link(
            "a@b.co", LINK, http=brevo_client(lambda r: httpx.Response(401))
        )
    assert sent is False
    assert "401" in caplog.text
    assert "secret-key" not in caplog.text and "token=abc" not in caplog.text


def test_brevo_network_error_does_not_crash(monkeypatch):
    monkeypatch.setattr(config, "BREVO_API_KEY", "k")

    def handler(request):
        raise httpx.ConnectError("down")

    assert mail.send_sign_in_link("a@b.co", LINK, http=brevo_client(handler)) is False


def test_brevo_wins_over_smtp(monkeypatch):
    monkeypatch.setattr(config, "BREVO_API_KEY", "k")
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(mail, "_send_smtp", lambda *a: pytest.fail("smtp used"))
    assert (
        mail.send_sign_in_link(
            "a@b.co", LINK, http=brevo_client(lambda r: httpx.Response(201, json={}))
        )
        is True
    )


def test_smtp_is_used_when_no_brevo_key(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.com")
    calls = []
    monkeypatch.setattr(mail, "_send_smtp", lambda to, link: calls.append((to, link)))
    assert mail.send_sign_in_link("a@b.co", LINK) is True
    assert calls == [("a@b.co", LINK)]


def test_smtp_failure_returns_false(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.com")

    def boom(to, link):
        raise OSError("refused")

    monkeypatch.setattr(mail, "_send_smtp", boom)
    assert mail.send_sign_in_link("a@b.co", LINK) is False


def test_no_provider_prints_the_link(caplog):
    with caplog.at_level(logging.WARNING, logger="tracker.mail"):
        assert mail.send_sign_in_link("a@b.co", LINK) is False
    assert LINK in caplog.text
