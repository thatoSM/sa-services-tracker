"""Offline-first pieces: the manifest, the service worker, and reports that are sent twice."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models import Report, Service, User
from app.reports import REPORTS_PER_ACCOUNT_PER_HOUR, RateLimited, create_report

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
SANDTON = (-26.1076, 28.0567)


# ---- manifest, service worker and the saved shell -----------------------------------------


def test_manifest_can_be_installed(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    manifest = response.json()
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).status_code == 200
    assert "official" not in json.dumps(manifest).replace("not official", "")


def test_service_worker_is_served_from_the_root_and_never_cached(client):
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert response.headers["service-worker-allowed"] == "/"
    assert response.headers["cache-control"] == "no-cache"


def test_every_file_the_worker_saves_exists(client):
    source = (STATIC / "sw.js").read_text()
    listed = re.search(r"SHELL_FILES = \[(.*?)\];", source, re.S).group(1)
    paths = re.findall(r'"(/[^"]*)"', listed)
    assert "/offline" in paths and len(paths) >= 6
    for path in paths:
        assert client.get(path).status_code == 200, path


def test_worker_never_touches_posts_or_other_sites_except_map_tiles():
    source = (STATIC / "sw.js").read_text()
    assert 'request.method !== "GET"' in source
    assert "tile.openstreetmap.org" in source
    # An opaque tile would cost several megabytes of quota each.
    assert 'mode: "cors"' in source


def test_pages_load_the_offline_script_and_manifest(client):
    for path in ["/", "/report", "/areas", "/offline"]:
        html = client.get(path).text
        assert "/static/offline.js" in html, path
        assert "/manifest.webmanifest" in html, path
    assert 'id="queue-status"' in client.get("/").text


def test_lite_page_stays_script_free_but_links_the_manifest(client):
    html = client.get("/lite").text.lower()
    assert "<script" not in html
    assert "/manifest.webmanifest" in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("name", ["sw.js", "offline.js", "map.js"])
def test_scripts_have_no_syntax_errors(name):
    result = subprocess.run(
        ["node", "--check", str(STATIC / name)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_offline_script_keeps_the_rules_the_server_cannot_see():
    source = (STATIC / "offline.js").read_text()
    assert "MAX_AGE_MS" in source  # old reports are dropped, not sent as news
    assert "MAX_QUEUED" in source
    assert 'form[action="/auth/signout"]' in source  # sign-out wipes saved reports


def test_report_page_has_the_queue_hooks(client, sign_in, people):
    sign_in("alice")
    html = client.get("/report").text
    for hook in ['id="report-form"', 'id="report-result"', 'id="use-my-location"']:
        assert hook in html


# ---- sending the same report twice --------------------------------------------------------


@pytest.fixture
def services(session):
    made = [Service(name=f"Service {n}", category="electricity", source="crowd") for n in range(8)]
    session.add_all(made)
    session.commit()
    return made


def body(service, client_id=None, text="no power"):
    data = {
        "service_id": service.id,
        "description": text,
        "latitude": SANDTON[0],
        "longitude": SANDTON[1],
    }
    if client_id:
        data["client_id"] = client_id
    return data


def count(session):
    return session.scalar(select(func.count()).select_from(Report))


def test_same_client_id_saves_one_report(client, session, services, people, sign_in):
    sign_in("alice")
    first = client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    again = client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    assert first.status_code == 201 and first.json()["duplicate"] is False
    assert again.status_code == 200 and again.json()["duplicate"] is True
    assert again.json()["report_id"] == first.json()["report_id"]
    assert count(session) == 1


def test_a_resend_does_not_use_up_the_rate_limit(client, session, services, people, sign_in):
    sign_in("alice")
    for _ in range(REPORTS_PER_ACCOUNT_PER_HOUR + 3):
        assert client.post("/api/reports", json=body(services[0], "phone-abc-0001")).status_code in (200, 201)
    assert count(session) == 1


def test_new_client_ids_cannot_get_round_the_limits(client, session, services, people, sign_in):
    sign_in("alice")
    codes = [
        client.post("/api/reports", json=body(services[n], f"phone-abc-{n:04d}")).status_code
        for n in range(REPORTS_PER_ACCOUNT_PER_HOUR + 2)
    ]
    assert codes[:REPORTS_PER_ACCOUNT_PER_HOUR] == [201] * REPORTS_PER_ACCOUNT_PER_HOUR
    assert codes[REPORTS_PER_ACCOUNT_PER_HOUR:] == [429, 429]
    assert count(session) == REPORTS_PER_ACCOUNT_PER_HOUR


def test_same_service_cooldown_still_holds_for_queued_reports(client, session, services, people, sign_in):
    sign_in("alice")
    assert client.post("/api/reports", json=body(services[0], "phone-abc-0001")).status_code == 201
    second = client.post("/api/reports", json=body(services[0], "phone-abc-0002"))
    assert second.status_code == 429
    assert "retry-after" in second.headers


def test_client_id_belongs_to_one_account(client, session, services, people, sign_in):
    sign_in("alice")
    client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    sign_in("bob")
    other = client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    assert other.status_code == 201 and other.json()["duplicate"] is False
    assert count(session) == 2


def test_a_resend_never_counts_as_a_second_person(client, session, services, people, sign_in):
    sign_in("alice")
    client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    incident = client.get("/api/incidents").json()[0]
    assert incident["confirmed_by"] == 0  # reports alone never raise "confirmed by N"
    assert count(session) == 1


def test_unsigned_in_resend_is_refused(client, services):
    response = client.post("/api/reports", json=body(services[0], "phone-abc-0001"))
    assert response.status_code == 401


def test_bad_client_id_is_refused(client, services, people, sign_in):
    sign_in("alice")
    for bad in ["short", "has spaces in it", "x" * 65]:
        assert client.post("/api/reports", json=body(services[0], bad)).status_code == 422


def test_report_time_is_when_the_server_got_it(session, services, people):
    user = session.get(User, "alice")
    saved = create_report(session, user, services[0].id, "no power", *SANDTON, "ip1", client_id="phone-abc-0001")
    assert saved.created_at is not None


def test_create_report_returns_the_first_one_for_a_known_client_id(session, services, people):
    user = session.get(User, "alice")
    first = create_report(session, user, services[0].id, "no power", *SANDTON, "ip1", client_id="phone-abc-0001")
    again = create_report(session, user, services[0].id, "no power", *SANDTON, "ip1", client_id="phone-abc-0001")
    assert again.id == first.id
    with pytest.raises(RateLimited):
        create_report(session, user, services[0].id, "no power", *SANDTON, "ip1", client_id="phone-abc-0002")


def test_incident_list_names_the_suburb(client, session, services, people):
    from app.models import Area, Incident

    area = Area(name="Sandton", location="SRID=4326;POINT(28.0567 -26.1076)")
    session.add(area)
    session.flush()
    session.add(Incident(service_id=services[0].id, title="Power out", area_id=area.id))
    session.commit()
    assert client.get("/api/incidents").json()[0]["area"] == "Sandton"
    assert "(Sandton)" in client.get("/lite").text
