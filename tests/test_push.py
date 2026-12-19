"""Web push alerts. No test sends anything over the network: the sender is always replaced."""

import base64
import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException
from sqlalchemy import select

from app import config, push
from app.incidents import advance_stage
from app.models import Area, Incident, PushSubscription, Service
from app.stages import Stage

GOOD_ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def browser_keys() -> dict:
    """Keys shaped like the ones a real browser sends (a P-256 point and 16 random bytes)."""
    point = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return {"p256dh": b64(point), "auth": b64(os.urandom(16))}


@pytest.fixture
def vapid(monkeypatch):
    public, private = push.generate_keys()
    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", public)
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", private)
    return public


@pytest.fixture
def sent(monkeypatch):
    """Run alerts straight away and record them instead of sending."""
    calls = []

    def fake_send_one(sub, message):
        calls.append((sub["endpoint"], message))
        return True

    monkeypatch.setattr(push, "send_one", fake_send_one)
    monkeypatch.setattr(push, "run_in_background", lambda subs, message: push.send_all(subs, message))
    return calls


@pytest.fixture
def suburb(session, incident):
    area = Area(name="Sandton")
    session.add(area)
    session.flush()
    incident.area_id = area.id
    session.commit()
    return area


def follow(session, area, endpoint=GOOD_ENDPOINT):
    keys = browser_keys()
    push.subscribe(session, endpoint, keys["p256dh"], keys["auth"], area.id, "iphash")


# ---- keys and switching on -------------------------------------------------------------------


def test_generated_keys_have_the_right_size():
    public, private = push.generate_keys()
    assert len(base64.urlsafe_b64decode(public + "==")) == 65
    assert len(base64.urlsafe_b64decode(private + "==")) == 32


def test_alerts_are_off_without_keys(client, monkeypatch):
    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", None)
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", None)
    assert client.get("/api/push/public-key").status_code == 503
    body = {"endpoint": GOOD_ENDPOINT, "keys": browser_keys(), "area_id": 1}
    assert client.post("/api/push/subscribe", json=body).status_code == 503


def test_public_key_is_served_but_the_private_key_never_is(client, vapid):
    response = client.get("/api/push/public-key")
    assert response.json() == {"public_key": vapid}
    assert config.VAPID_PRIVATE_KEY not in response.text


def test_real_signing_and_encryption_work_with_generated_keys(vapid, monkeypatch):
    """Runs the real pywebpush code up to the network call, which is replaced by a stub."""
    seen = {}

    class FakeSession:
        def post(self, url, data=None, headers=None, timeout=None):
            seen.update(url=url, headers=headers, size=len(data))

            class Response:
                status_code = 201
                ok = True
                text = ""

            return Response()

    from pywebpush import webpush as real_webpush

    keys = browser_keys()
    real_webpush(
        subscription_info={"endpoint": GOOD_ENDPOINT, "keys": keys},
        data="{}",
        vapid_private_key=config.VAPID_PRIVATE_KEY,
        vapid_claims={"sub": "mailto:me@example.com"},
        requests_session=FakeSession(),
    )
    assert seen["url"] == GOOD_ENDPOINT
    assert seen["headers"]["authorization"].startswith("vapid ")


# ---- subscribe, unsubscribe -------------------------------------------------------------------


def test_subscribe_then_status_then_unsubscribe(client, vapid, suburb):
    body = {"endpoint": GOOD_ENDPOINT, "keys": browser_keys(), "area_id": suburb.id}
    assert client.post("/api/push/subscribe", json=body).status_code == 201
    status = {"endpoint": GOOD_ENDPOINT, "area_id": suburb.id}
    assert client.post("/api/push/status", json=status).json() == {"subscribed": True}

    left = client.post("/api/push/unsubscribe", json=status).json()
    assert left == {"still_following": 0}
    assert client.post("/api/push/status", json=status).json() == {"subscribed": False}


def test_subscribing_twice_keeps_one_row(session, suburb):
    follow(session, suburb)
    follow(session, suburb)
    assert len(session.scalars(select(PushSubscription)).all()) == 1


def test_unsubscribe_one_suburb_leaves_the_others(session, suburb):
    other = Area(name="Rosebank")
    session.add(other)
    session.commit()
    follow(session, suburb)
    follow(session, other)
    assert push.unsubscribe(session, GOOD_ENDPOINT, suburb.id) == 1
    assert push.unsubscribe(session, GOOD_ENDPOINT) == 0


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/abc",  # not https
        "https://127.0.0.1/steal",  # our own machine
        "https://169.254.169.254/latest/meta-data",  # cloud metadata address
        "https://fcm.googleapis.com.evil.example/x",  # looks right, is not
        "https://evil.example/fcm.googleapis.com",
        "https://user@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
    ],
)
def test_endpoints_that_are_not_browser_push_services_are_refused(session, suburb, endpoint):
    keys = browser_keys()
    with pytest.raises(push.PushError):
        push.subscribe(session, endpoint, keys["p256dh"], keys["auth"], suburb.id, "h")


