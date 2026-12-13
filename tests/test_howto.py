from app.howto import how_to_report


def test_electricity_steps_mention_a_reference_number_and_eskom(client, session, incident):
    page = client.get(f"/incidents/{incident.id}").text
    assert "Has it been logged?" in page
    assert "reference number" in page


def test_no_municipality_phone_is_invented():
    info = how_to_report("water", "City of Cape Town")
    assert info["phone"] is None and info["phone_note"]
    assert info["eskom_phone"] is None


def test_electricity_offers_the_eskom_call_link(client, session, incident):
    info = how_to_report("electricity", None)
    assert info["eskom_phone"] == "08600 37566"


def test_unknown_category_gets_generic_steps():
    assert how_to_report("sewage", None)["steps"]


def test_panel_says_not_yet_then_shows_reference(client, session, incident, people):
    from app.incidents import advance_stage

    assert "Not yet" in client.get(f"/incidents/{incident.id}").text
    advance_stage(session, incident.id, "alice", 2, utility_reference_number="REF-123")
    page = client.get(f"/incidents/{incident.id}").text
    assert "Yes. People have entered" in page and "REF-123" in page
