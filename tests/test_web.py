import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.geo import point
from app.incidents import advance_stage
from app.main import app
from app.models import Area, Incident, Service
from app.stages import Stage
from app.web import get_db


@pytest.fixture
def client(session):
    """A test browser that uses the same fresh database as the session fixture."""
    factory = sessionmaker(bind=session.get_bind())

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def data(session):
    area = Area(name="Sandton", location=point(-26.1076, 28.0567))
    mapped = Service(name="Sandton power", category="electricity", source="crowd", area=area)
    unmapped = Service(name="Some website", category="online", source="statuspage")
    session.add_all([mapped, unmapped])
    session.flush()
    on_map = Incident(service_id=mapped.id, title="Power out")
    off_map = Incident(service_id=unmapped.id, title="Site down <b>now</b>")
    done = Incident(service_id=mapped.id, title="Old outage")
    session.add_all([on_map, off_map, done])
    session.commit()
    advance_stage(session, on_map.id, "alice", Stage.CONFIRMED, "dark street")
    advance_stage(session, on_map.id, "bob", Stage.FIXING)
    advance_stage(session, done.id, "alice", Stage.RESOLVED)
    return {"on_map": on_map.id, "off_map": off_map.id, "done": done.id}


def test_api_lists_open_incidents_only_by_default(client, data):
    body = client.get("/api/incidents").json()
    assert {i["title"] for i in body} == {"Power out", "Site down <b>now</b>"}


def test_api_can_include_resolved(client, data):
    body = client.get("/api/incidents?include_resolved=true").json()
    assert "Old outage" in {i["title"] for i in body}


def test_api_gives_coordinates_stage_and_confidence(client, data):
    body = {i["id"]: i for i in client.get("/api/incidents").json()}
    mapped = body[data["on_map"]]
    assert (mapped["latitude"], mapped["longitude"]) == (-26.1076, 28.0567)
    assert mapped["stage"] == "fixing"
    assert mapped["confirmed_by"] == 2
    assert mapped["confirmed_label"] == "confirmed by 2 people"

    unmapped = body[data["off_map"]]
    assert unmapped["latitude"] is None
    assert unmapped["confirmed_label"] == "confirmed by 0 people"


def test_api_detail_has_history_and_no_account_ids(client, data):
    response = client.get(f"/api/incidents/{data['on_map']}")
    detail = response.json()
    assert [h["to_stage"] for h in detail["history"]] == ["confirmed", "fixing"]
    assert detail["history"][0]["note"] == "dark street"
    assert "alice" not in response.text and "bob" not in response.text


def test_api_detail_404(client, data):
    assert client.get("/api/incidents/9999").status_code == 404


def test_home_page_lists_incidents_without_javascript(client, data):
    html = client.get("/").text
    assert "Power out" in html
    assert "/static/vendor/leaflet/leaflet.js" in html
    assert "confirmed by 2 people" in html


def test_pages_say_reports_are_not_official(client, data):
    for path in ["/", "/lite"]:
        html = client.get(path).text.lower()
        assert "not an official" in html or "not official" in html
        assert "confirmed by" in html


def test_titles_are_escaped(client, data):
    html = client.get("/lite").text
    assert "<b>now</b>" not in html
    assert "&lt;b&gt;now&lt;/b&gt;" in html


def test_lite_page_has_no_scripts_or_stylesheets(client, data):
    html = client.get("/lite").text.lower()
    assert "<script" not in html
    assert "stylesheet" not in html
    assert len(html.encode()) < 3000


def test_history_page_shows_every_change(client, data):
    html = client.get(f"/incidents/{data['on_map']}").text
    assert "reported &rarr; confirmed" in html or "reported → confirmed" in html
    assert "dark street" in html


def test_history_page_404(client, data):
    assert client.get("/incidents/9999").status_code == 404


def test_vendored_leaflet_is_served(client):
    assert client.get("/static/vendor/leaflet/leaflet.js").status_code == 200
    assert client.get("/static/map.js").status_code == 200
