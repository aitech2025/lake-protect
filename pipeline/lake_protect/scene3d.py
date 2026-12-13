"""The 3D scene of a change (DECISIONS.md D-092), for the incident's 3D view.

What it holds, each from a named source and nothing invented:
- **The ground:** the Copernicus DEM (GLO-30, 30 m, from TanDEM-X radar of 2011 to 2015, so the ground
  about the time of the default 2015 reference), around the change. It is a surface model: over water it is the
  water's surface, and it says nothing of the ground now.
- **The images:** Sentinel-2 true colour of the place's reference look (the baseline dates in force, D-090/D-091) and of the
  newest clear look, on the same 10 m pixels, with one fixed stretch so the two compare like for like, and
  enlarged smoothly; they add no detail.
- **The change, pixel by pixel:** each 10 m pixel of the change with the month from which it has held its
  new state in every clear look since (verification's look record), or 0 when the record cannot say.
- **The outlines:** the lake's boundary, its buffer and the change.

The desk draws the ground in relief and raises each changed pixel as a column coloured by its month; the
column's height is the same for all and is not a measured height (the desk says so).
"""
from __future__ import annotations

import base64
import datetime as dt
import io

import numpy as np

from lake_protect.aoi import Grid, to_lonlat
from lake_protect.indices import MASKED
from lake_protect.rules import configure_gdal, rules

EPOCH_YEAR = 2015


def month_code(d: dt.date) -> int:
    return (d.year - EPOCH_YEAR) * 12 + d.month


def change_months(rec, mask: np.ndarray, family) -> np.ndarray:
    """Per pixel of mask: the month code of the first look of the final unbroken run of the new state (two
    clear looks at least), or 0 when the record cannot say."""
    cl = rec.classes(mask)
    k = cl.shape[1]
    run_start = np.full(k, -1)
    count = np.zeros(k, int)
    broken = np.zeros(k, bool)
    for i in range(rec.n - 1, -1, -1):
        inf = cl[i] != MASKED
        old = np.isin(cl[i], family)
        hit = inf & ~old & ~broken
        run_start[hit] = i
        count[hit] += 1
        broken |= inf & old
    codes = np.zeros(k, np.int32)
    ok = count >= 2
    codes[ok] = [month_code(rec.dates[i]) for i in run_start[ok]]
    return codes


def _r(v, nd: int = 6):
    if isinstance(v, (list, tuple)):
        return [_r(x, nd) for x in v]
    return round(float(v), nd)


def _geojson_ll(geom_utm) -> dict | None:
    from shapely.geometry import mapping

    if geom_utm is None or geom_utm.is_empty:
        return None
    g = mapping(to_lonlat(geom_utm.simplify(1.0)))
    return {"type": g["type"], "coordinates": _r(g["coordinates"])}


def _png_b64(rgb: np.ndarray, scale: int) -> str:
    from PIL import Image

    img = Image.fromarray(rgb, "RGB")
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def _texture(scene, sub: Grid, as_of: dt.date, label: str) -> dict:
    from lake_protect.raster import read_bands
    from lake_protect.series import stretch_fixed

    rgb = stretch_fixed(read_bands(scene, sub, as_of, cache=False))
    return {"label": label, "date": scene.date.isoformat(), "scene_id": scene.id,
            "png_b64": _png_b64(rgb, int(rules()["verification"]["scene3d"]["texture_scale"]))}


def reference_scene(aoi, sub: Grid, as_of: dt.date):
    """The clearest look over the window in the reference months (late 2015), else the fallback months."""
    from lake_protect.raster import clear_fraction, read_scl
    from lake_protect.stac import archive_scenes, scenes_for

    ref = rules()["reference"]
    whole = np.ones((sub.height, sub.width), bool)
    spans = [(ref["start"], ref["end"])]
    if ref.get("fallback_start"):
        spans.append((ref["fallback_start"], ref["fallback_end"]))
    for a, b in spans:
        a, b = dt.date.fromisoformat(str(a)), dt.date.fromisoformat(str(b))
        best = None
        for s in scenes_for(aoi.aoi_ll, a, b, archive_scenes(aoi.ring_ll.bounds, a, b)):
            try:
                f = clear_fraction(read_scl(s, sub, as_of), whole)
            except (RuntimeError, OSError, KeyError):
                continue
            if best is None or f > best[1] + 1e-6:
                best = (s, f)
            if f >= 0.98:
                break
        if best and best[1] >= 0.6:
            return best[0]
    return None


