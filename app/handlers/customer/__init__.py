from aiogram import Router

from app.handlers.customer import booking_flow, my_bookings

router = Router(name="customer")
router.include_router(booking_flow.router)
router.include_router(my_bookings.router)

__all__ = ["router"]
