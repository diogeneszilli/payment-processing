from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://sfr3:sfr3dev@localhost:5432/sfr3_payments"
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"

    IDEMPOTENCY_TTL_SECONDS: int = 86400  # 24 hours

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
