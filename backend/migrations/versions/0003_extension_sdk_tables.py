from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_extension_sdk_tables"
down_revision: str | Sequence[str] | None = "0002_companion_brain_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_extensions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("extension_id", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("secrets_encrypted", sa.Text(), nullable=True),
        sa.Column("oauth_encrypted", sa.Text(), nullable=True),
        sa.Column("oauth_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sync_status", sa.String(length=16), nullable=False, server_default="idle"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "extension_id", name="uq_user_extensions_user_ext"),
    )
    op.create_index("ix_user_extensions_enabled", "user_extensions", ["enabled", "extension_id"])

    op.create_table(
        "extension_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("extension_id", sa.String(length=64), nullable=False),
        sa.Column("record_type", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=160), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False, default="{}"),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "extension_id",
            "external_id",
            name="uq_extension_records_user_ext_external",
        ),
    )
    op.create_index(
        "ix_extension_records_lookup",
        "extension_records",
        ["user_id", "extension_id", "record_type", "occurred_at"],
    )

    op.create_table(
        "world_state_slices",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("extension_id", sa.String(length=64), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "extension_id", name="uq_world_state_slices_user_ext"),
    )
    op.create_index("ix_world_state_slices_user_id", "world_state_slices", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_world_state_slices_user_id", table_name="world_state_slices")
    op.drop_table("world_state_slices")

    op.drop_index("ix_extension_records_lookup", table_name="extension_records")
    op.drop_table("extension_records")

    op.drop_index("ix_user_extensions_enabled", table_name="user_extensions")
    op.drop_table("user_extensions")
