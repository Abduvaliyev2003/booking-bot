from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("ix_bookings_business_start", "business_id", "start_at"),
        Index("ix_bookings_business_created", "business_id", "created_at"),
        UniqueConstraint("business_id", "id", name="uq_bookings_business_id_id"),
        CheckConstraint("end_at > start_at", name="times_ordered"),
        CheckConstraint("status IN ('pending', 'confirmed', 'cancelled', 'done', 'no_show')", name="status_valid"),
        ForeignKeyConstraint(["business_id", "customer_id"], ["customers.business_id", "customers.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["business_id", "staff_id"], ["staff.business_id", "staff.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["business_id", "service_id"], ["services.business_id", "services.id"], ondelete="RESTRICT"),
        ExcludeConstraint(
            ("staff_id", "="),
            (text("tstzrange(start_at, end_at, '[)')"), "&&"),
            where=text("status IN ('pending', 'confirmed')"),
            name="ex_bookings_staff_time_active",
            using="gist",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    customer_id: Mapped[int]
    staff_id: Mapped[int]
    service_id: Mapped[int]
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    review_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
