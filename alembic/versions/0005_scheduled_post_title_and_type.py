"""add title and post_type to scheduled_posts

Revision ID: 0005_post_title_type
Revises: 0004_social_campaign_tables
Create Date: 2026-03-04
"""

from alembic import op
import sqlalchemy as sa


revision = "0005_post_title_type"
down_revision = "0004_social_campaign_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scheduled_posts", sa.Column("title", sa.String(), nullable=True))
    op.add_column("scheduled_posts", sa.Column("post_type", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("scheduled_posts", "post_type")
    op.drop_column("scheduled_posts", "title")
