"""Application entry point (bot polling/webhook wiring is added with handlers)."""
import logging

from app.config import get_settings


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper())
    logging.getLogger(__name__).info("Configuration loaded; bot dispatcher is not wired yet")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
