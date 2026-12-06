"""ISRO's Bhoonidhi catalogue (NRSC), for the image series an official asks for (DECISIONS.md D-074).

Bhoonidhi is a STAC catalogue behind a login (https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/):
- `POST /auth/token` with userId and password gives an access token (about 20 minutes) and a refresh
  token. Token requests are limited to 20 an hour, so one client keeps its tokens and logs out at the
  end, which frees the session ("Max sessions already active" otherwise).
- `POST /data/search` finds scenes by geometry, collection and date range (3 requests a second).
- `GET /download?id=&collection=` streams a whole product (2 a minute, 5 at a time); only scenes
  marked Online = Y can be downloaded.

The account is the State's (LP_BHOONIDHI_USER, LP_BHOONIDHI_PASSWORD); it is never stored by GeoGuard.
LISS-IV has green, red and near-infrared bands but no blue. Its pictures are simulated natural colour,
matched to a clear Sentinel-2 look a few days away (see colour_fit), or false colour when no match is
possible. Before a download (about 600 MB), the product's public preview is checked for cloud over
the place (see clear_in_preview).
"""
from __future__ import annotations

import datetime as dt
import io
import os
import re
import time
import zipfile
from pathlib import Path

BASE = "https://bhoonidhi-api.nrsc.gov.in"
# The LISS-IV multispectral products of Resourcesat-2 and 2A: 5.8 m, the sharpest optical in the catalogue.
DEFAULT_COLLECTIONS = ["ResourceSat-2A_LISS4-MX70_L2", "ResourceSat-2_LISS4-MX70_L2"]
LICENCE = "ISRO/NRSC Bhoonidhi data, used under the State's account"


class BhoonidhiError(RuntimeError):
    pass


def credentials() -> tuple[str, str] | None:
    user, password = os.environ.get("LP_BHOONIDHI_USER", "").strip(), os.environ.get("LP_BHOONIDHI_PASSWORD", "")
    return (user, password) if user and password else None


