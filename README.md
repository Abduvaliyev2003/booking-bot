# Booking bot

Python 3.12 multi-tenant booking bot using aiogram 3, SQLAlchemy async, PostgreSQL, Redis FSM and an arq reminder worker. `plans` is a global catalog. `days_off` and `staff_services` are tenant-scoped through `staff_id`; reminders are tenant-scoped through `booking_id`. The migrations enable `btree_gist`, prevent overlapping active bookings, and enforce matching tenant IDs between bookings and their customer, staff member, and service.

## Local setup

```bash
cd booking-bot
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set BOT_TOKEN, DATABASE_URL and REDIS_URL in .env
alembic upgrade head
python -m app.main
```

PostgreSQL and Redis must already be running and reachable through `.env`. No containers are included. `MODE` accepts `polling` or `webhook`. Run migrations manually; the application does not migrate the database on startup.

In a second terminal, run the reminder worker:

```bash
cd booking-bot
source .venv/bin/activate
arq app.worker.settings.WorkerSettings
```

In webhook mode, set `WEBHOOK_BASE_URL`, `WEBHOOK_PATH` and `WEBHOOK_SECRET`. The bot listens on port `8080`; route that port through your own proxy.

## Bot commands

- Customers open `https://t.me/<bot>?start=<business-slug>`. First-time customers choose Uzbek or Russian and share their own contact. They can then book a service, select a staff member or “any”, choose an available date and time, and confirm the appointment. `/my_bookings` lists upcoming appointments and lets the customer request cancellation; cancellation is blocked within one hour of start time.
- Arq sends due 24-hour and 1-hour reminders once per minute, with a cancellation action. Reminder delivery is rate-limited to about 25 messages/second; users who blocked the bot are marked inactive.
- A user runs `/register` to create one company on the Free plan. The flow asks for its name, phone, and timezone, then returns the customer deep link. The Free plan allows one active staff member and 50 bookings created per business-local calendar month; `alembic upgrade head` creates it if it is not already present.
- Owners and `business_users` with the `owner` or `admin` role can open `/admin` or tap **Boshqaruv / Управление**. The menu provides service creation/editing/deactivation, staff creation/deactivation and service assignment, weekly hours, days off with a reason, today’s and tomorrow’s bookings with staff filters, booking status updates, customer search/cards, and the customer link.
- `/add_service`, `/add_staff`, `/set_hours <staff_id> <weekday 0-6> <HH:MM> <HH:MM>`, `/day_off <staff_id> <YYYY-MM-DD>`, and `/today` legacy commands remain available.
- New confirmed bookings notify the company owner. The arq worker sends reminders 24 hours and 1 hour before in the business timezone.
- The bot handles customer and admin conversations only in private chats, so contact details and today's booking list are not posted into groups.
- The tenant slug is kept in Redis FSM state. Blocked firms are stopped by the business middleware. The i18n middleware reads `customers.language` for that firm and injects `t(key)` into handlers.

Admin callbacks verify each service and staff ID against the active tenant. Business creation writes the business and owner membership in one database transaction. Billing and broadcasts have database models only; their bot workflows are not part of this MVP.

## Slot and reminder tests

```bash
python -m pytest tests/test_slots.py tests/test_reminders.py
```

`app.services.slots.get_free_slots` accepts a local working date, working-hour periods, UTC busy intervals, service duration and a day-off flag. It returns UTC-aware start times; convert to the business timezone only for display. `merge_staff_slots` unions availability and assigns one suitable staff member to each time. Reminder-service tests mock Telegram delivery and cover successful/duplicate delivery, canceled or expired bookings, blocked users, and flood-limit retry.
