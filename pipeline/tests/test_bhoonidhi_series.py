"""The Bhoonidhi client and the image-series helpers (D-074), against a fake Bhoonidhi."""
import datetime as dt
import json

import httpx
import numpy as np
import pytest

from lake_protect.aoi import Grid
from lake_protect.integrations import bhoonidhi as bh
from lake_protect.series import stretch_fixed, view_grid


class FakeBhoonidhi:
    def __init__(self):
        self.calls = []
        self.logins = 0
        self.downloads = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if path == "/auth/token":
            body = json.loads(request.content)
            if body["grant_type"] == "password":
                self.logins += 1
                if body["password"] != "right":
                    return httpx.Response(401, json={"ErrorCode": "401"})
            return httpx.Response(200, json={"access_token": f"A{self.logins}", "refresh_token": "R", "expires_in": 1200})
        if path == "/auth/logout":
            return httpx.Response(200, json={})
        if path == "/data/search":
            page = 1 if request.method == "POST" else 2
            feats = [{"id": f"L4-{page}", "collection": "ResourceSat-2A_LISS4-MX70_L2",
                      "properties": {"datetime": f"2026-10-0{page}T05:30:00Z", "Online": "Y" if page == 2 else "N"}}]
            links = [{"rel": "next", "href": "https://bhoonidhi-api.nrsc.gov.in/data/search?page=2", "method": "GET"}] if page == 1 else []
            return httpx.Response(200, json={"type": "FeatureCollection", "features": feats, "links": links})
        if path == "/download":
            self.downloads += 1
            if self.downloads == 1:
                return httpx.Response(412)  # five downloads at a time: wait and try again
            return httpx.Response(200, content=b"PK fake product", headers={"content-disposition": 'attachment; filename="L4-2_product.zip"'})
        return httpx.Response(404)


def _client(fake, password="right"):
    return bh.Bhoonidhi("state.user", password, http=httpx.Client(transport=httpx.MockTransport(fake)), sleep=lambda s: None)


def test_search_signs_in_once_follows_pages_and_logs_out():
    fake = FakeBhoonidhi()
    with _client(fake) as client:
        found = client.search({"type": "Point", "coordinates": [78.4, 17.4]}, dt.date(2026, 8, 29), dt.date(2026, 11, 29),
                              bh.DEFAULT_COLLECTIONS)
    assert [f["id"] for f in found] == ["L4-1", "L4-2"]
    assert fake.logins == 1 and fake.calls[-1] == ("POST", "/auth/logout")
    summaries = [bh.scene_summary(f) for f in found]
    assert summaries[1] == {**summaries[1], "date": "2026-10-02", "online": True, "collection": "ResourceSat-2A_LISS4-MX70_L2"}
    assert summaries[0]["online"] is False


def test_a_refused_password_is_said_plainly():
    with pytest.raises(bh.BhoonidhiError, match="refused"):
        _client(FakeBhoonidhi(), password="wrong").token()


def test_download_waits_when_busy_and_keeps_the_file(tmp_path):
    fake = FakeBhoonidhi()
    with _client(fake) as client:
        path = client.download("L4-2", "ResourceSat-2A_LISS4-MX70_L2", tmp_path)
        again = client.download("L4-2", "ResourceSat-2A_LISS4-MX70_L2", tmp_path)  # cached: no second download
    assert path.read_bytes() == b"PK fake product" and path.name.startswith("L4-2") and again == path
    assert fake.downloads == 2  # one 412, one success


def test_band_numbers_are_read_from_product_file_names():
    assert bh._band_number("R2A_L4MX_BAND2.tif") == 2
    assert bh._band_number("data/IMG_B4.TIF") == 4
    assert bh._band_number("BAND_META.txt") is None


def test_the_view_is_widened_to_a_kilometre_about_the_same_centre():
    small = Grid("EPSG:32644", 1000.0, 5000.0, 30, 20, 10.0)
    v = view_grid(small)
    assert (v.width, v.height) == (100, 100)
    assert v.x0 + v.width * v.res / 2 == small.x0 + small.width * small.res / 2
    assert v.y0 - v.height * v.res / 2 == small.y0 - small.height * small.res / 2
    big = Grid("EPSG:32644", 0.0, 0.0, 150, 120, 10.0)
    assert (view_grid(big).width, view_grid(big).height) == (150, 120)


def test_one_fixed_stretch_for_every_date():
    bands = {k: np.full((2, 2), 0.15, dtype=np.float32) for k in ("red", "green", "blue")}
    bands["red"][0, 0] = np.nan
    rgb = stretch_fixed(bands)
    assert rgb.dtype == np.uint8 and rgb[0, 0, 0] == 0 and rgb[1, 1, 0] == int(((0.15 / 0.3) ** 0.6) * 255)


