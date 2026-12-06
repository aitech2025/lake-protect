"""D-087: the check of a field report against its incident, and the temporal analysis of an image series.

The check is a triage aid for the officials who act on a field report (the district officer, the senior
official) and the admin: never shown to the field officer, never a finding. The analysis says what each
clear look showed inside the incident's outline; it describes land cover only."""
import base64
import datetime as dt
import io

import pytest
from PIL import Image
from PIL.TiffImagePlugin import IFDRational
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.models import FieldReportAssessment, ImageSeries
from app.rules import field_check as rules
from app.services import field_check
from app.workflow import incidents
from tests.factories import TEST_LAT, TEST_LON, Team, auth, ingest, make_asset, offset, square

T0 = dt.datetime(2025, 6, 20, 6, tzinfo=dt.timezone.utc)
TOKEN = {"X-Pipeline-Token": "test-pipeline-token"}
DETAILED = ("Fresh red soil dumped along the east bund over about forty metres, levelled by a machine; two lorries were "
            "unloading when I arrived and the old footpath is buried")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def at(days: float) -> dt.datetime:
    return T0 + dt.timedelta(days=days)


def photo(taken: str | None = "2025:06:21 10:30:00", zone: str | None = "+05:30", lat: float | None = TEST_LAT, lon: float | None = TEST_LON,
          colour=(90, 120, 60)) -> bytes:
    """A JPEG with the time and position a phone writes into it (EXIF)."""
    exif = Image.Exif()
    sub = exif.get_ifd(0x8769)
    if taken:
        sub[36867] = taken
    if zone:
        sub[36881] = zone
    if lat is not None:
        gps = exif.get_ifd(0x8825)
        dms = lambda v: tuple(IFDRational(x) for x in (int(abs(v)), int(abs(v) * 60 % 60), round(abs(v) * 3600 % 60, 2)))  # noqa: E731
        gps[1], gps[2], gps[3], gps[4] = ("N" if lat >= 0 else "S"), dms(lat), ("E" if lon >= 0 else "W"), dms(lon)
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), colour).save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def report(db, alert, team, *, outcome="confirmed", findings=DETAILED, observed=1.1, submitted=1.2, lat=TEST_LAT, lon=TEST_LON,
           accuracy=8.0, photos=None):
    return incidents.submit_field_report(db, alert, team.field, outcome=outcome, findings=findings, observed_at=at(observed),
                                         lat=lat, lon=lon, photos=[photo()] if photos is None else photos, at=at(submitted),
                                         gps_accuracy_m=accuracy)


def check_of(db, row) -> FieldReportAssessment:
    return db.scalars(select(FieldReportAssessment).where(FieldReportAssessment.field_report_id == row.id)).one()


def keys(items) -> set[str]:
    return {i["key"] for i in items}


# --- The rules -----------------------------------------------------------------------------------

def test_every_point_comes_from_the_versioned_rule_file():
    cfg = rules.rules()
    assert cfg["version"] == "field-check-v1"
    out = rules.score(outcome="confirmed", gps=True, distance_m=12, gps_accuracy_m=8, photos=3, photo_hours=[1.5], photo_distances_m=[40],
                      report_delay_days=0.2, findings_words=30, satellite="change", satellite_basis="weekly_screen")
    assert sum(f["points"] for f in out["factors"]) == out["score"] == 100.0 and out["band"] == "high"
    assert out["attention"] == [] and out["rule_version"] == "field-check-v1"
    points = {f["key"]: f["points"] for f in out["factors"]}
    assert points == {"base": cfg["base"], "distance": 20, "accuracy_good": 5, "photos": 10, "photo_taken_near": 5,
                      "photo_located_near": 5, "detailed": 5, "agrees_change": 10}


