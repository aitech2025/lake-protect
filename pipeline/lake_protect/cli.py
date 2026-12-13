"""`lp` command line. Heavy geospatial imports stay inside each command."""
import typer

app = typer.Typer(help="GeoGuard pipeline commands (package name lake_protect kept, D-061).", no_args_is_help=True)


@app.callback()
def main() -> None:
    """GeoGuard pipeline commands."""


@app.command()
def version() -> None:
    """Print the pipeline version."""
    from lake_protect import __version__

    typer.echo(__version__)


@app.command("verify-pack")
def verify_pack(
    zip_path: str = typer.Argument(..., help="Evidence pack zip."),
    manifest_sha256: str = typer.Option(None, help="Manifest hash recorded for this pack, to catch a rewritten manifest."),
) -> None:
    """Recompute every hash in an evidence pack. Exits 1 if anything changed."""
    from lake_protect.packverify import verify

    result = verify(zip_path, manifest_sha256)
    typer.echo(f"manifest sha256: {result['manifest_sha256']}")
    typer.echo(f"files checked:   {result['files_checked']}")
    for problem in result["problems"]:
        typer.echo(f"FAIL  {problem}")
    typer.echo("PASS  every file matches its hash" if result["ok"] else "FAIL  the pack does not match its manifest")
    raise typer.Exit(0 if result["ok"] else 1)


@app.command("assets-osm")
def assets_osm(
    search: str = typer.Option("data/case_lake_search.yml", help="Name patterns per case lake."),
    out: str = typer.Option("data/assets.geojson", help="Output asset file."),
    raw: str = typer.Option("data/sources/overpass_water_orr.json", help="Saved Overpass response."),
    refetch: bool = typer.Option(False, help="Query Overpass again instead of using the saved response."),
) -> None:
    """Build real assets from OpenStreetMap water polygons (status `derived`, cohort D)."""
    from pathlib import Path

    from lake_protect.osm_assets import build

    result = build(Path(search), Path(raw), Path(out), refetch)
    typer.echo(f"Overpass elements: {result['elements']}, matched features: {result['features']}")
    for case, hits in result["matches"].items():
        label = "no OSM match" if not hits else ("unique" if len(hits) == 1 else f"AMBIGUOUS x{len(hits)}")
        typer.echo(f"  {case:<24} {label:<14} " + "; ".join(f"{h['name']} [{h['osm']}, {h['area_acres']} ac]" for h in hits))
    if Path(AREAS_RAW).exists():
        typer.echo("Re-applying districts, mandals and villages from the saved responses (lp assets-areas).")
        assets_areas(search=search, assets=out, raw=AREAS_RAW, refetch=False)


AREAS_RAW = "data/sources/overpass_admin_orr.json"


@app.command("assets-areas")
def assets_areas(
    search: str = typer.Option("data/case_lake_search.yml", help="Holds the bounding box."),
    assets: str = typer.Option("data/assets.geojson", help="Asset file to update in place."),
    raw: str = typer.Option(AREAS_RAW, help="Saved Overpass response of district and mandal boundaries."),
    refetch: bool = typer.Option(False, help="Query Overpass again instead of using the saved response."),
) -> None:
    """Place each real lake in its district, mandal (OpenStreetMap boundaries, D-060) and village (nearest place, D-069)."""
    from pathlib import Path

    import yaml

    from lake_protect.osm_areas import run

    bbox = yaml.safe_load(Path(search).read_text(encoding="utf-8"))["bbox"]
    result = run(Path(assets), Path(raw), bbox, refetch)
    typer.echo(f"Boundaries: {result['boundaries']}; lakes: {result['features']}; with a district: {result['district']}; "
               f"with a mandal: {result['mandal']}; with a village: {result.get('village', 0)}")
    for key, n in result["by_area"].items():
        typer.echo(f"  {n:>3}  {key}")
    if result["unplaced"]:
        typer.echo("Not placed: " + ", ".join(result["unplaced"]))


def _date(value: str | None):
    import datetime as dt

    return dt.date.fromisoformat(value) if value else None


