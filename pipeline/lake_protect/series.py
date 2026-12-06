"""An image series of one place (DECISIONS.md D-074): the latest and past months of satellite images.

An ad hoc run, asked for by an official, on top of the weekly screen. It detects nothing; it gives the
official pictures to look at:
- **Sentinel-2:** one true-colour picture for each look in the months asked for where at least 60% of
  the place is clear of cloud, newest first, with the boundary and buffer drawn, at 10 m pixels.
  Cloudy looks are counted, not shown, so "no picture" is never read as "no change".
- **Bhoonidhi (ISRO):** when the State's account is set up and the ISRO source is on, the catalogue
  entries whose picture covers the place in the same months and the year before; and, when the
  official asked for it, a picture at 5 m pixels from the newest LISS-IV product that is clear over
  the place on its preview. LISS-IV passes over a place only a few times a year, so when none in the
  months asked is clear, the newest clear one of the LOOKBACK_DAYS before is shown, marked as older;
  and each scene in the months asked that was too cloudy gets a quick look, its preview around the
  place, so the official sees the cloud (D-078).
  Its colours are matched to the nearest clear Sentinel-2 look within REFERENCE_DAYS (simulated
  natural colour), or it is false colour when there is none.

The worker answers in steps (D-078, D-087): the standard view (Sentinel-2) as soon as it is ready, then
the temporal analysis, then the close-up (Bhoonidhi), which may wait on a large download. The looks are
read in parallel.

**The incident's outline on every picture (D-087).** The API sends the incident's polygon: the change the
weekly screen found, or the spot a citizen reported. Every picture, Sentinel-2 and LISS-IV, is then
centred on it (`focus_grid`) and outlines it in yellow, so a 1,000 sq m change on a large lake is clearly
visible rather than a few pixels in a picture of the whole lake.

**The temporal analysis (D-087).** For every look in which at least half of the outline is clear, what the
look shows inside the outline: the share of each land cover (the weekly screen's own classes and
thresholds, `detect_rules.yaml`), and the mean greenness (NDVI), wetness (MNDWI) and bare-soil index (BSI);
and the same for the ground around it (20 to 120 m out), so a change of the place alone can be told from
one of the whole area, such as the season. The analysis reaches back far enough to include the
change's last clear look. It describes physical land cover only; it is not a finding.
"""
from __future__ import annotations

import base64
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from shapely.geometry import box, mapping

from lake_protect.review import aoi_for

MIN_CLEAR = 0.6
MAX_FRAMES = 18
PREVIEWS = 8  # LISS-IV previews looked at, newest first, before choosing which product to download
GOOD_CLEAR = 0.9  # a preview this clear over the place is taken before a newer one that is only clear enough
REFERENCE_DAYS = 30  # the farthest a Sentinel-2 look may be from a LISS-IV picture to match its colours
SCL_WORKERS = 8  # looks whose cloud layer is read at once (small windows; a look may run beside it, D-082)
PICTURE_WORKERS = 3  # clear looks whose bands are read at once (each reads its five bands in parallel)
LOOKBACK_DAYS = 365  # how far before the months asked to look for a clear close-up (D-078)
BEFORE_NOTE = "before the months asked"
SEARCH_SPAN_DAYS = 366  # Bhoonidhi refuses a search over a longer date range ("Date range too big")
VIEW_M = 1000  # a picture shows at least this much ground, so a small place keeps its surroundings
# One fixed stretch for every date, so two pictures of the same place compare like for like: surface
# reflectance 0 to 0.3 mapped to the screen, brightened with a gamma of 0.6.
REFLECTANCE_MAX = 0.3
GAMMA = 0.6


def view_grid(grid, side_m: float = VIEW_M):
    """The place's grid, widened about its centre to at least side_m on each side."""
    from lake_protect.aoi import Grid

    w = max(grid.width, int(round(side_m / grid.res)))
    h = max(grid.height, int(round(side_m / grid.res)))
    cx = grid.x0 + grid.width * grid.res / 2
    cy = grid.y0 - grid.height * grid.res / 2
    return Grid(grid.crs, cx - w * grid.res / 2, cy + h * grid.res / 2, w, h, grid.res)