def test_a_report_with_nothing_to_rely_on_is_low_and_says_what_needs_a_look():
    out = rules.score(outcome="confirmed", gps=False, photos=0, findings_words=3, visit_before_assignment=True, report_delay_days=10)
    assert out["score"] == 0 and out["band"] == "low"
    assert keys(out["attention"]) == {"no_gps", "no_photos", "brief", "visit_before_assignment", "late_report"}


@pytest.mark.parametrize("kw, factor, attention", [
    ({"distance_m": 400}, "far", True),
    ({"distance_m": 80}, "distance", False),
    ({"gps_accuracy_m": 65}, "accuracy_poor", True),
    ({"photo_hours": [2, 70]}, "photo_taken_far", True),
    ({"photo_distances_m": [90, 900]}, "photo_located_far", True),
    ({"photos_reused": 1}, "photo_reused", True),
    ({"earlier_differs": True}, "earlier_report_differs", True),
])
def test_each_concern_is_scored_and_named(kw, factor, attention):
    base = {"outcome": "confirmed", "gps": True, "distance_m": 5, "photos": 2, "findings_words": 30}
    out = rules.score(**(base | kw))
    assert factor in keys(out["factors"])
    assert (factor in keys(out["attention"])) is attention


def test_the_satellite_counts_both_ways_but_small_works_are_not_held_against_a_confirmed_visit():
    base = {"gps": True, "distance_m": 5, "photos": 2, "findings_words": 30}
    agree_none = rules.score(outcome="false_alarm", satellite="no_change", satellite_basis="satellite_review", **base)
    assert "agrees_no_change" in keys(agree_none["factors"])
    strong = rules.score(outcome="false_alarm", satellite="change", satellite_strong=True, satellite_basis="weekly_screen", **base)
    weak = rules.score(outcome="false_alarm", satellite="change", satellite_basis="image_series", **base)
    assert "disagrees_strong" in keys(strong["attention"]) and "disagrees" in keys(weak["attention"]) and strong["score"] < weak["score"]
    unseen = rules.score(outcome="confirmed", satellite="no_change", **base)
    assert not keys(unseen["factors"]) & {"agrees_change", "agrees_no_change", "disagrees", "disagrees_strong"}


def test_a_visit_that_could_not_reach_the_place_cannot_support_a_decision():
    out = rules.score(outcome="cannot_access", gps=True, distance_m=5, gps_accuracy_m=5, photos=3, findings_words=40)
    assert out["score"] == rules.rules()["cannot_access_max"] and out["band"] == "low" and "cannot_access" in keys(out["attention"])
    with pytest.raises(ValueError):
        rules.score(outcome="illegal", gps=False)
    with pytest.raises(ValueError):
        rules.score(outcome="confirmed", gps=False, satellite="maybe")


# --- A photo's own time and position -------------------------------------------------------------

def test_a_photos_time_and_position_are_read_before_they_are_removed():
    facts = field_check.photo_facts(photo())
    assert facts["taken_at"] == dt.datetime(2025, 6, 21, 5, 0, tzinfo=dt.timezone.utc)
    assert facts["lat"] == pytest.approx(TEST_LAT, abs=1e-4) and facts["lon"] == pytest.approx(TEST_LON, abs=1e-4)
    # No zone written: the phone's clock is taken as Telangana's.
    assert field_check.photo_facts(photo(zone=None))["taken_at"].utcoffset() == dt.timedelta(hours=5, minutes=30)
    assert field_check.photo_facts(photo(lat=None)).keys() == {"taken_at"}
    assert field_check.photo_facts(PNG) == {} and field_check.photo_facts(b"not a picture") == {}


# --- The check, made when the report is submitted -------------------------------------------------

