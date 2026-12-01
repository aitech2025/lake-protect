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

The worker answers in two steps (D-078): the standard view (Sentinel-2) as soon as it is ready, then
the close-up (Bhoonidhi), which may wait on a large download. The looks are read in parallel.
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


def stretch_fixed(bands: dict):
    import numpy as np

    rgb = np.dstack([bands["red"], bands["green"], bands["blue"]])
    x = np.clip(rgb / REFLECTANCE_MAX, 0, 1) ** GAMMA
    return (np.where(np.isfinite(x), x, 0) * 255).astype(np.uint8)


def _b64(png: bytes) -> str:
    return base64.b64encode(png).decode()


def sentinel2_frames(aoi, start: dt.date, end: dt.date, log=print) -> tuple[list[dict], dict, list]:
    """The pictures, the counts of looks, and the scenes shown (each with its clear share)."""
    from lake_protect.chips import render
    from lake_protect.raster import clear_fraction, read_bands, read_scl
    from lake_protect.stac import scenes_for

    scenes = scenes_for(aoi.aoi_ll, start, end)
    view = view_grid(aoi.grid)
    newest = list(reversed(scenes))
    # The cloud layer of every look at once, then the bands of the clear ones a few at a time: the reads
    # wait on the network, so in parallel they take a fraction of the time one after another did.
    with ThreadPoolExecutor(max_workers=SCL_WORKERS) as pool:
        fracs = list(pool.map(lambda s: clear_fraction(read_scl(s, aoi.grid, end), aoi.masks["aoi"]), newest))
    clear = [(s, f) for s, f in zip(newest, fracs) if f >= MIN_CLEAR][:MAX_FRAMES]
    cloudy = sum(1 for f in fracs if f < MIN_CLEAR)
    with ThreadPoolExecutor(max_workers=PICTURE_WORKERS) as pool:
        rgbs = list(pool.map(lambda sf: stretch_fixed(read_bands(sf[0], view, end)), clear))
    frames, shown = [], []
    for (scene, frac), rgb in zip(clear, rgbs):  # newest first; drawn one at a time
        shown.append((scene, frac))
        png = render(rgb, win=(0, view.height, 0, view.width), grid=view, primary_utm=aoi.primary_utm,
                     buffer_outer_utm=aoi.buffer_outer_utm, change_utm=None, label="True colour", when=scene.acquired_at, scene_id=scene.id)
        frames.append({"date": scene.date.isoformat(), "source": "sentinel-2", "sensor": "Sentinel-2 MSI", "scene_id": scene.id,
                       "cloud_pct": scene.cloud_pct, "clear_pct": round(100 * frac, 1), "resolution_m": 10, "bands": "true colour",
                       "png_b64": _b64(png)})
        log(f"  Sentinel-2 {scene.date}: {round(100 * frac)}% clear")
    return frames, {"looks": len(scenes), "cloudy": cloudy}, shown


def _reference(aoi, shown: list, end: dt.date):
    """For a LISS-IV date, the nearest clear Sentinel-2 look (within REFERENCE_DAYS) and its bands on the
    place's view, to match the picture's colours to; None when there is none. A look already shown is
    used first; for an older close-up (D-078), the catalogue is searched around its date."""
    from lake_protect.raster import clear_fraction, read_bands, read_scl
    from lake_protect.stac import scenes_for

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
        return scene, read_bands(scene, view_grid(aoi.grid), end)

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
         reference=None) -> tuple[list[dict], list[dict], str | None]:
    """Bhoonidhi catalogue entries over the place, and the newest LISS-IV picture clear over it when asked for."""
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
                    png, bands = bh.liss4_picture(product, aoi, when=when, scene_id=s["id"], reference=ref)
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
    "standard", and what step 2 needs."""
    aoi = aoi_for(item)
    start, end = dt.date.fromisoformat(item["start_date"]), dt.date.fromisoformat(item["end_date"])
    frames, counts, shown = sentinel2_frames(aoi, start, end, log)
    detail = (f"Sentinel-2: {counts['looks']} look(s) from {start:%d %b %Y} to {end:%d %b %Y}; {len(frames)} clear enough to show "
              f"(at least {round(MIN_CLEAR * 100)}% of the place clear), {counts['cloudy']} cloudy.")
    return {"status": "standard", "frames": frames, "detail": detail}, (aoi, start, end, shown, detail)


def closeups(item: dict, source: dict | None, cache: Path, step1: tuple, log=print) -> dict:
    """Step 2 (D-078): the close-up, added to the standard view already sent (append)."""
    aoi, start, end, shown, detail = step1
    detail = [detail]
    try:
        isro_scenes, frames, note = isro(item, aoi, start, end, source, cache, log, reference=_reference(aoi, shown, end))
        if note:
            detail.append(f"ISRO: {note}.")
    except Exception as exc:  # noqa: BLE001 - Bhoonidhi failing must not lose the Sentinel-2 pictures
        isro_scenes, frames = [], []
        detail.append(f"ISRO: the Bhoonidhi search failed ({type(exc).__name__}: {str(exc)[:200]}).")
    return {"status": "done", "append": True, "frames": frames, "isro_scenes": isro_scenes, "detail": " ".join(detail)}


def build(item: dict, source: dict | None, cache: Path, log=print) -> dict:
    """Both steps in one body, for an app that takes a series in one answer."""
    first, step1 = standard(item, log)
    last = closeups(item, source, cache, step1, log)
    return {"status": "done", "frames": first["frames"] + last["frames"], "isro_scenes": last["isro_scenes"], "detail": last["detail"]}
