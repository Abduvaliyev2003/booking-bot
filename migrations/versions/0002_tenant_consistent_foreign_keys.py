"""Enforce matching tenant IDs across bookings and related records."""
from alembic import op

revision = "0002_tenant_fks"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE customers ADD CONSTRAINT uq_customers_business_id_id UNIQUE (business_id, id)")
    op.execute("ALTER TABLE services ADD CONSTRAINT uq_services_business_id UNIQUE (business_id, id)")
    op.execute("ALTER TABLE staff ADD CONSTRAINT uq_staff_business_id UNIQUE (business_id, id)")
    op.execute("ALTER TABLE subscriptions ADD CONSTRAINT uq_subscriptions_business_id UNIQUE (business_id, id)")
    op.execute("ALTER TABLE payments ADD CONSTRAINT uq_payments_business_id UNIQUE (business_id, id)")

    op.execute("ALTER TABLE bookings DROP CONSTRAINT fk_bookings_customer_id_customers")
    op.execute("ALTER TABLE bookings DROP CONSTRAINT fk_bookings_staff_id_staff")
    op.execute("ALTER TABLE bookings DROP CONSTRAINT fk_bookings_service_id_services")
    op.execute("ALTER TABLE bookings ADD CONSTRAINT fk_bookings_business_id_customers FOREIGN KEY (business_id, customer_id) REFERENCES customers (business_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE bookings ADD CONSTRAINT fk_bookings_business_id_staff FOREIGN KEY (business_id, staff_id) REFERENCES staff (business_id, id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE bookings ADD CONSTRAINT fk_bookings_business_id_services FOREIGN KEY (business_id, service_id) REFERENCES services (business_id, id) ON DELETE RESTRICT")

    op.execute("ALTER TABLE working_hours DROP CONSTRAINT fk_working_hours_staff_id_staff")
    op.execute("ALTER TABLE working_hours ADD CONSTRAINT fk_working_hours_business_id_staff FOREIGN KEY (business_id, staff_id) REFERENCES staff (business_id, id) ON DELETE CASCADE")

    op.execute("ALTER TABLE payments DROP CONSTRAINT fk_payments_subscription_id_subscriptions")
    op.execute("ALTER TABLE payments ADD CONSTRAINT fk_payments_business_id_subscriptions FOREIGN KEY (business_id, subscription_id) REFERENCES subscriptions (business_id, id) ON DELETE CASCADE")


def downgrade() -> None:
    op.execute("ALTER TABLE payments DROP CONSTRAINT fk_payments_business_id_subscriptions")
    op.execute("ALTER TABLE payments ADD CONSTRAINT fk_payments_subscription_id_subscriptions FOREIGN KEY (subscription_id) REFERENCES subscriptions (id) ON DELETE SET NULL")
    op.execute("ALTER TABLE working_hours DROP CONSTRAINT fk_working_hours_business_id_staff")
    op.execute("ALTER TABLE working_hours ADD CONSTRAINT fk_working_hours_staff_id_staff FOREIGN KEY (staff_id) REFERENCES staff (id) ON DELETE CASCADE")

    op.execute("ALTER TABLE bookings DROP CONSTRAINT fk_bookings_business_id_customers")
    op.execute("ALTER TABLE bookings DROP CONSTRAINT fk_bookings_business_id_staff")
    op.execute("ALTER TABLE bookings DROP CONSTRAINT fk_bookings_business_id_services")
    op.execute("ALTER TABLE bookings ADD CONSTRAINT fk_bookings_customer_id_customers FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE bookings ADD CONSTRAINT fk_bookings_staff_id_staff FOREIGN KEY (staff_id) REFERENCES staff (id) ON DELETE RESTRICT")
    op.execute("ALTER TABLE bookings ADD CONSTRAINT fk_bookings_service_id_services FOREIGN KEY (service_id) REFERENCES services (id) ON DELETE RESTRICT")

    op.execute("ALTER TABLE payments DROP CONSTRAINT uq_payments_business_id")
    op.execute("ALTER TABLE subscriptions DROP CONSTRAINT uq_subscriptions_business_id")
    op.execute("ALTER TABLE staff DROP CONSTRAINT uq_staff_business_id")
    op.execute("ALTER TABLE services DROP CONSTRAINT uq_services_business_id")
    op.execute("ALTER TABLE customers DROP CONSTRAINT uq_customers_business_id_id")
