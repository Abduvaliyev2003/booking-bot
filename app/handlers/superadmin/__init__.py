from aiogram import Router
from app.handlers.superadmin import businesses, payments, stats

router = Router(name="superadmin")
router.include_router(stats.router)
router.include_router(businesses.router)
router.include_router(payments.router)
