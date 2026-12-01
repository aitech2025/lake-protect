"""Image series: an official asks for the latest and past months of satellite images of a place (D-074).

An officer working an incident asks for the newest clear images and those of the months before (3 by
default). The satellite worker (`lp review-reports`, the reviewer service) answers: one picture per
clear Sentinel-2 look, and, when the State's Bhoonidhi account is set up, the ISRO scenes over the
place in the same months, with the newest LISS-IV image when the officer asked for it.

- `image_series`: the request (who, when, which months, why) and what came back. A row is never
  deleted; once done or failed it does not change (the guard below).
- `frames`: [{date, source, sensor, scene_id, cloud_pct, clear_pct, resolution_m, bands, key}]: the
  PNG of each look is in the store under `key`.
- `isro_scenes`: the Bhoonidhi catalogue entries found: id, collection, date, online.

Revision ID: 0021
Revises: 0020
"""
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

UP = r"""
CREATE TABLE image_series (
    id            bigserial PRIMARY KEY,
    alert_id      bigint      NOT NULL REFERENCES alerts(id),
    asset_id      bigint      NOT NULL REFERENCES assets(id),
    requested_by  bigint      NOT NULL REFERENCES users(id),
    requested_at  timestamptz NOT NULL,
    months        smallint    NOT NULL CHECK (months BETWEEN 1 AND 12),
    start_date    date        NOT NULL,
    end_date      date        NOT NULL,
    with_isro     boolean     NOT NULL DEFAULT false,
    reason        text        NOT NULL CHECK (length(btrim(reason)) >= 3),
    status        text        NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'failed')),
    attempts      integer     NOT NULL DEFAULT 0,
    done_at       timestamptz,
    frames        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    isro_scenes   jsonb       NOT NULL DEFAULT '[]'::jsonb,
    detail        text,
    is_demo       boolean     NOT NULL DEFAULT false,
    CHECK (start_date <= end_date),
    CHECK ((status = 'pending') = (done_at IS NULL))
);
CREATE INDEX image_series_alert ON image_series (alert_id, id);
CREATE INDEX image_series_pending ON image_series (requested_at) WHERE status = 'pending';

CREATE FUNCTION lp_image_series_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'image_series rows are not deleted (D-074)';
    END IF;
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'A finished image series does not change (D-074)';
    END IF;
    IF NEW.alert_id <> OLD.alert_id OR NEW.asset_id <> OLD.asset_id OR NEW.requested_by <> OLD.requested_by
       OR NEW.requested_at <> OLD.requested_at OR NEW.months <> OLD.months OR NEW.reason <> OLD.reason
       OR NEW.start_date <> OLD.start_date OR NEW.end_date <> OLD.end_date OR NEW.with_isro <> OLD.with_isro THEN
        RAISE EXCEPTION 'The request of an image series does not change (D-074)';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER image_series_guard BEFORE UPDATE OR DELETE ON image_series
    FOR EACH ROW EXECUTE FUNCTION lp_image_series_guard();
"""

DOWN = """
DROP TRIGGER image_series_guard ON image_series;
DROP FUNCTION lp_image_series_guard();
DROP TABLE image_series;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
