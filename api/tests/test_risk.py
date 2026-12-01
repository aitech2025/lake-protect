"""D-082: the risk score of a citizen's incident, made at once, again with the satellite's answer and with
another citizen's report; for officials only."""
import datetime as dt
import json

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.models import Alert, CitizenReport, RiskAssessment, SatelliteReview
from app.rules import risk as risk_rules
from tests.factories import PNG_B64, TG_LAT, TG_LON, Team, auth, make_asset, offset, square

TOKEN = {"X-Pipeline-Token": "test-token"}
CUTOFF = dt.date(2024, 7, 19)


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setattr(settings, "pipeline_token", "test-token")


def _report(client, db, lon=TG_LON, lat=TG_LAT, what="construction") -> CitizenReport:
    resp = client.post("/citizen/reports", data={"data": json.dumps({"language": "en", "what": what, "lon": lon, "lat": lat})})
    assert resp.status_code == 201, resp.text
    return db.scalar(select(CitizenReport).where(CitizenReport.ref == resp.json()["ref"]))


def test_the_rules_add_up_and_explain_every_point():
    high = risk_rules.score(satellite="change_found", change_area_sq_m=2500, first_changed=dt.date(2026, 10, 1), zone="inside_ftl",
                            what="construction", photos=True, confirmed_boundary=True, cutoff=CUTOFF)
    assert high["score"] == 40 + 6 + 5 + 25 + 10 + 5 and high["band"] == "high" and high["confidence"] == "high"
    assert {f["key"] for f in high["factors"]} == {"satellite_change_found", "change_area", "change_after_cutoff", "zone_inside_ftl", "reported", "photos"}
    low = risk_rules.score(satellite="no_change", zone="outside", what="other", repeat_false_reports=True, cutoff=CUTOFF)
    assert low["score"] == 0 and low["band"] == "low"  # 5 + 3 - 15, floored at 0
    waiting = risk_rules.score(satellite="pending", reported_place=True, what="dumping", cutoff=CUTOFF)
    assert waiting["score"] == 35 and waiting["band"] == "medium" and waiting["confidence"] == "low"
    old = risk_rules.score(satellite="change_found", first_changed=dt.date(2023, 5, 1), zone="buffer", cutoff=CUTOFF)
    assert any(f["key"] == "change_before_cutoff" and f["points"] < 0 for f in old["factors"])


def test_a_citizen_incident_is_scored_at_once_then_with_the_satellite_check(db, client):
    team = Team(db)
    make_asset(db, geometry=square(TG_LON, TG_LAT))
    report = _report(client, db)
    alert = db.get(Alert, report.alert_id)
    first = db.scalars(select(RiskAssessment).where(RiskAssessment.alert_id == alert.id)).all()
    assert [r.stage for r in first] == ["reported"]
    assert any(f["key"] == "satellite_pending" for f in first[0].factors["factors"])
    # The satellite's answer: a change near the pin raises the score.
    rid = db.scalar(select(SatelliteReview.id).where(SatelliteReview.alert_id == alert.id, SatelliteReview.kind == "automatic"))
    today = dt.date.today()
    body = {"status": "done", "result": "change_found", "as_of": today.isoformat(), "before_date": (today - dt.timedelta(days=40)).isoformat(),
            "after_date": (today - dt.timedelta(days=3)).isoformat(), "scenes": [], "before_png_b64": PNG_B64, "after_png_b64": PNG_B64,
            "change": {"change_type": "building", "area_sq_m": 2400, "first_changed_at": (today - dt.timedelta(days=20)).isoformat()}}
    assert client.post(f"/pipeline/reviews/{rid}", json=body, headers=TOKEN).status_code == 200
    rows = db.scalars(select(RiskAssessment).where(RiskAssessment.alert_id == alert.id).order_by(RiskAssessment.id)).all()
    assert [r.stage for r in rows] == ["reported", "satellite_checked"] and rows[1].score > rows[0].score
    # Officials see it on the incident and in the lists ...
    detail = client.get(f"/alerts/{alert.id}", headers=auth(team.district)).json()
    assert detail["risk"]["score"] == float(rows[1].score) and detail["risk"]["stage"] == "satellite_checked"
    assert len(detail["risk"]["history"]) == 2 and any(e["action"] == "incident.risk_scored" for e in detail["timeline"])
    listed = next(x for x in client.get("/alerts", headers=auth(team.senior)).json()["items"] if x["id"] == alert.id)
    assert listed["risk_score"] == float(rows[1].score) and listed["risk_band"] == rows[1].band
    desk = next(x for x in client.get("/reports", headers=auth(team.senior)).json()["items"] if x["id"] == report.id)
    assert desk["risk_score"] == float(rows[1].score)
    # ... the citizen never does.
    public = client.get(f"/citizen/reports/{report.ref}").json()
    assert "risk" not in json.dumps(public).lower() and "score" not in json.dumps(public).lower()