def _print_results(results, meta) -> None:
    from lake_protect.screen import asset_summary

    typer.echo(f"\n{meta['rule_version']}  as of {meta['as_of']}  ({meta['seconds']} s)")
    for r in results:
        s = asset_summary(r)
        typer.echo(
            f"  {s['name'][:34]:<34} {s['status']:<16} looks {s['looks']:>3} "
            f"({s['first_look'] or '-'} to {s['last_look'] or '-'})  candidates {s['candidates']}  before-baseline {s['legacy_changes']}"
        )
        for c in r.candidates:
            typer.echo(
                f"      {c['change_type']:<10} {c['area_sq_m']:>7.0f} sq m  last clear {c['last_clear_at']}  first changed {c['first_changed_at']}"
                f"  looks {c['looks_changed']}  conf {c['confidence']}  {','.join(c['flags'])}"
            )


@app.command()
def detect(
    asset: list[str] = typer.Option(None, "--asset", help="asset_key from the asset file. Repeat for several. Default: all."),
    assets: str = typer.Option("data/assets.geojson", help="Asset file."),
    as_of: str = typer.Option(None, help="Use only scenes acquired on or before this date (default: today)."),
    baseline: str = typer.Option(None, help="Override every asset's baseline date."),
    out: str = typer.Option(None, help="Report folder (default reports/detect/<as_of>)."),
    workers: int = typer.Option(16, help="Parallel reads."),
    chips: bool = typer.Option(True, help="Render before and after chips."),
) -> None:
    """Detect change on Sentinel-2 for assets in the asset file and write a report folder."""
    import datetime as dt
    from pathlib import Path

    from lake_protect.screen import aois_from_file, run, write_report

    day = _date(as_of) or dt.date.today()
    aois = aois_from_file(Path(assets), asset or None, _date(baseline))
    results, meta = run(aois, day, workers=workers, with_chips=chips, log=typer.echo)
    folder = write_report(results, meta, Path(out or f"reports/detect/{day.isoformat()}"))
    _print_results(results, meta)
    typer.echo(f"\nReport: {folder}")


@app.command()
def screen(
    api: str = typer.Option("http://localhost:8100", envvar="LP_API_URL", help="GeoGuard API."),
    token: str = typer.Option(..., envvar="LP_PIPELINE_TOKEN", help="Pipeline token (LP_PIPELINE_TOKEN)."),
    as_of: str = typer.Option(None, help="Use only scenes acquired on or before this date (default: today)."),
    asset: list[str] = typer.Option(None, "--asset", help="Limit to these asset_keys."),
    out: str = typer.Option(None, help="Report folder (default reports/screen/<as_of>)."),
    workers: int = typer.Option(16, help="Parallel reads."),
    dry_run: bool = typer.Option(False, help="Detect and write the report, but send nothing to the API."),
    repeat_hours: float = typer.Option(0, help="Run again every this many hours (the scheduled container uses 168, weekly). 0: once."),
) -> None:
    """Weekly screen: watch list from the API, Sentinel-2 detection, candidates and coverage sent back."""
    import time

    if repeat_hours and not as_of and not dry_run:
        # The scheduled container: a restart does not screen again before the week is out (D-080).
        wait = _schedule_wait(_last_screen(api, token), repeat_hours)
        if wait > 0:
            typer.echo(f"The last screen was less than {repeat_hours:g} hours ago; the next is due in {wait / 3600:.1f} hours")
            time.sleep(wait)
    while True:
        try:
            _screen_once(api, token, as_of, asset, out, workers, dry_run)
        except Exception as exc:  # a scheduled run that fails is logged and retried next time
            if not repeat_hours:
                raise
            typer.echo(f"Screen failed: {type(exc).__name__}: {exc}")
        if not repeat_hours:
            return
        typer.echo(f"Next screen in {repeat_hours} hours")
        time.sleep(repeat_hours * 3600)


def _last_screen(api: str, token: str) -> str | None:
    """When the last weekly screen finished, from the app; None when it cannot say."""
    import httpx

    for _ in range(10):  # the app may still be starting
        try:
            r = httpx.get(f"{api}/pipeline/last-run", headers={"X-Pipeline-Token": token}, timeout=20)
            if r.status_code == 200:
                return (r.json().get("last") or {}).get("finished_at")
            return None  # an older app: screen now, as before
        except httpx.TransportError:
            import time

            time.sleep(6)
    return None


