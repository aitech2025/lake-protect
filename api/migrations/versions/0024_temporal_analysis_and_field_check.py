"""Temporal analysis of an image series, and the check of a field report (D-087).

- `image_series.analysis`: what each clear look shows inside the incident's outline and around it, with
  a summary, sent by the satellite worker while the series is pending. A finished series still does not
  change (the 0021 guard).
- `asset_inspections.gps_accuracy_m`: the accuracy the phone gave with the visit's GPS position.
- `field_report_assessments`: the check of a field report against its incident, each time it is made.
  A row never changes and is never deleted. For the officials who act on the report and the admin; the
  field officer does not see it, and no citizen endpoint reads it.

Revision ID: 0024
Revises: 0023
"""
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

UP = r"""
ALTER TABLE image_series ADD COLUMN analysis jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE asset_inspections ADD COLUMN gps_accuracy_m numeric(8,2)
    CHECK (gps_accuracy_m IS NULL OR gps_accuracy_m >= 0);

CREATE TABLE field_report_assessments (
    id               bigserial PRIMARY KEY,
    field_report_id  bigint       NOT NULL REFERENCES field_reports(id),
    alert_id         bigint       NOT NULL REFERENCES alerts(id),
    at               timestamptz  NOT NULL,
    stage            text         NOT NULL CHECK (stage IN ('submitted', 'rescored')),
    score            numeric(5,1) NOT NULL CHECK (score BETWEEN 0 AND 100),
    band             text         NOT NULL CHECK (band IN ('high', 'medium', 'low')),
    factors          jsonb        NOT NULL,
    attention        jsonb        NOT NULL DEFAULT '[]'::jsonb,
    inputs           jsonb        NOT NULL,
    rule_version     text         NOT NULL,
    is_demo          boolean      NOT NULL DEFAULT false
);
CREATE INDEX field_report_assessments_report ON field_report_assessments (field_report_id, id);
CREATE INDEX field_report_assessments_alert ON field_report_assessments (alert_id, id);

CREATE FUNCTION lp_field_report_assessments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.alert_id IS DISTINCT FROM (SELECT alert_id FROM field_reports WHERE id = NEW.field_report_id) THEN
            RAISE EXCEPTION 'A field report check belongs to the field report''s own incident (D-087)';
        END IF;
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'field_report_assessments rows are append-only (D-087)';
END $$;
CREATE TRIGGER field_report_assessments_guard BEFORE INSERT OR UPDATE OR DELETE ON field_report_assessments
    FOR EACH ROW EXECUTE FUNCTION lp_field_report_assessments_guard();
"""

DOWN = """
DROP TRIGGER field_report_assessments_guard ON field_report_assessments;
DROP FUNCTION lp_field_report_assessments_guard();
DROP TABLE field_report_assessments;
ALTER TABLE asset_inspections DROP COLUMN gps_accuracy_m;
ALTER TABLE image_series DROP COLUMN analysis;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
