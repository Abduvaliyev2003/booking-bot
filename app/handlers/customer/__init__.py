from aiogram import Router

from app.handlers.customer import booking_flow, my_bookings, privacy, review

router = Router(name="customer")
router.include_router(booking_flow.router)
router.include_router(my_bookings.router)
router.include_router(privacy.router)
router.include_router(review.router)

__all__ = ["router"]
