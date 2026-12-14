"""holiday calendar + attendance regularization requests

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "holidays",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=96), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="national"),
        sa.Column("region_id", sa.Uuid(), sa.ForeignKey("regions.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("date", "region_id", name="uq_holiday_date_region"),
    )
    op.create_index("ix_holidays_date", "holidays", ["date"])
    op.create_table(
        "regularization_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("station_id", sa.Uuid(), sa.ForeignKey("stations.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("in_time", sa.String(length=5), nullable=True),
        sa.Column("out_time", sa.String(length=5), nullable=True),
        sa.Column("reason", sa.String(length=256), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="pending"),
        sa.Column("approver_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.String(length=256), nullable=True),
        sa.Column("applied_via", sa.String(length=12), nullable=False, server_default="app"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_regularization_requests_staff_id", "regularization_requests", ["staff_id"])
    op.create_index("ix_regularization_requests_status", "regularization_requests", ["status"])
    op.create_index("ix_regularization_requests_approver_user_id", "regularization_requests", ["approver_user_id"])


def downgrade() -> None:
    op.drop_table("regularization_requests")
    op.drop_index("ix_holidays_date", table_name="holidays")
    op.drop_table("holidays")
