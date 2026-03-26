from alembic import op
import sqlalchemy as sa

revision = "0002_refresh_token_tracking"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("refresh_token_hash", sa.String(), nullable=True))
    op.add_column("users", sa.Column("refresh_token_issued_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "refresh_token_issued_at")
    op.drop_column("users", "refresh_token_hash")
