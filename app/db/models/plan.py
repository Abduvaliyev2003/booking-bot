from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint("price >= 0", name="price_nonnegative"),
        CheckConstraint("stars_price >= 0", name="stars_price_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    # UZS tiyin for the local reference price, whole Telegram Stars for XTR invoices.
    price: Mapped[int] = mapped_column(BigInteger, default=0)
    stars_price: Mapped[int] = mapped_column(BigInteger, default=0)
    max_staff: Mapped[int] = mapped_column(Integer, default=1)
    max_bookings: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    max_broadcasts: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    businesses: Mapped[list["Business"]] = relationship(back_populates="plan")
