import asyncio
import logging

from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from app.config import get_settings
from app.db.session import engine
from app.loader import create_dispatcher


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    bot, dispatcher, redis = create_dispatcher(settings)
    try:
        if settings.mode == "polling":
            await bot.delete_webhook(drop_pending_updates=False)
            await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
        else:
            if settings.webhook_base_url is None or settings.webhook_secret is None:
                raise ValueError("WEBHOOK_BASE_URL and WEBHOOK_SECRET are required in webhook mode")
            if settings.webhook_base_url.scheme != "https":
                raise ValueError("WEBHOOK_BASE_URL must use HTTPS")
            path = "/" + settings.webhook_path.strip("/")
            url = f"{str(settings.webhook_base_url).rstrip('/')}{path}"
            await bot.set_webhook(url=url, secret_token=settings.webhook_secret.get_secret_value(), allowed_updates=dispatcher.resolve_used_update_types())
            app = web.Application()
            SimpleRequestHandler(dispatcher=dispatcher, bot=bot, secret_token=settings.webhook_secret.get_secret_value()).register(app, path=path)
            setup_application(app, dispatcher, bot=bot)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, host="0.0.0.0", port=8080)
            await site.start()
            logging.getLogger(__name__).info("Webhook listener started", extra={"path": path, "port": 8080})
            await asyncio.Event().wait()
    finally:
        await dispatcher.storage.close()
        await redis.aclose()
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
