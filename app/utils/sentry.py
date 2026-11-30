import logging

from app.config import Settings

logger = logging.getLogger(__name__)


def configure_sentry(settings: Settings) -> None:
    if settings.sentry_dsn is None:
        return
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed")
        return
    sentry_sdk.init(dsn=settings.sentry_dsn.get_secret_value(), send_default_pii=False, traces_sample_rate=0.0)
