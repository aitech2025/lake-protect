"""Ask GeoGuard: questions in plain language about locations, incidents, documents and records (D-071).

Read-only, in three steps, so what the model can reach is fixed by code:

1. **Plan.** The model turns the question into a search (structured output: area, names, kinds of record,
   incident states, change types, a time window). It sees the area names the official may use, never
   any record.
2. **Search.** This module runs that search against the database with the official's own access rules
   (app.access, D-067): a district officer finds only their areas; records are State-level. It reads
   metadata only: names, areas, boundary status, incident states, document titles and references.
   No citizen's name or number, no owner or claimant, and no file contents ever reach the model.
3. **Answer.** The model writes a short answer from those results alone, linking every record it names.

Every question is in the audit log with the search it became and how many records it returned. The
copilot never changes anything, and it reports physical change only: it makes no legal finding and
recommends no action against anyone (CONTEXT.md section 6.8, AGENTS.md).

Configuration, one of two models (D-086):
- **Claude (Anthropic):** LP_ANTHROPIC_API_KEY (or ANTHROPIC_API_KEY); LP_COPILOT_MODEL, default claude-opus-5-5.
- **Gemini (Google):** LP_GEMINI_API_KEY; LP_GEMINI_MODEL, default gemini-3.8-flash. Called through Google's
  Interactions API over plain HTTP, with `store` off. On Gemini's free tier Google may use what is sent (the
  question and the records' metadata) to improve its products; the paid tier does not. When that model is
  busy at Google, out of free quota or not available, LP_GEMINI_FALLBACK_MODELS are asked in turn (default
  gemini-3.5-flash, gemini-2.5-flash); the audit log names the model that answered.
LP_COPILOT_PROVIDER picks one when both keys are set ("anthropic" or "gemini"); empty means Claude when its key
is set, else Gemini. Without a key the page says the copilot is not set up.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import access
from app.config import settings
from app.models import User
from app.notify import routing
from app.services import alert_view

LIMIT = 25
STATES = ["OPEN", "UNDER_REVIEW", "FIELD_VISIT", "FIELD_REPORTED", "RECOMMENDED", "CONFIRMED", "DISMISSED", "CLOSED"]
CHANGES = ["building", "small_structure", "soil_fill", "levelling", "clearing", "other"]
KINDS = ["locations", "incidents", "documents", "permits", "works", "court-cases"]
FALLBACK_BETA = "server-side-fallback-2026-07-01"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_REVISION = "2026-05-20"  # the API revision the structured-output examples are written for
GEMINI_MODEL_WAIT_S = 45.0  # the longest one Gemini model is waited for before the next is asked (D-086)
GEMINI_QUESTION_S = 100.0  # one question in all, plan and answer: under the desk's 120 s wait for the API
GEMINI_MIN_WAIT_S = 5.0  # less time than this left: no other model is asked


class CopilotError(RuntimeError):
    status_code = 502


class NotConfigured(CopilotError):
    status_code = 503


def _anthropic_key() -> bool:
    return bool(settings.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def provider() -> str | None:
    """The model behind the copilot (D-086): "anthropic", "gemini", or None when neither is set up."""
    chosen = (settings.copilot_provider or "").strip().lower()
    if chosen == "gemini":
        return "gemini" if settings.gemini_api_key else None
    if chosen == "anthropic":
        return "anthropic" if _anthropic_key() else None
    if _anthropic_key():
        return "anthropic"
    return "gemini" if settings.gemini_api_key else None


def model_name() -> str | None:
    return {"anthropic": settings.copilot_model, "gemini": settings.gemini_model}.get(provider() or "")


def configured() -> bool:
    which = provider()
    if which == "anthropic":
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
    return which is not None


def gemini_models() -> list[str]:
    """The Gemini models to ask, in order (D-086): LP_GEMINI_MODEL, then each of LP_GEMINI_FALLBACK_MODELS."""
    out: list[str] = []
    for m in [settings.gemini_model, *(settings.gemini_fallback_models or "").split(",")]:
        m = (m or "").strip()
        if m and m not in out:
            out.append(m)
    return out


class Gemini:
    """Google's Gemini through the Interactions API, over plain HTTP (D-086). Nothing is stored on Google's side.

    `models` are asked in order, once each: a model that is busy at Google (5xx, "high demand", or no answer
    within GEMINI_MODEL_WAIT_S), out of its free quota (429) or not available to the key (404) hands the
    question to the next. The model that answers goes first for the rest of the question (the plan, then the
    answer), and `model` names it. One question, both steps and every model, gets GEMINI_QUESTION_S in all,
    so the desk (which waits 120 s for the API) hears back."""

    def __init__(self, api_key: str, models: str | list[str], http=None, budget_s: float | None = None):
        import time

        import httpx

        self.models = [models] if isinstance(models, str) else list(models)
        self.model = self.models[0]
        self.http = http or httpx.Client(timeout=120.0)
        self.headers = {"x-goog-api-key": api_key, "Content-Type": "application/json", "Api-Revision": GEMINI_REVISION}
        self.deadline = time.monotonic() + (GEMINI_QUESTION_S if budget_s is None else budget_s)

    def complete(self, *, system: str, messages: list[dict], max_tokens: int, schema: dict | None, effort: str) -> str:
        steps = [{"type": "user_input" if m["role"] == "user" else "model_output", "content": [{"type": "text", "text": m["content"]}]}
                 for m in messages]
        body = {"system_instruction": system, "input": steps, "store": False, "background": False,
                "generation_config": {"max_output_tokens": max_tokens, "thinking_level": effort}}
        if schema is not None:
            body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": _gemini_schema(schema)}
        import time

        tried: list[str] = []
        last: CopilotError | None = None
        for model in list(self.models):
            if self.deadline - time.monotonic() < GEMINI_MIN_WAIT_S:
                break  # no time left to wait for another model
            tried.append(model)
            try:
                text_out = self._once(model, body, schema)
            except CopilotError as exc:
                if not getattr(exc, "next_model", False):
                    raise
                last = exc
                continue
            self.models.remove(model)
            self.models.insert(0, model)
            self.model = model
            return text_out
        if last is None:
            raise CopilotError("Gemini did not answer in time: try again in a few minutes")
        if len(tried) > 1:
            raise CopilotError(f"{last} (asked {', '.join(tried)})")
        raise last

    def _once(self, model: str, body: dict, schema: dict | None) -> str:
        import time

        import httpx

        wait = max(GEMINI_MIN_WAIT_S, min(GEMINI_MODEL_WAIT_S, self.deadline - time.monotonic()))
        try:
            r = self.http.post(GEMINI_URL, headers=self.headers, json={"model": model, **body}, timeout=httpx.Timeout(wait, connect=10.0))
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise CopilotError("The copilot cannot be reached: it needs internet") from exc
        except httpx.TimeoutException as exc:  # reached Google, but the model did not answer in time: busy
            raise _next(CopilotError("Gemini did not answer in time (busy at Google): try again in a few minutes")) from exc
        except httpx.HTTPError as exc:  # the connection broke off mid-answer
            raise _next(CopilotError("The connection to Gemini broke off: try again")) from exc
        if r.status_code != 200:
            raise _gemini_error(r, model)
        out = r.json()
        if isinstance(out, list):  # as Google wraps its errors, a reply may come in a list
            out = out[0] if out and isinstance(out[0], dict) else {}
        status = out.get("status")
        if status in ("failed", "cancelled"):
            detail = "; ".join(str(e.get("message", "")) for e in out.get("errors") or [])[:200]
            raise _next(CopilotError("The copilot could not answer" + (f": {detail}" if detail else "")))
        text_out = "".join(c.get("text", "") for s in out.get("steps") or [] if s.get("type") == "model_output"
                           for c in s.get("content") or [] if c.get("type") == "text")
        if status == "incomplete" and schema is not None:
            raise CopilotError("The copilot's answer was cut short: ask a narrower question")
        if not text_out.strip():
            raise CopilotError("The copilot gave no answer")
        return text_out


def _next(exc: CopilotError) -> CopilotError:
    """Mark an error that another Gemini model may not have: busy, out of quota, unavailable or failed."""
    exc.next_model = True
    return exc


def _gemini_schema(schema):
    """The plan's JSON Schema as Gemini takes it: an enum lists values only, nullability is in "type"."""
    if isinstance(schema, dict):
        out = {k: _gemini_schema(v) for k, v in schema.items()}
        if isinstance(out.get("enum"), list):
            out["enum"] = [v for v in out["enum"] if v is not None]
        return out
    if isinstance(schema, list):
        return [_gemini_schema(v) for v in schema]
    return schema