def test_a_good_report_is_checked_at_once_and_kept_with_its_inputs(db):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Photograph the east bund", at=at(1))
    row = report(db, alert, team)
    check = check_of(db, row)
    assert (check.stage, check.band, check.rule_version, check.alert_id) == ("submitted", "high", "field-check-v1", alert.id)
    assert keys(check.factors) == {"base", "distance", "accuracy_good", "photos", "photo_taken_near", "photo_located_near", "detailed", "agrees_change"}
    assert float(check.score) == 95.0 and check.attention == []
    # Only figures derived from the photo's metadata are kept: hours and metres, never its time or position.
    assert check.inputs["photo_hours"] == [3.4] and check.inputs["photo_distances_m"] == [0]
    assert check.inputs["satellite_basis"] == "weekly_screen" and check.inputs["gps_accuracy_m"] == 8.0
    assert not {"lat", "lon", "taken_at"} & set(check.inputs)
    logged = db.execute(text("SELECT details FROM audit_log WHERE action = 'incident.field_report_checked' AND entity_id = :a"),
                        {"a": str(alert.id)}).scalar_one()
    assert logged["check_id"] == check.id and logged["band"] == "high" and logged["attention"] == []


def test_a_visit_far_away_before_it_was_asked_for_and_reported_late_needs_a_look(db):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    lon, lat = offset(TEST_LON, TEST_LAT, east_m=600)
    row = report(db, alert, team, observed=0.5, submitted=9, lat=lat, lon=lon, accuracy=80.0, findings="Saw fill",
                 photos=[photo(taken="2025:06:15 09:00:00", lat=lat, lon=lon)])
    check = check_of(db, row)
    assert {"far", "accuracy_poor", "visit_before_assignment", "late_report", "brief", "photo_taken_far", "photo_located_far"} <= keys(check.attention)
    assert check.band == "low"


def test_a_second_report_with_the_same_photo_and_the_opposite_finding_is_flagged(db):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)), sensor_basis="optical_and_radar")
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    same = photo(colour=(200, 40, 40))
    report(db, alert, team, photos=[same])
    incidents.transition(db, alert, "FIELD_VISIT", actor=team.district, note="Photograph the north side too", at=at(1.5))
    second = report(db, alert, team, outcome="false_alarm", observed=1.6, submitted=1.7, photos=[same])
    check = check_of(db, second)
    assert {"photo_reused", "earlier_report_differs", "disagrees_strong"} <= keys(check.attention)
    assert check.inputs["photos_reused"] == 1 and check.inputs["satellite_strong"] is True


def test_the_check_is_append_only_and_belongs_to_its_reports_incident(db):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    _, other = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    check = check_of(db, report(db, alert, team))
    with pytest.raises(DBAPIError, match="append-only"):
        with db.begin_nested():
            db.execute(text("UPDATE field_report_assessments SET score = 1 WHERE id = :i"), {"i": check.id})
    with pytest.raises(DBAPIError, match="append-only"):
        with db.begin_nested():
            db.execute(text("DELETE FROM field_report_assessments WHERE id = :i"), {"i": check.id})
    with pytest.raises(DBAPIError, match="own incident"):
        with db.begin_nested():
            db.execute(text("INSERT INTO field_report_assessments (field_report_id, alert_id, at, stage, score, band, factors, inputs, rule_version) "
                            "VALUES (:r, :a, now(), 'rescored', 50, 'medium', '[]', '{}', 'field-check-v1')"),
                       {"r": check.field_report_id, "a": other.id})


def test_the_officials_and_the_admin_see_the_check_and_the_field_officer_does_not(db, client):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    files = [("photos", ("p.jpg", photo(), "image/jpeg"))]
    data = {"outcome": "confirmed", "findings": DETAILED, "observed_at": at(1.1).isoformat(), "lat": str(TEST_LAT), "lon": str(TEST_LON),
            "gps_accuracy_m": "12.4"}
    assert client.post(f"/alerts/{alert.id}/field-report", data=data, files=files, headers=auth(team.field)).status_code == 201
    for official in (team.district, team.senior, team.admin):
        body = client.get(f"/alerts/{alert.id}", headers=auth(official)).json()
        fr = body["field_reports"][0]
        assert fr["check"]["rule_version"] == "field-check-v1" and fr["check"]["band"] in ("high", "medium", "low")
        assert fr["gps_accuracy_m"] == 12.4
        assert "incident.field_report_checked" in {t["action"] for t in body["timeline"]}
    seen = client.get(f"/alerts/{alert.id}", headers=auth(team.field)).json()
    assert seen["field_reports"][0]["check"] is None and seen["field_reports"][0]["gps_accuracy_m"] == 12.4
    assert "incident.field_report_checked" not in {t["action"] for t in seen["timeline"]}
    assert "field-check-v1" not in str(seen)


