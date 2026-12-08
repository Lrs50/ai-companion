from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_companion_brain_tables"
down_revision: str | Sequence[str] | None = "0001_initial_core_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_threads",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column(
            "is_default_quick_chat",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_threads_user_updated", "chat_threads", ["user_id", "updated_at"])

    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.add_column(sa.Column("thread_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("attachments_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("tool_badges_json", sa.Text(), nullable=True))
        batch_op.create_index("ix_chat_messages_thread_id", ["thread_id"])
        batch_op.create_foreign_key(
            "fk_chat_messages_thread_id",
            "chat_threads",
            ["thread_id"],
            ["id"],
            ondelete="CASCADE",
        )

    op.create_table(
        "companion_actions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "thread_id",
            sa.String(length=36),
            sa.ForeignKey("chat_threads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            sa.String(length=36),
            sa.ForeignKey("chat_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action_type", sa.String(length=48), nullable=False),
        sa.Column("summary", sa.String(length=240), nullable=False),
        sa.Column(
            "is_destructive",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="applied"),
        sa.Column("params_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("undo_snapshot_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_companion_actions_user_thread",
        "companion_actions",
        ["user_id", "thread_id", "created_at"],
    )

    op.create_table(
        "card_triggers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "card_id",
            sa.String(length=36),
            sa.ForeignKey("dashboard_cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("item_ref", sa.String(length=120), nullable=True),
        sa.Column("trigger_kind", sa.String(length=32), nullable=False),
        sa.Column("schedule_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("importance", sa.String(length=16), nullable=False, server_default="low"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_fired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_card_triggers_user_card", "card_triggers", ["user_id", "card_id"])

    op.create_table(
        "user_preferences",
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "active_companion_id",
            sa.String(length=64),
            nullable=False,
            server_default="nebi",
        ),
        sa.Column("quiet_hours_start", sa.String(length=5), nullable=True, server_default="23:00"),
        sa.Column("quiet_hours_end", sa.String(length=5), nullable=True, server_default="07:00"),
        sa.Column("chat_model", sa.String(length=120), nullable=True),
        sa.Column("heartbeat_model", sa.String(length=120), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("user_preferences")
    op.drop_index("ix_card_triggers_user_card", table_name="card_triggers")
    op.drop_table("card_triggers")
    op.drop_index("ix_companion_actions_user_thread", table_name="companion_actions")
    op.drop_table("companion_actions")
    with op.batch_alter_table("chat_messages") as batch_op:
        batch_op.drop_constraint("fk_chat_messages_thread_id", type_="foreignkey")
        batch_op.drop_index("ix_chat_messages_thread_id")
        batch_op.drop_column("tool_badges_json")
        batch_op.drop_column("attachments_json")
        batch_op.drop_column("thread_id")
    op.drop_index("ix_chat_threads_user_updated", table_name="chat_threads")
    op.drop_table("chat_threads")