def test_another_citizens_report_of_the_place_scores_it_again(db, client):
    Team(db)
    make_asset(db, geometry=square(TG_LON, TG_LAT))
    first = _report(client, db)
    lon, lat = offset(TG_LON, TG_LAT, east_m=20)
    second = _report(client, db, lon=lon, lat=lat, what="dumping")
    assert second.alert_id == first.alert_id
    rows = db.scalars(select(RiskAssessment).where(RiskAssessment.alert_id == first.alert_id).order_by(RiskAssessment.id)).all()
    assert rows[-1].stage == "new_report" and any(f["key"] == "corroboration" for f in rows[-1].factors["factors"])


def test_risk_scores_are_append_only(db, client):
    Team(db)
    make_asset(db, geometry=square(TG_LON, TG_LAT))
    alert_id = _report(client, db).alert_id
    rid = db.scalar(select(RiskAssessment.id).where(RiskAssessment.alert_id == alert_id))
    for sql in ("UPDATE risk_assessments SET score = 99 WHERE id = :i", "DELETE FROM risk_assessments WHERE id = :i"):
        with pytest.raises(DBAPIError, match="append-only"):
            with db.begin_nested():
                db.execute(text(sql), {"i": rid})


# D-083: every incident, including those the weekly screen finds ---------------------------------
def test_a_screen_incident_is_scored_from_what_the_screen_saw():
    radar = risk_rules.score(origin="satellite", change_type="building", sensor_basis="optical_and_radar", detector_confidence=0.9,
                             change_area_sq_m=2500, first_changed=dt.date(2026, 10, 1), zone="inside_ftl", confirmed_boundary=True, cutoff=CUTOFF)
    keys = {f["key"]: f["points"] for f in radar["factors"]}
    assert keys == {"detected_change": 25, "radar_confirmed": 10, "detector_confidence": 9, "changed": 10, "change_area": 6,
                    "change_after_cutoff": 5, "zone_inside_ftl": 25}
    assert radar["score"] == 90 and radar["band"] == "high" and radar["confidence"] == "high"
    unsure = risk_rules.score(origin="satellite", change_type="clearing", sensor_basis="optical_only", detector_confidence=0.5,
                              change_area_sq_m=1200, first_changed=dt.date(2026, 10, 1), zone="watch_ring", history_partial=True, cutoff=CUTOFF)
    keys = {f["key"]: f["points"] for f in unsure["factors"]}
    assert keys["boundary_unconfirmed"] == -6 and keys["zone_watch_ring"] + keys["boundary_unconfirmed"] > 0  # still above "outside"
    # 25 + 5 + 2 + 3 + 5 + 10 - 6 - 5: well below the radar-confirmed building above
    assert keys["history_partial"] < 0 and unsure["score"] == 39 and unsure["band"] == "medium" and unsure["confidence"] == "medium"
    seen = risk_rules.score(origin="satellite", change_type="soil_fill", seen_again=7, more_reports=1, cutoff=CUTOFF)
    keys = {f["key"]: f["points"] for f in seen["factors"]}
    assert keys["seen_again"] == 6 and keys["citizen_reports"] == 5  # seen again: capped; a citizen's report counts from the first