def _schedule_wait(last_finished: str | None, repeat_hours: float, now=None) -> float:
    """Seconds to wait before the next scheduled screen: none when there was no screen, or it is due."""
    import datetime as dt

    if not last_finished:
        return 0.0
    now = now or dt.datetime.now(dt.timezone.utc)
    last = dt.datetime.fromisoformat(last_finished.replace("Z", "+00:00"))
    return max(0.0, (last + dt.timedelta(hours=repeat_hours) - now).total_seconds())


def _apply_sources(client) -> bool:
    """The image sources the admin keeps in the app (D-066); the rule file's if the app does not
    answer. Returns whether the radar check is on."""
    from lake_protect.rules import radar_enabled, set_settings, set_sources

    try:
        resp = client.get("/pipeline/satellites")
        resp.raise_for_status()
        found = resp.json()
    except Exception as exc:  # an older API, or no answer: the rule file's sources
        typer.echo(f"Image sources: could not read them from the app ({type(exc).__name__})")
        found = None
    for line in set_sources(found):
        typer.echo(line)
    try:  # the reference dates the admin set (D-091); an older API has none
        resp = client.get("/pipeline/settings")
        resp.raise_for_status()
        for line in set_settings(resp.json()):
            typer.echo(line)
    except Exception as exc:  # noqa: BLE001
        typer.echo(f"Reference image: the rule file's dates (the app gave none: {type(exc).__name__})")
    return radar_enabled()


def _screen_once(api, token, as_of, asset, out, workers, dry_run, request_id: int | None = None) -> dict:
    import datetime as dt
    from pathlib import Path

    import httpx

    from lake_protect.screen import aois_from_watchlist, api_payload, asset_summary, image_payload, run, write_report

    day = _date(as_of) or dt.date.today()
    headers = {"X-Pipeline-Token": token}
    with httpx.Client(base_url=api, headers=headers, timeout=120) as client:
        resp = client.get("/pipeline/watchlist")
        resp.raise_for_status()
        aois = aois_from_watchlist(resp.json()["assets"], asset or None)
        typer.echo(f"Watch list: {len(aois)} assets")
        use_radar = _apply_sources(client)
        started = dt.datetime.now(dt.timezone.utc)
        results, meta = run(aois, day, workers=workers, use_radar=use_radar, log=typer.echo)
        folder = write_report(results, meta, Path(out or f"reports/screen/{day.isoformat()}"))
        _print_results(results, meta)
        outcomes: dict[str, int] = {}
        sent = []
        changes: dict[str, list[dict]] = {}
        for r in results:
            for c in r.candidates:
                if dry_run:
                    continue
                resp = client.post("/candidates", json=api_payload(c))
                if resp.status_code == 201:
                    body = resp.json()
                    outcomes[body["outcome"]] = outcomes.get(body["outcome"], 0) + 1
                    sent.append({"asset_key": r.aoi.asset_key, **{k: body[k] for k in ("outcome", "alert_code", "state")}})
                    changes.setdefault(r.aoi.asset_key, []).append({k: body[k] for k in ("candidate_id", "alert_id", "outcome")})
                    shown = body["alert_code"] or f"withheld ({(body.get('verification') or {}).get('verdict')})"
                    typer.echo(f"  -> {r.aoi.name}: {shown} {body['outcome']} {body['state'] or ''}")
                else:
                    outcomes[f"refused_{resp.status_code}"] = outcomes.get(f"refused_{resp.status_code}", 0) + 1
                    typer.echo(f"  -> {r.aoi.name}: refused {resp.status_code} {resp.text[:200]}")
        if not dry_run:
            run_body = {
                **{k: meta[k] for k in ("as_of", "rule_version", "rules_sha256", "collection")},
                "started_at": started.isoformat(),
                "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "outcomes": outcomes,
                "assets": [{k: v for k, v in asset_summary(r).items() if k not in ("asset_key", "name")}
                           | image_payload(r) | {"changes": changes.get(r.aoi.asset_key, [])} for r in results],
            }
            if request_id is not None:  # the admin's satellite pull (D-091): kept apart from the weekly schedule
                run_body["screen_request_id"] = request_id
            resp = client.post("/pipeline/runs", json=run_body)
            typer.echo(f"Run recorded: {resp.status_code} {resp.text[:200]}")
            if request_id is not None:
                resp.raise_for_status()
        typer.echo(f"Outcomes: {outcomes or 'none sent'}\nReport: {folder}")
        return {"assets": len(results), "changes": sum(len(r.candidates) for r in results), "outcomes": outcomes,
                "rule_version": meta["rule_version"], "seconds": meta.get("seconds")}


