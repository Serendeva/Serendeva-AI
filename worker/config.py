"""
worker/config.py

Worker-specific settings — extends the shared base config with fields
only the worker service needs (image processing, CV pipeline, storage,
AI classifier keys).
"""

from shared.config import BaseAppSettings


class Settings(BaseAppSettings):
    APP_NAME: str = "Sérén.ai — Worker"

    # Direct HTTP use-case routes (/detect-clothing, ...) for local development only.
    # In production all work arrives through the BullMQ queue, never over HTTP.
    DEBUG_ROUTES_ENABLED: bool = False

    # Cloudflare R2 (S3-compatible API via boto3)
    R2_ACCOUNT_ID: str = ""
    R2_ENDPOINT_URL: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = "serendeva-assets"
    # Optional second bucket, READ ONLY (platform repo: docs/decisions/worker-bucket.md). When set,
    # R2_BUCKET_NAME is the worker's OWN bucket: every write and delete goes there, and user files
    # (users/, vendors/) are read from this assets bucket with its own read-only credential. Leave unset
    # to keep one bucket.
    R2_ASSETS_BUCKET_NAME: str = ""
    R2_ASSETS_ACCESS_KEY_ID: str = ""
    R2_ASSETS_SECRET_ACCESS_KEY: str = ""

    # Hosted providers: reserved, nothing calls them. The owner chose local models and no paid API (PROGRESS.md).
    ANTHROPIC_API_KEY: str = ""
    REPLICATE_API_TOKEN: str = ""

    R2_REGION: str = "auto"

    # Redis shared with the platform (Upstash in production). BullMQ queues live under QUEUE_PREFIX; the
    # platform's default is BullMQ's own "bull", so leave it empty unless the API sets QUEUE_PREFIX too.
    # Queue names are fixed by the contract (garment, body, avatar, outfit, catalog), not configured.
    REDIS_URL: str = "redis://localhost:6379/0"
    QUEUE_PREFIX: str = ""
    QUEUE_CONSUMER_ENABLED: bool = True

    # Signed fallback callback to the core backend (CONTRACTS_AND_EVENTS.md §4.4). The primary result
    # channel is the BullMQ return value; the callback is only for the rare job that needs it.
    PLATFORM_API_URL: str = "http://localhost:3001"
    INTERNAL_SERVICE_SECRET: str = ""

    # FIM boundary — in_process | http
    FIM_ADAPTER: str = "in_process"
    FIM_SERVICE_URL: str = "http://localhost:8001"

    # Local model files (TECH_STACK.md §3.2): ${MODEL_WEIGHTS_DIR}/<model>/<version>/<file>. In containers a
    # read-only mount; on a Mac point it at the repo's git-ignored weights/ folder.
    MODEL_WEIGHTS_DIR: str = "/opt/serendeva/weights"

    # Adapter selection — change this to switch AI phases
    CLASSIFIER_ADAPTER: str = "fashionclip"   # the local FashionCLIP classifier is the only adapter (no paid API)
    # birefnet (decision 0003: needs about 3.5 GB) | u2netp (the small fallback for a box without it)
    BACKGROUND_REMOVER_ADAPTER: str = "birefnet"


settings = Settings()
