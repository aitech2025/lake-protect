"""Rule sets the admin keeps in the app (DECISIONS.md D-091): the newest version of a kind is in force.

The risk score (risk.yaml), the field report check (field_check.yaml) and the baseline (the reference
image dates and the cut-off) each start from their file. When the admin saves a version on the Settings
page it is stored in `rule_sets` (append-only, one row per version) and is in force from then on. Every
score and check still stores the version it was made with.

Always read through the caller's database session, never a global one, so a test's database is never
mixed with the live one.
"""
from __future__ import annotations

from sqlalchemy import select

KINDS = ("risk", "field_check", "baseline")


def active(db, kind: str):
    """The newest rule set of this kind kept in the app, or None (the file is in force)."""
    if db is None:
        return None
    from app.models import RuleSet

    return db.scalars(select(RuleSet).where(RuleSet.kind == kind).order_by(RuleSet.id.desc()).limit(1)).first()


def body(db, kind: str) -> dict | None:
    row = active(db, kind)
    return dict(row.body) if row is not None else None
