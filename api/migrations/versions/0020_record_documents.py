"""Records: who added each one, its document, and removal instead of deletion (DECISIONS.md D-070).

Permits, authorised works and court cases (section 9.1) can now be added one at a time with their
document (a PDF or an image), as well as imported from CSV. The admin can delete one: it is marked
removed with who, when and why, stops counting in legal checks from then on, and stays in the
database, so incidents already decided with it can still be explained. Every addition, removal and
download is in the audit log.

- `added_by`, `added_at`: who entered the record (NULL for rows that predate this migration).
- `file_key`, `file_name`, `content_type`, `sha256`, `byte_size`: the document, if one is held.
- `removed_at`, `removed_by`, `removed_reason`: set together, once. The guard refuses a DELETE and
  any change to a removal once made.

Revision ID: 0020
Revises: 0019
"""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

TABLES = ("permits", "authorised_works", "court_cases")

COLUMNS = """
ALTER TABLE {t}
    ADD COLUMN added_by       bigint REFERENCES users(id),
    ADD COLUMN added_at       timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN file_key       text,
    ADD COLUMN file_name      text,
    ADD COLUMN content_type   text,
    ADD COLUMN sha256         text,
    ADD COLUMN byte_size      integer,
    ADD COLUMN removed_at     timestamptz,
    ADD COLUMN removed_by     bigint REFERENCES users(id),
    ADD COLUMN removed_reason text,
    ADD CONSTRAINT {t}_removal_whole CHECK (
        (removed_at IS NULL AND removed_by IS NULL AND removed_reason IS NULL)
        OR (removed_at IS NOT NULL AND removed_by IS NOT NULL AND length(btrim(removed_reason)) >= 5)),
    ADD CONSTRAINT {t}_file_whole CHECK ((file_key IS NULL) = (sha256 IS NULL));
CREATE TRIGGER {t}_removal_guard BEFORE UPDATE OR DELETE ON {t}
    FOR EACH ROW EXECUTE FUNCTION lp_record_removal_guard();
CREATE INDEX ix_{t}_live ON {t} (id) WHERE removed_at IS NULL;
"""

UP = r"""
CREATE FUNCTION lp_record_removal_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION '% rows are not deleted: mark them removed, with a reason (D-070)', TG_TABLE_NAME;
    END IF;
    IF OLD.removed_at IS NOT NULL AND (NEW.removed_at IS DISTINCT FROM OLD.removed_at
            OR NEW.removed_by IS DISTINCT FROM OLD.removed_by OR NEW.removed_reason IS DISTINCT FROM OLD.removed_reason) THEN
        RAISE EXCEPTION 'A removed % row stays removed (D-070)', TG_TABLE_NAME;
    END IF;
    IF NEW.file_key IS DISTINCT FROM OLD.file_key AND OLD.file_key IS NOT NULL THEN
        RAISE EXCEPTION 'The document of a % row is not replaced: add a new record (D-070)', TG_TABLE_NAME;
    END IF;
    RETURN NEW;
END $$;
""" + "".join(COLUMNS.format(t=t) for t in TABLES)

DOWN = "".join(
    f"""
DROP TRIGGER {t}_removal_guard ON {t};
DROP INDEX ix_{t}_live;
ALTER TABLE {t} DROP CONSTRAINT {t}_removal_whole, DROP CONSTRAINT {t}_file_whole,
    DROP COLUMN added_by, DROP COLUMN added_at, DROP COLUMN file_key, DROP COLUMN file_name, DROP COLUMN content_type,
    DROP COLUMN sha256, DROP COLUMN byte_size, DROP COLUMN removed_at, DROP COLUMN removed_by, DROP COLUMN removed_reason;
"""
    for t in TABLES
) + "DROP FUNCTION lp_record_removal_guard();\n"


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
