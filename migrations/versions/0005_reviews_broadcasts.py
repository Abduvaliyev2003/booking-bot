"""Add customer reviews and persistent broadcast delivery state."""
from alembic import op
import sqlalchemy as sa

revision = "0005_reviews_broadcasts"
down_revision = "0004_monthly_booking_limit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("""
        UPDATE customers AS c
        SET created_at = COALESCE(
            (SELECT min(b.created_at) FROM bookings AS b WHERE b.business_id = c.business_id AND b.customer_id = c.id),
            (SELECT bs.created_at FROM businesses AS bs WHERE bs.id = c.business_id),
            now()
        )
    """)
    op.alter_column("customers", "created_at", existing_type=sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
    op.create_index("ix_customers_created_at", "customers", ["created_at"])
    op.create_unique_constraint("uq_bookings_business_id_id", "bookings", ["business_id", "id"])
    op.create_unique_constraint("uq_broadcasts_business_id_id", "broadcasts", ["business_id", "id"])
    op.add_column("bookings", sa.Column("review_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="rating_valid"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id", "booking_id"], ["bookings.business_id", "bookings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id", "customer_id"], ["customers.business_id", "customers.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("business_id", "booking_id", name="uq_reviews_business_booking"),
    )
    op.create_index("ix_reviews_business_created", "reviews", ["business_id", "created_at"])
    op.add_column("broadcasts", sa.Column("photo_file_id", sa.String(length=512), nullable=True))
    op.add_column("broadcasts", sa.Column("language", sa.String(length=2), server_default="uz", nullable=False))
    op.add_column("broadcasts", sa.Column("delivered_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("broadcasts", sa.Column("failed_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("broadcasts", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_broadcasts_business_created", "broadcasts", ["business_id", "created_at"])
    op.create_table(
        "broadcast_recipients",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), nullable=False),
        sa.Column("broadcast_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id", "broadcast_id"], ["broadcasts.business_id", "broadcasts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id", "customer_id"], ["customers.business_id", "customers.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("business_id", "broadcast_id", "customer_id", name="uq_broadcast_recipient"),
    )
    op.create_index("ix_broadcast_recipients_pending", "broadcast_recipients", ["business_id", "broadcast_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_broadcast_recipients_pending", table_name="broadcast_recipients")
    op.drop_table("broadcast_recipients")
    op.drop_index("ix_customers_created_at", table_name="customers")
    op.drop_index("ix_broadcasts_business_created", table_name="broadcasts")
    op.drop_column("broadcasts", "finished_at")
    op.drop_column("broadcasts", "failed_count")
    op.drop_column("broadcasts", "delivered_count")
    op.drop_column("broadcasts", "photo_file_id")
    op.drop_column("broadcasts", "language")
    op.drop_index("ix_reviews_business_created", table_name="reviews")
    op.drop_table("reviews")
    op.drop_column("bookings", "review_requested_at")
    op.drop_constraint("uq_broadcasts_business_id_id", "broadcasts", type_="unique")
    op.drop_constraint("uq_bookings_business_id_id", "bookings", type_="unique")
    op.drop_column("customers", "created_at")
