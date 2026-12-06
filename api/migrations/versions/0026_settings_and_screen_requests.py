"""The admin's detection settings, rule sets and ad hoc satellite pulls; the dates of a change's images (D-090, D-091).

- `candidates.before_chip_at`, `after_chip_at`: the dates of the two images of a change. Since detect-v3
  the "before" image is the place's 2015 (or early 2016) reference, not the last look before the change,
  so the image dates are kept apart from the change's dated bracket.
- `rule_sets`: a version of a rule set the admin keeps in the app (D-091): the risk score, the field
  report check, and the baseline (the reference image dates and the cut-off). The newest row of a kind is
  in force; with none, the rule file is. A row never changes and is never deleted, and each version
  string is used once per kind.
- `screen_requests`: a satellite pull the admin asks for now, outside the weekly schedule (D-091): every
  watched place, one district, or chosen places. The satellite worker takes it, runs it and says how it
  went. Only its status moves, forward: queued, running, then done or failed.
- `screen_runs.screen_request_id`: the pull a run answered. The weekly schedule and the week's digest
  follow the weekly runs only, so a pull of one district neither delays the next weekly screen nor sends
  the digest early.

Revision ID: 0026
Revises: 0025
"""
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

UP = r"""
ALTER TABLE candidates ADD COLUMN before_chip_at date, ADD COLUMN after_chip_at date;

CREATE TABLE rule_sets (
    id          bigserial PRIMARY KEY,
    kind        text        NOT NULL CHECK (kind IN ('risk', 'field_check', 'baseline')),
    version     text        NOT NULL CHECK (length(version) BETWEEN 1 AND 60),
    body        jsonb       NOT NULL,
    note        text        NOT NULL CHECK (length(note) BETWEEN 1 AND 1000),
    created_by  bigint      NOT NULL REFERENCES users(id),
    created_at  timestamptz NOT NULL,
    UNIQUE (kind, version)
);
CREATE INDEX rule_sets_kind ON rule_sets (kind, id);
CREATE TRIGGER rule_sets_append_only BEFORE UPDATE OR DELETE ON rule_sets
    FOR EACH ROW EXECUTE FUNCTION lp_reject_change();

CREATE TABLE screen_requests (
    id            bigserial PRIMARY KEY,
    scope         text        NOT NULL CHECK (scope IN ('all', 'district', 'assets')),
    district      text,
    asset_ids     bigint[]    NOT NULL DEFAULT '{}',
    note          text        NOT NULL CHECK (length(note) BETWEEN 1 AND 1000),
    requested_by  bigint      NOT NULL REFERENCES users(id),
    requested_at  timestamptz NOT NULL,
    status        text        NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    started_at    timestamptz,
    finished_at   timestamptz,
    outcome       jsonb       NOT NULL DEFAULT '{}'::jsonb,
    error         text,
    CHECK ((scope = 'district') = (district IS NOT NULL)),
    CHECK ((scope = 'assets') = (cardinality(asset_ids) > 0))
);
CREATE INDEX screen_requests_status ON screen_requests (status, id);

CREATE FUNCTION lp_screen_request_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'screen_requests rows are never deleted (D-091)';
    END IF;
    IF (NEW.id, NEW.scope, NEW.district, NEW.asset_ids, NEW.note, NEW.requested_by, NEW.requested_at)
       IS DISTINCT FROM (OLD.id, OLD.scope, OLD.district, OLD.asset_ids, OLD.note, OLD.requested_by, OLD.requested_at) THEN
        RAISE EXCEPTION 'Only the status of a satellite pull changes (D-091)';
    END IF;
    IF NOT ((OLD.status = 'queued' AND NEW.status IN ('running', 'failed'))
            OR (OLD.status = 'running' AND NEW.status IN ('running', 'done', 'failed'))) THEN
        RAISE EXCEPTION 'A satellite pull moves from queued to running to done or failed, never back (D-091)';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER screen_requests_guard BEFORE UPDATE OR DELETE ON screen_requests
    FOR EACH ROW EXECUTE FUNCTION lp_screen_request_guard();

ALTER TABLE screen_runs ADD COLUMN screen_request_id bigint REFERENCES screen_requests(id);
"""

DOWN = """
ALTER TABLE screen_runs DROP COLUMN IF EXISTS screen_request_id;
DROP TRIGGER screen_requests_guard ON screen_requests;
DROP FUNCTION lp_screen_request_guard();
DROP TABLE screen_requests;
DROP TRIGGER rule_sets_append_only ON rule_sets;
DROP TABLE rule_sets;
ALTER TABLE candidates DROP COLUMN after_chip_at, DROP COLUMN before_chip_at;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