def dem(bbox_ll) -> dict | None:
    """The Copernicus DEM over bbox (lon/lat), on its own 1 arc-second grid, as decimetres."""
    configure_gdal()
    import planetary_computer
    import rasterio
    from rasterio.windows import from_bounds
    from shapely.geometry import Point, shape

    from lake_protect.verify import _pc_items

    w, s, e, n = bbox_ll
    items = _pc_items(rules()["verification"]["scene3d"]["dem_collection"], bbox_ll)
    centre = Point((w + e) / 2, (s + n) / 2)
    item = next((i for i in items if shape(i["geometry"]).contains(centre)), None)
    if item is None:
        return None
    with rasterio.open(planetary_computer.sign(item["assets"]["data"]["href"])) as src:
        win = from_bounds(w, s, e, n, src.transform).round_offsets().round_lengths()
        a = src.read(1, window=win, boundless=True, fill_value=np.nan if src.dtypes[0].startswith("float") else 0).astype(np.float32)
        t = src.window_transform(win)
        nodata = src.nodata
    if nodata is not None:
        a[a == nodata] = np.nan
    h, wd = a.shape
    bounds = [t.c, t.f + t.e * h, t.c + t.a * wd, t.f]
    dm = np.where(np.isfinite(a), np.round(a * 10), -32768).astype("<i2")
    ok = a[np.isfinite(a)]
    return {"bbox": _r(bounds, 7), "width": int(wd), "height": int(h), "dm_b64": base64.b64encode(dm.tobytes()).decode(),
            "min_m": round(float(ok.min()), 1) if ok.size else None, "max_m": round(float(ok.max()), 1) if ok.size else None,
            "source": "Copernicus DEM GLO-30", "epoch": "2011-2015", "res_m": 30}


def build(aoi, it: dict, rec, as_of: dt.date) -> dict:
    from pyproj import Transformer
    from shapely.geometry import box, shape

    from lake_protect import chips
    from lake_protect.verify import OLD_FAMILY

    g = aoi.grid
    mask = it["mask"]
    r0, r1, c0, c1 = chips.window_for(mask)
    sub = Grid(g.crs, g.x0 + c0 * g.res, g.y0 - r0 * g.res, c1 - c0, r1 - r0, g.res)
    to_ll = Transformer.from_crs(g.crs, "EPSG:4326", always_xy=True).transform
    wx0, wy1, wx1, wy0 = sub.x0, sub.y0, sub.x0 + sub.width * g.res, sub.y0 - sub.height * g.res
    corners = [to_ll(x, y) for x, y in ((wx0, wy1), (wx1, wy1), (wx1, wy0), (wx0, wy0))]

    # The changed pixels with their months.
    codes = change_months(rec, mask, OLD_FAMILY[it["change_type"]])
    ys, xs = np.nonzero(mask)
    x0 = g.x0 + xs * g.res
    y0 = g.y0 - ys * g.res
    cx = np.stack([x0, x0 + g.res, x0 + g.res, x0, x0], axis=1)
    cy = np.stack([y0, y0, y0 - g.res, y0 - g.res, y0], axis=1)
    lon, lat = to_ll(cx.ravel(), cy.ravel())
    lon, lat = np.asarray(lon).reshape(cx.shape), np.asarray(lat).reshape(cy.shape)
    pixels = [{"type": "Feature", "properties": {"m": int(m)},
               "geometry": {"type": "Polygon", "coordinates": [[[round(float(a), 7), round(float(b), 7)] for a, b in zip(lo, la)]]}}
              for lo, la, m in zip(lon, lat, codes)]
    known = codes[codes > 0]

    # The images: the reference look and the newest clear look of the record.
    textures = {}
    ref = reference_scene(aoi, sub, as_of)
    if ref is not None:
        textures["before"] = _texture(ref, sub, as_of, "reference")
    win_cls = rec.cls[:, r0:r1, c0:c1] if rec.n else None
    if win_cls is not None:
        clear = (win_cls != MASKED).reshape(rec.n, -1).mean(axis=1)
        order = [i for i in range(rec.n - 1, -1, -1) if clear[i] >= 0.9] or ([int(np.argmax(clear))] if rec.n else [])
        if order and rec.scenes:
            textures["after"] = _texture(rec.scenes[order[0]], sub, as_of, "now")

    # The ground, a little wider than the window.
    lons = [c[0] for c in corners]
    lats = [c[1] for c in corners]
    pad = 0.003
    ground = dem((min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad))

    clip = box(wx0 - 300, wy0 - 300, wx1 + 300, wy1 + 300)
    outlines = []
    for kind, geom in (("lake", aoi.primary_utm), ("buffer", aoi.buffer_outer_utm)):
        gj = _geojson_ll(geom.intersection(clip).boundary if geom is not None else None)
        if gj:
            outlines.append({"type": "Feature", "properties": {"kind": kind}, "geometry": gj})
    c = it["cand"]["geometry"]
    outlines.append({"type": "Feature", "properties": {"kind": "change"},
                     "geometry": {"type": c["type"], "coordinates": _r(c["coordinates"], 7)} if "coordinates" in c else shape(c).__geo_interface__})
    return {
        "version": 1, "as_of": as_of.isoformat(), "change_type": it["change_type"],
        "window": {"corners": _r(corners, 7), "width": sub.width, "height": sub.height, "res_m": g.res},
        "textures": textures, "dem": ground,
        "pixels": {"type": "FeatureCollection", "features": pixels},
        "months": {"first": int(known.min()) if known.size else None, "last": int(known.max()) if known.size else None,
                   "unresolved": int((codes == 0).sum()), "epoch_year": EPOCH_YEAR},
        "outlines": {"type": "FeatureCollection", "features": outlines},
    }