FOCUS_MAX_M = 4000  # a picture centred on a change shows at most this much ground


def change_of(item: dict) -> dict | None:
    """The incident's polygon the API sent (D-087), in UTM, with what it is; None from an older API."""
    from shapely.geometry import shape

    from lake_protect.aoi import to_utm

    c = item.get("change") or {}
    if not c.get("geometry"):
        return None
    g = shape(c["geometry"])
    if not g.is_valid:
        g = g.buffer(0)
    if g.is_empty:
        return None
    return {**c, "utm": to_utm(g)}


def focus_grid(aoi, change_utm, side_m: float = VIEW_M):
    """A square view centred on the change: at least side_m across and four times the change's size (at
    most FOCUS_MAX_M), on the place's own pixel lattice so every date lands on the same pixels."""
    import math

    from lake_protect.aoi import Grid

    res = aoi.grid.res
    w, s, e, n = change_utm.bounds
    side = min(FOCUS_MAX_M, max(side_m, 4 * max(e - w, n - s)))
    px = int(math.ceil(side / res))
    cx, cy = (w + e) / 2, (s + n) / 2
    x0 = math.floor((cx - px * res / 2) / res) * res
    y0 = math.ceil((cy + px * res / 2) / res) * res
    return Grid(aoi.grid.crs, x0, y0, px, px, res)


def stretch_fixed(bands: dict):
    import numpy as np

    rgb = np.dstack([bands["red"], bands["green"], bands["blue"]])
    x = np.clip(rgb / REFLECTANCE_MAX, 0, 1) ** GAMMA
    return (np.where(np.isfinite(x), x, 0) * 255).astype(np.uint8)


def _b64(png: bytes) -> str:
    return base64.b64encode(png).decode()


def sentinel2_frames(aoi, start: dt.date, end: dt.date, log=print, change: dict | None = None) -> tuple[list[dict], dict, list]:
    """The pictures, the counts of looks, and the scenes shown (each with its clear share).

    With the incident's polygon (`change_of`, D-087), each picture is centred on it, outlines it in yellow,
    and its clear share is that of the picture itself."""
    import numpy as np

    from lake_protect.chips import render
    from lake_protect.raster import clear_fraction, read_bands, read_scl
    from lake_protect.stac import scenes_for

    scenes = scenes_for(aoi.aoi_ll, start, end)
    view = focus_grid(aoi, change["utm"]) if change else view_grid(aoi.grid)
    newest = list(reversed(scenes))
    if change:
        whole = np.ones((view.height, view.width), bool)

        def frac_of(s):
            return clear_fraction(read_scl(s, view, end), whole)
    else:
        def frac_of(s):
            return clear_fraction(read_scl(s, aoi.grid, end), aoi.masks["aoi"])
    # The cloud layer of every look at once, then the bands of the clear ones a few at a time: the reads
    # wait on the network, so in parallel they take a fraction of the time one after another did.
    with ThreadPoolExecutor(max_workers=SCL_WORKERS) as pool:
        fracs = list(pool.map(frac_of, newest))
    clear = [(s, f) for s, f in zip(newest, fracs) if f >= MIN_CLEAR][:MAX_FRAMES]
    cloudy = sum(1 for f in fracs if f < MIN_CLEAR)
    with ThreadPoolExecutor(max_workers=PICTURE_WORKERS) as pool:
        rgbs = list(pool.map(lambda sf: stretch_fixed(read_bands(sf[0], view, end)), clear))
    frames, shown = [], []
    for (scene, frac), rgb in zip(clear, rgbs):  # newest first; drawn one at a time
        shown.append((scene, frac))
        png = render(rgb, win=(0, view.height, 0, view.width), grid=view, primary_utm=aoi.primary_utm,
                     buffer_outer_utm=aoi.buffer_outer_utm, change_utm=change["utm"] if change else None,
                     label="True colour", when=scene.acquired_at, scene_id=scene.id)
        frames.append({"date": scene.date.isoformat(), "source": "sentinel-2", "sensor": "Sentinel-2 MSI", "scene_id": scene.id,
                       "cloud_pct": scene.cloud_pct, "clear_pct": round(100 * frac, 1), "resolution_m": 10, "bands": "true colour",
                       "outline": (change.get("kind") or "detected_change") if change else None, "png_b64": _b64(png)})
        log(f"  Sentinel-2 {scene.date}: {round(100 * frac)}% clear")
    return frames, {"looks": len(scenes), "cloudy": cloudy}, shown