def _screen_request_once(api: str, token: str, workers: int) -> None:
    """A satellite pull the admin asked for now (D-091): take it, run the screen over its places, say how it went."""
    import datetime as dt

    import httpx

    with httpx.Client(base_url=api, headers={"X-Pipeline-Token": token}, timeout=120) as client:
        req = client.post("/pipeline/screen-requests/next").raise_for_status().json()["request"]
    if not req:
        return
    typer.echo(f"Satellite pull {req['id']} ({req['scope']}{': ' + req['district'] if req.get('district') else ''}): starting")
    try:
        keys = req.get("asset_keys") or None
        if req["scope"] != "all" and not keys:
            raise RuntimeError("No watched places in this pull")
        out = _screen_once(api, token, dt.date.today().isoformat(), keys, f"/tmp/screen-request-{req['id']}", workers, False,
                           request_id=req["id"])
        ok, error = True, None
    except Exception as exc:  # noqa: BLE001 - the pull is marked failed, with why
        out, ok, error = {}, False, f"{type(exc).__name__}: {exc}"[:2000]
    with httpx.Client(base_url=api, headers={"X-Pipeline-Token": token}, timeout=120) as client:
        client.post(f"/pipeline/screen-requests/{req['id']}", json={"ok": ok, "outcome": out, "error": error}).raise_for_status()
    typer.echo(f"Satellite pull {req['id']}: {'done' if ok else 'failed: ' + str(error)}")


