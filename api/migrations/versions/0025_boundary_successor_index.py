"""An index on boundaries.supersedes_id (D-088).

The view `boundary_versions` finds each version's successor by `supersedes_id`. Without an index every
lookup reads the whole table: with the State's tank files loaded (about 38,000 tanks, 114,000 boundary
rows) the Locations list took minutes. With it, about a second.

Revision ID: 0025
Revises: 0024
"""
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS boundaries_supersedes ON boundaries (supersedes_id) WHERE supersedes_id IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS boundaries_supersedes")
