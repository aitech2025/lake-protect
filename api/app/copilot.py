"""Ask GeoGuard: questions in plain language about locations, incidents, documents and records (D-071).

Read-only, in three steps, so what the model can reach is fixed by code:

1. **Plan.** Claude turns the question into a search (structured output: area, names, kinds of record,
   incident states, change types, a time window). It sees the area names the official may use, never
   any record.
2. **Search.** This module runs that search against the database with the official's own access rules
   (app.access, D-067): a district officer finds only their areas; records are State-level. It reads
   metadata only: names, areas, boundary status, incident states, document titles and references.
   No citizen's name or number, no owner or claimant, and no file contents ever reach the model.
3. **Answer.** Claude writes a short answer from those results alone, linking every record it names.

Every question is in the audit log with the search it became and how many records it returned. The
copilot never changes anything, and it reports physical change only: it makes no legal finding and
recommends no action against anyone (CONTEXT.md section 6.8, AGENTS.md).

Configuration: LP_ANTHROPIC_API_KEY (or ANTHROPIC_API_KEY); LP_COPILOT_MODEL, default claude-opus-5-5.
Without a key the page says the copilot is not set up.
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


class CopilotError(RuntimeError):
    status_code = 502


class NotConfigured(CopilotError):
    status_code = 503


def configured() -> bool:
    if not (settings.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def _client():
    if not configured():
        raise NotConfigured("The copilot is not set up: give the API an Anthropic API key (LP_ANTHROPIC_API_KEY)")
    import anthropic

    # The key from settings when given; otherwise the SDK's own lookup (ANTHROPIC_API_KEY and others).
    kwargs = {"api_key": settings.anthropic_api_key} if settings.anthropic_api_key else {}
    return anthropic.Anthropic(timeout=120.0, max_retries=2, **kwargs)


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
    message = _call(
        client,
        max_tokens=8000,
        system=PLAN_SYSTEM.format(states=", ".join(STATES), changes=", ".join(CHANGES), areas=_areas_text(db, user)),
        messages=messages,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": PLAN_SCHEMA}},
    )
    try:
        out = json.loads(_first_text(message))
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
    message = _call(
        client,
        max_tokens=16000,
        system=ANSWER_SYSTEM.format(language="Telugu" if language == "te" else "English"),
        messages=[{"role": "user", "content": f"Records found:\n{payload}\n\nQuestion: {question}"}],
        output_config={"effort": "medium"},
    )
    return _first_text(message).strip()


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
    return {"answer": reply, "plan": p, "results": found, "counts": counts,
            "scope": "Telangana" if access.statewide(user) else [f"{a['mandal']}, {a['district']}" if a.get("mandal") else a["district"]
                                                                  for a in routing.areas_of(db, user.id)]}
