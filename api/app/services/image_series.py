"""Image series (D-074): the latest and past months of satellite images of an incident's place.

An officer working the incident asks; the satellite worker answers when it runs (the reviewer service,
`lp review-reports`, needs internet). It answers in two steps (D-078): the standard view first, the
Sentinel-2 pictures, within a minute or two; then the close-up, the ISRO LISS-IV picture through
Bhoonidhi, which can take longer because a product is a large download. This is an ad hoc run, on top of the weekly
screen: it reads the same Sentinel-2 catalogue, and the State's Bhoonidhi account for ISRO scenes when
one is set up. It detects nothing and tells no citizen: officials look at the pictures, add notes, and
may add the place to the weekly watch.
"""
from __future__ import annotations

import base64
import datetime as dt
import re

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit import chain
from app.models import Alert, Candidate, ImageSeries, User
from app.storage import store

MAX_ATTEMPTS = 3
MAX_FRAMES = 24
MAX_PNG_BYTES = 6 * 1024 * 1024
SOURCES = {"sentinel-2", "bhoonidhi"}
# The temporal analysis (D-087): at most this many looks, and this much JSON.
MAX_ANALYSIS_POINTS = 150
MAX_ANALYSIS_BYTES = 400_000


class SeriesError(ValueError):
    status_code = 422


def months_back(day: dt.date, months: int) -> dt.date:
    """The same day `months` months earlier (the last day of a shorter month)."""
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    m += 1
    for d in (day.day, 30, 29, 28):
        try:
            return dt.date(y, m, d)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def request(db: Session, alert: Alert, user: User, *, months: int, reason: str, at: dt.datetime, with_isro: bool = True) -> ImageSeries:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise SeriesError("Say why the images are needed")
    if not 1 <= months <= 12:
        raise SeriesError("Choose between 1 and 12 months")
    open_one = db.scalar(select(ImageSeries.id).where(ImageSeries.alert_id == alert.id, ImageSeries.status == "pending"))
    if open_one:
        raise SeriesError("Images for this incident are already being fetched")
    asset_id = db.get(Candidate, alert.candidate_id).asset_id
    end = at.date()
    row = ImageSeries(alert_id=alert.id, asset_id=asset_id, requested_by=user.id, requested_at=at, months=months,
                      start_date=months_back(end, months), end_date=end, with_isro=with_isro, reason=reason, status="pending",
                      attempts=0, frames=[], isro_scenes=[], is_demo=alert.is_demo)
    db.add(row)
    db.flush()
    chain.record(db, actor_id=user.id, action="incident.image_series_requested", entity="alert", entity_id=alert.id, at=at,
                 details={"series_id": row.id, "months": months, "from": row.start_date.isoformat(), "to": end.isoformat(),
                          "with_isro": with_isro, "reason": reason})
    return row


# The worker's first answer starts its detail with this: the standard view is in, the close-up is coming.
STANDARD_DONE = "Sentinel-2:"


def as_dict(s: ImageSeries, names: dict[int, str] | None = None) -> dict:
    return {
        # Still fetching the close-up after the standard view came in (D-078).
        "standard_done": s.status != "pending" or (s.detail or "").startswith(STANDARD_DONE),
        "id": s.id, "alert_id": s.alert_id, "asset_id": s.asset_id, "requested_by": (names or {}).get(s.requested_by),
        "requested_at": s.requested_at.isoformat(), "months": s.months, "start_date": s.start_date.isoformat(),
        "end_date": s.end_date.isoformat(), "with_isro": s.with_isro, "reason": s.reason, "status": s.status,
        "attempts": s.attempts, "done_at": s.done_at.isoformat() if s.done_at else None, "detail": s.detail,
        "frames": [{k: v for k, v in f.items() if k != "key"} | {"n": i, "has_image": bool(f.get("key"))} for i, f in enumerate(s.frames or [])],
        "isro_scenes": s.isro_scenes or [],
        # What each clear look shows inside the incident's outline (D-087); None until the worker sends it.
        "analysis": s.analysis or None,
    }


def for_alert(db: Session, alert_id: int) -> list[dict]:
    rows = list(db.scalars(select(ImageSeries).where(ImageSeries.alert_id == alert_id).order_by(ImageSeries.id.desc())))
    names = dict(db.execute(text("SELECT id, name FROM users")).all())
    return [as_dict(r, names) for r in rows]


def for_asset(db: Session, user: User, asset_id: int) -> list[dict]:
    """Every image series asked for on the incidents at this location that the person may see, newest first."""
    from app import access

    ids = db.scalars(text(f"""
        SELECT s.id FROM image_series s JOIN alerts al ON al.id = s.alert_id JOIN assets a ON a.id = s.asset_id
        WHERE s.asset_id = :a AND {access.alert_sql(user, 'al', 'a')} ORDER BY s.id DESC
    """), {"a": asset_id}).all()
    names = dict(db.execute(text("SELECT id, name FROM users")).all())
    codes = dict(db.execute(text("SELECT id, code FROM alerts WHERE id IN (SELECT alert_id FROM image_series WHERE asset_id = :a)"), {"a": asset_id}).all())
    return [as_dict(db.get(ImageSeries, i), names) | {"alert_code": codes.get(db.get(ImageSeries, i).alert_id)} for i in ids]


def pending(db: Session, limit: int = 10) -> list[ImageSeries]:
    # A WhatsApp test incident's images are fetched too: the pictures are real (D-077).
    return list(db.scalars(select(ImageSeries).where(ImageSeries.status == "pending")
                           .order_by(ImageSeries.requested_at).limit(limit)))


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value)[:80]


