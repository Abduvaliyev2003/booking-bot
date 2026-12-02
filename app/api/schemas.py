from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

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
    role: Literal["customer", "admin", "owner"]


class UpdateMeRequest(BaseModel):
    language: str | None = Field(default=None, pattern="^(uz|ru)$")
    phone: str | None = Field(default=None, min_length=1, max_length=64)


class PageResponse(BaseModel):
    items: list[dict[str, object]]
    total: int


class AdminBookingStatusRequest(BaseModel):
    status: str = Field(pattern="^(done|no_show|cancelled)$")
    reason: str | None = Field(default=None, max_length=500)


class AdminServiceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    price: Decimal = Field(gt=0)
    duration_min: int = Field(gt=0)


class AdminServicePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    price: Decimal | None = Field(default=None, gt=0)
    duration_min: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class AdminStaffCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    service_ids: list[int] = Field(default_factory=list, max_length=100)


class AdminStaffPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None
    service_ids: list[int] | None = Field(default=None, max_length=100)


class WorkingHourInput(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time


class ScheduleReplaceRequest(BaseModel):
    hours: list[WorkingHourInput] = Field(max_length=70)


class DayOffCreate(BaseModel):
    date: date
    reason: str | None = Field(default=None, max_length=255)


class AdminPlanSummary(BaseModel):
    id: int | None
    name: str


class AdminBillingResponse(BaseModel):
    plan: AdminPlanSummary
    ends_at: datetime | None
    usage: dict[str, int]
    limits: dict[str, int | None]