def _gemini_error(r, model: str | None = None) -> CopilotError:
    """Google's error, in plain words; the key is never echoed. Busy, out of quota and not available are
    marked so the next model is asked (D-086)."""
    try:
        data = r.json()
    except ValueError:
        data = {}
    if isinstance(data, list):  # Google may wrap the error in a list: [{"error": {...}}]
        data = data[0] if data and isinstance(data[0], dict) else {}
    err = (data.get("error") if isinstance(data, dict) else None) or {}
    message = str(err.get("message") or "")
    status = str(err.get("status") or "").upper()
    reason = (status + " " + message).lower()
    model = model or settings.gemini_model
    if r.status_code == 429 or "resource_exhausted" in reason or "quota" in reason:
        return _next(CopilotError("The copilot's free Gemini quota is used up for now: try again in a minute, or later today"))
    if r.status_code in (401, 403) or "api key" in reason or "permission" in reason:
        return NotConfigured("The copilot's Gemini API key was refused")
    if r.status_code == 404 or status == "NOT_FOUND":
        return _next(CopilotError(f"The copilot's model ({model}) is not available to this Gemini key"))
    if r.status_code in (500, 502, 503, 504) or status in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED"):
        return _next(CopilotError("Gemini is busy at Google right now (high demand): try again in a few minutes"))
    return CopilotError(f"The copilot could not answer ({r.status_code}{': ' + message[:160] if message else ''})")


