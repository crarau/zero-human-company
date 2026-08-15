"""Runtime configuration. Everything comes from the environment; see .env.example."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"
    log_level: str = "INFO"
    database_url: str = "postgresql+asyncpg://zhc:zhc@localhost:5432/zhc"

    # --- engine ---------------------------------------------------------
    # Seconds between unattended engine ticks.
    engine_tick_seconds: int = 300
    # Max candidates a single actor may return per run. Keeps cost bounded.
    actor_max_candidates: int = 25
    # Score thresholds, mirroring the prism curation pattern.
    surface_threshold: float = 4.5
    watchlist_threshold: float = 3.5
    # True = generate recommendations but perform no outbound side effects.
    dry_run: bool = True

    # --- model ----------------------------------------------------------
    llm_provider: Literal["anthropic", "openai_compatible"] = "anthropic"
    llm_model: str = "claude-sonnet-5"
    anthropic_api_key: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None

    # --- revenue --------------------------------------------------------
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None

    # --- tools ----------------------------------------------------------
    apify_token: str | None = None
    elevenlabs_api_key: str | None = None
    elevenlabs_voice_id: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
