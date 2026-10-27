"""
worker/config.py

Worker-specific settings — extends the shared base config with fields
only the worker service needs (image processing, CV pipeline, storage,
AI classifier keys).
"""

from shared.config import BaseAppSettings


class Settings(BaseAppSettings):
    APP_NAME: str = "Sérén.ai — Worker"

    # Cloudflare R2 (S3-compatible API via boto3)
    R2_ACCOUNT_ID: str = ""
    R2_ENDPOINT_URL: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = "serendeva-assets"

    # Claude API (Phase 1)
    ANTHROPIC_API_KEY: str = ""

    # Replicate API (Phase 1 — IDM-VTON)
    REPLICATE_API_TOKEN: str = ""

    # Upstash Redis (BullMQ consumer)
    REDIS_URL: str = "redis://localhost:6379/0"
    BULLMQ_QUEUE_NAME: str = "ai-processing"

    # FIM boundary — in_process | http
    FIM_ADAPTER: str = "in_process"
    FIM_SERVICE_URL: str = "http://localhost:8001"

    # Adapter selection — change this to switch AI phases
    CLASSIFIER_ADAPTER: str = "claude"   # mock | claude | fashionclip | custom


settings = Settings()