# The temporal analysis (D-087) ------------------------------------------------------------------------
COVER = {1: "water", 2: "vegetation", 3: "bare", 4: "built", 5: "other"}  # indices.WATER ... OTHER
ANALYSIS_LEAD_DAYS = 60  # the analysis starts this long before the change's last clear look
ANALYSIS_MAX_DAYS = 730  # and reaches back two years at most
ANALYSIS_MAX_LOOKS = 90  # the newest looks kept, when there are more
MIN_SPOT_CLEAR = 0.5  # a look counts when at least this share of the outline is clear
AROUND_M = (20, 120)  # the ground around the outline: from 20 m to 120 m out
MIN_AROUND_CLEAR = 0.3  # the ground around is described only when this share of it is clear


def spot_masks(change_utm, grid):
    """Pixels inside the outline, and the ring of ground around it, on grid. A spot smaller than a pixel
    takes every pixel it touches."""
    import numpy as np
    from rasterio.features import rasterize

    def burn(g, touched: bool = False):
        if g is None or g.is_empty:
            return np.zeros((grid.height, grid.width), bool)
        return rasterize([(mapping(g), 1)], out_shape=(grid.height, grid.width), transform=grid.transform, fill=0,
                         dtype="uint8", all_touched=touched).astype(bool)

    spot = burn(change_utm)
    if not spot.any():
        spot = burn(change_utm, touched=True)
    near, far = AROUND_M
    around = burn(change_utm.buffer(far)) & ~burn(change_utm.buffer(near), touched=True) & ~spot
    return spot, around


def _cover(cls, mask) -> dict:
    import numpy as np

    c = cls[mask]
    c = c[c != 0]
    if c.size == 0:
        return {}
    return {name: round(float(np.mean(c == code)), 3) for code, name in COVER.items() if np.any(c == code)}


def _mean(a, mask) -> float | None:
    import numpy as np

    v = a[mask]
    v = v[np.isfinite(v)]
    return round(float(v.mean()), 3) if v.size else None


def look_figures(bands: dict, clear, spot, around, cfg: dict | None = None) -> dict | None:
    """What one look shows inside the outline and around it; None when under MIN_SPOT_CLEAR of the outline
    is clear. Land cover with the weekly screen's own classes (indices.classify)."""
    from lake_protect.indices import bsi, classify, mndwi, ndvi

    n = int(spot.sum())
    if n == 0:
        return None
    cls = classify(bands, clear, cfg)
    seen = spot & (cls != 0)
    share = float(seen.sum()) / n
    if share < MIN_SPOT_CLEAR:
        return None
    index = {"ndvi": ndvi(bands["nir"], bands["red"]), "mndwi": mndwi(bands["green"], bands["swir16"]),
             "bsi": bsi(bands["swir16"], bands["red"], bands["nir"], bands["blue"])}
    out = {"clear_pct": round(100 * share, 1), "cover": _cover(cls, seen), "inside": {k: _mean(v, seen) for k, v in index.items()},
           "around_cover": {}, "around": {}}
    around_seen = around & (cls != 0)
    if around.any() and around_seen.sum() >= MIN_AROUND_CLEAR * around.sum():
        out["around_cover"] = _cover(cls, around_seen)
        out["around"] = {k: _mean(v, around_seen) for k, v in index.items()}
    return out