def test_an_accuracy_without_a_position_is_not_kept(db, client):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    incidents.assign(db, alert, team.district, team.field.id, "Visit", at=at(1))
    data = {"outcome": "confirmed", "findings": DETAILED, "observed_at": at(1.1).isoformat(), "gps_accuracy_m": "9"}
    assert client.post(f"/alerts/{alert.id}/field-report", data=data, headers=auth(team.field)).status_code == 201
    fr = client.get(f"/alerts/{alert.id}", headers=auth(team.district)).json()["field_reports"][0]
    assert fr["gps_accuracy_m"] is None and fr["lat"] is None and "no_gps" in keys(fr["check"]["attention"])


# --- The temporal analysis of an image series ---------------------------------------------------

@pytest.fixture()
def pipeline(monkeypatch):
    monkeypatch.setattr(settings, "pipeline_token", "test-pipeline-token")


def _point(date: str, cover: dict) -> dict:
    return {"date": date, "scene_id": f"S2-{date}", "clear_pct": 92.0, "cover": cover, "inside": {"ndvi": 0.1, "mndwi": -0.2, "bsi": 0.2},
            "around_cover": {"vegetation": 1.0}, "around": {"ndvi": 0.5, "mndwi": -0.4, "bsi": 0.0}}


def _analysis(points: list[dict], change: dict | None) -> dict:
    return {"version": 1, "rule_version": "detect-v2", "from": "2025-03-01", "to": "2025-06-20", "looks_searched": len(points) + 3,
            "outline": {"kind": "detected_change", "area_sq_m": 3600}, "around_m": [20, 120], "min_clear_pct": 50,
            "detected": {"last_clear_at": "2025-06-01", "first_changed_at": "2025-06-10"}, "points": points,
            "summary": {"looks": len(points), "start": {"date": points[0]["date"], "cover": "water", "share": 1.0} if points else None,
                        "latest": {"date": points[-1]["date"], "cover": "bare", "share": 1.0} if points else None, "change": change,
                        "around_start": "vegetation", "around_latest": "vegetation"}}


CHANGED = {"from_cover": "water", "to_cover": "bare", "last_before": "2025-06-01", "since": "2025-06-10", "looks_since": 2}


