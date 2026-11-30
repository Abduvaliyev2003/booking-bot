"""Add priced plans and transactional subscription payments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_billing_plans"
down_revision = "0005_reviews_broadcasts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plans", sa.Column("price", sa.BigInteger(), server_default="0", nullable=False))
    op.add_column("plans", sa.Column("stars_price", sa.BigInteger(), server_default="0", nullable=False))
    op.add_column("plans", sa.Column("max_broadcasts", sa.Integer(), nullable=True))
    op.add_column("plans", sa.Column("features", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False))
    op.create_check_constraint("price_nonnegative", "plans", "price >= 0")
    op.create_check_constraint("stars_price_nonnegative", "plans", "stars_price >= 0")
    op.execute("""
        INSERT INTO plans (name, price, stars_price, max_bookings, max_staff, max_broadcasts, features, is_active)
        VALUES
          ('Free', 0, 0, 50, 1, 1, '{"support":"community"}'::jsonb, TRUE),
          ('Standard', 9900000, 650, 500, 5, 5, jsonb_build_object('support', 'priority', 'analytics', true), TRUE),
          ('Pro', 19900000, 1300, 5000, 20, 20, jsonb_build_object('support', 'priority', 'analytics', true, 'custom_branding', true), TRUE)
        ON CONFLICT (name) DO UPDATE SET
          price = EXCLUDED.price,
          stars_price = EXCLUDED.stars_price,
          max_bookings = EXCLUDED.max_bookings,
          max_staff = EXCLUDED.max_staff,
          max_broadcasts = EXCLUDED.max_broadcasts,
          features = EXCLUDED.features,
          is_active = TRUE
    """)

    op.add_column("subscriptions", sa.Column("reminder_3d_sent", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("subscriptions", sa.Column("reminder_1d_sent", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("subscriptions", sa.Column("grace_notified_on", sa.Date(), nullable=True))
    op.create_check_constraint("status_valid", "subscriptions", "status IN ('active', 'expired', 'cancelled')")

    op.add_column("payments", sa.Column("plan_id", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE payments AS p
        SET plan_id = COALESCE(
            (SELECT s.plan_id FROM subscriptions AS s WHERE s.business_id = p.business_id AND s.id = p.subscription_id),
            (SELECT b.plan_id FROM businesses AS b WHERE b.id = p.business_id),
            (SELECT id FROM plans WHERE name = 'Free')
        )
    """)
    op.alter_column("payments", "plan_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key("fk_payments_plan_id_plans", "payments", "plans", ["plan_id"], ["id"], ondelete="RESTRICT")
    op.alter_column(
        "payments", "amount", existing_type=sa.Numeric(12, 2), type_=sa.BigInteger(),
        postgresql_using="round(amount * 100)::bigint", nullable=False,
    )
    op.execute("UPDATE payments SET provider = 'legacy' WHERE provider IS NULL")
    op.alter_column("payments", "provider", existing_type=sa.String(length=32), nullable=False, server_default="telegram")
    op.create_check_constraint("amount_nonnegative", "payments", "amount >= 0")
    op.create_check_constraint("status_valid", "payments", "status IN ('pending', 'paid', 'failed', 'refunded')")


def downgrade() -> None:
    op.drop_constraint("ck_payments_status_valid", "payments", type_="check")
    op.drop_constraint("ck_payments_amount_nonnegative", "payments", type_="check")
    op.alter_column("payments", "provider", existing_type=sa.String(length=32), nullable=True, server_default=None)
    op.alter_column(
        "payments", "amount", existing_type=sa.BigInteger(), type_=sa.Numeric(12, 2),
        postgresql_using="amount / 100.0",
    )
    op.drop_constraint("fk_payments_plan_id_plans", "payments", type_="foreignkey")
    op.drop_column("payments", "plan_id")
    op.drop_constraint("ck_subscriptions_status_valid", "subscriptions", type_="check")
    op.drop_column("subscriptions", "grace_notified_on")
    op.drop_column("subscriptions", "reminder_1d_sent")
    op.drop_column("subscriptions", "reminder_3d_sent")
    op.drop_constraint("ck_plans_price_nonnegative", "plans", type_="check")
    op.drop_constraint("ck_plans_stars_price_nonnegative", "plans", type_="check")
    op.drop_column("plans", "features")
    op.drop_column("plans", "max_broadcasts")
    op.drop_column("plans", "stars_price")
    op.drop_column("plans", "price")
