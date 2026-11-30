from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Business, Customer, DayOff, Plan, Reminder, Service, Staff, StaffService, WorkingHours


class BookingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def business_by_slug(self, slug: str) -> Business | None:
        return await self.session.scalar(select(Business).where(Business.slug == slug, Business.status == "active"))

    async def slug_exists(self, slug: str) -> bool:
        return await self.session.scalar(select(Business.id).where(Business.slug == slug)) is not None

    async def business_by_id(self, business_id: int) -> Business | None:
        return await self.session.scalar(select(Business).where(Business.id == business_id, Business.status == "active"))

    async def get_customer(self, business_id: int, tg_id: int) -> Customer | None:
        return await self.session.scalar(select(Customer).where(Customer.business_id == business_id, Customer.tg_id == tg_id))

    async def save_customer(self, business_id: int, tg_id: int, name: str, phone: str, language: str) -> Customer:
        customer = await self.get_customer(business_id, tg_id)
        if customer is None:
            customer = Customer(business_id=business_id, tg_id=tg_id, name=name, phone=phone, language=language)
            self.session.add(customer)
        else:
            customer.name, customer.phone, customer.language, customer.is_active = name, phone, language, True
        await self.session.flush()
        return customer

    async def list_services(self, business_id: int) -> list[Service]:
        return list((await self.session.scalars(select(Service).where(Service.business_id == business_id, Service.is_active.is_(True)).order_by(Service.id))).all())

    async def list_staff(self, business_id: int, service_id: int) -> list[Staff]:
        query = select(Staff).join(StaffService, StaffService.staff_id == Staff.id).join(Service, Service.id == StaffService.service_id).where(
            Staff.business_id == business_id, Service.business_id == business_id, Staff.is_active.is_(True), StaffService.service_id == service_id
        ).order_by(Staff.id)
        return list((await self.session.scalars(query)).all())

    async def service(self, business_id: int, service_id: int) -> Service | None:
        return await self.session.scalar(select(Service).where(Service.business_id == business_id, Service.id == service_id, Service.is_active.is_(True)))

    async def staff(self, business_id: int, staff_id: int, service_id: int | None = None) -> Staff | None:
        q = select(Staff).where(Staff.business_id == business_id, Staff.id == staff_id, Staff.is_active.is_(True))
        if service_id is not None:
            q = q.join(StaffService, StaffService.staff_id == Staff.id).join(Service, Service.id == StaffService.service_id).where(
                Service.business_id == business_id, StaffService.service_id == service_id
            )
        return await self.session.scalar(q)

    async def availability_data(self, business_id: int, staff_id: int, day: date) -> tuple[list[WorkingHours], list[Booking], bool]:
        business = await self.business_by_id(business_id)
        if business is None:
            return [], [], True
        zone = ZoneInfo(business.timezone)
        day_start = datetime.combine(day, time.min, zone).astimezone(timezone.utc)
        day_end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
        hours = list((await self.session.scalars(select(WorkingHours).where(
            WorkingHours.business_id == business_id, WorkingHours.staff_id == staff_id, WorkingHours.weekday == day.weekday()
        ))).all())
        bookings = list((await self.session.scalars(select(Booking).where(
            Booking.business_id == business_id, Booking.staff_id == staff_id,
            Booking.status.in_(["pending", "confirmed"]), Booking.start_at < day_end, Booking.end_at > day_start
        ))).all())
        day_off = await self.session.scalar(select(DayOff.id).join(Staff, Staff.id == DayOff.staff_id).where(
            Staff.business_id == business_id, DayOff.staff_id == staff_id, DayOff.day == day))
        return hours, bookings, day_off is not None

    async def lock_staff_day(self, business_id: int, staff_id: int, day: date) -> None:
        """Serialize booking attempts for one tenant/staff/local day."""
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"booking:{business_id}:{staff_id}:{day.isoformat()}"},
        )

    async def lock_business_month(self, business_id: int, month_key: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"booking-quota:{business_id}:{month_key}"},
        )

    async def plan_for_business(self, business_id: int) -> Plan | None:
        query = select(Plan).join(Business, Business.plan_id == Plan.id).where(Business.id == business_id)
        return await self.session.scalar(query)

    async def customer_by_id(self, business_id: int, customer_id: int) -> Customer | None:
        return await self.session.scalar(select(Customer).where(
            Customer.business_id == business_id, Customer.id == customer_id, Customer.is_active.is_(True),
        ))

    async def monthly_booking_count(self, business_id: int, start_utc: datetime, end_utc: datetime) -> int:
        count = await self.session.scalar(select(func.count(Booking.id)).where(
            Booking.business_id == business_id, Booking.created_at >= start_utc,
            Booking.created_at < end_utc, Booking.status != "cancelled",
        ))
        return int(count or 0)

    async def create_booking(self, *, business_id: int, customer_id: int, staff_id: int, service: Service, start_at: datetime) -> Booking:
        customer = await self.session.scalar(select(Customer.id).where(Customer.business_id == business_id, Customer.id == customer_id, Customer.is_active.is_(True)))
        staff = await self.session.scalar(select(Staff.id).where(Staff.business_id == business_id, Staff.id == staff_id, Staff.is_active.is_(True)))
        owned_service = await self.service(business_id, service.id)
        if customer is None or staff is None or owned_service is None:
            raise ValueError("invalid_selection")
        booking = Booking(business_id=business_id, customer_id=customer_id, staff_id=staff_id, service_id=service.id,
                          start_at=start_at, end_at=start_at + timedelta(minutes=service.duration_min), price=Decimal(service.price), status="confirmed")
        try:
            async with self.session.begin_nested():
                self.session.add(booking)
                await self.session.flush()
        except IntegrityError as exc:
            original = exc.orig
            constraint = getattr(original, "constraint_name", None) or getattr(
                getattr(original, "diag", None), "constraint_name", None,
            )
            sqlstate = getattr(original, "sqlstate", None)
            if constraint == "ex_bookings_staff_time_active" or sqlstate == "23P01":
                raise ValueError("slot_taken") from exc
            raise
        return booking

    async def add_reminders(self, business_id: int, booking: Booking) -> None:
        owned_booking_id = await self.session.scalar(select(Booking.id).where(
            Booking.business_id == business_id, Booking.id == booking.id,
        ))
        if owned_booking_id is None:
            raise ValueError("invalid_booking")
        now = datetime.now(timezone.utc)
        for reminder_type, delta in (("24h", timedelta(hours=24)), ("1h", timedelta(hours=1))):
            send_at = booking.start_at - delta
            if send_at > now:
                self.session.add(Reminder(booking_id=booking.id, send_at=send_at, type=reminder_type, sent=False))

    async def customer_bookings(self, business_id: int, customer_id: int) -> list[Booking]:
        return list((await self.session.scalars(select(Booking).where(Booking.business_id == business_id, Booking.customer_id == customer_id,
            Booking.status.in_(["pending", "confirmed"]), Booking.start_at >= datetime.now(timezone.utc)).order_by(Booking.start_at))).all())

    async def customer_booking_details(self, business_id: int, customer_id: int) -> list[tuple[Booking, Service, Staff]]:
        now = datetime.now(timezone.utc)
        query = select(Booking, Service, Staff).join(
            Service, and_(Service.id == Booking.service_id, Service.business_id == business_id),
        ).join(Staff, and_(Staff.id == Booking.staff_id, Staff.business_id == business_id)).where(
            Booking.business_id == business_id, Booking.customer_id == customer_id,
            Booking.status.in_(["pending", "confirmed"]),
            Booking.start_at >= now,
        ).order_by(Booking.start_at)
        return [tuple(row) for row in (await self.session.execute(query)).all()]

    async def customer_booking_detail(self, business_id: int, customer_id: int, booking_id: int) -> tuple[Booking, Service, Staff] | None:
        now = datetime.now(timezone.utc)
        query = select(Booking, Service, Staff).join(
            Service, and_(Service.id == Booking.service_id, Service.business_id == business_id),
        ).join(Staff, and_(Staff.id == Booking.staff_id, Staff.business_id == business_id)).where(
            Booking.business_id == business_id, Booking.customer_id == customer_id,
            Booking.id == booking_id, Booking.status.in_(["pending", "confirmed"]), Booking.start_at >= now,
        )
        row = (await self.session.execute(query)).first()
        return tuple(row) if row else None

    async def cancel_booking(self, business_id: int, customer_id: int, booking_id: int, cutoff: datetime) -> bool:
        booking = await self.session.scalar(select(Booking).where(Booking.business_id == business_id, Booking.customer_id == customer_id,
            Booking.id == booking_id, Booking.status.in_(["pending", "confirmed"]), Booking.start_at >= cutoff).with_for_update())
        if booking is None:
            return False
        booking.status = "cancelled"
        await self.session.flush()
        return True

    async def bookings_for_day(self, business_id: int, day_start_utc: datetime, day_end_utc: datetime) -> list[Booking]:
        return list((await self.session.scalars(select(Booking).where(Booking.business_id == business_id,
            Booking.start_at >= day_start_utc, Booking.start_at < day_end_utc).order_by(Booking.start_at))).all())

    async def admin_bookings(
        self, business_id: int, day_start_utc: datetime, day_end_utc: datetime,
        *, staff_id: int | None = None, offset: int = 0, limit: int = 8,
    ) -> list[tuple[Booking, Customer, Service, Staff]]:
        query = select(Booking, Customer, Service, Staff).join(
            Customer, and_(Customer.id == Booking.customer_id, Customer.business_id == business_id),
        ).join(Service, and_(Service.id == Booking.service_id, Service.business_id == business_id)).join(
            Staff, and_(Staff.id == Booking.staff_id, Staff.business_id == business_id),
        ).where(
            Booking.business_id == business_id,
            Booking.start_at >= day_start_utc,
            Booking.start_at < day_end_utc,
        )
        if staff_id is not None:
            query = query.where(Booking.staff_id == staff_id)
        query = query.order_by(Booking.start_at, Booking.id).offset(max(0, offset)).limit(max(1, limit))
        return [tuple(row) for row in (await self.session.execute(query)).all()]

    async def admin_booking_summary(
        self, business_id: int, day_start_utc: datetime, day_end_utc: datetime,
        *, staff_id: int | None = None,
    ) -> tuple[int, Decimal]:
        filters = [
            Booking.business_id == business_id,
            Booking.start_at >= day_start_utc,
            Booking.start_at < day_end_utc,
        ]
        if staff_id is not None:
            filters.append(Booking.staff_id == staff_id)
        query = select(
            func.count(Booking.id),
            func.coalesce(func.sum(case((Booking.status.in_(["confirmed", "done"]), Booking.price), else_=0)), 0),
        ).where(*filters)
        count, revenue = (await self.session.execute(query)).one()
        return int(count or 0), Decimal(revenue or 0)

    async def active_staff_for_business(self, business_id: int) -> list[Staff]:
        query = select(Staff).where(Staff.business_id == business_id, Staff.is_active.is_(True)).order_by(Staff.id)
        return list((await self.session.scalars(query)).all())

    async def transition_booking_status(
        self, business_id: int, booking_id: int, new_status: str, now: datetime,
    ) -> tuple[Booking, Customer, Service, Staff] | None:
        if new_status not in {"done", "no_show", "cancelled"}:
            raise ValueError("invalid_status")
        booking = await self.session.scalar(select(Booking).where(
            Booking.business_id == business_id, Booking.id == booking_id,
        ).with_for_update())
        if booking is None or booking.status not in {"pending", "confirmed"}:
            return None
        if new_status in {"done", "no_show"} and booking.start_at > now:
            return None
        booking.status = new_status
        await self.session.flush()
        details = await self.booking_details(business_id, booking_id)
        if details is None:
            return None
        current_booking, customer, staff, service = details
        return current_booking, customer, service, staff

    async def search_customers(
        self, business_id: int, query_text: str | None, *, offset: int = 0, limit: int = 10,
    ) -> tuple[list[tuple[Customer, int]], int]:
        filters = [Customer.business_id == business_id]
        if query_text:
            pattern = f"%{query_text.strip()}%"
            filters.append(or_(Customer.name.ilike(pattern), Customer.phone.ilike(pattern)))
        visit_count = func.count(Booking.id).label("visit_count")
        base = select(Customer.id).where(*filters)
        total = int(await self.session.scalar(select(func.count()).select_from(base.subquery())) or 0)
        query = select(Customer, visit_count).outerjoin(
            Booking,
            and_(Booking.business_id == business_id, Booking.customer_id == Customer.id, Booking.status == "done"),
        ).where(*filters).group_by(Customer.id).order_by(Customer.name, Customer.id).offset(offset).limit(limit)
        rows = (await self.session.execute(query)).all()
        return [(customer, int(count)) for customer, count in rows], total

    async def customer_profile(self, business_id: int, customer_id: int) -> tuple[Customer, list[tuple[Booking, Service, Staff]], int, int] | None:
        customer = await self.session.scalar(select(Customer).where(
            Customer.business_id == business_id, Customer.id == customer_id,
        ))
        if customer is None:
            return None
        history_query = select(Booking, Service, Staff).join(
            Service, and_(Service.id == Booking.service_id, Service.business_id == business_id),
        ).join(Staff, and_(Staff.id == Booking.staff_id, Staff.business_id == business_id)).where(
            Booking.business_id == business_id, Booking.customer_id == customer_id,
        ).order_by(Booking.start_at.desc()).limit(5)
        history = [tuple(row) for row in (await self.session.execute(history_query)).all()]
        visits = int(await self.session.scalar(select(func.count(Booking.id)).where(
            Booking.business_id == business_id,
            Booking.customer_id == customer_id,
            Booking.status == "done",
        )) or 0)
        no_show = int(await self.session.scalar(select(func.count(Booking.id)).where(
            Booking.business_id == business_id,
            Booking.customer_id == customer_id,
            Booking.status == "no_show",
        )) or 0)
        return customer, history, visits, no_show

    async def active_business_ids(self) -> list[int]:
        return list((await self.session.scalars(select(Business.id).where(Business.status == "active"))).all())

    async def due_reminders(self, business_id: int, at: datetime, limit: int = 100) -> list[Reminder]:
        query = select(Reminder).join(Booking, Booking.id == Reminder.booking_id).where(
            Booking.business_id == business_id, Reminder.sent.is_(False), Reminder.send_at <= at
        ).limit(limit).with_for_update(skip_locked=True, of=Reminder)
        return list((await self.session.scalars(query)).all())

    async def create_business(self, *, owner_tg_id: int, name: str, phone: str, timezone_name: str, slug: str) -> Business:
        business = Business(owner_tg_id=owner_tg_id, name=name, phone=phone, timezone=timezone_name, slug=slug, status="active")
        self.session.add(business)
        await self.session.flush()
        from app.db.models import BusinessUser
        self.session.add(BusinessUser(business_id=business.id, tg_id=owner_tg_id, role="owner"))
        await self.session.flush()
        return business

    async def create_service(self, business_id: int, name: str, price: Decimal, duration_min: int) -> Service:
        item = Service(business_id=business_id, name=name, price=price, duration_min=duration_min, is_active=True)
        self.session.add(item)
        await self.session.flush()
        return item

    async def deactivate_service(self, business_id: int, service_id: int) -> bool:
        item = await self.session.scalar(select(Service).where(Service.business_id == business_id, Service.id == service_id, Service.is_active.is_(True)))
        if item is None:
            return False
        item.is_active = False
        await self.session.flush()
        return True

    async def create_staff(self, business_id: int, name: str) -> Staff:
        item = Staff(business_id=business_id, name=name, is_active=True)
        self.session.add(item)
        await self.session.flush()
        return item

    async def set_staff_service(self, business_id: int, staff_id: int, service_id: int) -> None:
        if await self.staff(business_id, staff_id) is None or await self.service(business_id, service_id) is None:
            raise ValueError("invalid_selection")
        self.session.add(StaffService(staff_id=staff_id, service_id=service_id))
        await self.session.flush()

    async def add_day_off(self, business_id: int, staff_id: int, day: date) -> bool:
        if await self.staff(business_id, staff_id) is None:
            raise ValueError("invalid_staff")
        existing = await self.session.scalar(select(DayOff.id).join(Staff, Staff.id == DayOff.staff_id).where(
            Staff.business_id == business_id, DayOff.staff_id == staff_id, DayOff.day == day))
        if existing:
            return False
        self.session.add(DayOff(staff_id=staff_id, day=day))
        await self.session.flush()
        return True

    async def set_working_hours(self, business_id: int, staff_id: int, weekday: int, start: time, end: time) -> None:
        from sqlalchemy import delete
        await self.session.execute(delete(WorkingHours).where(WorkingHours.business_id == business_id, WorkingHours.staff_id == staff_id, WorkingHours.weekday == weekday))
        self.session.add(WorkingHours(business_id=business_id, staff_id=staff_id, weekday=weekday, start_time=start, end_time=end))
        await self.session.flush()

    async def owner_business(self, owner_tg_id: int) -> Business | None:
        from app.db.models import BusinessUser
        q = select(Business).outerjoin(BusinessUser, and_(BusinessUser.business_id == Business.id, BusinessUser.tg_id == owner_tg_id)).where(
            Business.status == "active", (Business.owner_tg_id == owner_tg_id) | (
                (BusinessUser.tg_id == owner_tg_id) & BusinessUser.role.in_(["owner", "admin"])
            )
        ).order_by(Business.id)
        return await self.session.scalar(q)

    async def booking_notice_recipients(self, business_id: int) -> list[int]:
        from app.db.models import BusinessUser
        return list((await self.session.scalars(select(BusinessUser.tg_id).where(
            BusinessUser.business_id == business_id, BusinessUser.role.in_(["owner", "admin"])
        ).distinct())).all())

    async def booking_details(self, business_id: int, booking_id: int) -> tuple[Booking, Customer, Staff, Service] | None:
        q = select(Booking, Customer, Staff, Service).join(Customer, and_(Customer.id == Booking.customer_id, Customer.business_id == business_id)).join(
            Staff, and_(Staff.id == Booking.staff_id, Staff.business_id == business_id)).join(Service, and_(Service.id == Booking.service_id, Service.business_id == business_id)
        ).where(Booking.business_id == business_id, Booking.id == booking_id)
        row = (await self.session.execute(q)).first()
        return tuple(row) if row else None