def test_the_worker_gets_the_incidents_outline_and_sends_the_analysis_before_the_close_up(db, client, pipeline):
    team = Team(db)
    _, alert = ingest(db, make_asset(db, geometry=square(side_m=450)))
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 3, "reason": "Is the fill growing?"}, headers=auth(team.district)).json()["id"]
    item = next(p for p in client.get("/pipeline/image-series", headers=TOKEN).json()["series"] if p["id"] == sid)
    change = item["change"]
    assert change["kind"] == "detected_change" and change["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert change["change_type"] == "soil_fill" and change["area_sq_m"] > 0 and change["last_clear_at"].startswith("2025-06-01")

    frame = {"date": "2025-06-15", "source": "sentinel-2", "scene_id": "S2-A", "clear_pct": 98.0, "resolution_m": 10, "bands": "true colour",
             "outline": "detected_change", "png_b64": base64.b64encode(PNG).decode()}
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "standard", "frames": [frame]}, headers=TOKEN).status_code == 200
    points = [_point("2025-05-20", {"water": 1.0}), _point("2025-06-01", {"water": 0.9, "bare": 0.1}),
              _point("2025-06-10", {"bare": 0.8, "water": 0.2}), _point("2025-06-15", {"bare": 1.0})]
    r = client.post(f"/pipeline/image-series/{sid}", json={"status": "analysis", "analysis": _analysis(points, CHANGED)}, headers=TOKEN)
    assert r.status_code == 200 and r.json()["status"] == "pending"  # the close-up is still to come
    seen = client.get(f"/alerts/{alert.id}/image-series", headers=auth(team.senior)).json()["items"][0]
    assert seen["analysis"]["summary"]["change"] == CHANGED and seen["frames"][0]["outline"] == "detected_change"
    assert field_check.series_evidence(db, alert.id) == "changed"

    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "append": True, "frames": []}, headers=TOKEN).status_code == 200
    done = client.get(f"/alerts/{alert.id}/image-series", headers=auth(team.senior)).json()["items"][0]
    assert done["status"] == "done" and done["analysis"]["summary"]["looks"] == 4  # kept when the close-up is added
    logged = db.execute(text("SELECT details FROM audit_log WHERE action = 'incident.image_series_analysis' AND entity_id = :a"),
                        {"a": str(alert.id)}).scalar_one()
    assert logged["looks"] == 4 and logged["change"] == CHANGED and logged["start_cover"] == "water" and logged["latest_cover"] == "bare"
    timeline = client.get(f"/alerts/{alert.id}", headers=auth(team.district)).json()["timeline"]
    assert "incident.image_series_analysis" in {t["action"] for t in timeline}
    # A finished series does not change (D-074), the analysis included.
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "analysis", "analysis": _analysis(points, None)}, headers=TOKEN).status_code == 409


@pytest.mark.parametrize("analysis, words", [
    ({"points": [{"date": "2025-06-01"}]}, "land cover"),
    ({"points": [{"cover": {"bare": 1.0}}]}, "its date"),
    ({"points": [{"date": "not a date", "cover": {}}]}, "its date"),
    ({"points": [{"date": "2099-01-01", "cover": {"bare": 1.0}}]}, "future"),
    ({"points": [{"date": "2025-06-01", "cover": {"bare": 1.0}}] * 151}, "at most"),
    ({"points": "many"}, "at most"),
])
def test_a_bad_analysis_is_refused_and_the_series_waits(db, client, pipeline, analysis, words):
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 1, "reason": "Check"}, headers=auth(team.senior)).json()["id"]
    r = client.post(f"/pipeline/image-series/{sid}", json={"status": "analysis", "analysis": analysis}, headers=TOKEN)
    assert r.status_code == 422 and words in r.json()["detail"]
    assert db.get(ImageSeries, sid).status == "pending"
    frame = {"date": "2025-06-15", "source": "sentinel-2", "outline": "somewhere else"}
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "standard", "frames": [frame]}, headers=TOKEN).status_code == 422


def test_the_series_counts_as_satellite_evidence_only_when_it_says_enough(db, client, pipeline):
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    assert field_check.series_evidence(db, alert.id) is None
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 1, "reason": "Check"}, headers=auth(team.senior)).json()["id"]
    once = dict(CHANGED, looks_since=1)  # seen changed on one look only: not enough
    points = [_point(d, {"water": 1.0}) for d in ("2025-05-01", "2025-05-20", "2025-06-01")]
    client.post(f"/pipeline/image-series/{sid}", json={"status": "analysis", "analysis": _analysis(points, once)}, headers=TOKEN)
    assert field_check.series_evidence(db, alert.id) is None
    client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "frames": []}, headers=TOKEN)
    # A newer series over three clear looks with no change says "unchanged".
    sid2 = client.post(f"/alerts/{alert.id}/image-series", json={"months": 1, "reason": "Again"}, headers=auth(team.senior)).json()["id"]
    client.post(f"/pipeline/image-series/{sid2}", json={"status": "done", "frames": [], "analysis": _analysis(points, None)}, headers=TOKEN)
    assert field_check.series_evidence(db, alert.id) == "unchanged"
