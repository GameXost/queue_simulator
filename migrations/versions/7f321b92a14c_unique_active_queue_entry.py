"""Allow one active queue entry per student and session."""

from alembic import op
import sqlalchemy as sa


revision = "7f321b92a14c"
down_revision = "1bcfd814e8bc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_queue_entries_active_student",
        "queue_entries",
        ["session_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('waiting', 'checking')"),
    )


def downgrade() -> None:
    op.drop_index("uq_queue_entries_active_student", table_name="queue_entries")
