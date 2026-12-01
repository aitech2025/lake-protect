"""D-073 to D-075: a navigation point on every location, image series asked for by officials and
answered by the satellite worker, the Bhoonidhi connection check, and the analysis figures and reports."""
import base64
import datetime as dt
import io

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import bhoonidhi
from app.config import settings
from app.models import ImageSeries
from app.services import analytics, image_series
from tests.factories import TEST_DISTRICT, Team, auth, decide, ingest, make_asset, make_user, review

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
TOKEN = {"X-Pipeline-Token": "test-pipeline-token"}


@pytest.fixture()
def pipeline(monkeypatch):
    monkeypatch.setattr(settings, "pipeline_token", "test-pipeline-token")


def test_every_location_has_a_point_to_navigate_to(db, client):
    team = Team(db)
    asset = make_asset(db)
    feature = client.get(f"/assets/{asset.id}", headers=auth(team.senior)).json()
    lat, lon = feature["properties"]["lat"], feature["properties"]["lon"]
    assert 14 < lat < 15 and 81 < lon < 82  # inside the test square (factories.TEST_LON/LAT)
    _, alert = ingest(db, asset)
    detail = client.get(f"/alerts/{alert.id}", headers=auth(team.senior)).json()
    assert detail["lat"] and detail["lon"] and detail["asset"]["district"] == TEST_DISTRICT


def test_months_back_keeps_the_day_or_takes_the_last_of_a_shorter_month():
    assert image_series.months_back(dt.date(2026, 11, 29), 3) == dt.date(2026, 8, 29)
    assert image_series.months_back(dt.date(2026, 5, 31), 3) == dt.date(2026, 2, 28)
    assert image_series.months_back(dt.date(2026, 1, 15), 12) == dt.date(2025, 1, 15)


def test_officers_ask_for_an_image_series_and_the_worker_answers(db, client, pipeline):
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    body = {"months": 3, "with_isro": True, "reason": "Citizen says soil is being dumped"}
    assert client.post(f"/alerts/{alert.id}/image-series", json=body, headers=auth(team.admin)).status_code == 403  # the admin takes no step
    r = client.post(f"/alerts/{alert.id}/image-series", json=body, headers=auth(team.district))
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert client.post(f"/alerts/{alert.id}/image-series", json=body, headers=auth(team.senior)).status_code == 422  # one at a time
    pending = client.get("/pipeline/image-series", headers=TOKEN).json()["series"]
    item = next(p for p in pending if p["id"] == sid)
    assert item["with_isro"] and item["months"] == 3 and "ftl" in item["asset"]["boundaries"] and item["lat"]
    frames = [{"date": "2025-06-10", "source": "sentinel-2", "scene_id": "S2-A", "clear_pct": 98.0, "resolution_m": 10,
               "bands": "true colour", "png_b64": base64.b64encode(PNG).decode()},
              {"date": "2025-06-25", "source": "sentinel-2", "scene_id": "S2-B", "clear_pct": 75.0, "resolution_m": 10,
               "bands": "true colour", "png_b64": base64.b64encode(PNG).decode()}]
    done = client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "frames": frames,
                                                               "isro_scenes": [{"id": "L4-1", "collection": "ResourceSat-2A_LISS4-MX70_L2", "online": False}],
                                                               "detail": "2 clear looks"}, headers=TOKEN)
    assert done.status_code == 200, done.text
    listed = client.get(f"/alerts/{alert.id}/image-series", headers=auth(team.district2)).json()["items"][0]
    assert listed["status"] == "done" and [f["date"] for f in listed["frames"]] == ["2025-06-25", "2025-06-10"]  # newest first
    assert listed["requested_by"] == team.district.name and listed["isro_scenes"][0]["id"] == "L4-1"
    img = client.get(f"/alerts/{alert.id}/image-series/{sid}/frames/0", headers=auth(team.senior))
    assert img.status_code == 200 and img.content == PNG
    actions = db.scalars(text("SELECT action FROM audit_log WHERE entity = 'alert' AND entity_id = :a"), {"a": str(alert.id)}).all()
    assert {"incident.image_series_requested", "incident.image_series_done", "view.image_series"} <= set(actions)
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "failed"}, headers=TOKEN).status_code == 409
    # The official who asked hears in their inbox that the images are ready; nobody else does.
    inbox = client.get("/notifications", headers=auth(team.district)).json()
    items = inbox["items"] if isinstance(inbox, dict) else inbox
    ready = [n for n in items if n["kind"] == "satellite_review" and n.get("alert_id") == alert.id]
    assert ready and "Satellite images ready" in ready[0]["subject"] and "2 picture(s)" in ready[0]["subject"]
    other = client.get("/notifications", headers=auth(team.district2)).json()
    other_items = other["items"] if isinstance(other, dict) else other
    assert not [n for n in other_items if n["kind"] == "satellite_review" and n.get("alert_id") == alert.id]


