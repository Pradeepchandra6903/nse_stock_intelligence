"""Initial schema

Revision ID: 001
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "scans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("universes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("strategies", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("regime", sa.String(32)),
        sa.Column("universe_size", sa.Integer()),
        sa.Column("scored_count", sa.Integer()),
        sa.Column("excluded_count", sa.Integer()),
        sa.Column("status", sa.String(32)),
    )
    op.create_table(
        "scan_results",
        sa.Column("scan_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("symbol", sa.String(32), primary_key=True),
        sa.Column("rank", sa.Integer()),
        sa.Column("composite_score", sa.Numeric(8, 2)),
        sa.Column("fund_score", sa.Numeric(8, 2)),
        sa.Column("tech_score", sa.Numeric(8, 2)),
        sa.Column("sent_score", sa.Numeric(8, 2)),
        sa.Column("payload", postgresql.JSONB()),
    )
    op.create_table(
        "symbol_cache_meta",
        sa.Column("symbol", sa.String(32), primary_key=True),
        sa.Column("dataset", sa.String(32), primary_key=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True)),
        sa.Column("ttl_expires_at", sa.DateTime(timezone=True)),
        sa.Column("path", sa.Text()),
    )
    op.create_table(
        "fundamentals_history",
        sa.Column("symbol", sa.String(32), primary_key=True),
        sa.Column("period_end", sa.DateTime(), primary_key=True),
        sa.Column("revenue", sa.Numeric(18, 2)),
        sa.Column("pat", sa.Numeric(18, 2)),
        sa.Column("ocf", sa.Numeric(18, 2)),
        sa.Column("source", sa.String(32)),
    )


def downgrade() -> None:
    op.drop_table("fundamentals_history")
    op.drop_table("symbol_cache_meta")
    op.drop_table("scan_results")
    op.drop_table("scans")