class Bhoonidhi:
    def __init__(self, user: str, password: str, base: str = BASE, http=None, sleep=time.sleep):
        import httpx

        self.user, self.password, self.base = user, password, base.rstrip("/")
        self.http = http or httpx.Client(timeout=120)
        self.sleep = sleep
        self.access: str | None = None
        self.refresh: str | None = None
        self.expires = 0.0

    # Tokens ---------------------------------------------------------------------------------------
    def _token_call(self, body: dict) -> None:
        r = self.http.post(f"{self.base}/auth/token", json=body)
        if r.status_code == 401:
            raise BhoonidhiError("Bhoonidhi refused the user name or password")
        if r.status_code == 403:
            raise BhoonidhiError("Bhoonidhi: the account already has its maximum sessions open; log out elsewhere and try again")
        if r.status_code == 429:
            raise BhoonidhiError("Bhoonidhi: too many sign-ins from this address this hour; try again later")
        if r.status_code != 200:
            raise BhoonidhiError(f"Bhoonidhi sign-in failed ({r.status_code}): {r.text[:200]}")
        out = r.json()
        self.access, self.refresh = out["access_token"], out.get("refresh_token") or self.refresh
        self.expires = time.monotonic() + max(60, int(out.get("expires_in", 1200)) - 60)

    def token(self) -> str:
        if self.access and time.monotonic() < self.expires:
            return self.access
        if self.refresh:
            try:
                self._token_call({"userId": self.user, "refresh_token": self.refresh, "grant_type": "refresh_token"})
                return self.access  # type: ignore[return-value]
            except BhoonidhiError:
                self.refresh = None
        self._token_call({"userId": self.user, "password": self.password, "grant_type": "password"})
        return self.access  # type: ignore[return-value]

    def close(self) -> None:
        """Log out, so the session does not count against the account's limit."""
        if self.refresh:
            try:
                self.http.post(f"{self.base}/auth/logout", headers={"Authorization": f"Bearer {self.refresh}"})
            except Exception:  # noqa: BLE001 - logging out is best effort
                pass
        self.access = self.refresh = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # Calls ----------------------------------------------------------------------------------------
    def _call(self, method: str, url: str, **kw):
        for attempt in range(4):
            r = self.http.request(method, url, headers={"Authorization": f"Bearer {self.token()}"}, **kw)
            if r.status_code == 401 and attempt == 0:
                self.access = None  # the session ended: sign in again once
                continue
            if r.status_code in (429, 503) and attempt < 3:
                self.sleep(float(r.headers.get("Retry-After") or 2 * (attempt + 1)))
                continue
            return r
        return r

    def search(self, geometry: dict, start: dt.date, end: dt.date, collections: list[str], limit: int = 100, pages: int = 3) -> list[dict]:
        body = {"collections": collections, "intersects": geometry, "limit": min(limit, 500),
                "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z"}
        r = self._call("POST", f"{self.base}/data/search", json=body)
        features: list[dict] = []
        for _ in range(pages):
            if r.status_code != 200:
                raise BhoonidhiError(f"Bhoonidhi search failed ({r.status_code}): {r.text[:300]}")
            page = r.json()
            features += page.get("features", [])
            nxt = next((link for link in page.get("links", []) if link.get("rel") == "next"), None)
            if not nxt or len(features) >= limit:
                break
            self.sleep(0.4)  # three searches a second at most
            r = self._call(nxt.get("method", "GET").upper(), nxt["href"], json=nxt.get("body"))
        return features[:limit]

    def preview_image(self, feature: dict):
        """The product's public preview (a PIL image), or None when there is none to look at."""
        from PIL import Image, UnidentifiedImageError

        href = ((feature.get("assets") or {}).get("thumbnail") or {}).get("href") or ""
        if not href.startswith(PREVIEW_HOST):
            return None
        try:
            r = self.http.get(href, timeout=30)  # the public site: no token is sent
        except Exception:  # noqa: BLE001 - no preview is not an error
            return None
        if r.status_code != 200:
            return None
        try:
            image = Image.open(io.BytesIO(r.content))
            image.load()
        except (UnidentifiedImageError, OSError):
            return None
        return image

    def preview_clear(self, feature: dict, bounds_ll: tuple) -> float | None:
        """The share of the place clear of cloud on the product's preview (0 when the picture misses
        it); None when there is no preview to look at."""
        image = self.preview_image(feature)
        if image is None:
            return None
        window = preview_window(feature, bounds_ll, image.size)
        return 0.0 if window is None else clear_in_preview(image, window)

    def download(self, item_id: str, collection: str, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        done = [p for p in folder.glob(f"{_safe(item_id)}*") if p.is_file() and not p.name.endswith(".part")]
        if done:
            return done[0]
        for attempt in range(4):
            with self.http.stream("GET", f"{self.base}/download", params={"id": item_id, "collection": collection},
                                  headers={"Authorization": f"Bearer {self.token()}"}, timeout=None) as r:
                if r.status_code == 404:
                    raise BhoonidhiError("The product is not on Bhoonidhi's online storage; order it through Bhoonidhi Browse & Order")
                if r.status_code in (412, 429, 504) and attempt < 3:
                    self.sleep(65)  # two downloads a minute, five at a time
                    continue
                if r.status_code != 200:
                    raise BhoonidhiError(f"Bhoonidhi download failed ({r.status_code})")
                name = _filename(r.headers.get("content-disposition"), item_id)
                part = folder / f"{name}.part"
                with part.open("wb") as fh:
                    for chunk in r.iter_bytes(1 << 20):
                        fh.write(chunk)
                final = folder / name
                part.replace(final)
                return final
        raise BhoonidhiError("Bhoonidhi download did not finish")


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value)[:120]


def _filename(disposition: str | None, item_id: str) -> str:
    m = re.search(r'filename="?([^";]+)"?', disposition or "")
    name = _safe(Path(m.group(1)).name) if m else f"{_safe(item_id)}.zip"
    return name if name.startswith(_safe(item_id)) else f"{_safe(item_id)}__{name}"


# Catalogue entries ----------------------------------------------------------------------------------
# A LISS-IV entry's footprint is the product rectangle; the picture is a strip inside it, slanted by the
# descending orbit (heading about 193 degrees over Telangana). Its top edge starts a quarter of the
# rectangle's height east of the west side, and its bottom edge ends as far west of the east side.
# Checked against the corner coordinates in a downloaded product (RAF14NOV2026...GTDD): 98% overlap.
SLANT = 0.25


def picture_footprint(feature: dict):
    """The ground a catalogue entry's picture covers: the slanted strip for LISS-IV, else its footprint."""
    from shapely.geometry import Polygon, shape

    g = shape(feature["geometry"])
    if "LISS4" not in (feature.get("collection") or "").upper():
        return g
    west, south, east, north = g.bounds
    d = (north - south) * SLANT
    return Polygon([(west + d, north), (east, north), (east - d, south), (west, south)])


