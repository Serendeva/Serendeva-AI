from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    APP_NAME: str = "serendeva-ai"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Internal API key — NestJS sends this, FastAPI verifies it
    INTERNAL_API_KEY: str = ""

    # AWS
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "ap-southeast-1"
    S3_BUCKET: str = "serendeva-uploads"

    # Claude API (Phase 1)
    ANTHROPIC_API_KEY: str = ""

    # Replicate API (Phase 1 — IDM-VTON)
    REPLICATE_API_TOKEN: str = ""

    # Redis (Celery queue)
    REDIS_URL: str = "redis://localhost:6379/0"

    # NestJS callback (for async jobs)
    NESTJS_CALLBACK_URL: str = "http://localhost:3000/api/ai/callback"

    # Adapter selection — change these to switch AI phases
    CLASSIFIER_ADAPTER: str = "claude"   # claude | fashionclip | custom
    SCORER_ADAPTER: str = "rule"         # rule | polyvore | custom


settings = Settings()