def _frames(s: ImageSeries, body: dict, at: dt.datetime, first: int = 0) -> list[dict]:
    frames = []
    for f in body.get("frames", [])[:MAX_FRAMES]:
        date = dt.date.fromisoformat(str(f["date"])[:10])
        if date > at.date():
            raise SeriesError("An image cannot be acquired in the future")
        if f.get("source") not in SOURCES:
            raise SeriesError(f"Unknown image source {f.get('source')}")
        out = {k: f.get(k) for k in ("date", "source", "sensor", "scene_id", "cloud_pct", "clear_pct", "resolution_m", "bands", "note", "outline")}
        out["date"] = date.isoformat()
        if f.get("png_b64"):
            png = base64.b64decode(f["png_b64"])
            if not png.startswith(b"\x89PNG") or len(png) > MAX_PNG_BYTES:
                raise SeriesError("Each image must be a PNG of at most 6 MB")
            out["key"] = store.put_object(f"series/{s.alert_id}/{s.id}/{first + len(frames):02d}_{_safe(f.get('scene_id') or date.isoformat())}.png", png)
        frames.append(out)
    return frames


def record_standard(db: Session, s: ImageSeries, body: dict, at: dt.datetime) -> ImageSeries:
    """The worker's first answer (D-078): the standard view's pictures. The series stays pending while
    the close-up is fetched; officials see these pictures at once."""
    frames = sorted(_frames(s, body, at), key=lambda f: f["date"], reverse=True)
    s.frames = frames
    detail = str(body.get("detail") or "")[:1000]
    s.detail = detail if detail.startswith(STANDARD_DONE) else f"{STANDARD_DONE} {detail}"[:1000]
    db.flush()
    chain.record(db, actor_id=None, action="incident.image_series_standard", entity="alert", entity_id=s.alert_id, at=at,
                 details={"series_id": s.id, "frames": len(frames), "dates": [f["date"] for f in frames]})
    return s


def _analysis(raw, at: dt.datetime) -> dict:
    """The worker's temporal analysis, checked: a dict, a bounded number of looks, none in the future."""
    import json

    if not isinstance(raw, dict):
        raise SeriesError("The analysis must be an object")
    points = raw.get("points") or []
    if not isinstance(points, list) or len(points) > MAX_ANALYSIS_POINTS:
        raise SeriesError(f"The analysis holds at most {MAX_ANALYSIS_POINTS} looks")
    for p in points:
        if not isinstance(p, dict) or not isinstance(p.get("cover"), dict):
            raise SeriesError("Each look of the analysis needs its land cover")
        try:
            day = dt.date.fromisoformat(str(p.get("date"))[:10])
        except ValueError as exc:
            raise SeriesError("Each look of the analysis needs its date") from exc
        if day > at.date():
            raise SeriesError("A look cannot be acquired in the future")
    if len(json.dumps(raw)) > MAX_ANALYSIS_BYTES:
        raise SeriesError("The analysis is too large")
    return raw


def record_analysis(db: Session, s: ImageSeries, analysis: dict, at: dt.datetime) -> ImageSeries:
    """The worker's second answer (D-087): the temporal analysis of the incident's outline, while the
    close-up is still being fetched. Audited with its summary."""
    s.analysis = _analysis(analysis, at)
    db.flush()
    summary = s.analysis.get("summary") or {}
    chain.record(db, actor_id=None, action="incident.image_series_analysis", entity="alert", entity_id=s.alert_id, at=at,
                 details={"series_id": s.id, "looks": len(s.analysis.get("points") or []), "error": s.analysis.get("error"),
                          "start_cover": (summary.get("start") or {}).get("cover"), "latest_cover": (summary.get("latest") or {}).get("cover"),
                          "change": summary.get("change")})
    return s


def record(db: Session, s: ImageSeries, body: dict, at: dt.datetime) -> ImageSeries:
    """The worker's answer: the pictures are stored, the series is done, and the step is audited. With
    `append`, the close-up is added to the standard view already in (D-078)."""
    kept = list(s.frames or []) if body.get("append") else []
    frames = kept + _frames(s, body, at, first=len(kept))
    frames.sort(key=lambda f: f["date"], reverse=True)
    s.frames = frames  # each step is capped at MAX_FRAMES
    if body.get("analysis") is not None:  # an app that took every step in one answer
        s.analysis = _analysis(body["analysis"], at)
    s.isro_scenes = list(body.get("isro_scenes") or [])[:200]
    s.detail = (body.get("detail") or None) and str(body["detail"])[:1000]
    s.status, s.done_at = "done", at
    db.flush()
    chain.record(db, actor_id=None, action="incident.image_series_done", entity="alert", entity_id=s.alert_id, at=at,
                 details={"series_id": s.id, "frames": len(frames), "isro_scenes": len(s.isro_scenes),
                          "dates": [f["date"] for f in frames]})
    _tell(db, s, at)
    return s


def _tell(db: Session, s: ImageSeries, at: dt.datetime) -> None:
    """The official who asked hears that the images are ready, or could not be fetched, in their inbox."""
    from app.notify import service as notify

    notify.image_series_ready(db, db.get(Alert, s.alert_id), s, at)


def failed(db: Session, s: ImageSeries, detail: str, at: dt.datetime) -> ImageSeries:
    s.attempts += 1
    s.detail = detail[:1000]
    if s.attempts >= MAX_ATTEMPTS:
        s.status, s.done_at = "failed", at
    db.flush()
    chain.record(db, actor_id=None, action="incident.image_series_failed", entity="alert", entity_id=s.alert_id, at=at,
                 details={"series_id": s.id, "attempts": s.attempts, "detail": detail[:200]})
    if s.status == "failed":
        _tell(db, s, at)
    return s