def scene_summary(feature: dict) -> dict:
    """What an official needs from a catalogue entry: when, which collection, and whether it can be fetched."""
    props = feature.get("properties") or {}
    when = props.get("datetime") or props.get("start_datetime") or props.get("DateOfPass") or props.get("acquisition_date")
    cloud = props.get("eo:cloud_cover", props.get("CloudCover", props.get("cloud_cover")))
    simple = {k: v for k, v in props.items() if isinstance(v, (str, int, float, bool)) and len(str(v)) <= 80}
    return {
        "id": feature.get("id"), "collection": feature.get("collection"),
        "date": str(when)[:10] if when else None,
        "online": str(props.get("Online", "")).upper() == "Y",
        "cloud_pct": float(cloud) if isinstance(cloud, (int, float)) else None,
        "clear_pct": None,  # filled in from the preview when it is looked at
        "properties": dict(list(simple.items())[:20]),
    }


# The preview -------------------------------------------------------------------------------------
# Bhoonidhi publishes a small JPEG of each product (the item's "thumbnail" asset, on its public site):
# the whole product rectangle, about 32 times smaller (some 160 m a pixel), north up, in false colour,
# with the counts scaled down but not stretched. Clear ground stays dim in it (under about 45 out of
# 255 in every band), while cloud is bright in every band. Checked on 15 previews over Hyderabad,
# April to November 2026, against the 14 Nov product's own corners. LISS-IV products carry no cloud
# figure ("CloudPercent= -NA-"), so the preview is the only way to see cloud before a 600 MB download.
PREVIEW_HOST = "https://bhoonidhi.nrsc.gov.in/"
CLOUD_LEVEL = 70  # a preview pixel at least this bright in every band is cloud
NO_DATA = 8  # the black outside the slanted picture


