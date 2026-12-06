"""Reset the database to a clean state with real data only (DECISIONS.md D-065, D-089).

    LP_ALLOW_RESET=true python -m app.seed.reset

Append-only tables cannot be emptied row by row, by design, so a reset rebuilds the schema: migrate
down to nothing, migrate up, load the role accounts and the lake register. Every generated file of
the records it removes goes too: chips, weekly images, image series, satellite reviews, field and
citizen photos, documents, evidence packs, bulletins and the email outbox. Kept: the Sentinel-2 base
map, and the State's tank files in the drop folder with their stored copies.

The lake register (`LP_RESET_REGISTER`):
- `state` (the default, D-089): the State's tank files from the drop folder, HYDRAA's ORR tanks first,
  then the Irrigation and CAD tank inventory (`docs/asset-engine.md` section 7). About 20 minutes.
  Without the files in the drop folder, no lakes are loaded and the reset says how to load them.
- `osm`: the 99 OpenStreetMap lakes of `data/assets.geojson`, the fixed world of the browser tests
  (`scripts/e2e.sh`), which replay a saved screen of those lakes. Never the live register (D-089).
"""
from __future__ import annotations

import os
import shutil

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal, engine
from app.seed import accounts, real_assets
from app.storage import store

# Files generated from the records a reset removes (D-089: every one, not only the older kinds).
GENERATED = ("chips", "weeks", "archive/weeks", "series", "reviews", "records", "documents", "field",
             "field-inspections", "citizen", "packs", "bulletins", "outbox", "tiles/demo")
# The State's tank files, in the order they load (D-088).
STATE_SOURCES = ("hydraa_orr", "irrigation_inventory")


def _clear_generated() -> None:
    for folder in GENERATED:  # "archive/..." is the archive volume
        shutil.rmtree(store.local_path(folder), ignore_errors=True)


def _load_state_register(db) -> None:
    from app.sources import engine as sources
    from app.sources.connectors import CONNECTORS

    for name in STATE_SOURCES:
        drop = sources.transport_for(name, "file_drop")
        if not drop.waiting(CONNECTORS[name]):
            print(f"{name}: no files in the drop folder; no lakes loaded. Put them there and run, in order:")
            for n in STATE_SOURCES:
                print(f"  python -m app.sources run {n} --transport file_drop --apply")
            return
        report = sources.run(db, name, transport="file_drop", dry_run=False)
        print(f"{name}:", report["counts"])


def main() -> None:
    if os.environ.get("LP_ALLOW_RESET") != "true":
        raise SystemExit("Refusing to reset: set LP_ALLOW_RESET=true. This deletes every record in the database.")
    register = os.environ.get("LP_RESET_REGISTER", "state")
    if register not in ("state", "osm"):
        raise SystemExit("LP_RESET_REGISTER is state (the default) or osm (the browser tests' lakes)")

    engine.dispose()
    cfg = Config("alembic.ini")
    cfg.attributes["url"] = settings.database_url
    command.downgrade(cfg, "0001")  # keep PostGIS: the image's other extensions depend on it
    command.upgrade(cfg, "head")
    _clear_generated()

    with SessionLocal() as db:
        print("role accounts:", accounts.load(db))
        if register == "osm":
            print("OpenStreetMap lakes (browser tests):", real_assets.load(db, settings.data_dir / "assets.geojson"))
            print("Next: lp replay reports/screen/<date> restores those lakes' incidents without internet.")
        else:
            _load_state_register(db)
            print("Next: the weekly screen watches the lakes inside the ORR; the rest wait in the tank register.")
    with engine.connect() as conn:  # fresh planner statistics after a bulk load (the watch list took 4x longer without)
        conn.execute(text("ANALYZE"))
        conn.commit()


if __name__ == "__main__":
    main()
