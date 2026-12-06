"""Which district and mandal an outline lies in (D-060, D-088).

The same OpenStreetMap boundaries the real lakes were placed with (`data/areas/admin_orr.geojson`:
five districts whole, and the mandals around the ORR), so an official's area matches a location by
name whichever source the location came from. Outside them, a connector keeps the source's own
names. A point inside the outline decides, as for the real lakes.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from shapely import STRtree
from shapely.geometry import shape

from app.config import settings

AREAS_FILE = "data/areas/admin_orr.geojson"


@lru_cache(maxsize=1)
def _areas() -> dict[str, tuple[STRtree, list[str]]]:
    path = Path(settings.repo_dir) / AREAS_FILE
    if not path.is_file():
        return {}
    features = json.loads(path.read_text(encoding="utf-8")).get("features") or []
    out = {}
    for level in ("district", "mandal"):
        chosen = [f for f in features if (f.get("properties") or {}).get("level") == level and f.get("geometry")]
        out[level] = (STRtree([shape(f["geometry"]) for f in chosen]), [f["properties"]["name"] for f in chosen])
    return out


def place(geometry: dict) -> tuple[str | None, str | None]:
    """(district, mandal) by OpenStreetMap's boundaries; None where the outline lies outside them."""
    areas = _areas()
    if not areas:
        return None, None
    point = shape(geometry).representative_point()
    found: dict[str, str | None] = {}
    for level, (tree, names) in areas.items():
        hits = tree.query(point, predicate="within")
        found[level] = names[int(min(hits))] if len(hits) else None
    if found.get("district") is None:
        return None, None
    return found["district"], found.get("mandal")
