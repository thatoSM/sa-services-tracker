import pytest

from app.geo import point
from app.incidents import advance_stage
from app.models import Area, Incident, Service
from app.stages import Stage

pytestmark = pytest.mark.usefixtures("people")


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
    advance_stage(session, on_map.id, "alice", Stage.LOGGED, "dark street")
    advance_stage(session, on_map.id, "bob", Stage.TECHNICIANS_FIXING)
    advance_stage(session, done.id, "alice", Stage.RESTORED)
    return {"on_map": on_map.id, "off_map": off_map.id, "done": done.id}


def test_api_lists_open_incidents_only_by_default(client, data):
    body = client.get("/api/incidents").json()
    assert {i["title"] for i in body} == {"Power out", "Site down <b>now</b>"}


def test_api_can_include_restored(client, data):
    body = client.get("/api/incidents?include_restored=true").json()
    assert "Old outage" in {i["title"] for i in body}


def test_api_gives_coordinates_stage_and_confidence(client, data):
    body = {i["id"]: i for i in client.get("/api/incidents").json()}
    mapped = body[data["on_map"]]
    assert (mapped["latitude"], mapped["longitude"]) == (-26.1076, 28.0567)
    assert mapped["stage"] == "technicians_fixing"
    assert mapped["confirmed_by"] == 2
    assert mapped["confirmed_label"] == "confirmed by 2 people"

    unmapped = body[data["off_map"]]
    assert unmapped["latitude"] is None
    assert unmapped["confirmed_label"] == "confirmed by 0 people"


def test_api_detail_has_history_and_no_account_ids(client, data):
    response = client.get(f"/api/incidents/{data['on_map']}")
    detail = response.json()
    assert [h["to_stage"] for h in detail["history"]] == ["logged", "technicians_fixing"]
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
    assert "reported &rarr; logged" in html or "reported → logged" in html
    assert "dark street" in html


def test_history_page_404(client, data):
    assert client.get("/incidents/9999").status_code == 404


def test_vendored_leaflet_is_served(client):
    assert client.get("/static/vendor/leaflet/leaflet.js").status_code == 200
    assert client.get("/static/map.js").status_code == 200


def test_api_confidence_ignores_unverified_accounts(client, session, data):
    from app.models import IncidentUpdate

    session.add(
        IncidentUpdate(incident_id=data["on_map"], user_id="mallory", from_stage=1, to_stage=2)
    )
    session.commit()
    body = {i["id"]: i for i in client.get("/api/incidents").json()}
    assert body[data["on_map"]]["confirmed_by"] == 2


# ---------- open read API ----------


def test_filter_by_category_and_service(client, data):
    body = client.get("/api/incidents?category=online").json()
    assert [i["title"] for i in body] == ["Site down <b>now</b>"]
    on_map = client.get(
        f"/api/incidents?service_id={client.get('/api/incidents').json()[1]['service_id']}"
    )
    assert on_map.status_code == 200


def test_filter_by_stage_overrides_hiding_resolved(client, data):
    body = client.get("/api/incidents?stage=restored").json()
    assert [i["title"] for i in body] == ["Old outage"]


def test_bad_stage_is_422(client, data):
    assert client.get("/api/incidents?stage=nonsense").status_code == 422


def test_paging(client, data):
    first = client.get("/api/incidents?include_restored=true&limit=1").json()
    second = client.get("/api/incidents?include_restored=true&limit=1&offset=1").json()
    assert len(first) == len(second) == 1 and first[0]["id"] != second[0]["id"]
    assert client.get("/api/incidents?limit=501").status_code == 422
    assert client.get("/api/incidents?limit=0").status_code == 422


def test_since_filter(client, data):
    assert client.get("/api/incidents?since=2999-01-01T00:00:00").json() == []


def test_services_endpoint(client, data):
    names = {s["name"] for s in client.get("/api/services").json()}
    assert names == {"Sandton power", "Some website"}


def test_public_reports_never_show_who_sent_them(client, session, sign_in):
    from app.models import Service

    service = Service(name="Grid", category="electricity", source="crowd")
    session.add(service)
    session.commit()
    sign_in("alice")
    client.post(
        "/api/reports",
        json={
            "service_id": service.id,
            "description": "dark street",
            "latitude": -26.1,
            "longitude": 28.0,
        },
    )
    response = client.get("/api/reports")
    body = response.json()
    assert body[0]["description"] == "dark street"
    assert set(body[0]) == {
        "id",
        "service_id",
        "incident_id",
        "description",
        "latitude",
        "longitude",
        "created_at",
    }
    assert "alice" not in response.text
    assert client.get(f"/api/reports?service_id={service.id + 99}").json() == []


def test_any_website_may_read_but_not_write(client, data):
    read = client.get("/api/incidents", headers={"Origin": "https://example.org"})
    assert read.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in read.headers
    assert read.headers["cache-control"] == "public, max-age=30"

    preflight = client.options(
        "/api/reports",
        headers={"Origin": "https://example.org", "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 400


def test_html_pages_are_not_cached_as_open_data(client, data):
    assert "cache-control" not in client.get("/").headers


def test_openapi_docs_describe_the_api(client):
    assert client.get("/docs").status_code == 200
    assert "/api/services" in client.get("/openapi.json").json()["paths"]
