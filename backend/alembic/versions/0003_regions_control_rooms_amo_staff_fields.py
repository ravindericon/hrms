"""zones -> regions (data preserving), control rooms, per-station AMO, configurable staff fields

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

EMPTY_LIST = sa.text("'[]'::jsonb")
EMPTY_OBJ = sa.text("'{}'::jsonb")


def upgrade() -> None:
    # --- zones -> regions (keep rows, ids and foreign keys)
    op.rename_table("zones", "regions")
    op.drop_column("regions", "amo_user_id")
    op.alter_column("stations", "zone_id", new_column_name="region_id")
    op.execute("ALTER INDEX ix_stations_zone_id RENAME TO ix_stations_region_id")
    op.alter_column("users", "scope_zone_ids", new_column_name="scope_region_ids")

    # --- control rooms (Region -> Control Room -> Station)
    op.create_table(
        "control_rooms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("region_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["region_id"], ["regions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_control_rooms_region_id", "control_rooms", ["region_id"])
    op.add_column("stations", sa.Column("control_room_id", sa.Uuid(), nullable=True))
    op.add_column("stations", sa.Column("amo_user_id", sa.Uuid(), nullable=True))
    op.create_index("ix_stations_control_room_id", "stations", ["control_room_id"])
    op.create_index("ix_stations_amo_user_id", "stations", ["amo_user_id"])
    op.create_foreign_key("stations_control_room_id_fkey", "stations", "control_rooms", ["control_room_id"], ["id"])
    op.create_foreign_key("stations_amo_user_id_fkey", "stations", "users", ["amo_user_id"], ["id"])
    op.add_column("users", sa.Column("scope_control_room_ids", postgresql.JSONB(), nullable=False, server_default=EMPTY_LIST))

    # --- AMO users used to be scoped by region: map them onto the stations of their regions so nobody loses access
    op.execute("""
        UPDATE stations s SET amo_user_id = u.id
        FROM users u JOIN roles r ON r.name = u.role
        WHERE r.name = 'amo' AND u.scope_region_ids ? s.region_id::text AND s.amo_user_id IS NULL
    """)
    op.execute("UPDATE roles SET scope_level = 'amo' WHERE name = 'amo' AND scope_level = 'zone'")

    # --- configurable staff fields
    op.create_table(
        "staff_field_defs",
        sa.Column("key", sa.String(length=48), nullable=False),
        sa.Column("label", sa.String(length=96), nullable=False),
        sa.Column("field_type", sa.String(length=12), nullable=False, server_default="text"),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("options", postgresql.JSONB(), nullable=False, server_default=EMPTY_LIST),
        sa.Column("show_in_list", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("key"),
    )
    op.add_column("staff", sa.Column("custom_fields", postgresql.JSONB(), nullable=False, server_default=EMPTY_OBJ))

    # --- new capabilities for existing databases (role edits made by Super Admin are otherwise preserved)
    for role in ("central_admin", "admin", "super_admin"):
        op.execute(f"""
            UPDATE roles SET capabilities = capabilities || '["control_rooms.manage","staff_fields.manage"]'::jsonb
            WHERE name = '{role}' AND NOT capabilities @> '["staff_fields.manage"]'::jsonb
        """)
    op.execute("UPDATE roles SET capabilities = REPLACE(capabilities::text, 'zones.manage', 'regions.manage')::jsonb")


def downgrade() -> None:
    raise NotImplementedError("0003 is a one-way data migration")
