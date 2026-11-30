from aiogram import Router

from app.handlers.admin import bookings, commands, customers, menu, register, schedule, services, staff, today

router = Router(name="admin")
router.include_router(register.router)
router.include_router(today.router)
router.include_router(bookings.router)
router.include_router(customers.router)
router.include_router(menu.router)
router.include_router(services.router)
router.include_router(staff.router)
router.include_router(schedule.router)
# Retain existing command-based utilities (/today, /set_hours, and legacy commands).
router.include_router(commands.router)

__all__ = ["router"]
