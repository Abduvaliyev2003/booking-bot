from fastapi import APIRouter, Depends

from app.api.deps import require_admin
from app.api.routers.admin import billing, bookings, catalog, customers, schedule, staff, stats

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])
for child in (bookings.router, catalog.router, staff.router, schedule.router, customers.router, stats.router, billing.router):
    router.include_router(child)
