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
arq app.worker.arq_worker.WorkerSettings
```

In webhook mode, set `WEBHOOK_BASE_URL`, `WEBHOOK_PATH` and `WEBHOOK_SECRET`. The bot listens on port `8080`; route that port through your own proxy.

## Bot commands

- Customers open `https://t.me/<bot>?start=<business-slug>`. First-time customers choose Uzbek or Russian and share their own contact; returning customers see a greeting in their saved language. The main-menu buttons currently reply that the feature is coming soon. Existing `/my_bookings` command and booking callback handlers remain available.
- A company owner runs `/register`, then `/add_service`, `/add_staff`, `/set_hours <staff_id> <weekday 0-6> <HH:MM> <HH:MM>`, `/day_off <staff_id> <YYYY-MM-DD>`, and `/today`.
- New confirmed bookings notify the company owner. The arq worker sends reminders 24 hours and 1 hour before in the business timezone.
- The bot handles customer and admin conversations only in private chats, so contact details and today's booking list are not posted into groups.
- The tenant slug is kept in Redis FSM state. Blocked firms are stopped by the business middleware. The i18n middleware reads `customers.language` for that firm and injects `t(key)` into handlers.

The bot supports owners and existing `business_users` records. Billing and broadcasts have database models only; their bot workflows are not part of this MVP.

## Slot tests

```bash
python -m pytest
```

`app.services.slots.calculate_slots` accepts a local working date and hours, busy ranges, service duration and a day-off flag. Convert stored UTC busy intervals into the business timezone before calling it.
