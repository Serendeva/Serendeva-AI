"""
worker/config.py

Worker-specific settings — extends the shared base config with fields
only the worker service needs (image processing, CV pipeline, storage,
AI classifier keys).
"""

from shared.config import BaseAppSettings


class Settings(BaseAppSettings):
    APP_NAME: str = "Sérén.ai — Worker"

    # AWS
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "ap-southeast-1"
    S3_BUCKET: str = "serendeva-uploads"

    # Claude API (Phase 1)
    ANTHROPIC_API_KEY: str = ""

    # Replicate API (Phase 1 — IDM-VTON)
    REPLICATE_API_TOKEN: str = ""

    # Redis (Celery / BullMQ queue)
    REDIS_URL: str = "redis://localhost:6379/0"

    # Adapter selection — change this to switch AI phases
    CLASSIFIER_ADAPTER: str = "claude"   # claude | fashionclip | custom


settings = Settings()