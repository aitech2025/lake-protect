"""D-077: WhatsApp test incidents seen by area, a reported place opens as a location, the Overview's
citizen figure, and the numbers beside the navigation."""
import json

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Alert, CitizenReport, Notification
from app.notify import service as notify
from tests.factories import TEST_DISTRICT, TG_LAT, TG_LON, Team, auth, cover, ingest, make_asset, make_user, square


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setattr(settings, "pipeline_token", "test-token")


def _citizen_incident(db, client) -> Alert:
    """A citizen's web report at a watched lake: it opens a citizen incident there."""
    make_asset(db, geometry=square(TG_LON, TG_LAT))
    resp = client.post("/citizen/reports", data={"data": json.dumps({"language": "en", "what": "dumping", "lon": TG_LON, "lat": TG_LAT})})
    assert resp.status_code == 201, resp.text
    report = db.scalar(select(CitizenReport).where(CitizenReport.ref == resp.json()["ref"]))
    return db.get(Alert, report.alert_id)


def _ids(client, user, q: str = "") -> set[int]:
    return {x["id"] for x in client.get(f"/alerts{q}", headers=auth(user)).json()["items"]}


def test_test_incidents_are_shown_by_area_and_marked(db, client):
    team = Team(db)
    elsewhere = make_user(db, "district_officer")
    cover(db, elsewhere, "Other District")
    real = ingest(db, make_asset(db))[1]
    test = ingest(db, make_asset(db, is_demo=True))[1]
    for who in (team.admin, team.senior, team.district):
        assert {real.id, test.id} <= _ids(client, who), who.role
    assert test.id not in _ids(client, elsewhere) and real.id not in _ids(client, elsewhere)
    row = next(x for x in client.get("/alerts", headers=auth(team.district)).json()["items"] if x["id"] == test.id)
    assert row["is_demo"] is True  # the desk marks it "WhatsApp test"
    assert client.get(f"/alerts/{test.id}", headers=auth(team.district)).status_code == 200
    assert client.get(f"/alerts/{test.id}", headers=auth(elsewhere)).status_code == 403


def test_a_test_incident_tells_its_officials_in_the_desk_only(db, client):
    team = Team(db)
    test = ingest(db, make_asset(db, is_demo=True))[1]
    notify.incident_opened(db, test)
    notes = db.scalars(select(Notification).where(Notification.alert_id == test.id)).all()
    assert {n.user_id for n in notes} >= {team.district.id, team.senior.id}
    assert all(n.is_demo for n in notes)  # the outside channels skip a demo note (test_notifications)


def test_the_origin_filter_lists_citizen_incidents(db, client):
    team = Team(db)
    sat = ingest(db, make_asset(db))[1]
    cit = _citizen_incident(db, client)
    assert cit.origin == "citizen"
    assert _ids(client, team.senior, "?origin=citizen") == {cit.id}
    assert {sat.id, cit.id} <= _ids(client, team.senior, "?origin=satellite,citizen")


def test_a_reported_place_opens_as_a_location_for_those_who_may_see_it(db, client):
    team = Team(db)
    elsewhere = make_user(db, "district_officer")
    cover(db, elsewhere, "Other District")
    place = make_asset(db, type="reported_place", cohort="D_UNNOTIFIED", name="Reported place TEST-REF", is_demo=True)
    got = client.get(f"/assets/{place.id}", headers=auth(team.district))
    assert got.status_code == 200 and got.json()["properties"]["type"] == "reported_place"
    assert client.get(f"/assets/{place.id}/boundaries", headers=auth(team.senior)).status_code == 200
    assert client.get(f"/assets/{place.id}", headers=auth(elsewhere)).status_code == 403
    # The locations list still holds only the watched locations.
    listed = {f["id"] for f in client.get("/assets", headers=auth(team.senior)).json()["features"]}
    assert place.id not in listed


def test_the_overview_counts_citizen_incidents_still_to_decide(db, client):
    team = Team(db)
    ingest(db, make_asset(db))
    _citizen_incident(db, client)
    figures = client.get("/dashboard", headers=auth(team.senior)).json()["figures"]
    assert figures["citizen"] == 1 and figures["open"] == 2


def test_the_navigation_counts_follow_each_persons_access(db, client):
    team = Team(db)
    elsewhere = make_user(db, "district_officer")
    cover(db, elsewhere, "Other District")
    ingest(db, make_asset(db))
    ingest(db, make_asset(db, is_demo=True))
    senior = client.get("/nav/counts", headers=auth(team.senior)).json()
    assert senior["incidents"] == 2 and senior["reports"] == 0 and senior["inbox"] >= 0
    assert client.get("/nav/counts", headers=auth(team.district)).json()["incidents"] == 2
    assert client.get("/nav/counts", headers=auth(elsewhere)).json()["incidents"] == 0
    field = client.get("/nav/counts", headers=auth(team.field)).json()
    assert field["incidents"] == 0 and field["reports"] is None  # nothing assigned; no citizen reports page
    assert TEST_DISTRICT  # the Team covers the test district


def test_the_locations_list_counts_open_incidents_within_each_persons_access(db, client):
    """D-085: the Map colours a location red when it has an open incident, green when it has none."""
    team = Team(db)
    elsewhere = make_user(db, "district_officer")
    cover(db, elsewhere, "Other District")
    with_one, quiet = make_asset(db), make_asset(db)
    ingest(db, with_one)
    rows = {f["id"]: f["properties"]["open_incidents"] for f in client.get("/assets", headers=auth(team.senior)).json()["features"]}
    assert rows[with_one.id] == 1 and rows[quiet.id] == 0
    assert client.get(f"/assets/{with_one.id}", headers=auth(team.district)).json()["properties"]["open_incidents"] == 1
    assert with_one.id not in {f["id"] for f in client.get("/assets", headers=auth(elsewhere)).json()["features"]}