def test_the_big_four_push_services_are_allowed():
    for endpoint in [
        "https://fcm.googleapis.com/fcm/send/x",
        "https://updates.push.services.mozilla.com/wpush/v2/x",
        "https://web.push.apple.com/x",
        "https://wns2-par02p.notify.windows.com/w/?token=x",
    ]:
        push.check_endpoint(endpoint)


def test_bad_keys_and_unknown_suburbs_are_refused(session, suburb):
    keys = browser_keys()
    with pytest.raises(push.PushError):
        push.subscribe(session, GOOD_ENDPOINT, "short", keys["auth"], suburb.id, "h")
    with pytest.raises(push.PushError):
        push.subscribe(session, GOOD_ENDPOINT, keys["p256dh"], keys["auth"], 99999, "h")


def test_one_address_cannot_sign_up_endlessly(session, suburb, monkeypatch):
    monkeypatch.setattr(push, "SUBSCRIBES_PER_IP_PER_HOUR", 3)
    keys = browser_keys()
    for n in range(3):
        endpoint = f"https://fcm.googleapis.com/fcm/send/{n}"
        push.subscribe(session, endpoint, keys["p256dh"], keys["auth"], suburb.id, "same-ip")
    with pytest.raises(push.PushError, match="Too many"):
        push.subscribe(
            session, "https://fcm.googleapis.com/fcm/send/9", keys["p256dh"], keys["auth"],
            suburb.id, "same-ip",
        )


def test_the_rate_limit_answers_429_over_http(client, vapid, suburb, monkeypatch):
    monkeypatch.setattr(push, "SUBSCRIBES_PER_IP_PER_HOUR", 0)
    body = {"endpoint": GOOD_ENDPOINT, "keys": browser_keys(), "area_id": suburb.id}
    assert client.post("/api/push/subscribe", json=body).status_code == 429


def test_one_browser_can_follow_only_a_few_suburbs(session, monkeypatch):
    monkeypatch.setattr(push, "AREAS_PER_BROWSER", 2)
    areas = [Area(name=f"Suburb {n}") for n in range(3)]
    session.add_all(areas)
    session.commit()
    follow(session, areas[0])
    follow(session, areas[1])
    with pytest.raises(push.PushError, match="at most 2"):
        follow(session, areas[2])


def test_subscribe_over_http_rejects_a_bad_endpoint(client, vapid, suburb):
    body = {"endpoint": "https://evil.example/x", "keys": browser_keys(), "area_id": suburb.id}
    assert client.post("/api/push/subscribe", json=body).status_code == 400


# ---- sending on a stage change ----------------------------------------------------------------


@pytest.mark.usefixtures("people")
def test_stage_change_alerts_followers_of_that_suburb_only(session, incident, suburb, vapid, sent):
    other = Area(name="Soweto")
    session.add(other)
    session.commit()
    follow(session, suburb, "https://fcm.googleapis.com/fcm/send/near")
    follow(session, other, "https://fcm.googleapis.com/fcm/send/far")

    advance_stage(session, incident.id, "alice", Stage.LOGGED)

    assert [endpoint for endpoint, _ in sent] == ["https://fcm.googleapis.com/fcm/send/near"]
    message = sent[0][1]
    assert message["title"] == "Power out in Sandton"
    assert "logged" in message["body"] and "confirmed by 1 person" in message["body"]
    assert message["url"] == f"/incidents/{incident.id}"
    assert "official" not in message["body"].lower().replace("not official", "")


@pytest.mark.usefixtures("people")
def test_every_new_stage_sends_a_new_alert(session, incident, suburb, vapid, sent):
    follow(session, suburb)
    advance_stage(session, incident.id, "alice", Stage.LOGGED)
    advance_stage(session, incident.id, "bob", Stage.RESTORED)
    assert len(sent) == 2
    assert "restored" in sent[1][1]["body"] and "2 people" in sent[1][1]["body"]


@pytest.mark.usefixtures("people")
def test_a_refused_stage_change_sends_nothing(session, incident, suburb, vapid, sent):
    follow(session, suburb)
    advance_stage(session, incident.id, "alice", Stage.TECHNICIANS_FIXING)
    sent.clear()
    with pytest.raises(Exception):
        advance_stage(session, incident.id, "bob", Stage.LOGGED)  # backwards
    with pytest.raises(Exception):
        advance_stage(session, incident.id, "mallory", Stage.RESTORED)  # not verified
    assert sent == []