def preview_window(feature: dict, bounds_ll: tuple, size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """The preview pixels (row0, row1, col0, col1) that hold bounds_ll, one pixel wider all round."""
    from rasterio.warp import transform

    corners = (feature.get("properties") or {}).get("ProdLatLon")
    if not corners:
        return None
    lons, lats = [float(c[0]) for c in corners[:4]], [float(c[1]) for c in corners[:4]]
    zone = int((sum(lons) / 4 + 180) // 6) + 1  # the product's UTM zone: the one its centre is in
    crs = f"EPSG:{32600 + zone}"
    xs, ys = transform("EPSG:4326", crs, lons, lats)
    w, h = size
    west, east, south, north = min(xs), max(xs), min(ys), max(ys)
    w0, s0, e0, n0 = bounds_ll
    px, py = transform("EPSG:4326", crs, [w0, e0, e0, w0], [s0, s0, n0, n0])
    cols = [(x - west) / (east - west) * w for x in px]
    rows = [(north - y) / (north - south) * h for y in py]
    r0, r1 = int(min(rows)) - 1, int(max(rows)) + 2
    c0, c1 = int(min(cols)) - 1, int(max(cols)) + 2
    if r1 <= 0 or c1 <= 0 or r0 >= h or c0 >= w:
        return None
    return max(r0, 0), min(r1, h), max(c0, 0), min(c1, w)


def clear_in_preview(image, window: tuple[int, int, int, int]) -> float:
    """The share of the window clear of cloud, a pixel beside a cloud counting as cloud; 0 when the
    picture does not hold the window (no data in more than a tenth of it)."""
    import numpy as np

    a = np.asarray(image.convert("RGB")).astype(np.int16)
    r0, r1, c0, c1 = window
    valid = a[r0:r1, c0:c1].max(axis=2) > NO_DATA
    if valid.size == 0 or valid.mean() < 0.9:
        return 0.0
    cloud = a.min(axis=2) >= CLOUD_LEVEL
    near = np.zeros_like(cloud)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            near |= np.roll(np.roll(cloud, dr, axis=0), dc, axis=1)
    hit = near[r0:r1, c0:c1] & valid
    return float(1 - hit.sum() / valid.sum())


# A LISS-IV picture of the place -------------------------------------------------------------------
QUICKLOOK_PAD = 40  # preview pixels each side of the place in a quick look: about 6 km at 160 m a pixel
QUICKLOOK_SCALE = 4


def preview_pixel_m(feature: dict, size: tuple[int, int]) -> float | None:
    """About how much ground one preview pixel holds, from the product's corners."""
    from rasterio.warp import transform

    corners = (feature.get("properties") or {}).get("ProdLatLon")
    if not corners:
        return None
    lons, lats = [float(c[0]) for c in corners[:4]], [float(c[1]) for c in corners[:4]]
    zone = int((sum(lons) / 4 + 180) // 6) + 1
    xs, _ = transform("EPSG:4326", f"EPSG:{32600 + zone}", lons, lats)
    return round((max(xs) - min(xs)) / size[0])


def quicklook_png(image, window: tuple[int, int, int, int]) -> bytes:
    """A quick look of a product over the place (D-078): its preview around the place, brightened so
    ground and cloud can be told apart, with the place outlined. For a scene too cloudy to download,
    so the official sees why there is no close-up of that date."""
    import numpy as np
    from PIL import Image, ImageDraw

    a = np.asarray(image.convert("RGB")).astype(np.float32)
    r0, r1, c0, c1 = window
    cy, cx = (r0 + r1) // 2, (c0 + c1) // 2
    top, left = max(cy - QUICKLOOK_PAD, 0), max(cx - QUICKLOOK_PAD, 0)
    crop = a[top:cy + QUICKLOOK_PAD, left:cx + QUICKLOOK_PAD]
    valid = crop.max(axis=2) > NO_DATA
    out = np.zeros_like(crop)
    for b in range(3):
        band = crop[..., b]
        lo, hi = (np.percentile(band[valid], (2, 98)) if valid.any() else (0.0, 255.0))
        out[..., b] = np.clip((band - lo) / max(hi - lo, 1.0), 0, 1) * 255
    out[~valid] = 0
    pic = Image.fromarray(out.astype(np.uint8)).resize((crop.shape[1] * QUICKLOOK_SCALE, crop.shape[0] * QUICKLOOK_SCALE), Image.BILINEAR)
    s = QUICKLOOK_SCALE
    ImageDraw.Draw(pic).rectangle([(c0 - left) * s, (r0 - top) * s, (c1 - left) * s, (r1 - top) * s], outline=(255, 214, 64), width=3)
    buf = io.BytesIO()
    pic.save(buf, format="PNG")
    return buf.getvalue()


def _band_number(name: str) -> int | None:
    m = re.search(r"(?:BAND|_B)0?(\d)(?!\d)", Path(name).name.upper())
    return int(m.group(1)) if m else None


def _read_liss4(product: Path, grid) -> dict:
    """Bands 2, 3 and 4 (green, red, near-infrared) of a downloaded LISS-IV product, as raw counts on grid."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT

    if zipfile.is_zipfile(product):
        names = zipfile.ZipFile(product).namelist()
        path_of = lambda n: f"/vsizip/{product.as_posix()}/{n}"  # noqa: E731
    else:
        names = [product.name]
        path_of = lambda n: product.as_posix()  # noqa: E731
    tifs = [n for n in names if n.lower().endswith((".tif", ".tiff"))]
    bands = {b: n for n in tifs if (b := _band_number(n))}
    if not all(b in bands for b in (2, 3, 4)):
        raise BhoonidhiError(f"Bands 2, 3 and 4 were not found in {product.name}: {', '.join(tifs[:8]) or 'no GeoTIFF'}")
    out = {}
    for b, name in ((2, "green"), (3, "red"), (4, "nir")):
        with rasterio.open(path_of(bands[b])) as src:
            with WarpedVRT(src, crs=grid.crs, transform=grid.transform, width=grid.width, height=grid.height,
                           resampling=Resampling.bilinear, src_nodata=0, nodata=0) as vrt:
                out[name] = vrt.read(1).astype("float32")
    return out


# Natural colour -----------------------------------------------------------------------------------
# LISS-IV has no blue band, so its own colours are false colour (vegetation red). For a picture that
# reads like a photograph, each of red, green and blue is a linear mix of LISS-IV's green, red and
# near-infrared, fitted on the same ground to a clear Sentinel-2 look a few days away. Only the colours
# come from Sentinel-2; every edge and shape in the picture is LISS-IV's own. The fit drops the worst
# fifth of the pixels and fits again, so a change between the two dates, or a stray cloud, does not
# steer it. A poor fit falls back to false colour rather than show wrong colours.
FIT_TRIM = 0.2
FIT_MIN_PIXELS = 500
FIT_MIN_R2 = 0.6


def _design(liss: dict):
    import numpy as np

    return np.stack([liss["green"] / 1023, liss["red"] / 1023, liss["nir"] / 1023, np.ones_like(liss["green"])], axis=-1)


def colour_fit(liss10: dict, s2: dict) -> dict | None:
    """Coefficients mapping LISS-IV counts to Sentinel-2's red, green and blue reflectance, with each fit's
    R squared; None when there is too little clear common ground or the fit is poor. Both on one 10 m grid."""
    import numpy as np

    x = _design(liss10).reshape(-1, 4)
    y = np.stack([s2["red"], s2["green"], s2["blue"]], axis=-1).reshape(-1, 3)
    ok = np.all(x[:, :3] > 0, axis=1) & np.all(np.isfinite(y), axis=1)
    x, y = x[ok], y[ok]
    if len(x) < FIT_MIN_PIXELS:
        return None
    keep = np.ones(len(x), bool)
    for _ in range(2):
        coef, *_ = np.linalg.lstsq(x[keep], y[keep], rcond=None)
        err = ((x @ coef - y) ** 2).sum(axis=1)
        keep = err <= np.quantile(err, 1 - FIT_TRIM)
    pred, obs = x[keep] @ coef, y[keep]
    r2 = 1 - ((pred - obs) ** 2).sum(axis=0) / np.maximum(((obs - obs.mean(axis=0)) ** 2).sum(axis=0), 1e-12)
    if float(r2.min()) < FIT_MIN_R2:
        return None
    return {"coef": coef.tolist(), "r2": [round(float(v), 3) for v in r2], "pixels": int(keep.sum())}


def natural_colour(liss: dict, fit: dict) -> dict:
    """Red, green and blue reflectance from LISS-IV counts with a colour_fit; nothing where LISS-IV has no data."""
    import numpy as np

    rgb = (_design(liss) @ np.asarray(fit["coef"], dtype="float32")).astype("float32")
    rgb[~np.all(np.stack([liss["green"], liss["red"], liss["nir"]]) > 0, axis=0)] = np.nan
    return {"red": rgb[..., 0], "green": rgb[..., 1], "blue": rgb[..., 2]}


def to_10m(a):
    """A 5 m array as 10 m: the mean of each 2 x 2 block, no data where any of the four has none."""
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    b = a[:h, :w].reshape(h // 2, 2, w // 2, 2)
    out = b.mean(axis=(1, 3))
    out[(b <= 0).any(axis=(1, 3))] = 0
    return out


def liss4_picture(product: Path, aoi, *, when: dt.datetime, scene_id: str, reference: tuple | None = None,
                  view=None, change_utm=None) -> tuple[bytes, str]:
    """A picture of the place from a downloaded LISS-IV product at 5 m, and what its colours are.

    reference: (a Sentinel-2 scene, its bands on the same 10 m view) to match natural colours to.
    Without one, or when the colours cannot be matched well, the picture is false colour (bands 4, 3, 2).
    view, change_utm (D-087): the 10 m view centred on the incident's outline, and the outline to draw."""
    import numpy as np

    from lake_protect.aoi import Grid
    from lake_protect.chips import render
    from lake_protect.series import stretch_fixed, view_grid

    g = view or view_grid(aoi.grid)  # the same ground as the Sentinel-2 pictures, at 5 m
    fine = Grid(g.crs, g.x0, g.y0, g.width * 2, g.height * 2, g.res / 2)
    liss = _read_liss4(product, fine)
    valid = np.all(np.stack(list(liss.values())) > 0, axis=0)
    if valid.mean() < 0.5:
        raise BhoonidhiError("The product covers less than half of the place")
    fit = None
    if reference is not None:
        s2_scene, s2_bands = reference
        fit = colour_fit({k: to_10m(v) for k, v in liss.items()}, s2_bands)
    if fit:
        rgb = stretch_fixed(natural_colour(liss, fit))  # the Sentinel-2 pictures' own fixed stretch
        rgb[~valid] = 0
        label = "Natural colour, simulated"
        bands = (f"natural colour, simulated: colours matched to Sentinel-2 of {s2_scene.date:%d %b %Y}, "
                 "blue estimated from green, red and near-infrared")
    else:
        stack = np.dstack([liss["nir"], liss["red"], liss["green"]])
        lo = np.percentile(stack[valid], 2, axis=0)
        hi = np.percentile(stack[valid], 98, axis=0)
        x = np.clip((stack - lo) / np.maximum(hi - lo, 1e-6), 0, 1) ** 0.9
        x[~valid] = 0
        rgb = (x * 255).astype("uint8")
        label, bands = "False colour", "false colour (NIR, red, green)"
    png = render(rgb, win=(0, fine.height, 0, fine.width), grid=fine, primary_utm=aoi.primary_utm,
                 buffer_outer_utm=aoi.buffer_outer_utm, change_utm=change_utm, label=label, when=when, scene_id=scene_id,
                 source_line="Resourcesat LISS-IV, 5 m pixels", credit=f"ISRO/NRSC Bhoonidhi {when.year}")
    return png, bands
