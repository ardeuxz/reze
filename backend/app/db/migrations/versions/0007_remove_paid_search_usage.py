"""remove metered web search usage storage (research now opens browser search)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("web_search_usage")


def downgrade() -> None:
    op.create_table(
        "web_search_usage",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("searches", sa.Integer(), nullable=False, server_default="0"),
    )
