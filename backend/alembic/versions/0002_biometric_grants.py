"""restrict biometric schema

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Biometric templates are reachable only by the owning (application/biometric-service) role.
    # In production run the app with a role that has been explicitly GRANTed USAGE on this schema and keep
    # reporting / BI / read-replica roles OUT of it.
    op.execute("REVOKE ALL ON SCHEMA biometric FROM PUBLIC")
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA biometric FROM PUBLIC")


def downgrade() -> None:
    pass
