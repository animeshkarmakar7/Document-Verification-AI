from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l5m6n7o8p9q0"
down_revision: str | Sequence[str] | None = "k4l5m6n7o8p9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "page_shard_status" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("page_shard_status")}
    if "dispatched_at" not in columns:
        op.add_column(
            "page_shard_status",
            sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "page_shard_status" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("page_shard_status")}
    if "dispatched_at" in columns:
        op.drop_column("page_shard_status", "dispatched_at")
