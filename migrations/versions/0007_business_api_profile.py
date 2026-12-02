"""Add public Mini App business profile fields."""
from alembic import op
import sqlalchemy as sa

revision = "0007_business_api_profile"
down_revision = "0006_billing_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("address", sa.String(length=500), nullable=True))
    op.add_column("businesses", sa.Column("language_default", sa.String(length=2), server_default="uz", nullable=False))


def downgrade() -> None:
    op.drop_column("businesses", "language_default")
    op.drop_column("businesses", "address")
