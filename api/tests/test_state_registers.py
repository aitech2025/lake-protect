"""D-088: the State's tank files as the source of the lake register.

The Irrigation and CAD tank inventory (GeoJSON) and HYDRAA's ORR tanks (KML) load through the asset
engine like any source. The files here are written by the tests: invented tanks at real Telangana
coordinates, in the test database only. No government system is called.
"""
import datetime as dt
import json

import pytest
from shapely.geometry import shape
from sqlalchemy import func, select

from app.models import Asset, AssetSourceLink, Boundary
from app.services import boundaries as bsvc
from app.sources import connectors, engine, places, privacy
from app.sources.base import Payload, SourceError
from tests.factories import Team, auth, cover, make_asset, make_user, square

# Inside the ORR watch area, in Ranga Reddy (Serilingampalle mandal) by OpenStreetMap's boundaries.
IN_LON, IN_LAT = 78.39, 17.45
# In Telangana, outside the watch area and outside the districts the app has boundaries for.
OUT_LON, OUT_LAT = 79.50, 18.50


def inventory(*tanks: dict) -> str:
    feats = []
    for t in tanks:
        props = {"OBJECTID": t["id"], "Tank_Name": t.get("name", ""), "D_N": t.get("district", "Rangareddy"),
                 "DM_N": t.get("mandal", "Gandipet"), "DMV_N": t.get("village", "Puppalguda")}
        props |= t.get("extra", {})
        feats.append({"type": "Feature", "properties": props, "geometry": t.get("geometry")})
    return json.dumps({"type": "FeatureCollection", "features": feats})


def _ring(geometry: dict) -> str:
    return " ".join(f"{x},{y}" for x, y in geometry["coordinates"][0])


def hydraa(*parts: dict) -> str:
    """One placemark per part, in the layout of HYDRAA's file: SimpleData in a SchemaData block."""
    marks = []
    for p in parts:
        data = {"ID": p["id"], "District": p.get("district", "Rangareddy"), "Mandal": p.get("mandal", "Gandipet"),
                "Village": p.get("village", "Puppalguda"), "WB_Name": p.get("name", ""), "Status_23": "Encroached"}
        data |= p.get("extra", {})
        simple = "".join(f'<SimpleData name="{k}">{v}</SimpleData>' for k, v in data.items())
        marks.append(
            f'<Placemark><ExtendedData><SchemaData schemaUrl="#s">{simple}</SchemaData></ExtendedData>'
            f'<Polygon><outerBoundaryIs><LinearRing><coordinates>{_ring(p["geometry"])}</coordinates>'
            f'</LinearRing></outerBoundaryIs></Polygon></Placemark>')
    return ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            '<Schema name="s" id="s"><SimpleField name="ID" type="string"/></Schema>'
            f'<Folder>{"".join(marks)}</Folder></Document></kml>')


def drop(isolated_storage, name: str, fname: str, content: str) -> None:
    folder = isolated_storage.local_path(f"source-drops/{name}")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.yml").write_text("source_date: 2026-12-04\nreference: TEST\n", encoding="utf-8")
    (folder / fname).write_text(content, encoding="utf-8")


def run(db, name: str) -> dict:
    return engine.run(db, name, transport="file_drop", dry_run=False)


def items(report: dict, action: str) -> dict[str, dict]:
    return {i["ref"]: i for i in report["items"] if i["action"] == action}


def by_key(db, key: str) -> Asset:
    found = db.scalar(select(Asset).where(Asset.asset_key == key))
    assert found is not None, key
    return found


def outlines(db, asset: Asset) -> list[Boundary]:
    return list(db.scalars(select(Boundary).where(Boundary.asset_id == asset.id, Boundary.kind == "ftl").order_by(Boundary.version)))


def parse(name: str, dataset: str, fname: str, content: str, fmt: str):
    clean, dropped = privacy.sanitise(content.encode(), fmt)
    payload = Payload(dataset=dataset, file_name=fname, content=clean, content_type="x", source_date=dt.date(2026, 12, 4))
    return connectors.get(name).parse({dataset: payload}), dropped


