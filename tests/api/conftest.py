import os

os.environ.setdefault("BOT_TOKEN", "123456:local-test-token")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("FRONTEND_ORIGIN", "https://mini.example.test")