def test_every_incident_the_screen_makes_is_scored_and_scored_again_when_seen_again(db, client):
    from tests.factories import ingest

    team = Team(db)
    asset = make_asset(db)
    out, alert = ingest(db, asset)
    assert out["outcome"] == "created"
    rows = db.scalars(select(RiskAssessment).where(RiskAssessment.alert_id == alert.id)).all()
    assert [r.stage for r in rows] == ["detected"] and rows[0].rule_version == "risk-v2"
    again, same = ingest(db, asset, at=dt.datetime(2025, 6, 27, 6, tzinfo=dt.timezone.utc))
    assert again["outcome"] == "recorded_on_open_incident" and same.id == alert.id
    rows = db.scalars(select(RiskAssessment).where(RiskAssessment.alert_id == alert.id).order_by(RiskAssessment.id)).all()
    assert [r.stage for r in rows] == ["detected", "seen_again"] and rows[1].score > rows[0].score
    detail = client.get(f"/alerts/{alert.id}", headers=auth(team.district)).json()
    assert detail["risk"]["stage"] == "seen_again" and any(f["key"] == "seen_again" for f in detail["risk"]["factors"])


def test_the_list_puts_the_highest_risk_first_within_a_state(db, client):
    from tests.factories import ingest

    team = Team(db)
    small = ingest(db, make_asset(db), change_type="clearing", stage=None)[1]
    big = ingest(db, make_asset(db), change_type="building", stage=None, sensor_basis="optical_and_radar")[1]
    ids = [x["id"] for x in client.get("/alerts?state=OPEN", headers=auth(team.senior)).json()["items"] if x["id"] in (small.id, big.id)]
    assert ids == [big.id, small.id]


def test_rescoring_scores_each_incident_not_under_the_rules_in_force_once(db, client):
    from app.services import risk
    from tests.factories import ingest

    Team(db)
    _, alert = ingest(db, make_asset(db))
    db.add(RiskAssessment(alert_id=alert.id, at=dt.datetime(2025, 6, 21, tzinfo=dt.timezone.utc), stage="detected", score=10, band="low",
                          confidence="low", factors={"factors": []}, rule_version="risk-v0"))
    db.flush()
    assert risk.rescore_all(db, dt.datetime(2025, 6, 22, tzinfo=dt.timezone.utc)) >= 1
    latest = db.scalar(select(RiskAssessment).where(RiskAssessment.alert_id == alert.id).order_by(RiskAssessment.id.desc()).limit(1))
    assert latest.stage == "rescored" and latest.rule_version == "risk-v2"
    assert risk.rescore_all(db, dt.datetime(2025, 6, 23, tzinfo=dt.timezone.utc)) == 0


# D-084: what changed, for an incident the screen found ------------------------------------------
def test_an_incident_the_screen_found_says_what_changed(db, client):
    from tests.factories import ingest

    team = Team(db)
    asset = make_asset(db)
    _, alert = ingest(db, asset, change_type="clearing", stage=None)
    ingest(db, asset, change_type="clearing", stage=None, at=dt.datetime(2025, 6, 27, 6, tzinfo=dt.timezone.utc))  # seen again
    detail = client.get(f"/alerts/{alert.id}", headers=auth(team.district)).json()
    w = detail["what_changed"]
    assert (w["change_type"], w["cover_before"], w["cover_after"]) == ("clearing", "vegetation", "bare")
    assert w["last_clear_at"] == "2025-06-01" and w["first_changed_at"] == "2025-06-10" and w["window_days"] == 9
    assert w["looks_changed"] == 2 and w["seen_again"] == 1 and w["zone"] and w["has_images"] and w["area_sq_m"] > 0
    row = next(x for x in client.get("/alerts", headers=auth(team.senior)).json()["items"] if x["id"] == alert.id)
    assert (row["cover_before"], row["cover_after"]) == ("vegetation", "bare")


def test_land_fill_reads_water_to_bare_or_to_built():
    from app.services.alert_view import cover_change

    assert cover_change("soil_fill", []) == ("water", "bare")
    assert cover_change("soil_fill", ["water_to_built"]) == ("water", "built")
    assert cover_change("building", None) == ("vegetation_or_bare", "built")
    assert cover_change("other", None) == (None, None)


def test_a_citizen_incident_has_no_screen_block(db, client):
    team = Team(db)
    make_asset(db, geometry=square(TG_LON, TG_LAT))
    report = _report(client, db)
    detail = client.get(f"/alerts/{report.alert_id}", headers=auth(team.senior)).json()
    assert detail["what_changed"] is None
