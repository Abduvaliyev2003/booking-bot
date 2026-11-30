"""Add monthly booking limit to subscription plans."""
from alembic import op
import sqlalchemy as sa

revision = "0004_monthly_booking_limit"
down_revision = "0003_admin_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plans", sa.Column("max_bookings", sa.Integer(), nullable=True))
    op.create_index("ix_bookings_business_created", "bookings", ["business_id", "created_at"])
    op.execute("UPDATE plans SET max_bookings = 50 WHERE name = 'Free'")


def downgrade() -> None:
    op.drop_index("ix_bookings_business_created", table_name="bookings")
    op.drop_column("plans", "max_bookings")
