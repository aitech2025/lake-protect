"""Risk assessments: the risk score of a citizen's incident (D-082).

Made as soon as the incident opens (before the satellite check is back), again when the check is back,
and when another citizen reports the same place. Each is a new row; a row never changes and is never
deleted. For officials only: no citizen endpoint reads this table.

Revision ID: 0022
Revises: 0021
"""
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

UP = r"""
CREATE TABLE risk_assessments (
    id            bigserial PRIMARY KEY,
    alert_id      bigint       NOT NULL REFERENCES alerts(id),
    at            timestamptz  NOT NULL,
    stage         text         NOT NULL CHECK (stage IN ('reported', 'satellite_checked', 'new_report')),
    score         numeric(5,1) NOT NULL CHECK (score BETWEEN 0 AND 100),
    band          text         NOT NULL CHECK (band IN ('high', 'medium', 'low')),
    confidence    text         NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    factors       jsonb        NOT NULL,
    rule_version  text         NOT NULL,
    is_demo       boolean      NOT NULL DEFAULT false
);
CREATE INDEX risk_assessments_alert ON risk_assessments (alert_id, id);

CREATE FUNCTION lp_risk_assessments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'risk_assessments rows are append-only (D-082)';
END $$;
CREATE TRIGGER risk_assessments_guard BEFORE UPDATE OR DELETE ON risk_assessments
    FOR EACH ROW EXECUTE FUNCTION lp_risk_assessments_guard();
"""

DOWN = """
DROP TRIGGER risk_assessments_guard ON risk_assessments;
DROP FUNCTION lp_risk_assessments_guard();
DROP TABLE risk_assessments;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
