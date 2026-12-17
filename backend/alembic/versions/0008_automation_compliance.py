"""automation: roster auto-generation + nozzle rotation settings, compliance alerts, job runs

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("roster_policies", sa.Column("nozzle_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("roster_policies", sa.Column("auto_generate", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("roster_policies", sa.Column("horizon_days", sa.Integer(), nullable=False, server_default="14"))
    op.add_column("nozzle_allotments", sa.Column("generated_by", sa.String(8), nullable=False, server_default="manual"))
    op.create_table(
        "compliance_alerts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(200), nullable=False, unique=True),
        sa.Column("kind", sa.String(32), nullable=False, index=True),
        sa.Column("severity", sa.String(8), nullable=False, server_default="medium"),
        sa.Column("station_id", sa.Uuid(), sa.ForeignKey("stations.id"), nullable=True, index=True),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(12), nullable=False, server_default="open", index=True),
        sa.Column("first_seen", sa.Date(), nullable=False),
        sa.Column("last_seen", sa.Date(), nullable=False),
        sa.Column("resolved_by", sa.String(64), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
    )
    op.create_table(
        "job_runs",
        sa.Column("name", sa.String(48), primary_key=True),
        sa.Column("last_run_on", sa.Date(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("detail", postgresql.JSONB(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_table("job_runs")
    op.drop_table("compliance_alerts")
    op.drop_column("nozzle_allotments", "generated_by")
    for c in ("horizon_days", "auto_generate", "nozzle_count"):
        op.drop_column("roster_policies", c)
