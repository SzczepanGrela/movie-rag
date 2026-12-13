"""Persist the shared Ask AI budget and short-lived replay records."""

import sqlalchemy as sa
from alembic import op

revision = "142650c14f4e"
down_revision = "e741cfe3c326"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ask_ai_admissions",
        sa.Column("token_hash", sa.LargeBinary, primary_key=True),
        sa.Column("utc_day", sa.Date, nullable=False),
        sa.Column("active_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ask_ai_admissions_utc_day", "ask_ai_admissions", ["utc_day"])
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'movierag_runtime') THEN
            GRANT SELECT, INSERT, DELETE ON TABLE ask_ai_admissions TO movierag_runtime;
            GRANT UPDATE (active_until) ON TABLE ask_ai_admissions TO movierag_runtime;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("ask_ai_admissions")
