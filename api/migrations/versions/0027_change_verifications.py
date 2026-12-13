"""The verification of each change the weekly screen finds, and its 3D scene (D-092).

- `change_verifications`: append-only. The evidence that a change is a lasting change of the place, not
  its season, the lake's level or a harvest (pipeline `verify.py`): each line of evidence with its figures,
  and the verdict, `confirmed`, `supported`, `unconfirmed`, `explained` or `not_run`. The newest row of a
  change is in force. A change found by the screen is verified before an incident may open (stage
  `screen`); a later screen that sees it again verifies it again (stage `seen_again`); an incident opened
  before verification existed is verified by the satellite worker (stage `recheck`). The row names the
  incident when there is one, and the guard keeps it on that incident's own change.
- `scene3d`: the storage key of the change's 3D scene (ground, images and the changed pixels by month).

Revision ID: 0027
Revises: 0026
"""
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

UP = r"""
CREATE TABLE change_verifications (
    id            bigserial PRIMARY KEY,
    candidate_id  bigint      NOT NULL REFERENCES candidates(id),
    alert_id      bigint      REFERENCES alerts(id),
    stage         text        NOT NULL CHECK (stage IN ('screen', 'seen_again', 'recheck')),
    verdict       text        NOT NULL CHECK (verdict IN ('confirmed', 'supported', 'unconfirmed', 'explained', 'not_run')),
    reason        text        NOT NULL CHECK (length(reason) BETWEEN 1 AND 60),
    evidence      jsonb       NOT NULL,
    scene3d       text,
    rule_version  text        NOT NULL,
    seen_candidate_id bigint  REFERENCES candidates(id),
    at            timestamptz NOT NULL,
    is_demo       boolean     NOT NULL DEFAULT false
);
CREATE INDEX change_verifications_candidate ON change_verifications (candidate_id, id);
CREATE INDEX change_verifications_alert ON change_verifications (alert_id, id);

CREATE FUNCTION lp_change_verifications_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.alert_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM alerts a WHERE a.id = NEW.alert_id AND a.candidate_id = NEW.candidate_id) THEN
            RAISE EXCEPTION 'A verification belongs to its incident''s own change (D-092)';
        END IF;
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'change_verifications rows are append-only (D-092)';
END $$;
CREATE TRIGGER change_verifications_guard BEFORE INSERT OR UPDATE OR DELETE ON change_verifications
    FOR EACH ROW EXECUTE FUNCTION lp_change_verifications_guard();
"""

DOWN = r"""
DROP TRIGGER change_verifications_guard ON change_verifications;
DROP FUNCTION lp_change_verifications_guard();
DROP TABLE change_verifications;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