def _client():
    which = provider()
    if not configured():
        raise NotConfigured("The copilot is not set up: give the API an Anthropic API key (LP_ANTHROPIC_API_KEY) "
                            "or a Gemini API key (LP_GEMINI_API_KEY)")
    if which == "gemini":
        return Gemini(settings.gemini_api_key, gemini_models())
    import anthropic

    # The key from settings when given; otherwise the SDK's own lookup (ANTHROPIC_API_KEY and others).
    kwargs = {"api_key": settings.anthropic_api_key} if settings.anthropic_api_key else {}
    return anthropic.Anthropic(timeout=120.0, max_retries=2, **kwargs)


def _complete(client, *, system: str, messages: list[dict], max_tokens: int, schema: dict | None, effort: str) -> str:
    """One answer from whichever model is set up: its text (JSON when a schema is given)."""
    if isinstance(client, Gemini):
        return client.complete(system=system, messages=messages, max_tokens=max_tokens, schema=schema, effort=effort)
    config = {"effort": effort, **({"format": {"type": "json_schema", "schema": schema}} if schema is not None else {})}
    return _first_text(_call(client, max_tokens=max_tokens, system=system, messages=messages, output_config=config))


# 1. Plan ------------------------------------------------------------------------------------------
_NULLABLE = lambda t: {"type": [t, "null"]}  # noqa: E731
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "answerable": {"type": "boolean", "description": "False when the question is not about GeoGuard's locations, incidents, documents or records."},
        "look_in": {"type": "array", "items": {"type": "string", "enum": KINDS}, "description": "Which kinds of record to search."},
        "district": _NULLABLE("string"), "mandal": _NULLABLE("string"), "village": _NULLABLE("string"),
        "name": {**_NULLABLE("string"), "description": "Part of a location's name, e.g. 'Kapra' or 'Durgam Cheruvu'."},
        "land": {"type": ["string", "null"], "enum": ["lakes", "lands", None]},
        "incident_states": {"type": "array", "items": {"type": "string", "enum": STATES}},
        "change_types": {"type": "array", "items": {"type": "string", "enum": CHANGES}},
        "since_days": {**_NULLABLE("integer"), "description": "Only incidents first seen within this many days."},
        "words": {**_NULLABLE("string"), "description": "Words to find in document titles or references, or in record references."},
        "unconfirmed_boundary_only": {"type": "boolean"},
    },
    "required": ["answerable", "look_in", "district", "mandal", "village", "name", "land", "incident_states", "change_types",
                 "since_days", "words", "unconfirmed_boundary_only"],
    "additionalProperties": False,
}

