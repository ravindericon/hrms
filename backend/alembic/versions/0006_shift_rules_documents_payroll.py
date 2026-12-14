"""shift attendance rules + default shift per staff, employee documents with files, payroll

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # shifts: company-wide shifts + attendance rules
    op.alter_column("shifts", "station_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("shifts", sa.Column("grace_minutes", sa.Integer(), nullable=False, server_default="15"))
    op.add_column("shifts", sa.Column("full_day_minutes", sa.Integer(), nullable=False, server_default="540"))
    op.add_column("shifts", sa.Column("half_day_minutes", sa.Integer(), nullable=False, server_default="270"))
    op.add_column("shifts", sa.Column("weekly_offs", postgresql.JSONB(), nullable=False, server_default=sa.text("'[6]'::jsonb")))
    op.add_column("staff", sa.Column("shift_id", sa.Uuid(), sa.ForeignKey("shifts.id"), nullable=True))

    # documents
    for name, col in [("doc_number", sa.String(64)), ("file_path", sa.String(512)), ("file_name", sa.String(256)),
                      ("content_type", sa.String(64)), ("file_size", sa.Integer()), ("uploaded_by", sa.String(64)),
                      ("reject_reason", sa.String(256))]:
        op.add_column("staff_documents", sa.Column(name, col, nullable=True))
    op.add_column("staff_documents", sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("staff_documents", sa.Column("uploaded_via", sa.String(12), nullable=False, server_default="dashboard"))

    # payroll
    op.create_table(
        "salary_structures",
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), primary_key=True),
        sa.Column("monthly_gross", sa.Float(), nullable=False),
        sa.Column("basic_pct", sa.Float(), nullable=False, server_default="50"),
        sa.Column("hra_pct_of_basic", sa.Float(), nullable=False, server_default="50"),
        sa.Column("pf_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("professional_tax", sa.Float(), nullable=False, server_default="200"),
        sa.Column("bank_name", sa.String(96)), sa.Column("account_number", sa.String(32)), sa.Column("ifsc", sa.String(16)),
        sa.Column("account_holder", sa.String(128)),
        sa.Column("effective_from", sa.Date(), nullable=False, server_default=sa.func.current_date()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "payroll_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("period", sa.String(7), nullable=False, unique=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="generated"),
        sa.Column("credit_date", sa.Date(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("generated_by", sa.String(64), nullable=False, server_default="system"),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("totals", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_table(
        "payslips",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("payroll_runs.id"), nullable=False),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("days_in_month", sa.Integer(), nullable=False),
        sa.Column("paid_days", sa.Float(), nullable=False),
        sa.Column("lop_days", sa.Float(), nullable=False),
        sa.Column("attendance", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("earnings", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("deductions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("gross_earnings", sa.Float(), nullable=False),
        sa.Column("total_deductions", sa.Float(), nullable=False),
        sa.Column("net_pay", sa.Float(), nullable=False),
        sa.Column("bank", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(12), nullable=False, server_default="generated"),
        sa.Column("employee_verified_at", sa.DateTime(timezone=True)),
        sa.Column("query_text", sa.String(512)), sa.Column("query_reply", sa.String(512)),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("staff_id", "period", name="uq_payslip_staff_period"),
    )
    op.create_index("ix_payslips_run_id", "payslips", ["run_id"])
    op.create_index("ix_payslips_staff_id", "payslips", ["staff_id"])


def downgrade() -> None:
    op.drop_table("payslips")
    op.drop_table("payroll_runs")
    op.drop_table("salary_structures")
    for c in ("uploaded_via", "details", "reject_reason", "uploaded_by", "file_size", "content_type", "file_name",
              "file_path", "doc_number"):
        op.drop_column("staff_documents", c)
    op.drop_column("staff", "shift_id")
    for c in ("weekly_offs", "half_day_minutes", "full_day_minutes", "grace_minutes"):
        op.drop_column("shifts", c)
    op.alter_column("shifts", "station_id", existing_type=sa.Uuid(), nullable=False)
