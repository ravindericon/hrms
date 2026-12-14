"""leave types catalogue, reporting manager per staff, leave approval fields

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

DEFAULT_TYPES = [
    # code, name, annual quota (None = unlimited), requires_reason, description, order
    ("casual", "Casual Leave", 12, False, "Short personal leave", 1),
    ("sick", "Sick Leave", 10, True, "Illness or medical appointment", 2),
    ("earned", "Earned Leave", 15, False, "Planned / vacation leave", 3),
    ("unpaid", "Leave Without Pay", None, True, "When paid leave is used up", 4),
    ("outdoor_duty", "Outdoor Duty", None, True, "Official work away from the station (punches allowed)", 5),
]


def upgrade() -> None:
    t = op.create_table(
        "leave_types",
        sa.Column("code", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("annual_quota", sa.Float(), nullable=True),
        sa.Column("requires_reason", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("description", sa.String(length=256), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.bulk_insert(t, [dict(code=c, name=n, annual_quota=q, requires_reason=r, description=d, sort_order=o, active=True)
                       for c, n, q, r, d, o in DEFAULT_TYPES])
    op.add_column("staff", sa.Column("manager_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True))
    op.create_index("ix_staff_manager_user_id", "staff", ["manager_user_id"])
    op.add_column("leave_requests", sa.Column("days", sa.Float(), nullable=True))
    op.add_column("leave_requests", sa.Column("approver_user_id", sa.Uuid(), nullable=True))
    op.create_index("ix_leave_requests_approver_user_id", "leave_requests", ["approver_user_id"])
    op.add_column("leave_requests", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("leave_requests", sa.Column("decision_note", sa.String(length=256), nullable=True))
    op.add_column("leave_requests", sa.Column("applied_via", sa.String(length=12), nullable=False, server_default="dashboard"))
    op.execute("UPDATE leave_requests SET days = (end_date - start_date) + 1")


def downgrade() -> None:
    for c in ("applied_via", "decision_note", "decided_at", "approver_user_id", "days"):
        if c == "approver_user_id":
            op.drop_index("ix_leave_requests_approver_user_id", table_name="leave_requests")
        op.drop_column("leave_requests", c)
    op.drop_index("ix_staff_manager_user_id", table_name="staff")
    op.drop_column("staff", "manager_user_id")
    op.drop_table("leave_types")