PLAN_SYSTEM = """You turn an official's question about GeoGuard into a search. GeoGuard watches lakes and government \
land in Telangana with weekly satellite images. It holds:
- locations: lakes and land parcels, each with a district, mandal and village, a boundary (confirmed, or an estimated \
outline), and whether it is watched;
- incidents: physical changes the satellite screen found (or citizens reported), with a state ({states}) and a change \
type ({changes});
- documents: legal documents attached to a location (notifications, survey sketches, orders), by title and reference;
- permits, authorised works and court cases.

Fill every field. Use only area names from the lists below, spelled as they are there; leave an area null when the \
question names none. Put a place name that is not an area into `name`. "Open" or "pending" incidents are the states \
before a decision (OPEN, UNDER_REVIEW, FIELD_VISIT, FIELD_REPORTED, RECOMMENDED). Choose every kind of record the \
answer needs; questions about one location usually need its incidents and documents too. Set answerable to false only \
for questions with nothing to do with these records.

Areas this official may search:
{areas}"""


def _areas_text(db: Session, user: User) -> str:
    rows = db.execute(text(
        f"SELECT DISTINCT district, mandal, village FROM assets a WHERE NOT a.is_demo AND a.district IS NOT NULL AND {access.asset_sql(user, 'a')} "
        "ORDER BY 1, 2, 3")).all()
    tree: dict[str, dict[str, set[str]]] = {}
    for d, m, v in rows:
        tree.setdefault(d, {}).setdefault(m or "", set()).update([v] if v else [])
    lines = []
    for d, mandals in tree.items():
        lines.append(f"District {d}:")
        for m, villages in mandals.items():
            if m:
                lines.append(f"  mandal {m}: villages {', '.join(sorted(villages)) or '-'}")
    return "\n".join(lines) or "(none)"


def _first_text(message) -> str:
    return next((b.text for b in message.content if getattr(b, "type", "") == "text"), "")


def _call(client, **kwargs):
    import anthropic

    try:
        message = client.beta.messages.create(
            model=settings.copilot_model,
            betas=[FALLBACK_BETA],
            fallbacks="default",  # a policy decline is retried on the server's fallback model
            **kwargs,
        )
    except anthropic.RateLimitError as exc:
        raise CopilotError("The copilot is busy: try again in a minute") from exc
    except anthropic.AuthenticationError as exc:
        raise NotConfigured("The copilot's API key was refused") from exc
    except anthropic.APIStatusError as exc:
        # Say why when the API says why (no credit, a model the key cannot use), never the key itself.
        reason = str(((getattr(exc, "body", None) or {}).get("error") or {}).get("message") or "") if isinstance(getattr(exc, "body", None), dict) else ""
        if "credit balance" in reason.lower():
            raise CopilotError("The copilot's Anthropic account has no credit left: add credits under Plans & Billing at "
                               "console.anthropic.com, then ask again") from exc
        if exc.status_code == 404 or "model" in reason.lower():
            raise CopilotError(f"The copilot's model ({settings.copilot_model}) is not available to this API key") from exc
        raise CopilotError(f"The copilot could not answer ({exc.status_code})") from exc
    except anthropic.APIConnectionError as exc:
        raise CopilotError("The copilot cannot be reached: it needs internet") from exc
    if message.stop_reason == "refusal":
        raise CopilotError("The copilot declined this question")
    return message


