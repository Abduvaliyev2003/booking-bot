from aiogram import Router

from app.handlers.admin import router as admin_router
from app.handlers.start import router as start_router
from app.handlers.customer import router as customer_router


def build_router() -> Router:
    router = Router()
    router.include_router(start_router)
    router.include_router(customer_router)
    router.include_router(admin_router)
    return router
