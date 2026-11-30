"""Admin catalog support: day-off reasons and Free plan seed."""
from alembic import op

revision = "0003_admin_catalog"
down_revision = "0002_tenant_fks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE days_off ADD COLUMN reason VARCHAR(255)")
    op.execute("INSERT INTO plans (name, max_staff, is_active) VALUES ('Free', 1, TRUE) ON CONFLICT (name) DO NOTHING")


def downgrade() -> None:
    op.execute("ALTER TABLE days_off DROP COLUMN reason")
    # The Free plan is retained because businesses may now reference it.
