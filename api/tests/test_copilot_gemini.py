"""D-086: Ask GeoGuard on Google Gemini, through the Interactions API, against a fake Google endpoint."""
import json

import httpx
import pytest
from sqlalchemy import text

from app import copilot
from app.config import settings
from tests.factories import Team, auth, make_asset


def _plan(**kw) -> dict:
    return {"answerable": True, "look_in": ["locations"], "district": None, "mandal": None, "village": None, "name": None, "land": None,
            "incident_states": [], "change_types": [], "since_days": None, "words": None, "unconfirmed_boundary_only": False} | kw


@pytest.fixture()
def gemini(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "copilot_provider", None)
    sent = []

    def install(handler):
        def wrapped(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return handler(request, json.loads(request.content))
        monkeypatch.setattr(copilot, "_client", lambda: copilot.Gemini("test-gemini-key", "gemini-test", http=httpx.Client(transport=httpx.MockTransport(wrapped))))
    return install, sent


def _ok(text_out: str, status: str = "completed") -> httpx.Response:
    return httpx.Response(200, json={"id": "i1", "status": status, "steps": [
        {"type": "user_input", "content": [{"type": "text", "text": "q"}]},
        {"type": "model_output", "content": [{"type": "text", "text": text_out}]}]})


def test_the_provider_follows_the_keys_and_the_setting(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    for anthropic_key, gemini_key, chosen, expected in (
        (None, None, None, None), (None, "g", None, "gemini"), ("a", None, None, "anthropic"), ("a", "g", None, "anthropic"),
        ("a", "g", "gemini", "gemini"), ("a", None, "gemini", None), (None, "g", "Anthropic", None),
    ):
        monkeypatch.setattr(settings, "anthropic_api_key", anthropic_key)
        monkeypatch.setattr(settings, "gemini_api_key", gemini_key)
        monkeypatch.setattr(settings, "copilot_provider", chosen)
        assert copilot.provider() == expected, (anthropic_key, gemini_key, chosen)


def test_gemini_plans_searches_and_answers_with_nothing_stored(db, client, gemini):
    install, sent = gemini
    team = Team(db)
    make_asset(db, name="Gemini Cheruvu")

    def handler(request, body):
        if "response_format" in body:  # the plan: JSON against the plan's schema
            fmt = body["response_format"]
            assert fmt["mime_type"] == "application/json" and fmt["schema"]["required"]
            assert None not in fmt["schema"]["properties"]["land"]["enum"]  # enum values only; null is in "type"
            return _ok(json.dumps(_plan(name="gemini")))
        assert "Gemini Cheruvu" in body["input"][-1]["content"][0]["text"]
        return _ok("One location matches: [Gemini Cheruvu](/assets/1).")

    install(handler)
    status = client.get("/copilot/status", headers=auth(team.senior)).json()
    assert status == {"configured": True, "provider": "gemini", "model": settings.gemini_model}
    r = client.post("/copilot/ask", json={"question": "Tell me about Gemini Cheruvu"}, headers=auth(team.senior))
    assert r.status_code == 200, r.text
    assert r.json()["answer"].startswith("One location matches") and r.json()["counts"] == {"locations": 1}
    first = json.loads(sent[0].content)
    assert str(sent[0].url) == copilot.GEMINI_URL and sent[0].headers["x-goog-api-key"] == "test-gemini-key"
    assert first["store"] is False and first["system_instruction"] and first["input"][-1]["type"] == "user_input"
    assert "Gemini Cheruvu" not in first["system_instruction"]  # the planner sees area names, never records
    logged = db.execute(text("SELECT details FROM audit_log WHERE action = 'copilot.asked' ORDER BY id DESC LIMIT 1")).scalar_one()
    assert logged["model"] == "gemini-test" and r.json()["model"] == "gemini-test"  # the model that answered


@pytest.mark.parametrize("response, words, status", [
    (httpx.Response(429, json={"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}}), "quota", 502),
    (httpx.Response(400, json={"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT"}}), "key was refused", 503),
    # As Google really sends it: the error inside a list.
    (httpx.Response(400, json=[{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}]), "key was refused", 503),
    (httpx.Response(200, json={"id": "i1", "status": "failed", "errors": [{"code": 13, "message": "internal"}], "steps": []}), "could not answer", 502),
    (httpx.Response(200, json={"id": "i1", "status": "incomplete", "steps": []}), "cut short", 502),
    # As Google said it every time from 1 to 3 Dec 2026.
    (httpx.Response(503, json={"error": {"code": 503, "message": "gemini-test is currently experiencing high demand, spikes in demand are "
                                         "usually temporary. Please try again later.", "status": "UNAVAILABLE"}}), "busy", 502),
    # A message naming a model is not taken for "model not available"; only a 404 is.
    (httpx.Response(400, json={"error": {"code": 400, "message": "Invalid model_output step", "status": "INVALID_ARGUMENT"}}), "could not answer (400", 502),
])
def test_gemini_errors_are_said_plainly_and_audited(db, client, gemini, response, words, status):
    install, _ = gemini
    team = Team(db)
    install(lambda request, body: response)
    r = client.post("/copilot/ask", json={"question": "Which lakes have open incidents?"}, headers=auth(team.senior))
    assert r.status_code == status and words in r.json()["detail"] and "test-gemini-key" not in r.text


def _busy(model: str) -> httpx.Response:
    return httpx.Response(503, json={"error": {"code": 503, "status": "UNAVAILABLE",
                                               "message": f"{model} is currently experiencing high demand. Please try again later."}})


def test_the_models_are_the_setting_then_its_fallbacks_each_once(monkeypatch):
    monkeypatch.setattr(settings, "gemini_model", "gemini-a")
    monkeypatch.setattr(settings, "gemini_fallback_models", " gemini-b, ,gemini-a,gemini-c ")
    assert copilot.gemini_models() == ["gemini-a", "gemini-b", "gemini-c"]
    monkeypatch.setattr(settings, "gemini_fallback_models", "")
    assert copilot.gemini_models() == ["gemini-a"]


def test_a_busy_model_hands_the_question_to_the_next_which_then_answers_both_steps(db, client, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "copilot_provider", None)
    monkeypatch.setattr(settings, "gemini_model", "gemini-busy")
    monkeypatch.setattr(settings, "gemini_fallback_models", "gemini-free,gemini-spare")
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body["model"])
        if body["model"] == "gemini-busy":
            return _busy("gemini-busy")
        if "response_format" in body:
            return _ok(json.dumps(_plan(name="fallback")))
        return _ok("One location matches.")

    # The models as the app reads them from the settings, over a fake Google endpoint.
    monkeypatch.setattr(copilot, "_client", lambda: copilot.Gemini(settings.gemini_api_key, copilot.gemini_models(),
                                                                   http=httpx.Client(transport=httpx.MockTransport(handler))))
    team = Team(db)
    make_asset(db, name="Fallback Cheruvu")
    r = client.post("/copilot/ask", json={"question": "Tell me about Fallback Cheruvu"}, headers=auth(team.senior))
    assert r.status_code == 200, r.text
    # The busy model once, then the next one for the plan, and the same one again for the answer.
    assert asked == ["gemini-busy", "gemini-free", "gemini-free"]
    assert r.json()["model"] == "gemini-free"
    logged = db.execute(text("SELECT details FROM audit_log WHERE action = 'copilot.asked' ORDER BY id DESC LIMIT 1")).scalar_one()
    assert logged["model"] == "gemini-free"


def test_when_every_model_is_busy_it_says_so_and_names_them():
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        asked.append(model)
        return _busy(model)

    g = copilot.Gemini("k", ["gemini-a", "gemini-b"], http=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(copilot.CopilotError) as caught:
        g.complete(system="s", messages=[{"role": "user", "content": "q"}], max_tokens=10, schema=None, effort="low")
    assert asked == ["gemini-a", "gemini-b"]
    assert "busy" in str(caught.value) and "gemini-a, gemini-b" in str(caught.value)


@pytest.mark.parametrize("response, cls", [
    (httpx.Response(400, json={"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT"}}), copilot.NotConfigured),
    (httpx.Response(400, json={"error": {"code": 400, "message": "Bad request", "status": "INVALID_ARGUMENT"}}), copilot.CopilotError),
    (httpx.Response(200, json={"id": "i1", "status": "incomplete", "steps": []}), copilot.CopilotError),
])
def test_a_refused_key_or_a_bad_question_is_not_tried_on_another_model(response, cls):
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["model"])
        return response

    g = copilot.Gemini("k", ["gemini-a", "gemini-b"], http=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(cls):
        g.complete(system="s", messages=[{"role": "user", "content": "q"}], max_tokens=10, schema={"type": "object"}, effort="low")
    assert asked == ["gemini-a"]


def test_a_model_that_does_not_answer_in_time_hands_over_but_no_internet_does_not():
    asked = []

    def slow_first(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        asked.append(model)
        if model == "gemini-a":  # as gemini-3.8-flash did on 4 Dec 2026: no answer at all
            raise httpx.ReadTimeout("timed out", request=request)
        return _ok("answered")

    g = copilot.Gemini("k", ["gemini-a", "gemini-b"], http=httpx.Client(transport=httpx.MockTransport(slow_first)))
    assert g.complete(system="s", messages=[{"role": "user", "content": "q"}], max_tokens=10, schema=None, effort="low") == "answered"
    assert asked == ["gemini-a", "gemini-b"] and g.model == "gemini-b"

    asked.clear()

    def offline(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["model"])
        raise httpx.ConnectError("name resolution failed", request=request)

    g = copilot.Gemini("k", ["gemini-a", "gemini-b"], http=httpx.Client(transport=httpx.MockTransport(offline)))
    with pytest.raises(copilot.CopilotError, match="needs internet"):
        g.complete(system="s", messages=[{"role": "user", "content": "q"}], max_tokens=10, schema=None, effort="low")
    assert asked == ["gemini-a"]


def test_no_model_is_asked_once_the_question_has_used_its_time():
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(1)
        return _ok("late")

    g = copilot.Gemini("k", ["gemini-a"], http=httpx.Client(transport=httpx.MockTransport(handler)), budget_s=0)
    with pytest.raises(copilot.CopilotError, match="did not answer in time"):
        g.complete(system="s", messages=[{"role": "user", "content": "q"}], max_tokens=10, schema=None, effort="low")
    assert asked == []