def dominant(cover: dict) -> tuple[str | None, float]:
    """The land cover with the largest share, and its share."""
    if not cover:
        return None, 0.0
    name = max(sorted(cover), key=lambda k: cover[k])
    return name, cover[name]


def summarise(points: list[dict]) -> dict:
    """In words an official can read: the land cover inside the outline at the first and the latest look,
    and, when it differs, the look from which the latest cover has held in every look since (with the
    look before it). The same for the ground around. Facts of land cover only."""
    if not points:
        return {"looks": 0, "start": None, "latest": None, "change": None, "around_start": None, "around_latest": None}
    doms = [dominant(p["cover"]) for p in points]
    names = [d[0] for d in doms]
    out = {
        "looks": len(points),
        "start": {"date": points[0]["date"], "cover": names[0], "share": doms[0][1]},
        "latest": {"date": points[-1]["date"], "cover": names[-1], "share": doms[-1][1]},
        "change": None,
    }
    if names[-1] != names[0]:
        k = len(names) - 1
        while k > 0 and names[k - 1] == names[-1]:
            k -= 1
        out["change"] = {"from_cover": names[k - 1], "to_cover": names[-1], "last_before": points[k - 1]["date"],
                         "since": points[k]["date"], "looks_since": len(names) - k}
    around = [dominant(p["around_cover"])[0] for p in points if p.get("around_cover")]
    out["around_start"] = around[0] if around else None
    out["around_latest"] = around[-1] if around else None
    return out


def temporal_analysis(aoi, change: dict, start: dt.date, end: dt.date, log=print) -> dict:
    """The temporal analysis of the incident's outline (D-087): every look from the months asked (reaching
    back to before the change's last clear look) in which the outline is clear enough, and a summary."""
    from lake_protect.raster import clear_mask, read_bands, read_scl
    from lake_protect.rules import rule_version
    from lake_protect.stac import scenes_for

    a_start = start
    if change.get("last_clear_at"):
        a_start = min(a_start, dt.date.fromisoformat(str(change["last_clear_at"])[:10]) - dt.timedelta(days=ANALYSIS_LEAD_DAYS))
    a_start = max(a_start, end - dt.timedelta(days=ANALYSIS_MAX_DAYS))
    view = focus_grid(aoi, change["utm"])
    spot, around = spot_masks(change["utm"], view)
    scenes = scenes_for(aoi.aoi_ll, a_start, end)

    def scl_of(s):
        try:
            return clear_mask(read_scl(s, view, end))
        except (RuntimeError, OSError, KeyError):
            return None

    def bands_of(s):
        try:
            return read_bands(s, view, end)
        except (RuntimeError, OSError, KeyError):
            return None

    with ThreadPoolExecutor(max_workers=SCL_WORKERS) as pool:
        masks = list(pool.map(scl_of, scenes))
    need = max(1, int(spot.sum()))
    usable = [(s, m) for s, m in zip(scenes, masks) if m is not None and (m & spot).sum() >= MIN_SPOT_CLEAR * need]
    usable = usable[-ANALYSIS_MAX_LOOKS:]
    with ThreadPoolExecutor(max_workers=PICTURE_WORKERS) as pool:
        bands = list(pool.map(lambda sm: bands_of(sm[0]), usable))
    points = []
    for (scene, clear), b in zip(usable, bands):
        figures = look_figures(b, clear, spot, around) if b is not None else None
        if figures:
            points.append({"date": scene.date.isoformat(), "scene_id": scene.id, **figures})
    log(f"  Analysis: {len(points)} look(s) with the outline clear, of {len(scenes)} from {a_start} to {end}")
    return {
        "version": 1, "rule_version": rule_version(), "from": a_start.isoformat(), "to": end.isoformat(),
        "looks_searched": len(scenes), "outline": {"kind": change.get("kind") or "detected_change", "area_sq_m": round(change["utm"].area)},
        "around_m": list(AROUND_M), "min_clear_pct": round(100 * MIN_SPOT_CLEAR),
        "detected": {"last_clear_at": change.get("last_clear_at"), "first_changed_at": change.get("first_changed_at")},
        "points": points, "summary": summarise(points),
    }


