"""fim/config.py — FIM-specific settings, extends the shared base."""
from shared.config import BaseAppSettings


class Settings(BaseAppSettings):
    APP_NAME: str = "Sérén.ai — FIM"

    # Adapter selection — change this to switch scoring approach
    SCORER_ADAPTER: str = "rule"   # rule | polyvore | custom


settings = Settings()