# Reading the files --------------------------------------------------------------------------


def test_inventory_rows_are_named_placed_and_checked():
    bowtie = {"type": "Polygon", "coordinates": [[[OUT_LON, OUT_LAT], [OUT_LON + 0.004, OUT_LAT + 0.004],
                                                   [OUT_LON + 0.004, OUT_LAT], [OUT_LON, OUT_LAT + 0.004], [OUT_LON, OUT_LAT]]]}
    text = inventory(
        {"id": 1, "name": "Pedda Cheruvu", "geometry": square(IN_LON, IN_LAT)},
        {"id": 2, "district": "Warangal_Urban", "mandal": "Hasanparthy", "village": "Ellapur", "geometry": bowtie},
        {"id": 3, "geometry": None},
        {"id": 1, "geometry": square(IN_LON + 0.01, IN_LAT)},
        {"id": 4, "name": "", "extra": {"Tank_N_Ori": "Chinna Kunta", "UID": "X-1"}, "district": "Rangareddy",
         "geometry": square(OUT_LON + 0.02, OUT_LAT)},
    )
    parsed, dropped = parse("irrigation_inventory", "inventory", "tg_waterbodies.geojson", text, "geojson")
    assert dropped == ["UID"]
    got = {a.external_id: a for a in parsed.assets}
    assert set(got) == {"1", "2", "4"}
    # Placed by OpenStreetMap's boundaries where the app has them, as the real lakes are.
    assert (got["1"].name, got["1"].district, got["1"].mandal) == ("Pedda Cheruvu", "Ranga Reddy", "Serilingampalle")
    # Elsewhere the file's own names, with the district's name of today; no name means the village's.
    assert (got["2"].name, got["2"].district, got["2"].mandal, got["2"].village) == (
        "Unnamed tank, Ellapur", "Hanumakonda", "Hasanparthy", "Ellapur")
    assert got["4"].name == "Chinna Kunta" and got["4"].district == "Ranga Reddy"
    # The bowtie is repaired into polygons, and the repair is reported.
    assert shape(got["2"].boundary.geometry).is_valid
    assert [w["ref"] for w in parsed.warnings] == ["irrigation_inventory:2"]
    assert {r["reason"] for r in parsed.rejected} == {"no outline in the layer", "OBJECTID appears twice in the layer"}
    b = got["1"].boundary
    assert (b.kind, b.status, b.source_date) == ("ftl", "derived", dt.date(2026, 12, 4))
    assert "not notified" in b.source_name and "OBJECTID 1" in b.source_name


def test_hydraa_parts_become_one_outline_and_its_status_words_stay_in_the_file():
    a = square(IN_LON, IN_LAT, 200)
    b = square(IN_LON + 0.0015, IN_LAT, 200)
    text = hydraa({"id": 7, "name": "Batemma Cheruvu", "geometry": a, "extra": {"Owner_Name": "PERSON-X"}},
                  {"id": 7, "geometry": b}, {"id": 8, "village": "Nanakaramguda", "geometry": square(OUT_LON, OUT_LAT)})
    parsed, dropped = parse("hydraa_orr", "tanks", "hydra_orr_tanks.kml", text, "kml")
    assert dropped == ["Owner_Name"]
    got = {x.external_id: x for x in parsed.assets}
    union = shape(got["7"].boundary.geometry)
    assert union.area == pytest.approx(shape(a).union(shape(b)).area)
    assert "(2 part(s))" in got["7"].boundary.source_name
    assert got["7"].name == "Batemma Cheruvu" and got["8"].name == "Unnamed tank, Nanakaramguda"
    # HYDRAA's assessment words are not read into the record.
    assert "Encroached" not in json.dumps([vars(x) | {"boundary": vars(x.boundary)} for x in parsed.assets], default=str)


def test_kml_with_a_doctype_is_refused():
    evil = '<?xml version="1.0"?><!DOCTYPE kml [<!ENTITY x "y">]><kml xmlns="http://www.opengis.net/kml/2.2"/>'
    with pytest.raises(SourceError, match="DOCTYPE"):
        parse("hydraa_orr", "tanks", "hydra_orr_tanks.kml", evil, "kml")