def _reference(aoi, shown: list, end: dt.date, view=None):
    """For a LISS-IV date, the nearest clear Sentinel-2 look (within REFERENCE_DAYS) and its bands on the
    picture's view, to match the picture's colours to; None when there is none. A look already shown is
    used first; for an older close-up (D-078), the catalogue is searched around its date."""
    from lake_protect.raster import clear_fraction, read_bands, read_scl
    from lake_protect.stac import scenes_for

    view = view or view_grid(aoi.grid)

    def nearest(day: dt.date):
        near = [(abs((s.date - day).days), -frac, s) for s, frac in shown if abs((s.date - day).days) <= REFERENCE_DAYS]
        if not near:
            around = scenes_for(aoi.aoi_ll, day - dt.timedelta(days=REFERENCE_DAYS), min(day + dt.timedelta(days=REFERENCE_DAYS), end))
            with ThreadPoolExecutor(max_workers=SCL_WORKERS) as pool:
                fracs = list(pool.map(lambda s: clear_fraction(read_scl(s, aoi.grid, end), aoi.masks["aoi"]), around))
            near = [(abs((s.date - day).days), -f, s) for s, f in zip(around, fracs) if f >= MIN_CLEAR]
        if not near:
            return None
        scene = min(near, key=lambda t: (t[0], t[1]))[2]
        return scene, read_bands(scene, view, end)

    return nearest


def choose(scenes: list[dict], clear: dict) -> list[dict]:
    """The order to try downloading in: those clear over the place on their preview (GOOD_CLEAR), then
    those clear enough (MIN_CLEAR), then those with no preview; newest first within each. Cloudy ones
    are left out, and so are those whose preview was not looked at."""
    rated = [s for s in scenes if s["id"] in clear]
    good = [s for s in rated if clear[s["id"]] is not None and clear[s["id"]] >= GOOD_CLEAR]
    fair = [s for s in rated if clear[s["id"]] is not None and MIN_CLEAR <= clear[s["id"]] < GOOD_CLEAR]
    return good + fair + [s for s in rated if clear[s["id"]] is None]


def search_span(client, geometry: dict, since: dt.date, end: dt.date, collections: list[str]) -> list[dict]:
    """A catalogue search over any range: newest first, in pieces Bhoonidhi accepts, each scene once."""
    found, seen = [], set()
    hi = end
    while hi >= since:
        lo = max(since, hi - dt.timedelta(days=SEARCH_SPAN_DAYS - 1))
        for f in client.search(geometry, lo, hi, collections):
            if f.get("id") not in seen:
                seen.add(f.get("id"))
                found.append(f)
        hi = lo - dt.timedelta(days=1)
    return found