def plan(client, db: Session, user: User, question: str, history: list[dict]) -> dict:
    messages = []
    for turn in history[-3:]:  # earlier questions in this conversation, so follow-ups make sense
        messages += [{"role": "user", "content": turn["question"]}, {"role": "assistant", "content": turn["answer"][:2000]}]
    messages.append({"role": "user", "content": question})
    reply = _complete(
        client,
        max_tokens=8000,
        system=PLAN_SYSTEM.format(states=", ".join(STATES), changes=", ".join(CHANGES), areas=_areas_text(db, user)),
        messages=messages,
        schema=PLAN_SCHEMA,
        effort="low",
    )
    try:
        out = json.loads(reply)
    except json.JSONDecodeError as exc:
        raise CopilotError("The copilot could not read the question") from exc
    out["look_in"] = [k for k in out.get("look_in", []) if k in KINDS]
    return out


# 2. Search ----------------------------------------------------------------------------------------
def _like(value: str | None) -> str | None:
    """A case-blind 'contains' pattern; %, _ and backslash in the words are taken literally."""
    value = (value or "").strip()
    if not value:
        return None
    escaped = re.sub(r"([\\%_])", r"\\\1", value)
    return f"%{escaped}%"


def _area_sql(alias: str) -> str:
    return " ".join(
        f"AND (CAST(:{k} AS text) IS NULL OR lower(btrim(coalesce({alias}.{k}, ''))) = lower(btrim(CAST(:{k} AS text))))"
        for k in ("district", "mandal", "village"))