def test_a_liss4_picture_is_the_slanted_strip_inside_its_catalogue_rectangle():
    from shapely.geometry import Point, Polygon, box, mapping

    from lake_protect.integrations.bhoonidhi import picture_footprint

    # RAF14NOV2026051569009900060SSANSTUC00GTDD: the catalogue rectangle and the image corners in its .meta file.
    entry = {"collection": "ResourceSat-2A_LISS4-MX70_L2", "geometry": mapping(box(77.5857, 17.154261, 78.459158, 17.903997))}
    real = Polygon([(77.776394, 17.894017), (78.448843, 17.903987), (78.269095, 17.164433), (77.599472, 17.154246)])
    strip = picture_footprint(entry)
    assert strip.intersection(real).area / real.area > 0.95
    # Pedda Cheruvu is inside the rectangle but east of the picture: the download would have been wasted.
    assert box(77.5857, 17.154261, 78.459158, 17.903997).contains(Point(78.3767, 17.3869))
    assert not strip.contains(Point(78.3767, 17.3869))
    # Other collections keep their footprint.
    other = {"collection": "EOS-04_SAR-FRS1_L2A", "geometry": entry["geometry"]}
    assert picture_footprint(other).equals(box(77.5857, 17.154261, 78.459158, 17.903997))


# The preview's cloud check, and simulated natural colour -------------------------------------------
# RAF14NOV2026051569009900060SSANSTUC00GTDD: its catalogue corners, and a 574 x 512 preview like Bhoonidhi's.
CORNERS = [["77.5857", "17.890764"], ["78.448865", "17.903997"], ["78.459158", "17.166916"], ["77.599462", "17.154261"], ["77.5857", "17.890764"]]
PATANCHERU = (78.2580, 17.5200, 78.2670, 17.5280)  # Patancheru Cheruvu: on the real preview, about column 446, row 262
FEATURE = {"id": "RAF14NOV", "collection": "ResourceSat-2A_LISS4-MX70_L2", "properties": {"ProdLatLon": CORNERS},
           "assets": {"thumbnail": {"href": "https://bhoonidhi.nrsc.gov.in//imgarchive/PRODUCTJPGS//R2A/RAF14NOV.jpg"}}}


def _preview(level=30, cloud_at=None, black=False):
    from PIL import Image

    a = np.full((512, 574, 3), 0 if black else level, np.uint8)
    if cloud_at:
        r, c = cloud_at
        a[r - 3:r + 4, c - 3:c + 4] = 200  # a small cumulus: bright in every band
    return Image.fromarray(a)


