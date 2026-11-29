# Booking bot

Python 3.12 Telegram booking bot starter using aiogram 3, SQLAlchemy async and PostgreSQL. Plans are a shared catalog; tenant-owned records carry `business_id`. Booking overlap is prevented by a PostgreSQL GiST exclusion constraint for pending and confirmed bookings. The initial migration enables `btree_gist`.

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

## Slot tests

```bash
pytest
```

`app.services.slots.calculate_slots` accepts a local working date and hours, busy ranges, service duration and a day-off flag. Convert stored UTC busy intervals into the business timezone before calling it.