def search(db: Session, user: User, p: dict, *, now: dt.datetime) -> dict:
    """Run the plan with the official's access rules. Metadata only; every row carries its link."""
    area = {k: p.get(k) or None for k in ("district", "mandal", "village")}
    name = _like(p.get("name"))
    land = p.get("land")
    types = {"lakes": ["lake"], "lands": ["revenue_parcel", "agency_parcel", "recovered_parcel", "endowment_land", "forest_land"]}.get(land or "")
    found: dict[str, list[dict]] = {}
    look = set(p.get("look_in") or [])

    if "locations" in look or "documents" in look or not look:
        rows = db.execute(text(f"""
            SELECT a.id, a.name, a.type::text AS type, a.district, a.mandal, a.village, a.area_acres, a.monitored,
                   b.status AS boundary_status,
                   (SELECT count(*) FROM alerts al JOIN candidates c ON c.id = al.candidate_id
                     WHERE c.asset_id = a.id AND NOT al.is_demo AND al.state IN ('OPEN','UNDER_REVIEW','FIELD_VISIT','FIELD_REPORTED','RECOMMENDED')) AS open_incidents
            FROM assets a
            LEFT JOIN LATERAL (SELECT status::text AS status FROM boundaries WHERE asset_id = a.id AND kind IN ('ftl','parcel')
                               ORDER BY valid_from DESC, version DESC LIMIT 1) b ON true
            WHERE NOT a.is_demo AND {access.asset_sql(user, 'a')} {_area_sql('a')}
              AND (CAST(:name AS text) IS NULL OR a.name ILIKE CAST(:name AS text) OR coalesce(a.name_te, '') ILIKE CAST(:name AS text))
              AND (CAST(:types AS text[]) IS NULL OR a.type::text = ANY(CAST(:types AS text[])))
              AND (NOT CAST(:unconfirmed AS boolean) OR b.status IN ('derived', 'survey_number_only', 'preliminary_notification'))
            ORDER BY open_incidents DESC, a.name LIMIT :n
        """), {**area, "name": name, "types": types, "unconfirmed": bool(p.get("unconfirmed_boundary_only")), "n": LIMIT}).mappings().all()
        found["locations"] = [{**dict(r), "area_acres": float(r["area_acres"]) if r["area_acres"] is not None else None,
                               "link": f"/assets/{r['id']}"} for r in rows]

    if "incidents" in look:
        states = ",".join(p.get("incident_states") or []) or None
        changes = ",".join(p.get("change_types") or []) or None
        rows = alert_view.list_alerts(db, state=states, change_type=changes, user=user, now=now, **area)
        since = p.get("since_days")
        loc_ids = {r["id"] for r in found.get("locations", [])} if name else None
        out = []
        for r in rows:
            if loc_ids is not None and r["asset_id"] not in loc_ids:
                continue
            if land and (r["asset_type"] == "lake") != (land == "lakes"):
                continue
            first = dt.datetime.fromisoformat(str(r["first_changed_at"])) if r.get("first_changed_at") else None
            if since and first and first.tzinfo and (now - first).days > since:
                continue
            out.append({"id": r["id"], "code": r["code"], "location": r["asset_name"], "state": r["state"], "change": r["change_type"],
                        "acres": r["area_acres"], "first_seen": str(r["first_changed_at"])[:10], "zone": r.get("zone"),
                        "district": r.get("district"), "mandal": r.get("mandal"), "village": r.get("village"),
                        "origin": r.get("origin"), "link": f"/alerts/{r['id']}"})
        found["incidents"] = out[:LIMIT]

    if "documents" in look:
        ids = [r["id"] for r in found.get("locations", [])] if (name or any(area.values())) else None
        rows = db.execute(text(f"""
            SELECT d.id, d.asset_id, a.name AS location, d.doc_type, d.title, d.reference, d.issued_on, d.issued_by,
                   (d.file_key IS NOT NULL) AS has_file, d.added_at
            FROM asset_documents d JOIN assets a ON a.id = d.asset_id
            WHERE NOT d.is_demo AND {access.asset_sql(user, 'a')}
              AND (CAST(:ids AS bigint[]) IS NULL OR d.asset_id = ANY(CAST(:ids AS bigint[])))
              AND (CAST(:w AS text) IS NULL OR d.title ILIKE CAST(:w AS text) OR coalesce(d.reference, '') ILIKE CAST(:w AS text)
                   OR coalesce(d.issued_by, '') ILIKE CAST(:w AS text))
              AND NOT EXISTS (SELECT 1 FROM asset_documents n WHERE n.supersedes_id = d.id)
            ORDER BY d.added_at DESC LIMIT :n
        """), {"ids": ids, "w": _like(p.get("words")), "n": LIMIT}).mappings().all()
        found["documents"] = [{**dict(r), "issued_on": str(r["issued_on"]) if r["issued_on"] else None, "added_at": str(r["added_at"])[:10],
                               "link": f"/assets/{r['asset_id']}"} for r in rows]

    # Permits, works and court cases are State-level registers (D-067).
    record_kinds = [k for k in ("permits", "works", "court-cases") if k in look]
    if record_kinds and not access.statewide(user):
        found["note"] = [{"text": "Permits, authorised works and court cases are State-level records: a district officer cannot search them."}]
    elif record_kinds:
        w = _like(p.get("words")) or _like(p.get("name"))
        queries = {
            "permits": "SELECT id, ref, source, kind, valid_from, valid_to FROM permits WHERE removed_at IS NULL AND NOT is_demo "
                       "AND (CAST(:w AS text) IS NULL OR ref ILIKE CAST(:w AS text) OR source ILIKE CAST(:w AS text) OR kind ILIKE CAST(:w AS text))",
            "works": "SELECT id, ref, agency, description, starts_on, ends_on FROM authorised_works WHERE removed_at IS NULL AND NOT is_demo "
                     "AND (CAST(:w AS text) IS NULL OR ref ILIKE CAST(:w AS text) OR agency ILIKE CAST(:w AS text) OR description ILIKE CAST(:w AS text))",
            "court-cases": "SELECT k.id, k.case_no, k.court, k.status, k.next_hearing, a.name AS location FROM court_cases k "
                           "LEFT JOIN assets a ON a.id = k.asset_id WHERE k.removed_at IS NULL AND NOT k.is_demo "
                           "AND (CAST(:w AS text) IS NULL OR k.case_no ILIKE CAST(:w AS text) OR k.court ILIKE CAST(:w AS text) "
                           "OR coalesce(a.name, '') ILIKE CAST(:w AS text))",
        }
        for kind in record_kinds:
            rows = db.execute(text(queries[kind] + " ORDER BY id DESC LIMIT :n"), {"w": w, "n": LIMIT}).mappings().all()
            found[kind] = [{k: (str(v) if isinstance(v, dt.date) else v) for k, v in r.items()} | {"link": f"/records?section={kind}"} for r in rows]
    return found