def test_places_outside_the_mapped_districts_are_not_guessed():
    assert places.place(square(IN_LON, IN_LAT)) == ("Ranga Reddy", "Serilingampalle")
    assert places.place(square(OUT_LON, OUT_LAT)) == (None, None)


# Loading -------------------------------------------------------------------------------------


def test_only_tanks_in_the_watch_area_are_watched_and_each_gets_its_area(db, isolated_storage):
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 11, "name": "Near", "geometry": square(IN_LON, IN_LAT)},
        {"id": 12, "name": "Far", "district": "Nalgonda", "geometry": square(OUT_LON, OUT_LAT)},
    ))
    report = run(db, "irrigation_inventory")
    assert report["counts"]["assets_created"] == 2 and report["counts"]["created_not_watched"] == 1
    near, far = by_key(db, "tank-11"), by_key(db, "tank-12")
    assert near.monitored and not far.monitored
    assert (near.cohort, far.cohort) == ("D_UNNOTIFIED", "D_UNNOTIFIED")
    assert float(near.area_acres) == pytest.approx(300 * 300 / 4046.86, rel=0.02)
    assert far.district == "Nalgonda"
    # Running the same file again changes nothing.
    again = run(db, "irrigation_inventory")
    assert "assets_created" not in again["counts"] and again["counts"].get("unchanged") == 2


def test_the_inventory_replaces_an_openstreetmap_outline_and_keeps_it_as_a_version(db, isolated_storage):
    osm = make_asset(db, cohort="D_UNNOTIFIED", geometry=square(IN_LON, IN_LAT, 300), district="Ranga Reddy")
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 21, "name": "Same Lake", "geometry": square(IN_LON + 0.0002, IN_LAT, 300)},
        # A second row in the same file on the same lake goes to the boundary desk.
        {"id": 22, "name": "Same Lake Again", "geometry": square(IN_LON + 0.0003, IN_LAT, 300)},
    ))
    report = run(db, "irrigation_inventory")
    done = items(report, "new_version")["irrigation_inventory:21"]
    assert done["asset_id"] == osm.id and done["replaced"] == "registry"
    assert "same file" in items(report, "conflict")["irrigation_inventory:22"]["reason"]
    versions = outlines(db, osm)
    assert [v.version for v in versions] == [1, 2] and versions[0].source_name == "Test fixture"
    assert "tank inventory" in versions[1].source_name
    assert db.scalar(select(func.count()).select_from(Asset).where(Asset.asset_key.like("tank-%"))) == 0


def test_hydraa_wins_over_the_inventory_whichever_loads_first(db, isolated_storage):
    big = square(IN_LON, IN_LAT, 400)
    # HYDRAA first: a smaller inventory outline inside it links to it and keeps HYDRAA's.
    drop(isolated_storage, "hydraa_orr", "hydra_orr_tanks.kml", hydraa({"id": 31, "name": "Wide Lake", "geometry": big}))
    run(db, "hydraa_orr")
    lake = by_key(db, "hydraa-orr-31")
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 32, "name": "Wide Lake", "geometry": square(IN_LON, IN_LAT, 250)}))
    report = run(db, "irrigation_inventory")
    kept = items(report, "kept_preferred")["irrigation_inventory:32"]
    assert kept["asset_id"] == lake.id and kept["matched_by"] == "spatial_contained"
    assert len(outlines(db, lake)) == 1
    link = db.scalar(select(AssetSourceLink).where(AssetSourceLink.connector == "irrigation_inventory"))
    assert (link.asset_id, link.external_id, link.matched_by) == (lake.id, "32", "spatial")

    # The inventory first: HYDRAA's wider outline, holding it, becomes the current one.
    far_small, far_big = square(OUT_LON, OUT_LAT, 300), square(OUT_LON, OUT_LAT, 400)
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 33, "name": "Other Lake", "district": "Nalgonda", "geometry": far_small}))
    run(db, "irrigation_inventory")
    other = by_key(db, "tank-33")
    drop(isolated_storage, "hydraa_orr", "hydra_orr_tanks.kml", hydraa({"id": 34, "geometry": far_big}))
    report = run(db, "hydraa_orr")
    assert items(report, "new_version")["hydraa_orr:34"]["replaced"] == "irrigation_inventory"
    assert [v.source_name.split(":")[0] for v in outlines(db, other)] == ["Irrigation and CAD Department", "HYDRAA"]


