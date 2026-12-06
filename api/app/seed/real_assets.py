"""Load real assets from data/assets.geojson.

    python -m app.seed.real_assets /srv/data/assets.geojson

Idempotent by asset_key. If a boundary geometry changed in the file, a new version is added and
the old one stays retrievable. Real assets are never marked is_demo.

baseline_date: the feature's `baseline_date` when the file gives one (DECISIONS.md D-039: HYDRAA's
policy cut-off, 19 July 2024), otherwise the date the boundary was retrieved (D-014). Only change
first seen after it can alert (rule 3). A changed baseline on an existing asset is updated and
logged. The backtest sets its own per-case baseline and does not read this value.

district, mandal and village: from the file (for the OpenStreetMap lakes, `lp assets-areas`: D-060 for
district and mandal, D-069 for the village).
A changed area on an existing asset is updated and logged: it decides which officials are notified.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit import chain
from app.models import Asset
from app.services import boundaries as bsvc

REQUIRED_BOUNDARY_FIELDS = ("kind", "status", "source_name", "source_url", "source_date")


def load(db: Session, path: Path) -> dict:
    collection = json.loads(path.read_text(encoding="utf-8"))
    created = versioned = unchanged = rebased = placed = kept = 0
    # D-088: an outline from a source the owner ranked above OpenStreetMap (sources.yaml
    # outline_precedence) stays current; this file does not put the OpenStreetMap one back.
    from app.sources import engine as source_engine

    preferred = set(source_engine.settings().get("outline_precedence") or [])
    for feature in collection["features"]:
        p = feature["properties"]
        b = p["boundary"]
        missing = [f for f in REQUIRED_BOUNDARY_FIELDS if not b.get(f)]
        if missing:
            raise ValueError(f"{p['asset_key']}: boundary is missing {missing}")
        if p.get("is_demo"):
            raise ValueError(f"{p['asset_key']}: demo data does not belong in the real asset file")
        source_date = dt.date.fromisoformat(b["source_date"])
        baseline = dt.date.fromisoformat(p["baseline_date"]) if p.get("baseline_date") else source_date
        asset = db.scalar(select(Asset).where(Asset.asset_key == p["asset_key"]))
        if asset is None:
            asset = Asset(
                asset_key=p["asset_key"],
                name=p["name"],
                name_te=p.get("name_te"),
                type=p["type"],
                cohort=p["cohort"],
                district=p.get("district"),
                mandal=p.get("mandal"),
                village=p.get("village"),
                survey_numbers=p.get("survey_numbers") or [],
                area_acres=p.get("area_acres"),
                custodian_agency=p.get("custodian_agency"),
                has_cctv=p.get("has_cctv"),
                baseline_date=baseline,
                is_demo=False,
                notes=p.get("notes"),
            )
            db.add(asset)
            db.flush()
            created += 1
        else:
            if asset.baseline_date != baseline:
                chain.record(
                    db,
                    actor_id=None,
                    action="asset.baseline_changed",
                    entity="asset",
                    entity_id=asset.id,
                    details={"from": asset.baseline_date.isoformat(), "to": baseline.isoformat(), "source": str(path.name)},
                )
                asset.baseline_date = baseline
                rebased += 1
            area = {k: p.get(k) for k in ("district", "mandal", "village")}
            if area != {k: getattr(asset, k) for k in area}:
                chain.record(
                    db,
                    actor_id=None,
                    action="asset.area_changed",
                    entity="asset",
                    entity_id=asset.id,
                    details={"from": {k: getattr(asset, k) for k in area}, "to": area, "source": p.get("area_source") or str(path.name),
                             **({"village_source": p["village_source"]} if p.get("village_source") else {})},
                )
                for k, v in area.items():
                    setattr(asset, k, v)
                placed += 1
            current = bsvc.primary_of(bsvc.current_boundary_set(db, asset.id))
            from_source = current is not None and db.scalar(
                text("SELECT s.connector FROM boundaries b JOIN source_snapshots s ON s.id = b.source_snapshot_id WHERE b.id = :i"),
                {"i": current["id"]},
            )
            if from_source in preferred:
                kept += 1
                continue
            same = current is not None and db.scalar(
                text("SELECT ST_Equals(geom, ST_GeomFromGeoJSON(:g)) FROM boundaries WHERE id = :i"),
                {"g": json.dumps(feature["geometry"]), "i": current["id"]},
            )
            if same:
                unchanged += 1
                continue
            versioned += 1
        bsvc.add_version(
            db,
            asset,
            kind=b["kind"],
            status=b["status"],
            geometry=feature["geometry"],
            source_name=b["source_name"],
            source_url=b.get("source_url"),
            source_date=source_date,
            notification_ref=b.get("notification_ref"),
            certified_by=b.get("certified_by"),
            valid_from=source_date,
        )
    db.commit()
    out = {"created": created, "new_versions": versioned, "unchanged": unchanged}
    if rebased:
        out["baseline_changed"] = rebased
    if placed:
        out["area_changed"] = placed
    if kept:
        out["kept_source_outline"] = kept
    return out


if __name__ == "__main__":
    from app.db import SessionLocal

    target = Path(sys.argv[1] if len(sys.argv) > 1 else "/srv/data/assets.geojson")
    with SessionLocal() as session:
        print(load(session, target))