def test_a_finished_series_cannot_change_and_rows_are_not_deleted(db, client, pipeline):
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 1, "reason": "Check"}, headers=auth(team.district)).json()["id"]
    client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "frames": []}, headers=TOKEN)
    with pytest.raises(DBAPIError, match="does not change"):
        with db.begin_nested():
            db.execute(text("UPDATE image_series SET detail = 'edited' WHERE id = :i"), {"i": sid})
    with pytest.raises(DBAPIError, match="not deleted"):
        with db.begin_nested():
            db.execute(text("DELETE FROM image_series WHERE id = :i"), {"i": sid})


def test_the_worker_retries_then_gives_up_and_bad_images_are_refused(db, client, pipeline):
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 3, "reason": "Check"}, headers=auth(team.senior)).json()["id"]
    future = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "frames": [{"date": future, "source": "sentinel-2"}]},
                       headers=TOKEN).status_code == 422
    bad_png = {"date": "2025-06-10", "source": "sentinel-2", "png_b64": base64.b64encode(b"not a png").decode()}
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "frames": [bad_png]}, headers=TOKEN).status_code == 422
    for n in range(image_series.MAX_ATTEMPTS):
        out = client.post(f"/pipeline/image-series/{sid}", json={"status": "failed", "detail": "No internet"}, headers=TOKEN).json()
    assert out["status"] == "failed" and out["attempts"] == image_series.MAX_ATTEMPTS
    assert db.get(ImageSeries, sid).done_at is not None