def isro(item: dict, aoi, start: dt.date, end: dt.date, source: dict | None, cache: Path, log=print,
         reference=None, view=None, change_utm=None) -> tuple[list[dict], list[dict], str | None]:
    """Bhoonidhi catalogue entries over the place, and the newest LISS-IV picture clear over it when asked for.
    With `view` and `change_utm` (D-087), the picture is centred on the incident's outline and draws it."""
    from lake_protect.integrations import bhoonidhi as bh

    creds = bh.credentials()
    if source is None:
        return [], [], "The ISRO source is switched off on the Satellites page"
    if creds is None:
        return [], [], "No Bhoonidhi account is set up (LP_BHOONIDHI_USER, LP_BHOONIDHI_PASSWORD)"
    collections = source.get("collections") or bh.DEFAULT_COLLECTIONS
    frames: list[dict] = []
    note = None
    with bh.Bhoonidhi(*creds) as client:
        place = box(*aoi.aoi_ll.bounds)
        # The months asked and the year before: LISS-IV passes over a place only a few times a year.
        found = search_span(client, mapping(place), start - dt.timedelta(days=LOOKBACK_DAYS), end, collections)
        # Only the scenes whose picture holds the whole place: a LISS-IV product's rectangle is wider
        # than its picture, and a download is about 600 MB.
        found = [f for f in found if bh.picture_footprint(f).contains(place)]
        by_id = {f.get("id"): f for f in found}
        scenes = sorted((bh.scene_summary(f) for f in found), key=lambda s: s["date"] or "", reverse=True)
        for s in scenes:
            s["in_window"] = bool(s["date"]) and s["date"] >= start.isoformat()
        log(f"  Bhoonidhi: {len(scenes)} scene(s) covering the place in {', '.join(collections)}, "
            f"{sum(s['in_window'] for s in scenes)} in the months asked")
        if item.get("with_isro"):
            fetchable = [s for s in scenes if s["online"] and s["date"] and "LISS4" in (s["collection"] or "").upper()]
            recent = [s for s in fetchable if s["in_window"]]
            older = [s for s in fetchable if not s["in_window"]]
            # Cloud first, on the free previews: a cloudy product is never downloaded.
            clear: dict[str, float | None] = {}
            seen: dict[str, tuple] = {}

            def rate(s: dict) -> None:
                image = client.preview_image(by_id[s["id"]])
                window = bh.preview_window(by_id[s["id"]], aoi.aoi_ll.bounds, image.size) if image is not None else None
                clear[s["id"]] = None if image is None else (0.0 if window is None else bh.clear_in_preview(image, window))
                if window is not None:
                    seen[s["id"]] = (image, window)
                s["clear_pct"] = None if clear[s["id"]] is None else round(100 * clear[s["id"]], 1)
                log(f"  Bhoonidhi preview {s['date']}: " + ("no preview" if clear[s["id"]] is None else f"{s['clear_pct']}% clear"))

            for s in recent[:PREVIEWS]:
                rate(s)
            if not any((clear.get(s["id"]) or 0) >= MIN_CLEAR for s in recent):
                for s in older[:PREVIEWS]:  # newest first, until one is clear
                    rate(s)
                    if (clear[s["id"]] or 0) >= GOOD_CLEAR:
                        break
            # A quick look of each scene in the months asked too cloudy to download: the official sees why.
            for s in recent:
                c = clear.get(s["id"])
                if s["id"] in seen and c is not None and c < MIN_CLEAR:
                    image, window = seen[s["id"]]
                    frames.append({"date": s["date"], "source": "bhoonidhi", "sensor": "Resourcesat LISS-IV (quick look)", "scene_id": s["id"],
                                   "cloud_pct": s["cloud_pct"], "clear_pct": s["clear_pct"],
                                   "resolution_m": bh.preview_pixel_m(by_id[s["id"]], image.size), "bands": "quick look, false colour",
                                   "note": "cloudy on the preview: not downloaded", "png_b64": _b64(bh.quicklook_png(image, window))})
            order = choose(recent, clear) + choose(older, clear)
            if not fetchable:
                note = "No LISS-IV product over the place in these months or the year before can be downloaded online"
            elif not order:
                note = (f"The {len(clear)} newest LISS-IV picture(s) over the place were cloudy on their previews "
                        f"(less than {round(MIN_CLEAR * 100)}% clear); none was downloaded")
            for s in order[:2]:  # the best; the next one if it cannot be read
                try:
                    product = client.download(s["id"], s["collection"], cache / "bhoonidhi")
                    day = dt.date.fromisoformat(s["date"])
                    when = dt.datetime.combine(day, dt.time(5), tzinfo=dt.timezone.utc)
                    ref = reference(day) if reference else None
                    png, bands = bh.liss4_picture(product, aoi, when=when, scene_id=s["id"], reference=ref, view=view, change_utm=change_utm)
                    frames.append({"date": s["date"], "source": "bhoonidhi", "sensor": "Resourcesat LISS-IV", "scene_id": s["id"],
                                   "cloud_pct": s["cloud_pct"], "clear_pct": s["clear_pct"], "resolution_m": 5.8, "bands": bands,
                                   "note": None if s["in_window"] else BEFORE_NOTE, "png_b64": _b64(png)})
                    log(f"  Bhoonidhi picture {s['date']}: {bands}")
                    note = None if s["in_window"] else (
                        f"No LISS-IV picture in the months asked was clear over the place; this is the newest clear one, "
                        f"of {day:%d %b %Y}")
                    break
                except bh.BhoonidhiError as exc:
                    note = f"{s['id']}: {exc}"
                    log(f"  Bhoonidhi picture: {exc}")
    return scenes, frames, note