@pytest.mark.usefixtures("people")
def test_nothing_is_sent_when_alerts_are_off(session, incident, suburb, monkeypatch, sent):
    follow(session, suburb)
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", None)
    advance_stage(session, incident.id, "alice", Stage.LOGGED)
    assert sent == []


@pytest.mark.usefixtures("people")
def test_a_failing_push_never_breaks_the_stage_change(session, incident, suburb, vapid, monkeypatch):
    follow(session, suburb)

    def boom(subs, message):
        raise RuntimeError("push service down")

    monkeypatch.setattr(push, "run_in_background", boom)
    advance_stage(session, incident.id, "alice", Stage.LOGGED)
    assert session.get(Incident, incident.id).stage == Stage.LOGGED


@pytest.mark.usefixtures("people")
def test_incident_without_its_own_suburb_uses_the_services(session, vapid, sent):
    area = Area(name="Fourways")
    session.add(area)
    session.flush()
    service = Service(name="Fourways grid", category="electricity", source="crowd", area_id=area.id)
    session.add(service)
    session.flush()
    new = Incident(service_id=service.id, title="Dark street")
    session.add(new)
    session.commit()
    follow(session, area)
    advance_stage(session, new.id, "alice", Stage.LOGGED)
    assert len(sent) == 1


# ---- the sender itself ------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


def failing(status):
    def fake(**kwargs):
        raise WebPushException("nope", response=FakeResponse(status))

    return fake


SUB = {"endpoint": GOOD_ENDPOINT, "p256dh": "x", "auth": "y"}
MESSAGE = {"incident_id": 7, "title": "t", "body": "b"}


def test_send_one_reports_gone_subscriptions(monkeypatch, vapid):
    monkeypatch.setattr(push, "webpush", failing(410))
    assert push.send_one(SUB, MESSAGE) is False
    monkeypatch.setattr(push, "webpush", failing(404))
    assert push.send_one(SUB, MESSAGE) is False


def test_send_one_keeps_subscriptions_on_temporary_errors(monkeypatch, vapid):
    monkeypatch.setattr(push, "webpush", failing(500))
    assert push.send_one(SUB, MESSAGE) is True

    def explode(**kwargs):
        raise ConnectionError("offline")

    monkeypatch.setattr(push, "webpush", explode)
    assert push.send_one(SUB, MESSAGE) is True


def test_send_one_sets_the_topic_and_expiry(monkeypatch, vapid):
    seen = {}
    monkeypatch.setattr(push, "webpush", lambda **kw: seen.update(kw))
    assert push.send_one(SUB, MESSAGE) is True
    assert seen["headers"] == {"Topic": "incident-7"}
    assert seen["ttl"] == push.TTL_SECONDS


def test_gone_subscriptions_are_forgotten(session, suburb, monkeypatch):
    follow(session, suburb, "https://fcm.googleapis.com/fcm/send/dead")
    follow(session, suburb, "https://fcm.googleapis.com/fcm/send/alive")
    monkeypatch.setattr(push, "send_one", lambda sub, message: "alive" in sub["endpoint"])
    subs = [
        {"endpoint": e, "p256dh": "x", "auth": "y"}
        for e in session.scalars(select(PushSubscription.endpoint)).all()
    ]
    dead = push.send_all(subs, MESSAGE)
    push.forget(session, dead)
    left = session.scalars(select(PushSubscription.endpoint)).all()
    assert left == ["https://fcm.googleapis.com/fcm/send/alive"]


# ---- pages and files --------------------------------------------------------------------------


def test_suburb_page_has_the_opt_in_button_and_no_auto_prompt(client, suburb):
    html = client.get(f"/areas/{suburb.id}").text
    assert 'id="push-box"' in html and f'data-area-id="{suburb.id}"' in html
    assert "/static/push.js" in html
    assert "not official" in html


def test_offline_worker_loads_the_alert_handler_and_saves_the_button_script():
    from pathlib import Path

    static = Path(__file__).resolve().parent.parent / "app/static"
    worker = (static / "sw.js").read_text()
    assert 'importScripts("/static/push-sw.js")' in worker
    assert '"/static/push.js"' in worker  # so the suburb page still works with no signal
    handler = (static / "push-sw.js").read_text()
    assert "showNotification" in handler and "notificationclick" in handler


def test_push_script_only_asks_permission_after_a_click():
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / "app/static/push.js").read_text()
    before_click = text.split('button.addEventListener("click"')[0]
    assert "requestPermission" not in before_click