def test_bhoonidhi_check_signs_in_lists_and_logs_out(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path == "/auth/token":
            return httpx.Response(200, json={"access_token": "A", "refresh_token": "R", "expires_in": 1200, "token_type": "Bearer"})
        if request.url.path == "/data/collections":
            assert request.headers["Authorization"] == "Bearer A"
            return httpx.Response(200, json={"collections": [{"id": "ResourceSat-2A_LISS4-MX70_L2"}, {"id": "EOS-04_SAR-MRS_L2A"}]})
        if request.url.path == "/auth/logout":
            assert request.headers["Authorization"] == "Bearer R"
            return httpx.Response(200, json={})
        return httpx.Response(404)

    monkeypatch.setattr(settings, "bhoonidhi_user", "state.user")
    monkeypatch.setattr(settings, "bhoonidhi_password", "secret")
    out = bhoonidhi.test(httpx.Client(transport=httpx.MockTransport(handler)))
    assert out == {"ok": True, "collections": ["EOS-04_SAR-MRS_L2A", "ResourceSat-2A_LISS4-MX70_L2"], "error": None}
    assert calls[-1] == ("POST", "/auth/logout")
    assert bhoonidhi.masked_user() == "st" + "•" * 6 + "er"
    refused = bhoonidhi.test(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    assert not refused["ok"] and "refused" in refused["error"]


def test_bhoonidhi_status_never_shows_the_password(db, client, monkeypatch):
    team = Team(db)
    monkeypatch.setattr(settings, "bhoonidhi_user", "state.user")
    monkeypatch.setattr(settings, "bhoonidhi_password", "secret-pass")
    body = client.get("/satellites/bhoonidhi", headers=auth(team.senior)).json()
    assert body["configured"] and "secret-pass" not in str(body) and "state.user" not in str(body)
    assert client.get("/satellites/bhoonidhi", headers=auth(team.district)).status_code == 403
    assert client.post("/satellites/bhoonidhi/test", headers=auth(team.senior)).status_code == 403


def test_analytics_counts_by_period_with_scope_area_and_land(db, client):
    team = Team(db)
    lake = make_asset(db, mandal="Mandal One")
    parcel = make_asset(db, type="revenue_parcel", kind="parcel", cohort="E_AGENCY", mandal="Mandal Two")
    away = make_asset(db, district="Other District")
    t0 = dt.datetime(2025, 6, 2, 6, tzinfo=dt.timezone.utc)  # a Monday
    seen = dict(first_changed=dt.date(2025, 5, 20), last_clear=dt.date(2025, 5, 10))  # looks before every ingest below
    _, a1 = ingest(db, lake, at=t0, **seen)
    _, a2 = ingest(db, parcel, at=t0 + dt.timedelta(days=8), **seen)
    ingest(db, away, at=t0 + dt.timedelta(days=9), **seen)
    review(db, a1, team.district, at=t0 + dt.timedelta(days=1))
    decide(db, a1, team.senior, "CONFIRMED", at=t0 + dt.timedelta(days=3))
    kw = dict(granularity="week", start=dt.date(2025, 6, 2), end=dt.date(2025, 6, 22))
    state = analytics.compute(db, team.senior, **kw)
    assert [r["new_incidents"] for r in state["series"]] == [1, 2, 0] and state["totals"]["confirmed"] == 1
    assert state["series"][0]["median_days"] == 3.0 and state["totals"]["median_days"] == 3.0
    assert {r["name"] for r in state["by_district"]} == {TEST_DISTRICT, "Other District"}
    district = analytics.compute(db, team.district, **kw)  # their area only
    assert district["totals"]["new_incidents"] == 2 and district["scope"] == TEST_DISTRICT
    assert analytics.compute(db, team.senior, **kw, land="lakes")["totals"]["new_incidents"] == 2
    assert analytics.compute(db, team.senior, **kw, land="lands")["totals"]["new_incidents"] == 1
    assert analytics.compute(db, team.senior, **kw, district=TEST_DISTRICT, mandal="Mandal Two")["totals"]["new_incidents"] == 1
    monthly = analytics.compute(db, team.senior, granularity="month", start=dt.date(2025, 5, 1), end=dt.date(2025, 7, 31))
    assert [r["period"] for r in monthly["series"]] == ["2025-05", "2025-06", "2025-07"] and monthly["series"][1]["new_incidents"] == 3
    with pytest.raises(analytics.AnalyticsError):
        analytics.compute(db, team.senior, granularity="week", start=dt.date(2020, 1, 1), end=dt.date(2025, 1, 1))


def test_analytics_reports_download_and_are_audited(db, client):
    from pypdf import PdfReader

    team = Team(db)
    ingest(db, make_asset(db), at=dt.datetime(2025, 6, 3, 6, tzinfo=dt.timezone.utc), first_changed=dt.date(2025, 5, 20), last_clear=dt.date(2025, 5, 10))
    q = "granularity=week&start=2025-06-01&end=2025-06-30"
    assert client.get(f"/analytics?{q}", headers=auth(team.field)).status_code == 403
    assert client.get(f"/analytics?{q}", headers=auth(team.district)).json()["totals"]["new_incidents"] == 1
    pdf = client.get(f"/analytics/report.pdf?{q}", headers=auth(team.senior))
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    words = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "GeoGuard report" in words and "New incidents, by week" in words
    csv_ = client.get(f"/analytics/report.csv?{q}", headers=auth(team.senior))
    assert csv_.status_code == 200 and "attachment" in csv_.headers["content-disposition"] and "new_incidents" in csv_.text
    exports = db.scalars(text("SELECT details->>'format' FROM audit_log WHERE action = 'export.analytics' ORDER BY id")).all()
    assert exports == ["pdf", "csv"]


def test_a_field_officer_may_ask_only_on_their_visit(db, client):
    team = Team(db)
    other_field = make_user(db, "field_officer")
    _, alert = ingest(db, make_asset(db))
    body = {"months": 3, "reason": "On site, need the before images"}
    assert client.post(f"/alerts/{alert.id}/image-series", json=body, headers=auth(team.field)).status_code in (403, 404)
    from app.workflow import incidents

    incidents.assign(db, alert, team.district, team.field.id, "Visit the bund", at=dt.datetime(2025, 6, 21, 6, tzinfo=dt.timezone.utc))
    assert client.post(f"/alerts/{alert.id}/image-series", json=body, headers=auth(team.field)).status_code == 201
    assert client.post(f"/alerts/{alert.id}/image-series", json=body, headers=auth(other_field)).status_code in (403, 404)


def test_the_worker_sends_the_standard_view_first_then_adds_the_close_up(db, client, pipeline):
    """D-078: both views by default; the Sentinel-2 pictures show while the close-up is fetched."""
    team = Team(db)
    _, alert = ingest(db, make_asset(db))
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 3, "reason": "Check both views"}, headers=auth(team.senior)).json()["id"]
    assert db.get(ImageSeries, sid).with_isro  # the close-up is asked for unless turned off
    png = base64.b64encode(PNG).decode()
    s2 = [{"date": "2025-06-10", "source": "sentinel-2", "scene_id": "S2-A", "clear_pct": 98.0, "resolution_m": 10, "png_b64": png}]
    first = client.post(f"/pipeline/image-series/{sid}", json={"status": "standard", "frames": s2, "detail": "Sentinel-2: 1 look(s), 1 clear."},
                        headers=TOKEN)
    assert first.status_code == 200 and first.json()["status"] == "pending"
    seen = client.get(f"/alerts/{alert.id}/image-series", headers=auth(team.senior)).json()["items"][0]
    assert seen["status"] == "pending" and seen["standard_done"] and [f["source"] for f in seen["frames"]] == ["sentinel-2"]
    l4 = [{"date": "2025-06-12", "source": "bhoonidhi", "scene_id": "L4-A", "resolution_m": 5.8, "png_b64": png}]
    last = client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "append": True, "frames": l4,
                                                              "detail": "Sentinel-2: 1 look(s), 1 clear. ISRO: one picture."}, headers=TOKEN)
    assert last.status_code == 200 and last.json()["frames"] == 2
    done = client.get(f"/alerts/{alert.id}/image-series", headers=auth(team.senior)).json()["items"][0]
    assert done["status"] == "done" and [f["source"] for f in done["frames"]] == ["bhoonidhi", "sentinel-2"]  # newest first
    for f in done["frames"]:
        assert client.get(f"/alerts/{alert.id}/image-series/{sid}/frames/{f['n']}", headers=auth(team.senior)).status_code == 200
    actions = set(db.scalars(text("SELECT action FROM audit_log WHERE entity = 'alert' AND entity_id = :a"), {"a": str(alert.id)}).all())
    assert {"incident.image_series_standard", "incident.image_series_done"} <= actions


