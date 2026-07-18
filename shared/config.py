"""
shared/config.py

Base configuration shared by every service in this repo (worker/, fim/).

Each service defines its own Settings class extending BaseAppSettings,
and adds only the fields that service specifically needs.

    # worker/config.py
    from shared.config import BaseAppSettings

    class Settings(BaseAppSettings):
        AWS_ACCESS_KEY_ID: str = ""
        ANTHROPIC_API_KEY: str = ""
        # ...worker-only fields

    settings = Settings()

Rule: if only ONE service needs a field, it does NOT belong here —
add it to that service's own config.py instead. This file should only
ever grow with fields that are genuinely common to every service.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseAppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Identity — each service overrides APP_NAME with its own value
    APP_NAME: str = "Sérén.ai"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Internal API key — NestJS sends this, every service verifies it
    # the same way, so it lives here rather than being redefined twice
    INTERNAL_API_KEY: str = ""

    # NestJS callback — both worker and fim report async job results here
    NESTJS_CALLBACK_URL: str = "http://localhost:3000/api/ai/callback"