def test_the_place_is_found_on_the_preview_and_cloud_over_it_is_seen():
    window = bh.preview_window(FEATURE, PATANCHERU, (574, 512))
    r0, r1, c0, c1 = window
    assert 7 <= r1 - r0 <= 10 and 7 <= c1 - c0 <= 10 and 258 < (r0 + r1) / 2 < 266 and 442 < (c0 + c1) / 2 < 450
    assert bh.clear_in_preview(_preview(), window) == 1.0
    assert bh.clear_in_preview(_preview(cloud_at=((r0 + r1) // 2, (c0 + c1) // 2)), window) < 0.2
    assert bh.clear_in_preview(_preview(cloud_at=(100, 100)), window) == 1.0  # cloud elsewhere does not count
    assert bh.clear_in_preview(_preview(black=True), window) == 0.0  # the picture does not hold the place
    assert bh.preview_window(FEATURE, (80.0, 20.0, 80.01, 20.01), (574, 512)) is None


def test_the_preview_is_fetched_from_bhoonidhi_only_and_without_the_token():
    seen = []

    def fake(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        buf = __import__("io").BytesIO()
        _preview().save(buf, format="JPEG")
        return httpx.Response(200, content=buf.getvalue())

    client = _client(fake)
    assert client.preview_clear(FEATURE, PATANCHERU) == 1.0
    assert seen[0].url.host == "bhoonidhi.nrsc.gov.in" and "authorization" not in seen[0].headers
    elsewhere = {**FEATURE, "assets": {"thumbnail": {"href": "https://example.com/x.jpg"}}}
    assert client.preview_clear(elsewhere, PATANCHERU) is None and len(seen) == 1
    assert _client(lambda r: httpx.Response(404, text="not found")).preview_clear(FEATURE, PATANCHERU) is None


def test_the_download_order_puts_clear_previews_first_and_leaves_cloudy_ones_out():
    from lake_protect.series import choose

    scenes = [{"id": i} for i in ("nov19", "nov14", "nov02", "jul22", "may06")]  # newest first
    clear = {"nov19": 0.7, "nov14": 1.0, "nov02": 0.3, "jul22": 0.0, "may06": None}
    assert [s["id"] for s in choose(scenes, clear)] == ["nov14", "nov19", "may06"]
    assert choose(scenes, {"nov02": 0.3}) == []


def test_natural_colour_is_fitted_to_sentinel2_and_refuses_a_poor_fit():
    rng = np.random.default_rng(7)
    shape = (60, 60)
    g, r, n = (rng.uniform(100, 600, shape).astype("float32") for _ in range(3))
    truth = np.array([[0.05, 0.25, 0.02], [0.30, 0.05, 0.03], [0.20, 0.08, -0.04], [0.01, 0.02, 0.03]])  # rows: g, r, n, 1
    x = np.stack([g / 1023, r / 1023, n / 1023, np.ones(shape)], axis=-1)
    s2 = {k: (x @ truth[:, i]).astype("float32") for i, k in enumerate(("red", "green", "blue"))}
    s2["red"][:6] = 0.9  # a change between the dates, or a cloud: the trimmed fit sets it aside
    fit = bh.colour_fit({"green": g, "red": r, "nir": n}, s2)
    assert fit and min(fit["r2"]) > 0.99
    out = bh.natural_colour({"green": g, "red": r, "nir": n}, fit)
    assert np.allclose(out["blue"], s2["blue"], atol=1e-3)
    noise = {k: rng.uniform(0, 0.3, shape).astype("float32") for k in ("red", "green", "blue")}
    assert bh.colour_fit({"green": g, "red": r, "nir": n}, noise) is None
    assert bh.colour_fit({"green": g[:10, :10], "red": r[:10, :10], "nir": n[:10, :10]}, {k: v[:10, :10] for k, v in s2.items()}) is None


def test_5m_counts_become_10m_with_no_data_kept():
    a = np.array([[4, 4, 0, 8], [4, 4, 8, 8]], dtype="float32")
    assert bh.to_10m(a).tolist() == [[4.0, 0.0]]


def test_a_cloudy_scene_gets_a_quick_look_of_the_place_with_it_outlined():
    """D-078: the preview around the place, brightened and enlarged, with the place's box drawn."""
    import io

    from PIL import Image

    window = bh.preview_window(FEATURE, PATANCHERU, (574, 512))
    png = bh.quicklook_png(_preview(cloud_at=((window[0] + window[1]) // 2, (window[2] + window[3]) // 2)), window)
    pic = Image.open(io.BytesIO(png))
    assert png.startswith(b"\x89PNG") and pic.size[0] == pic.size[1] and 300 <= pic.size[0] <= 2 * bh.QUICKLOOK_PAD * bh.QUICKLOOK_SCALE
    a = np.asarray(pic.convert("RGB"))
    assert ((a[..., 0] == 255) & (a[..., 1] == 214) & (a[..., 2] == 64)).sum() > 50  # the place, outlined
    assert 100 < bh.preview_pixel_m(FEATURE, (574, 512)) < 200  # about 160 m a preview pixel


def test_the_close_up_looks_back_a_year_when_the_months_asked_are_cloudy(tmp_path, monkeypatch):
    """D-078: none clear in the months asked, so the newest clear older one is downloaded, marked as
    older; the cloudy recent one gets a quick look."""
    import types

    from lake_protect import series

    recent = {**FEATURE, "id": "R2F02NOV", "properties": {**FEATURE["properties"], "datetime": "2026-11-02T05:30:00Z", "Online": "Y"}}
    older = {**FEATURE, "id": "RAF04JUN", "properties": {**FEATURE["properties"], "datetime": "2026-06-04T05:30:00Z", "Online": "Y"}}
    asked = []

    class Fake:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def search(self, geometry, start, end, collections):
            asked.append((start, end))
            return [recent, older]

        def preview_image(self, feature):
            w = bh.preview_window(FEATURE, PATANCHERU, (574, 512))
            return _preview(cloud_at=((w[0] + w[1]) // 2, (w[2] + w[3]) // 2)) if feature["id"] == "R2F02NOV" else _preview()

        def download(self, item_id, collection, folder):
            return tmp_path / f"{item_id}.zip"

    monkeypatch.setattr(bh, "Bhoonidhi", Fake)
    monkeypatch.setattr(bh, "credentials", lambda: ("u", "p"))
    monkeypatch.setattr(bh, "picture_footprint", lambda f: __import__("shapely.geometry", fromlist=["box"]).box(70, 10, 90, 30))
    monkeypatch.setattr(bh, "liss4_picture", lambda product, aoi, **kw: (b"\x89PNG fake", "natural colour"))
    aoi = types.SimpleNamespace(aoi_ll=__import__("shapely.geometry", fromlist=["box"]).box(*PATANCHERU))
    scenes, frames, note = series.isro({"with_isro": True}, aoi, dt.date(2026, 8, 30), dt.date(2026, 11, 30),
                                       {"collections": ["ResourceSat-2A_LISS4-MX70_L2"]}, tmp_path, log=lambda *_: None)
    # Searched in pieces Bhoonidhi accepts (366 days at most), back to a year before the months asked.
    assert all((hi - lo).days < series.SEARCH_SPAN_DAYS for lo, hi in asked) and asked[0][1] == dt.date(2026, 11, 30)
    assert min(lo for lo, _ in asked) == dt.date(2026, 8, 30) - dt.timedelta(days=series.LOOKBACK_DAYS)
    assert [s["in_window"] for s in scenes] == [True, False]
    kinds = [(f["date"], f["bands"], f.get("note")) for f in frames]
    assert ("2026-11-02", "quick look, false colour", "cloudy on the preview: not downloaded") in kinds
    assert ("2026-06-04", "natural colour", series.BEFORE_NOTE) in kinds
    assert note and "newest clear one" in note and "04 Jun 2026" in note
