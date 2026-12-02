from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BusinessResponse(BaseModel):
    id: int
    name: str
    phone: str
    address: str | None
    timezone: str
    language_default: str


class ServiceResponse(BaseModel):
    id: int
    name: str
    price: Decimal
    duration_min: int


class StaffResponse(BaseModel):
    id: int
    name: str
    photo_url: str | None = None


class AvailableDatesResponse(BaseModel):
    dates: list[date]


class SlotResponse(BaseModel):
    start: datetime
    staff_id: int


class SlotsResponse(BaseModel):
    slots: list[SlotResponse]


class CreateBookingRequest(BaseModel):
    service_id: int = Field(gt=0)
    staff_id: int | None = Field(default=None, gt=0)
    start: datetime

    @field_validator("start")
    @classmethod
    def start_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("start must include a timezone offset")
        return value


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    service: str
    staff: str
    start: datetime
    end: datetime
    price: Decimal
    status: str


class MyBookingResponse(BookingResponse):
    can_cancel: bool


class CancelBookingResponse(BaseModel):
    id: int
    status: str


class MeResponse(BaseModel):
    id: int
    name: str
    phone: str | None
    language: str


class UpdateMeRequest(BaseModel):
    language: str | None = Field(default=None, pattern="^(uz|ru)$")
    phone: str | None = Field(default=None, min_length=1, max_length=64)