def test_an_outline_across_two_lakes_goes_to_the_boundary_desk(db, isolated_storage):
    west = make_asset(db, cohort="D_UNNOTIFIED", geometry=square(IN_LON - 0.002, IN_LAT, 200))
    east = make_asset(db, cohort="D_UNNOTIFIED", geometry=square(IN_LON + 0.002, IN_LAT, 200))
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 41, "geometry": square(IN_LON, IN_LAT, 700)}))
    report = run(db, "irrigation_inventory")
    reason = items(report, "conflict")["irrigation_inventory:41"]["reason"]
    assert west.asset_key in reason and east.asset_key in reason
    assert report["counts"].get("assets_created") is None


def test_two_unlisted_sources_still_conflict(db, isolated_storage):
    """Precedence is only for the sources the owner ranked; others keep the boundary desk."""
    run_ = engine._Run.__new__(engine._Run)
    run_.cfg = engine.settings()
    assert run_._preference("hydraa_orr") > run_._preference("irrigation_inventory") > run_._preference(None)
    assert run_._preference("irrigation") == run_._preference("hmda_lpc") == run_._preference(None) == 0


# Showing them ---------------------------------------------------------------------------------


def test_register_tanks_wait_in_the_register_until_the_admin_watches_one(db, client, isolated_storage):
    team = Team(db)
    other = make_user(db, "district_officer")
    cover(db, other, "Nalgonda")
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 51, "name": "Near Tank", "geometry": square(IN_LON, IN_LAT)},
        {"id": 52, "name": "Far Tank", "district": "Nalgonda", "mandal": "Miryalaguda", "geometry": square(OUT_LON, OUT_LAT)},
    ))
    run(db, "irrigation_inventory")
    far = by_key(db, "tank-52")

    listed = {f["id"] for f in client.get("/assets", headers=auth(team.admin)).json()["features"]}
    assert by_key(db, "tank-51").id in listed and far.id not in listed

    reg = client.get("/assets/register", headers=auth(team.admin)).json()
    assert [r["id"] for r in reg["items"]] == [far.id] and reg["total"] == 1
    assert reg["items"][0]["sources"] == ["irrigation_inventory"]
    assert reg["districts"] == [{"district": "Nalgonda", "n": 1}]
    assert client.get("/assets/register?q=far", headers=auth(team.admin)).json()["total"] == 1
    assert client.get("/assets/register?q=52", headers=auth(team.admin)).json()["total"] == 1
    assert client.get("/assets/register?q=nothing", headers=auth(team.admin)).json()["total"] == 0
    # District officers see their own districts' tanks only.
    assert client.get("/assets/register", headers=auth(team.district)).json()["total"] == 0
    assert client.get("/assets/register", headers=auth(other)).json()["total"] == 1
    assert client.get("/assets/register").status_code == 401
    # The tank opens like any location.
    one = client.get(f"/assets/{far.id}", headers=auth(other))
    assert one.status_code == 200 and one.json()["properties"]["monitored"] is False

    started = client.post(f"/assets/{far.id}/monitoring", json={"monitored": True, "reason": "Owner asked to watch it"},
                          headers=auth(team.admin))
    assert started.status_code == 200
    assert client.get("/assets/register", headers=auth(team.admin)).json()["total"] == 0
    assert far.id in {f["id"] for f in client.get("/assets", headers=auth(team.admin)).json()["features"]}


