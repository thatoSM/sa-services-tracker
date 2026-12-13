from datetime import timedelta

import pytest

from app import trust
from app.auth import _naive_now
from app.geo import point
from app.incidents import advance_stage
from app.models import Incident, Report, Service, User
from app.stages import Stage

NOW = _naive_now()


def make_user(session, user_id, days_verified=0, role="resident", verified=True):
    user = User(
        id=user_id,
        email=f"{user_id}@example.com",
        role=role,
        verified_at=NOW - timedelta(days=days_verified) if verified else None,
    )
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def service(session):
    made = Service(name="Grid", category="electricity", source="crowd")
    session.add(made)
    session.commit()
    return made


def new_incident(session, service, stage=1):
    made = Incident(service_id=service.id, title="x", stage=stage)
    session.add(made)
    session.commit()
    return made


def add_report(session, user, incident):
    session.add(
        Report(
            service_id=incident.service_id,
            incident_id=incident.id,
            user_id=user.id,
            description="x",
            location=point(-26.1, 28.0),
            reporter_hash="h",
        )
    )
    session.commit()


# ---------- the weight of one account ----------


def test_brand_new_account_counts_little(session):
    assert trust.weight_for(make_user(session, "a"), 0, NOW) == 0.2


def test_age_adds_weight_up_to_a_limit(session):
    assert trust.weight_for(make_user(session, "a", days_verified=15), 0, NOW) == 0.4
    assert trust.weight_for(make_user(session, "b", days_verified=30), 0, NOW) == 0.6
    assert trust.weight_for(make_user(session, "c", days_verified=900), 0, NOW) == 0.6


def test_past_confirmed_reports_add_weight_up_to_a_limit(session):
    user = make_user(session, "a")
    assert trust.weight_for(user, 1, NOW) == 0.28
    assert trust.weight_for(user, 5, NOW) == 0.6
    assert trust.weight_for(user, 500, NOW) == 0.6


def test_the_best_resident_weighs_one(session):
    assert trust.weight_for(make_user(session, "a", days_verified=60), 9, NOW) == 1.0


def test_municipality_weighs_one_and_system_weighs_nothing(session):
    assert trust.weight_for(make_user(session, "m", role="municipality"), 0, NOW) == 1.0
    assert trust.weight_for(make_user(session, "s", role="system"), 99, NOW) == 0.0


def test_unverified_account_weighs_nothing(session):
    assert trust.weight_for(make_user(session, "u", verified=False), 0, NOW) == 0.0


# ---------- past confirmed reports ----------


def test_report_backed_by_someone_else_counts(session, service):
    reporter, helper = make_user(session, "reporter"), make_user(session, "helper")
    incident = new_incident(session, service)
    add_report(session, reporter, incident)
    advance_stage(session, incident.id, helper.id, Stage.LOGGED)
    assert trust.confirmed_report_counts(session, ["reporter"]) == {"reporter": 1}


def test_logging_your_own_report_does_not_count(session, service):
    reporter = make_user(session, "reporter")
    incident = new_incident(session, service)
    add_report(session, reporter, incident)
    advance_stage(session, incident.id, reporter.id, Stage.LOGGED)
    assert trust.confirmed_report_counts(session, ["reporter"]) == {}


def test_a_report_nobody_backed_does_not_count(session, service):
    reporter = make_user(session, "reporter")
    add_report(session, reporter, new_incident(session, service))
    assert trust.confirmed_report_counts(session, ["reporter"]) == {}


def test_an_automatic_check_is_not_someone_backing_you(session, service):
    reporter = make_user(session, "reporter")
    robot = make_user(session, "robot", role="system")
    incident = new_incident(session, service)
    add_report(session, reporter, incident)
    advance_stage(session, incident.id, robot.id, Stage.LOGGED, source="statuspage")
    assert trust.confirmed_report_counts(session, ["reporter"]) == {}


def test_no_users_means_no_counts(session):
    assert trust.confirmed_report_counts(session, []) == {}


# ---------- an incident's confidence ----------


def test_confidence_adds_up_each_persons_weight(session, service):
    incident = new_incident(session, service)
    advance_stage(
        session, incident.id, make_user(session, "old", days_verified=30).id, Stage.LOGGED
    )
    advance_stage(session, incident.id, make_user(session, "new").id, Stage.FAULT_FINDING)
    assert trust.confidence_scores(session, [incident.id], NOW) == {incident.id: 0.8}  # 0.6 + 0.2


def test_ten_brand_new_accounts_do_not_reach_high(session, service):
    incident = new_incident(session, service)
    for n in range(10):
        user = make_user(session, f"fresh{n}")
        stage = [Stage.LOGGED, Stage.FAULT_FINDING, Stage.TECHNICIANS_FIXING, Stage.RESTORED][
            min(n, 3)
        ]
        if n < 3:
            advance_stage(session, incident.id, user.id, stage)
    score = trust.confidence_scores(session, [incident.id], NOW)[incident.id]
    assert score == 0.6  # only three updates are possible before the incident is restored
    # What matters: a pile of fresh accounts weighs 0.2 each, so ten would be 2.0, below "high".
    assert 10 * trust.weight_for(make_user(session, "probe"), 0, NOW) < trust.HIGH_FROM


def test_automatic_checks_add_nothing(session, service):
    incident = new_incident(session, service)
    advance_stage(
        session,
        incident.id,
        make_user(session, "robot", role="system").id,
        Stage.LOGGED,
        source="statuspage",
    )
    assert trust.confidence_scores(session, [incident.id], NOW) == {incident.id: 0.0}


def test_levels():
    assert trust.level_for(0, 0) is None
    assert trust.level_for(0.4, 1) == "low"
    assert trust.level_for(1.5, 3) == "medium"
    assert trust.level_for(3.5, 4) == "high"


# ---------- on the website ----------


def test_api_shows_confidence_and_the_page_explains_it(client, session, service):
    incident = new_incident(session, service)
    advance_stage(
        session, incident.id, make_user(session, "old", days_verified=60).id, Stage.LOGGED
    )
    advance_stage(
        session, incident.id, make_user(session, "old2", days_verified=60).id, Stage.FAULT_FINDING
    )
    body = client.get(f"/api/incidents/{incident.id}").json()
    assert body["confirmed_by"] == 2
    assert body["confidence_score"] == 1.2
    assert body["confidence_level"] == "low"
    page = client.get(f"/incidents/{incident.id}").text
    assert "confidence low" in page and "plain head count" in page
    assert "confirmed by 2 people" in page


def test_an_incident_nobody_confirmed_has_no_confidence_level(client, session, service):
    incident = new_incident(session, service)
    body = client.get("/api/incidents").json()[0]
    assert body["confidence_level"] is None and body["confirmed_by"] == 0
    assert "confidence low" not in client.get(f"/incidents/{incident.id}").text