@app.command("review-reports")
def review_reports(
    api: str = typer.Option("http://localhost:8100", envvar="LP_API_URL", help="GeoGuard API."),
    token: str = typer.Option(..., envvar="LP_PIPELINE_TOKEN", help="Pipeline token (LP_PIPELINE_TOKEN)."),
    every: int = typer.Option(0, help="Look for new reviews and image series every this many seconds (the reviewer service uses 5). 0: once."),
    radar: bool = typer.Option(True, help="Use Sentinel-1 radar to confirm built-up, as the weekly screen does."),
    workers: int = typer.Option(16, help="Parallel reads, as the weekly screen (32 gets throttled by the image host, D-082)."),
) -> None:
    """Satellite review of citizens' reports (D-063), and the image series officials ask for (D-074).
    The two run side by side (D-082), so a long ISRO download never holds up a look."""
    import threading
    import time

    import httpx

    def loop(step) -> None:
        while True:
            try:
                step()
            except httpx.TransportError as exc:
                if not every:
                    raise
                # The app is restarting or unreachable: the service waits and tries again.
                typer.echo(f"The app cannot be reached ({type(exc).__name__}); trying again in {every} s")
            except Exception as exc:  # noqa: BLE001 - one bad round must not stop the service
                if not every:
                    raise
                typer.echo(f"Round failed: {type(exc).__name__}: {exc}")
            if not every:
                return
            time.sleep(every)

    reviews = lambda: _review_once(api, token, radar, workers)  # noqa: E731
    series = lambda: _series_once(api, token)  # noqa: E731
    screens = lambda: _screen_request_once(api, token, workers)  # noqa: E731 - satellite pulls the admin asks for (D-091)
    verifying = lambda: _verify_once(api, token, limit=5)  # noqa: E731 - incidents opened before verification (D-092)
    if not every:
        reviews()
        series()
        screens()
        verifying()
        return
    threads = [threading.Thread(target=loop, args=(step,), name=name, daemon=True)
               for name, step in (("reviews", reviews), ("series", series), ("screens", screens), ("verify", verifying))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


@app.command("verify-incidents")
def verify_incidents(
    api: str = typer.Option("http://localhost:8100", envvar="LP_API_URL", help="GeoGuard API."),
    token: str = typer.Option(..., envvar="LP_PIPELINE_TOKEN", help="Pipeline token (LP_PIPELINE_TOKEN)."),
    limit: int = typer.Option(200, help="At most this many incidents."),
    as_of: str = typer.Option(None, help="Verify as of this date (default today)."),
) -> None:
    """Verify the open incidents the weekly screen found before verification existed (D-092): each one's change
    against its whole image record and independent sources, with its 3D scene, sent to the app. It changes no
    incident's state: that is the officials' to decide."""
    n = _verify_once(api, token, limit=limit, as_of=as_of)
    typer.echo(f"Verified {n} incident(s)")


def _verify_once(api: str, token: str, limit: int = 5, as_of: str | None = None) -> int:
    import datetime as dt
    from collections import defaultdict

    import httpx

    from lake_protect import verify
    from lake_protect.review import aoi_for

    if not verify.enabled():
        return 0
    day = _date(as_of) or dt.date.today()
    with httpx.Client(base_url=api, headers={"X-Pipeline-Token": token}, timeout=300) as client:
        items = client.get("/pipeline/verify-queue", params={"limit": limit}).raise_for_status().json()["incidents"]
        if not items:
            return 0
        _apply_sources(client)
        by_place: dict[int, list[dict]] = defaultdict(list)
        for it in items:
            by_place[it["asset"]["id"]].append(it)
        aois = {k: aoi_for(v[0]) for k, v in by_place.items()}
        cands = {k: [{**it["change"], "radar": None} for it in v] for k, v in by_place.items()}
        start = min(verify.record_start(verify.items_dates(c)) for c in cands.values())
        pool = verify.scene_pool(list(aois.values()), start, day, typer.echo)
        done = 0
        for k, its in by_place.items():
            typer.echo(f"Verifying {len(its)} incident(s) at {aois[k].name}")
            try:
                res = verify.verify_place(aois[k], cands[k], verify.for_place(aois[k], pool, day), day, typer.echo)
            except Exception as exc:  # noqa: BLE001 - one place failing is said on its incidents; the next screen tries again
                typer.echo(f"  failed: {type(exc).__name__}: {exc}"[:200])
                res = [{"verification": verify.not_run(f"{type(exc).__name__}: {exc}", day)} for _ in its]
            for it, r in zip(its, res):
                body = {"candidate_id": it["candidate_id"], "verification": r["verification"], "scene3d": r.get("scene3d")}
                resp = client.post(f"/pipeline/verifications/{it['alert_id']}", json=body)
                typer.echo(f"  -> {it['code']}: {r['verification']['verdict']} ({r['verification']['reason']}) {resp.status_code}")
                done += resp.status_code == 201
        return done


def _series_once(api: str, token: str) -> None:
    import httpx

    with httpx.Client(base_url=api, headers={"X-Pipeline-Token": token}, timeout=300) as client:
        _image_series(client)


def _review_once(api: str, token: str, radar: bool, workers: int) -> None:
    import datetime as dt

    import httpx

    from lake_protect.review import aoi_for, look_day, result_for
    from lake_protect.screen import run

    with httpx.Client(base_url=api, headers={"X-Pipeline-Token": token}, timeout=300) as client:
        items = client.get("/pipeline/reviews").raise_for_status().json()["reviews"]
        if items:
            typer.echo(f"{len(items)} report(s) to review")
            use_radar = _apply_sources(client) and radar
        for item in items:
            typer.echo(f"Review {item['id']}: incident {item['code']}, report {item['ref']}, {item['asset']['name']}")
            try:
                # A citizen's review answers within a minute (D-082): the weekly screen's verification is not run here.
                results, _ = run([aoi_for(item)], look_day(item, dt.date.today()), workers=workers, use_radar=use_radar, log=typer.echo,
                                 verify_changes=False)
                body = result_for(item, results[0])
            except Exception as exc:  # a review that fails is reported, and tried again later
                body = {"status": "failed", "detail": f"{type(exc).__name__}: {exc}"[:400]}
            resp = client.post(f"/pipeline/reviews/{item['id']}", json=body)
            typer.echo(f"  -> {body.get('result') or body['status']}: {resp.status_code} {resp.text[:160]}")


def _image_series(client) -> None:
    """The image series officials asked for (D-074): Sentinel-2 pictures, and ISRO scenes through Bhoonidhi."""
    from pathlib import Path

    from lake_protect.rules import cache_dir
    from lake_protect.series import analysis_body, closeups, standard

    try:
        resp = client.get("/pipeline/image-series")
        resp.raise_for_status()
    except Exception as exc:  # an older API: nothing to do
        typer.echo(f"Image series: not available from the app ({type(exc).__name__})")
        return
    items = resp.json()["series"]
    if not items:
        return
    _apply_sources(client)
    try:
        isro_source = client.get("/pipeline/satellites").json().get("isro")
    except Exception:  # noqa: BLE001
        isro_source = None
    for item in items:
        typer.echo(f"Image series {item['id']}: incident {item['code']}, {item['asset']['name']}, {item['start_date']} to {item['end_date']}")
        url = f"/pipeline/image-series/{item['id']}"
        try:
            # Step 1, the standard view, goes to the app as soon as it is ready (D-078) ...
            first, step1 = standard(item, log=typer.echo)
            resp = client.post(url, json=first)
            typer.echo(f"  -> standard view, {len(first['frames'])} picture(s): {resp.status_code} {resp.text[:120]}")
            # ... then step 2, the temporal analysis of the incident's outline (D-087) ...
            analysis = analysis_body(item, step1, log=typer.echo)
            if analysis is not None and resp.status_code == 200:
                sent = client.post(url, json={"status": "analysis", "analysis": analysis})
                typer.echo(f"  -> analysis, {len(analysis.get('points', []))} look(s): {sent.status_code} {sent.text[:120]}")
            # ... then step 3, the close-up, is added to it. An app that cannot take step 1 gets everything at once.
            body = closeups(item, isro_source, Path(cache_dir()), step1, log=typer.echo)
            if resp.status_code != 200:
                body = {**body, "append": False, "frames": first["frames"] + body["frames"]}
                if analysis is not None:
                    body["analysis"] = analysis
        except Exception as exc:  # a series that fails is reported, and tried again later
            body = {"status": "failed", "detail": f"{type(exc).__name__}: {exc}"[:400]}
        resp = client.post(url, json=body)
        typer.echo(f"  -> {body['status']}, {len(body.get('frames', []))} picture(s): {resp.status_code} {resp.text[:160]}")


@app.command()
def replay(
    report: str = typer.Argument(..., help="A report folder written by lp screen (holds summary.json and payloads.jsonl)."),
    api: str = typer.Option("http://localhost:8100", envvar="LP_API_URL"),
    token: str = typer.Option(..., envvar="LP_PIPELINE_TOKEN"),
) -> None:
    """Resend a saved screen to the API: its candidates, then its coverage. Needs no internet.

    Used after a demo reset, which rebuilds the database. Assets are matched by asset_key, so new
    database ids do not matter. Ingest is the normal path: the legal check and the state machine run
    again, and an alert already open on the same change is not duplicated.
    """
    import datetime as dt
    import json
    from pathlib import Path

    import httpx

    folder = Path(report)
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    with httpx.Client(base_url=api, headers={"X-Pipeline-Token": token}, timeout=120) as client:
        ids = {a["asset_key"]: a["id"] for a in client.get("/pipeline/watchlist").raise_for_status().json()["assets"]}
        outcomes: dict[str, int] = {}
        for line in (folder / "payloads.jsonl").read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            if item["asset_key"] not in ids:
                typer.echo(f"  skip {item['asset_key']}: not on the watch list")
                continue
            body = {**item["payload"], "asset_id": ids[item["asset_key"]]}
            resp = client.post("/candidates", json=body)
            key = resp.json().get("outcome", "created") if resp.status_code == 201 else f"refused_{resp.status_code}"
            outcomes[key] = outcomes.get(key, 0) + 1
            if resp.status_code != 201:
                typer.echo(f"  {item['asset_key']}: {resp.status_code} {resp.text[:160]}")
        import base64

        assets = []
        for a in summary["assets"]:
            if a["asset_key"] in ids:
                row = {k: v for k, v in a.items() if k not in ("asset_key", "name", "image_file")} | {"asset_id": ids[a["asset_key"]]}
                image = folder / a["image_file"] if a.get("image_file") else None
                if image is not None and image.is_file():
                    row["image_png_b64"] = base64.b64encode(image.read_bytes()).decode()
                assets.append(row)
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        body = {k: summary[k] for k in ("as_of", "rule_version", "rules_sha256", "collection")}
        body |= {"started_at": summary.get("started_at", now), "finished_at": summary.get("finished_at", now), "outcomes": outcomes, "assets": assets}
        resp = client.post("/pipeline/runs", json=body)
        typer.echo(f"Candidates: {outcomes}. Coverage for {len(assets)} assets: {resp.status_code} {resp.text[:160]}")


@app.command()
def basemap(
    as_of: str = typer.Option(None, help="Use scenes acquired on or before this date (default: today)."),
    days: int = typer.Option(75, help="Look back this many days for clear scenes."),
    out: str = typer.Option(None, help="Zip to write (default <LP_CACHE_DIR>/basemap/s2_<as_of>.zip)."),
    upload: bool = typer.Option(False, help="Send the zip to the API (POST /pipeline/basemap)."),
    api: str = typer.Option("http://localhost:8100", envvar="LP_API_URL"),
    token: str = typer.Option(None, envvar="LP_PIPELINE_TOKEN"),
) -> None:
    """Build the offline Sentinel-2 base map for the area up to the ORR."""
    import datetime as dt
    from pathlib import Path

    from lake_protect.basemap import build
    from lake_protect.rules import cache_dir

    day = _date(as_of) or dt.date.today()
    target = Path(out) if out else cache_dir() / "basemap" / f"s2_{day.isoformat()}.zip"
    build(target, day, days=days, log=typer.echo)
    if upload:
        import httpx

        if not token:
            raise SystemExit("LP_PIPELINE_TOKEN is needed to upload")
        with target.open("rb") as fh:
            resp = httpx.post(f"{api}/pipeline/basemap", headers={"X-Pipeline-Token": token}, files={"file": (target.name, fh, "application/zip")}, timeout=600)
        typer.echo(f"Upload: {resp.status_code} {resp.text[:200]}")


@app.command("historical-replay")
def historical_replay(
    start: str = typer.Option(..., help="First replay as-of date (YYYY-MM-DD)."),
    end: str = typer.Option(..., help="Last replay as-of date (YYYY-MM-DD)."),
    assets: str = typer.Option("data/assets.geojson", help="Fixed asset/boundary snapshot used for every replay date."),
    asset: list[str] = typer.Option(None, "--asset", help="Limit to these asset_keys. Repeat for several."),
    out: str = typer.Option("reports/m3/historical-replay", help="Replay output directory; checkpoints and reports are retained here."),
    step_days: int = typer.Option(7, min=1, help="Days between replay as-of dates; default weekly."),
    workers: int = typer.Option(16, min=1, help="Parallel raster reads."),
    chips: bool = typer.Option(True, help="Render dated before/after evidence chips for candidates."),
    use_radar: bool = typer.Option(True, help="Apply the configured Sentinel-1 built-up check."),
    resume: bool = typer.Option(True, help="Resume completed dates from verified checkpoints."),
) -> None:
    """Replay the frozen detector at weekly historical dates without look-ahead.

    The detector rules hash and fixed AOI snapshot are bound to the output directory. If either
    changes, start a new output directory and disclose the new run rather than mixing results.
    """
    from pathlib import Path

    from lake_protect.replay import run_replay
    from lake_protect.screen import aois_from_file

    first, last = _date(start), _date(end)
    if first is None or last is None:
        raise typer.BadParameter("start and end must be YYYY-MM-DD dates")
    aois = aois_from_file(Path(assets), asset or None, None)
    result = run_replay(
        aois, start=first, end=last, out_dir=Path(out), step_days=step_days,
        workers=workers, with_chips=chips, use_radar=use_radar, resume=resume, log=typer.echo,
    )
    typer.echo(
        f"Replay {result['status']}: {len(result['completed_dates'])} dates, "
        f"{result['detections']} unique detections; manifest={Path(out) / 'replay-manifest.json'}"
    )


if __name__ == "__main__":
    app()
