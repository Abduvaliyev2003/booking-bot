"""Initial tenant, booking, subscription and billing schema."""
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS btree_gist')
    op.execute('CREATE TABLE plans (\n    id SERIAL NOT NULL, \n    name VARCHAR(100) NOT NULL, \n    max_staff INTEGER NOT NULL, \n    is_active BOOLEAN NOT NULL, \n    CONSTRAINT pk_plans PRIMARY KEY (id), \n    CONSTRAINT uq_plans_name UNIQUE (name)\n)')
    op.execute("CREATE TABLE businesses (\n    id SERIAL NOT NULL, \n    name VARCHAR(200) NOT NULL, \n    owner_tg_id BIGINT NOT NULL, \n    phone VARCHAR(32) NOT NULL, \n    slug VARCHAR(80) NOT NULL, \n    timezone VARCHAR(64) NOT NULL, \n    plan_id INTEGER, \n    status VARCHAR(16) NOT NULL, \n    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n    CONSTRAINT pk_businesses PRIMARY KEY (id), \n    CONSTRAINT ck_businesses_status_valid CHECK (status IN ('active', 'blocked')), \n    CONSTRAINT fk_businesses_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id) ON DELETE SET NULL\n)")
    op.execute('CREATE INDEX ix_businesses_owner_tg_id ON businesses (owner_tg_id)')
    op.execute('CREATE UNIQUE INDEX ix_businesses_slug ON businesses (slug)')
    op.execute('CREATE TABLE broadcasts (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    message TEXT NOT NULL, \n    status VARCHAR(16) NOT NULL, \n    scheduled_at TIMESTAMP WITH TIME ZONE, \n    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n    CONSTRAINT pk_broadcasts PRIMARY KEY (id), \n    CONSTRAINT fk_broadcasts_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_broadcasts_business_id ON broadcasts (business_id)')
    op.execute('CREATE TABLE business_users (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    tg_id BIGINT NOT NULL, \n    role VARCHAR(16) NOT NULL, \n    CONSTRAINT pk_business_users PRIMARY KEY (id), \n    CONSTRAINT uq_business_users_business_id UNIQUE (business_id, tg_id), \n    CONSTRAINT fk_business_users_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_business_users_business_id ON business_users (business_id)')
    op.execute('CREATE TABLE customers (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    tg_id BIGINT NOT NULL, \n    name VARCHAR(200) NOT NULL, \n    phone VARCHAR(32) NOT NULL, \n    language VARCHAR(2) NOT NULL, \n    is_active BOOLEAN NOT NULL, \n    CONSTRAINT pk_customers PRIMARY KEY (id), \n    CONSTRAINT uq_customers_business_id UNIQUE (business_id, tg_id), \n    CONSTRAINT fk_customers_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_customers_business_id ON customers (business_id)')
    op.execute('CREATE TABLE services (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    name VARCHAR(200) NOT NULL, \n    price NUMERIC(12, 2) NOT NULL, \n    duration_min INTEGER NOT NULL, \n    is_active BOOLEAN NOT NULL, \n    CONSTRAINT pk_services PRIMARY KEY (id), \n    CONSTRAINT ck_services_duration_positive CHECK (duration_min > 0), \n    CONSTRAINT ck_services_price_nonnegative CHECK (price >= 0), \n    CONSTRAINT fk_services_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_services_business_id ON services (business_id)')
    op.execute('CREATE TABLE staff (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    name VARCHAR(200) NOT NULL, \n    is_active BOOLEAN NOT NULL, \n    CONSTRAINT pk_staff PRIMARY KEY (id), \n    CONSTRAINT fk_staff_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_staff_business_id ON staff (business_id)')
    op.execute('CREATE TABLE subscriptions (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    plan_id INTEGER NOT NULL, \n    starts_at TIMESTAMP WITH TIME ZONE NOT NULL, \n    ends_at TIMESTAMP WITH TIME ZONE, \n    status VARCHAR(16) NOT NULL, \n    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n    CONSTRAINT pk_subscriptions PRIMARY KEY (id), \n    CONSTRAINT fk_subscriptions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, \n    CONSTRAINT fk_subscriptions_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id) ON DELETE RESTRICT\n)')
    op.execute('CREATE INDEX ix_subscriptions_business_id ON subscriptions (business_id)')
    op.execute("CREATE TABLE bookings (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    customer_id INTEGER NOT NULL, \n    staff_id INTEGER NOT NULL, \n    service_id INTEGER NOT NULL, \n    start_at TIMESTAMP WITH TIME ZONE NOT NULL, \n    end_at TIMESTAMP WITH TIME ZONE NOT NULL, \n    price NUMERIC(12, 2) NOT NULL, \n    status VARCHAR(16) NOT NULL, \n    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n    CONSTRAINT pk_bookings PRIMARY KEY (id), \n    CONSTRAINT ck_bookings_times_ordered CHECK (end_at > start_at), \n    CONSTRAINT ck_bookings_status_valid CHECK (status IN ('pending', 'confirmed', 'cancelled', 'done', 'no_show')), \n    CONSTRAINT ex_bookings_staff_time_active EXCLUDE USING gist (staff_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) WHERE (status IN ('pending', 'confirmed')), \n    CONSTRAINT fk_bookings_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, \n    CONSTRAINT fk_bookings_customer_id_customers FOREIGN KEY(customer_id) REFERENCES customers (id) ON DELETE RESTRICT, \n    CONSTRAINT fk_bookings_staff_id_staff FOREIGN KEY(staff_id) REFERENCES staff (id) ON DELETE RESTRICT, \n    CONSTRAINT fk_bookings_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE RESTRICT\n)")
    op.execute('CREATE INDEX ix_bookings_business_start ON bookings (business_id, start_at)')
    op.execute('CREATE TABLE days_off (\n    id SERIAL NOT NULL, \n    staff_id INTEGER NOT NULL, \n    day DATE NOT NULL, \n    CONSTRAINT pk_days_off PRIMARY KEY (id), \n    CONSTRAINT uq_days_off_staff_id UNIQUE (staff_id, day), \n    CONSTRAINT fk_days_off_staff_id_staff FOREIGN KEY(staff_id) REFERENCES staff (id) ON DELETE CASCADE\n)')
    op.execute('CREATE TABLE payments (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    subscription_id INTEGER, \n    amount NUMERIC(12, 2) NOT NULL, \n    currency VARCHAR(3) NOT NULL, \n    status VARCHAR(16) NOT NULL, \n    provider VARCHAR(32), \n    provider_payment_id VARCHAR(128), \n    paid_at TIMESTAMP WITH TIME ZONE, \n    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n    CONSTRAINT pk_payments PRIMARY KEY (id), \n    CONSTRAINT fk_payments_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, \n    CONSTRAINT fk_payments_subscription_id_subscriptions FOREIGN KEY(subscription_id) REFERENCES subscriptions (id) ON DELETE SET NULL, \n    CONSTRAINT uq_payments_provider_payment_id UNIQUE (provider_payment_id)\n)')
    op.execute('CREATE INDEX ix_payments_business_id ON payments (business_id)')
    op.execute('CREATE TABLE staff_services (\n    id SERIAL NOT NULL, \n    staff_id INTEGER NOT NULL, \n    service_id INTEGER NOT NULL, \n    CONSTRAINT pk_staff_services PRIMARY KEY (id), \n    CONSTRAINT uq_staff_services_staff_id UNIQUE (staff_id, service_id), \n    CONSTRAINT fk_staff_services_staff_id_staff FOREIGN KEY(staff_id) REFERENCES staff (id) ON DELETE CASCADE, \n    CONSTRAINT fk_staff_services_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE\n)')
    op.execute('CREATE TABLE working_hours (\n    id SERIAL NOT NULL, \n    business_id INTEGER NOT NULL, \n    staff_id INTEGER NOT NULL, \n    weekday SMALLINT NOT NULL, \n    start_time TIME WITHOUT TIME ZONE NOT NULL, \n    end_time TIME WITHOUT TIME ZONE NOT NULL, \n    CONSTRAINT pk_working_hours PRIMARY KEY (id), \n    CONSTRAINT uq_working_hours_staff_id UNIQUE (staff_id, weekday), \n    CONSTRAINT ck_working_hours_weekday_valid CHECK (weekday BETWEEN 0 AND 6), \n    CONSTRAINT ck_working_hours_hours_ordered CHECK (end_time > start_time), \n    CONSTRAINT fk_working_hours_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, \n    CONSTRAINT fk_working_hours_staff_id_staff FOREIGN KEY(staff_id) REFERENCES staff (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_working_hours_business_id ON working_hours (business_id)')
    op.execute("CREATE TABLE reminders (\n    id SERIAL NOT NULL, \n    booking_id INTEGER NOT NULL, \n    send_at TIMESTAMP WITH TIME ZONE NOT NULL, \n    type VARCHAR(3) NOT NULL, \n    sent BOOLEAN NOT NULL, \n    CONSTRAINT pk_reminders PRIMARY KEY (id), \n    CONSTRAINT ck_reminders_type_valid CHECK (type IN ('24h', '1h')), \n    CONSTRAINT fk_reminders_booking_id_bookings FOREIGN KEY(booking_id) REFERENCES bookings (id) ON DELETE CASCADE\n)")
    op.execute('CREATE INDEX ix_reminders_booking_id ON reminders (booking_id)')


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reminders")
    op.execute("DROP TABLE IF EXISTS broadcasts")
    op.execute("DROP TABLE IF EXISTS payments")
    op.execute("DROP TABLE IF EXISTS staff_services")
    op.execute("DROP TABLE IF EXISTS days_off")
    op.execute("DROP TABLE IF EXISTS bookings")
    op.execute("DROP TABLE IF EXISTS working_hours")
    op.execute("DROP TABLE IF EXISTS subscriptions")
    op.execute("DROP TABLE IF EXISTS business_users")
    op.execute("DROP TABLE IF EXISTS customers")
    op.execute("DROP TABLE IF EXISTS services")
    op.execute("DROP TABLE IF EXISTS staff")
    op.execute("DROP TABLE IF EXISTS businesses")
    op.execute("DROP TABLE IF EXISTS plans")
