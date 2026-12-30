"""Which language model wrote an assistant answer, and why the fixed text was shown instead."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assistant_transcripts", sa.Column("llm", sa.String(100), nullable=True))
    op.add_column("assistant_transcripts", sa.Column("fallback", sa.String(50), nullable=True))


def downgrade() -> None:
    op.drop_column("assistant_transcripts", "fallback")
    op.drop_column("assistant_transcripts", "llm")
