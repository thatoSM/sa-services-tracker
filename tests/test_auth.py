from datetime import timedelta

import pytest
from sqlalchemy import select

from app import auth
from app.models import MagicLink, User


@pytest.fixture
def sent(monkeypatch):
    """Catch the sign-in links instead of emailing them."""
    links = []
    monkeypatch.setattr("app.routers.auth.send_sign_in_link", lambda to, link: links.append((to, link)))
    return links


def ask(client, email="Thato@Example.com"):
    return client.post("/auth/request", data={"email": email})


def test_link_is_emailed_and_token_is_not_shown_on_the_page(client, session, sent):
    response = ask(client)
    assert response.status_code == 200
    assert len(sent) == 1
    token = sent[0][1].split("token=")[1]
    assert token not in response.text


def test_only_a_hash_of_the_token_is_stored(client, session, sent):
    ask(client)
    token = sent[0][1].split("token=")[1]
    link = session.scalars(select(MagicLink)).one()
    assert link.token_hash != token
    assert link.token_hash == auth.hash_token(token)


def test_link_signs_you_in_and_verifies_the_account(client, session, sent):
    ask(client)
    response = client.get(sent[0][1].replace("http://localhost:8000", ""), follow_redirects=False)
    assert response.status_code == 303
    assert "session=" in response.headers["set-cookie"]
    assert "httponly" in response.headers["set-cookie"].lower()

    user = session.scalars(select(User)).one()
    assert user.email == "thato@example.com"
    assert user.verified_at is not None
    assert "thato@example.com" in client.get("/").text


def test_link_works_only_once(client, session, sent):
    ask(client)
    path = sent[0][1].replace("http://localhost:8000", "")
    assert client.get(path, follow_redirects=False).status_code == 303
    assert client.get(path, follow_redirects=False).status_code == 400


def test_expired_link_is_refused(session):
    now = auth._naive_now()
    token = auth.create_magic_link(session, "a@example.com", "ip1", now=now)
    with pytest.raises(auth.AuthError):
        auth.use_magic_link(session, token, now=now + auth.LINK_LIFETIME + timedelta(seconds=1))


def test_made_up_token_is_refused(client, session):
    assert client.get("/auth/verify?token=nonsense").status_code == 400


def test_unverified_account_is_not_signed_in_by_a_cookie(session):
    user = User(id="u1", email="x@example.com")
    session.add(user)
    session.commit()
    assert auth.user_from_cookie(session, auth.make_session_cookie(user)) is None


def test_tampered_cookie_is_refused(session):
    assert auth.user_from_cookie(session, "u1.garbage.signature") is None


def test_bad_email_is_refused(client, sent):
    assert ask(client, "not-an-email").status_code == 400
    assert sent == []


def test_per_email_limit(client, session, sent):
    for _ in range(auth.LINKS_PER_EMAIL_PER_HOUR):
        assert ask(client).status_code == 200
    blocked = ask(client)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    assert len(sent) == auth.LINKS_PER_EMAIL_PER_HOUR


def test_per_ip_limit(client, session, sent):
    for number in range(auth.LINKS_PER_IP_PER_HOUR):
        assert ask(client, f"person{number}@example.com").status_code == 200
    assert ask(client, "one-more@example.com").status_code == 429


def test_limits_reset_after_an_hour(session):
    start = auth._naive_now() - timedelta(hours=2)
    for _ in range(auth.LINKS_PER_EMAIL_PER_HOUR):
        auth.create_magic_link(session, "a@example.com", "ip1", now=start)
    assert auth.create_magic_link(session, "a@example.com", "ip1")  # no error


def test_signout_clears_the_cookie(client, session, sent):
    ask(client)
    client.get(sent[0][1].replace("http://localhost:8000", ""))
    client.post("/auth/signout")
    assert "Sign in" in client.get("/").text


def test_ip_is_stored_hashed(session):
    auth.create_magic_link(session, "a@example.com", auth.hash_ip("203.0.113.9"))
    stored = session.scalars(select(MagicLink)).one().ip_hash
    assert "203.0.113.9" not in stored
