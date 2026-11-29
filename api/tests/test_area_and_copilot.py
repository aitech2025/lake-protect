"""D-070 and D-071: the registry's district, mandal and village filters; the WhatsApp simulator's
incidents shown to the admin only; and Ask GeoGuard's search, scope, audit and set-up check."""
import datetime as dt
import json
from types import SimpleNamespace

from sqlalchemy import text

from app import copilot
from app.config import settings
from tests.factories import TEST_DISTRICT, Team, auth, ingest, make_asset

UTC = dt.timezone.utc
NOW = dt.datetime(2025, 7, 1, tzinfo=UTC)


def test_registry_lists_filter_by_district_mandal_and_village(db, client):
    team = Team(db)
    a = make_asset(db, name="Filter Lake A", mandal="Mandal One", village="Village X")
    b = make_asset(db, name="Filter Lake B", district="Other District", mandal="Mandal Two", village="Village Y")
    # Every location already has its registry identity, bridged by legacy_asset_id (migration 0017).
    assert db.scalar(text("SELECT count(*) FROM public_assets WHERE legacy_asset_id IN (:a, :b)"), {"a": a.id, "b": b.id}) == 2
    url = "/api/v1/platform/assets?limit=500"
    names = lambda q: {x["display_name"] for x in client.get(url + q, headers=auth(team.senior)).json()["items"]}  # noqa: E731
    assert {"Filter Lake A", "Filter Lake B"} <= names("")
    assert "Filter Lake A" in names(f"&district={TEST_DISTRICT.lower()}") and "Filter Lake B" not in names(f"&district={TEST_DISTRICT}")
    assert names("&district=Other%20District&mandal=Mandal%20Two&village=Village%20Y") == {"Filter Lake B"}
    row = next(x for x in client.get(url, headers=auth(team.senior)).json()["items"] if x["display_name"] == "Filter Lake A")
    assert (row["district"], row["mandal"], row["village"]) == (TEST_DISTRICT, "Mandal One", "Village X")
    assert client.get("/api/v1/platform/candidate-assets?district=Nowhere", headers=auth(team.senior)).json()["items"] == []


def test_simulator_incidents_are_shown_to_the_admin_only(db, client):
    team = Team(db)
    real = ingest(db, make_asset(db))[1]
    test = ingest(db, make_asset(db, is_demo=True))[1]
    assert test.is_demo
    admin = {x["id"] for x in client.get("/alerts", headers=auth(team.admin)).json()["items"]}
    senior = {x["id"] for x in client.get("/alerts", headers=auth(team.senior)).json()["items"]}
    assert {real.id, test.id} <= admin and real.id in senior and test.id not in senior


def _plan(**kw) -> dict:
    return {"answerable": True, "look_in": ["locations", "incidents", "documents", "permits", "court-cases"], "district": None, "mandal": None,
            "village": None, "name": None, "land": None, "incident_states": [], "change_types": [], "since_days": None, "words": None,
            "unconfirmed_boundary_only": False} | kw


def test_copilot_search_keeps_to_the_officials_area_and_state_level_records(db):
    team = Team(db)
    mine = make_asset(db, name="Copilot Cheruvu", mandal="Mandal One")
    other = make_asset(db, name="Copilot Kunta", district="Other District")
    ingest(db, mine)
    ingest(db, other)
    found = copilot.search(db, team.district, _plan(name="copilot"), now=NOW)
    assert {r["name"] for r in found["locations"]} == {"Copilot Cheruvu"}
    assert [r["location"] for r in found["incidents"]] == ["Copilot Cheruvu"]
    assert "permits" not in found and found["note"]  # records are State-level (D-067)
    senior = copilot.search(db, team.senior, _plan(name="copilot"), now=NOW)
    assert {r["name"] for r in senior["locations"]} == {"Copilot Cheruvu", "Copilot Kunta"} and "permits" in senior
    # Nothing about people reaches the model: rows carry no reporter, owner or contact fields.
    flat = json.dumps(senior, default=str)
    assert all(k not in flat for k in ("phone", "reporter", "owner", "claimant", "email"))
    # The wildcard characters of a name are taken literally.
    assert copilot.search(db, team.senior, _plan(name="%"), now=NOW)["locations"] == []


def test_copilot_says_when_it_is_not_set_up(db, client, monkeypatch):
    team = Team(db)
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert client.get("/copilot/status", headers=auth(team.district)).json()["configured"] is False
    r = client.post("/copilot/ask", json={"question": "Which lakes have open incidents?"}, headers=auth(team.district))
    assert r.status_code == 503 and "not set up" in r.json()["detail"]


def test_copilot_plans_searches_answers_and_audits(db, client, monkeypatch):
    team = Team(db)
    make_asset(db, name="Audit Cheruvu")
    calls = []

    def fake_call(client_, **kwargs):
        calls.append(kwargs)
        if "format" in kwargs["output_config"]:  # the plan
            body = json.dumps(_plan(look_in=["locations"], name="audit"))
        else:  # the answer, written from the records it was given
            assert "Audit Cheruvu" in kwargs["messages"][-1]["content"]
            body = "One location matches: [Audit Cheruvu](/assets/1)."
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=body)], stop_reason="end_turn")

    monkeypatch.setattr(copilot, "_client", lambda: object())
    monkeypatch.setattr(copilot, "_call", fake_call)
    r = client.post("/copilot/ask", json={"question": "Tell me about Audit Cheruvu", "language": "en"}, headers=auth(team.senior))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["answer"].startswith("One location matches") and out["counts"] == {"locations": 1}
    assert "Audit Cheruvu" not in calls[0]["system"]  # the planner sees area names, never records
    logged = db.execute(text("SELECT details FROM audit_log WHERE action = 'copilot.asked' ORDER BY id DESC LIMIT 1")).scalar_one()
    assert logged["question"] == "Tell me about Audit Cheruvu" and logged["counts"] == {"locations": 1}
