# Booking bot

Python 3.12 multi-tenant booking bot using aiogram 3, SQLAlchemy async, PostgreSQL, Redis FSM and an arq reminder worker. `plans` is a global catalog. `days_off` and `staff_services` are tenant-scoped through `staff_id`; reminders are tenant-scoped through `booking_id`. The migrations enable `btree_gist`, prevent overlapping active bookings, and enforce matching tenant IDs between bookings and their customer, staff member, and service.

## Local setup

```bash
cd booking-bot
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set BOT_TOKEN, DATABASE_URL and REDIS_URL in .env.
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
Webhook requests are checked against Telegram's secret-token header. `GET /health` checks both PostgreSQL and Redis and responds with HTTP 200 or 503. Configure `SUPERADMIN_IDS` as comma-separated Telegram numeric IDs. `SENTRY_DSN` is optional.

## Mini App API

The FastAPI API shares the bot's PostgreSQL models and booking service. Set `FRONTEND_ORIGIN` to the exact frontend origin, plus `API_HOST` and `API_PORT`. Run the latest migrations first (`alembic upgrade head`), then start the API:

```bash
set -a
. ./.env
set +a
uvicorn app.api.main:app --host "$API_HOST" --port "$API_PORT"
```

OpenAPI documentation is at `/docs`. Every `/api/*` request must send `Authorization: tma <Telegram.WebApp.initData>` and `X-Business-Slug: <slug>`. The API validates Telegram's HMAC and rejects init data older than one hour. `/health` checks PostgreSQL and Redis. `FRONTEND_ORIGIN` is the only allowed CORS origin.

The API returns errors as `{ "error": { "code": "...", "message": "..." } }`. Customer routes include `GET /api/business`, `GET /api/services`, `GET /api/staff?service_id=...`, `GET /api/available-dates`, `GET /api/slots`, `POST /api/bookings`, `GET /api/bookings/my`, `POST /api/bookings/{id}/cancel`, and `GET/PATCH /api/me`. `/api/me` includes the tenant-specific `role` (`customer`, `admin`, or `owner`).

Business owners and admins listed in that tenant's `business_users` table can use `/api/admin/*`. Customer accounts and administrators from another company receive `403 forbidden`. Admin routes cover paginated booking lists and status changes, service and staff management, complete staff schedule replacement and days off, customer search/cards, SQL aggregated reports, and current plan/usage. All returned customer/contact details are tenant-scoped. Admin changes are logged with actor ID, tenant, action, and affected object ID; phone numbers are excluded. Revenue in reports currently counts `done` bookings (`REVENUE_STATUSES` in `app/api/routers/admin/stats.py` controls this).

Admin date filters use the business timezone. Date ranges over 366 days are rejected. Lists accept `page` and `page_size` (1–100). Working hours reject invalid weekdays, end times not after start, and overlaps within a weekday. Service and staff IDs are checked against the current tenant; status transitions use the bot's booking service so reminders are cancelled with the same rules as bot operations.

## Bot commands

- Customers open `https://t.me/<bot>?start=<business-slug>`. First-time customers choose Uzbek or Russian and share their own contact. They can then book a service, select a staff member or “any”, choose an available date and time, and confirm the appointment. `/my_bookings` lists upcoming appointments and lets the customer request cancellation; cancellation is blocked within one hour of start time.
- Arq sends due 24-hour and 1-hour reminders once per minute, with a cancellation action. Reminder delivery is rate-limited to about 25 messages/second; users who blocked the bot are marked inactive.
- A user runs `/register` to create one company on the Free plan. The flow asks for its name, phone, and timezone, then returns the customer deep link. The Free plan allows one active staff member and 50 bookings created per business-local calendar month; `alembic upgrade head` creates it if it is not already present.
- Owners and `business_users` with the `owner` or `admin` role can open `/admin` or tap **Boshqaruv / Управление**. The menu provides service creation/editing/deactivation, staff creation/deactivation and service assignment, weekly hours, days off with a reason, today’s and tomorrow’s bookings with staff filters, booking status updates, customer search/cards, and the customer link.
- `/add_service`, `/add_staff`, `/set_hours <staff_id> <weekday 0-6> <HH:MM> <HH:MM>`, `/day_off <staff_id> <YYYY-MM-DD>`, and `/today` legacy commands remain available.
- New confirmed bookings notify the company owner. The arq worker sends reminders 24 hours and 1 hour before in the business timezone.
- The worker also asks for a rating two hours after a completed appointment. Business admins can read the average and recent reviews from **Sharhlar / Отзывы**.
- Business admins can send a text or photo broadcast from **Ommaviy xabar / Рассылка**. The worker sends at about 20 messages/second, deactivates blocked customers, and reports delivery totals. The Free plan allows one broadcast per month; every plan is limited to two per day.
- Customers can use `/delete_my_data` while inside a company context. Their name and phone are anonymized and booking history remains. Phone numbers are normalized to `+998XXXXXXXXX`.
- Superadmins listed in `SUPERADMIN_IDS` can use `/sa_stats` and `/sa_businesses` to view service metrics, block/unblock businesses, and change plans. New registrations notify configured superadmins.
- Owners can open **Tarif va to‘lov / Тариф и оплата**. In-bot invoices use Telegram Stars (`XTR`): 650⭐ for Standard and 1,300⭐ for Pro. The local reference prices are stored in UZS tiyin: 9,900,000 tiyin (99,000 so‘m) and 19,900,000 tiyin (199,000 so‘m); Free is zero. Free/Standard/Pro limits are 50/500/5,000 bookings, 1/5/20 active staff, and 1/5/20 broadcasts per month. A purchase activates the selected plan immediately and extends the current subscription by one calendar month; no proration is calculated. Telegram requires Stars for digital services sold inside bots; no provider token or card data is handled by this adapter.
- The arq worker checks subscription notices and expiry once daily. It warns 3 and 1 days before expiry, then preserves the paid plan for a 3-day grace period before setting the business back to Free. Existing staff, bookings, and reminder rows are retained. `/sa_payments` shows payment totals; superadmins can use `/sa_grant` for manual cash/gift subscription grants.
- The bot handles customer and admin conversations only in private chats, so contact details and today's booking list are not posted into groups.
- The tenant slug is kept in Redis FSM state. Blocked firms are stopped by the business middleware. The i18n middleware reads `customers.language` for that firm and injects `t(key)` into handlers.

Admin callbacks verify IDs against the active tenant. User-provided broadcast and review text has strict length limits. Messages use Telegram's plain-text mode, so user input is not interpreted as HTML.

## Database backup

Install the PostgreSQL client tools and expose `DATABASE_URL` to the script (it understands the `postgresql+asyncpg://` application URL):

```bash
mkdir -p backups
DATABASE_URL='postgresql+asyncpg://user:pass@host:5432/dbname' ./scripts/backup_db.sh
```

The script creates a custom-format dump under `./backups/`, keeps the latest 14 dumps, and does not print database credentials. A daily cron entry at 02:30 UTC:

```cron
30 2 * * * cd /path/to/booking-bot && set -a && . /etc/booking-bot/backup.env && set +a && ./scripts/backup_db.sh >> /var/log/booking-bot-backup.log 2>&1
```

Restore with `pg_restore` after setting a protected `PGPASSFILE` (or `PGPASSWORD`) and replacing the target connection values. This overwrites objects with matching names:

```bash
pg_restore --clean --if-exists --no-owner --dbname='postgresql://user@host:5432/dbname' backups/booking-YYYYMMDDTHHMMSSZ.dump
```

## Slot and reminder tests

```bash
python -m pytest
```

Tests cover slot calculation, mocked reminder/review delivery, broadcast quotas, superadmin authorization, Uzbek phone normalization, Stars payment validation and idempotency, subscription extension/expiry, grace periods, and plan limits. Telegram payment API calls are not sent by the tests.