def test_adding_a_location_over_a_register_tank_points_to_it(db, client, isolated_storage):
    team = Team(db)
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 61, "name": "Quiet Tank", "district": "Nalgonda", "geometry": square(OUT_LON, OUT_LAT, 300)}))
    run(db, "irrigation_inventory")
    tank = by_key(db, "tank-61")
    from app.services import locations as loc_svc

    with pytest.raises(loc_svc.SamePlace) as found:
        loc_svc.check_outline(db, square(OUT_LON, OUT_LAT, 300))
    assert "register" in str(found.value) and found.value.asset_id == tank.id
    # Through the page too: the admin is sent to the tank instead of adding it twice.
    checked = client.post("/assets/outline-check", json={"geometry": square(OUT_LON, OUT_LAT, 300)}, headers=auth(team.admin))
    assert checked.json()["ok"] is False and checked.json()["asset_id"] == tank.id


def test_a_run_writes_its_audit_entries_together_at_its_end_and_the_chain_holds(db, isolated_storage):
    from app.audit import chain
    from app.models import AuditLog

    chain.record(db, actor_id=None, action="test.before", entity="test")
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 71, "geometry": square(IN_LON, IN_LAT)}, {"id": 72, "district": "Nalgonda", "geometry": square(OUT_LON, OUT_LAT)}))
    report = run(db, "irrigation_inventory")
    actions = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))
    assert actions[0] == "test.before" and actions[-1] == "sources.import_run"
    assert actions.count("asset.created_from_source") == 2 and actions.count("boundary.version_added") == 2
    created = list(db.scalars(select(AuditLog.entity_id).where(AuditLog.action == "asset.created_from_source").order_by(AuditLog.id)))
    assert created == [str(by_key(db, "tank-71").id), str(by_key(db, "tank-72").id)]
    assert chain.verify(db)["ok"] is True
    assert "audit_deferred" not in db.info and report["run_id"]
    # A dry run leaves nothing held and nothing written.
    before = db.scalar(select(func.count()).select_from(AuditLog))
    engine.run(db, "irrigation_inventory", transport="file_drop", dry_run=True)
    assert "audit_deferred" not in db.info and db.scalar(select(func.count()).select_from(AuditLog)) == before


def test_reloading_the_openstreetmap_lakes_keeps_the_state_files_outline(db, tmp_path, isolated_storage):
    from app.config import settings
    from app.seed import real_assets

    collection = json.loads((settings.data_dir / "assets.geojson").read_text(encoding="utf-8"))
    one = collection["features"][0]
    collection["features"] = [one]
    path = tmp_path / "assets.geojson"
    path.write_text(json.dumps(collection), encoding="utf-8")
    real_assets.load(db, path)
    lake = by_key(db, one["properties"]["asset_key"])
    # HYDRAA's outline of the same lake: its OpenStreetMap outline, a little wider.
    wider = shape(one["geometry"]).buffer(0.0002)
    drop(isolated_storage, "hydraa_orr", "hydra_orr_tanks.kml", hydraa({"id": 81, "geometry": {
        "type": "Polygon", "coordinates": [list(map(list, wider.exterior.coords))]}}))
    assert items(run(db, "hydraa_orr"), "new_version")["hydraa_orr:81"]["asset_id"] == lake.id

    out = real_assets.load(db, path)
    assert out["kept_source_outline"] == 1 and out["new_versions"] == 0
    assert outlines(db, lake)[-1].source_name.startswith("HYDRAA")


def test_a_tank_found_by_its_file_id_comes_first(db, client, isolated_storage):
    team = Team(db)
    drop(isolated_storage, "irrigation_inventory", "tg_waterbodies.geojson", inventory(
        {"id": 152, "name": "Aaa Tank", "district": "Nalgonda", "geometry": square(OUT_LON, OUT_LAT)},
        {"id": 52, "name": "Zzz Tank", "district": "Nalgonda", "geometry": square(OUT_LON + 0.02, OUT_LAT)}))
    run(db, "irrigation_inventory")
    found = client.get("/assets/register?q=52", headers=auth(team.admin)).json()
    assert found["total"] == 2 and found["items"][0]["name"] == "Zzz Tank"
