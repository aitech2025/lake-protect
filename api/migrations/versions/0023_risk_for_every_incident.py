"""Risk scores for every incident (D-083): the stages of an incident the weekly screen found, and a
rescore under new rules.

- detected: the weekly screen made the incident;
- seen_again: a later weekly screen still sees the change;
- rescored: scored again under the rules in force (after a rule change, or for an incident made before
  scoring began).

Revision ID: 0023
Revises: 0022
"""
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

STAGES = "('reported', 'satellite_checked', 'new_report', 'detected', 'seen_again', 'rescored')"
OLD = "('reported', 'satellite_checked', 'new_report')"


def upgrade() -> None:
    op.execute("ALTER TABLE risk_assessments DROP CONSTRAINT risk_assessments_stage_check")
    op.execute(f"ALTER TABLE risk_assessments ADD CONSTRAINT risk_assessments_stage_check CHECK (stage IN {STAGES})")


def downgrade() -> None:
    op.execute("ALTER TABLE risk_assessments DROP CONSTRAINT risk_assessments_stage_check")
    op.execute(f"ALTER TABLE risk_assessments ADD CONSTRAINT risk_assessments_stage_check CHECK (stage IN {OLD}) NOT VALID")