def test_a_test_incidents_images_are_fetched_too(db, client, pipeline):
    """D-077/D-078: the worker answers a WhatsApp test incident's request; its pictures are real."""
    team = Team(db)
    _, alert = ingest(db, make_asset(db, is_demo=True))
    sid = client.post(f"/alerts/{alert.id}/image-series", json={"months": 1, "reason": "Test incident"}, headers=auth(team.senior)).json()["id"]
    assert sid in {p["id"] for p in client.get("/pipeline/image-series", headers=TOKEN).json()["series"]}
    assert client.post(f"/pipeline/image-series/{sid}", json={"status": "done", "frames": []}, headers=TOKEN).status_code == 200


def test_the_incident_timeline_carries_the_citizen_report_and_note_text(db, client, pipeline):
    """D-078: the thread shows what the citizen reported and was told, and an official's note in words."""
    import json as _json

    from sqlalchemy import select

    from app.models import Alert, CitizenReport
    from tests.factories import TG_LAT, TG_LON, square

    team = Team(db)
    make_asset(db, geometry=square(TG_LON, TG_LAT))
    resp = client.post("/citizen/reports", data={"data": _json.dumps({"language": "en", "what": "dumping", "lon": TG_LON, "lat": TG_LAT})})
    assert resp.status_code == 201, resp.text
    report = db.scalar(select(CitizenReport).where(CitizenReport.ref == resp.json()["ref"]))
    alert = db.get(Alert, report.alert_id)
    assert client.post(f"/alerts/{alert.id}/notes", json={"text": "Spoke to the tank engineer"}, headers=auth(team.district)).status_code in (200, 201)
    tl = client.get(f"/alerts/{alert.id}", headers=auth(team.senior)).json()["timeline"]
    actions = [e["action"] for e in tl]
    assert actions[0] == "report.received" and "citizen.incident_opened" in actions
    received = tl[0]["details"]
    assert received["ref"] == report.ref and received["channel"] == "web" and received["note"]
    note = next(e for e in tl if e["action"] == "incident.note")
    assert note["details"]["text"] == "Spoke to the tank engineer" and note["actor"] == team.district.name
    told = [e for e in tl if e["action"] == "notify.incident_opened"]
    assert told and team.district.name in told[0]["details"]["recipient_names"]
    assert [e["at"] for e in tl] == sorted(e["at"] for e in tl)  # oldest first
