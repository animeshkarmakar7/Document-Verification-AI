from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m6n7o8p9q0r1"
down_revision: str | Sequence[str] | None = "l5m6n7o8p9q0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "outbox_events" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("outbox_events")}
    if "attempt_count" not in columns:
        op.add_column(
            "outbox_events",
            sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        )
    if "next_attempt_at" not in columns:
        op.add_column(
            "outbox_events",
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "last_attempt_at" not in columns:
        op.add_column(
            "outbox_events",
            sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        )
    indexes = {index["name"] for index in inspector.get_indexes("outbox_events")}
    if "ix_outbox_events_dispatch" not in indexes:
        op.create_index(
            "ix_outbox_events_dispatch",
            "outbox_events",
            ["status", "next_attempt_at", "created_at"],
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "outbox_events" not in inspector.get_table_names():
        return
    indexes = {index["name"] for index in inspector.get_indexes("outbox_events")}
    if "ix_outbox_events_dispatch" in indexes:
        op.drop_index("ix_outbox_events_dispatch", table_name="outbox_events")
    columns = {column["name"] for column in inspector.get_columns("outbox_events")}
    for name in ("last_attempt_at", "next_attempt_at", "attempt_count"):
        if name in columns:
            op.drop_column("outbox_events", name)