def standard(item: dict, log=print) -> tuple[dict, tuple]:
    """Step 1 (D-078): the standard view, the body for POST /pipeline/image-series/{id} with status
    "standard", and what the later steps need."""
    aoi = aoi_for(item)
    start, end = dt.date.fromisoformat(item["start_date"]), dt.date.fromisoformat(item["end_date"])
    change = change_of(item)
    frames, counts, shown = sentinel2_frames(aoi, start, end, log, change=change)
    where = "of the picture" if change else "of the place"
    detail = (f"Sentinel-2: {counts['looks']} look(s) from {start:%d %b %Y} to {end:%d %b %Y}; {len(frames)} clear enough to show "
              f"(at least {round(MIN_CLEAR * 100)}% {where} clear), {counts['cloudy']} cloudy.")
    return {"status": "standard", "frames": frames, "detail": detail}, (aoi, start, end, shown, detail, change)


def analysis_body(item: dict, step1: tuple, log=print) -> dict | None:
    """Step 2 (D-087): the temporal analysis of the incident's outline, for status "analysis". None when the
    API sent no outline (an older API). A failure is said, never taken for "no change"."""
    aoi, start, end, _shown, _detail, change = step1
    if change is None:
        return None
    try:
        return temporal_analysis(aoi, change, start, end, log)
    except Exception as exc:  # noqa: BLE001 - the pictures stand without the analysis
        log(f"  Analysis failed: {type(exc).__name__}: {exc}")
        return {"version": 1, "error": f"{type(exc).__name__}: {str(exc)[:300]}", "points": [], "summary": summarise([])}


def closeups(item: dict, source: dict | None, cache: Path, step1: tuple, log=print) -> dict:
    """Step 3 (D-078): the close-up, added to the standard view already sent (append)."""
    aoi, start, end, shown, detail, change = step1
    view = focus_grid(aoi, change["utm"]) if change else None
    detail = [detail]
    try:
        isro_scenes, frames, note = isro(item, aoi, start, end, source, cache, log, reference=_reference(aoi, shown, end, view),
                                         view=view, change_utm=change["utm"] if change else None)
        if change:  # the downloaded close-ups draw the outline; a quick look only boxes the place
            for f in frames:
                if not str(f.get("bands", "")).startswith("quick look"):
                    f["outline"] = change.get("kind") or "detected_change"
        if note:
            detail.append(f"ISRO: {note}.")
    except Exception as exc:  # noqa: BLE001 - Bhoonidhi failing must not lose the Sentinel-2 pictures
        isro_scenes, frames = [], []
        detail.append(f"ISRO: the Bhoonidhi search failed ({type(exc).__name__}: {str(exc)[:200]}).")
    return {"status": "done", "append": True, "frames": frames, "isro_scenes": isro_scenes, "detail": " ".join(detail)}


def build(item: dict, source: dict | None, cache: Path, log=print) -> dict:
    """Every step in one body, for an app that takes a series in one answer."""
    first, step1 = standard(item, log)
    analysis = analysis_body(item, step1, log)
    last = closeups(item, source, cache, step1, log)
    body = {"status": "done", "frames": first["frames"] + last["frames"], "isro_scenes": last["isro_scenes"], "detail": last["detail"]}
    if analysis is not None:
        body["analysis"] = analysis
    return body