# 3. Answer ----------------------------------------------------------------------------------------
ANSWER_SYSTEM = """You answer an official's question about GeoGuard, Telangana's weekly satellite watch over lakes and \
government land, using only the records given to you as JSON. Rules:
- Use only those records. When they do not answer the question, say so plainly, and say what the official could \
look at instead. Never invent a location, incident, document, date or number.
- Each record has a `link`. Name records with markdown links to it, e.g. [Kapra Lake](/assets/12) or \
[LP-2026-0015](/alerts/5). Use no other links.
- Satellite images show physical change only. Make no legal finding about a place or a change: do not say it breaks \
any law or rule. Never name or guess at who is responsible, and never recommend removing a structure or any action \
against a person. Officials decide.
- An estimated boundary ("derived", "survey_number_only") is not a confirmed legal line: say so when it matters.
- Distinguish "no clear look" from "no change".
- Be brief: a sentence or two, then a short list if there are several records. At most about 200 words. Answer in \
{language}."""


def answer(client, question: str, found: dict, language: str) -> str:
    payload = json.dumps(found, ensure_ascii=False, default=str)
    reply = _complete(
        client,
        max_tokens=16000,
        system=ANSWER_SYSTEM.format(language="Telugu" if language == "te" else "English"),
        messages=[{"role": "user", "content": f"Records found:\n{payload}\n\nQuestion: {question}"}],
        schema=None,
        effort="medium",
    )
    return reply.strip()


def ask(db: Session, user: User, question: str, *, history: list[dict], language: str, now: dt.datetime) -> dict:
    client = _client()
    p = plan(client, db, user, question, history)
    if not p.get("answerable", True):
        found: dict = {}
        reply = ("I can answer questions about GeoGuard's locations, incidents, documents and records only." if language != "te"
                 else "నేను GeoGuard ప్రదేశాలు, సంఘటనలు, పత్రాలు, రికార్డుల గురించిన ప్రశ్నలకు మాత్రమే సమాధానం ఇవ్వగలను.")
    else:
        found = search(db, user, p, now=now)
        reply = answer(client, question, found, language)
    counts = {k: len(v) for k, v in found.items() if k != "note"}
    # The model that answered (D-086): with Gemini, a fallback when the first one was busy.
    model = client.model if isinstance(client, Gemini) else settings.copilot_model
    return {"answer": reply, "plan": p, "results": found, "counts": counts, "model": model,
            "scope": "Telangana" if access.statewide(user) else [f"{a['mandal']}, {a['district']}" if a.get("mandal") else a["district"]
                                                                  for a in routing.areas_of(db, user.id)]}
