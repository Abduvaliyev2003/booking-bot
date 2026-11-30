"""Compatibility import for the per-update database session middleware."""
from app.middlewares.session import DbSessionMiddleware

__all__ = ["DbSessionMiddleware"]
