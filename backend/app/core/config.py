"""Environment configuration. Only bootstrap values live here; everything an admin
can change at runtime lives in the `settings` table (doc 03 C1)."""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CW_", env_file=ROOT / ".env", extra="ignore")

    env: str = "dev"
    secret_key: str = ""  # 32 bytes, base64
    database_url: str = "postgresql+asyncpg://cw@127.0.0.1:5440/cw"
    redis_url: str = "redis://127.0.0.1:6390/0"
    files_dir: Path = ROOT / ".run" / "files"
    bootstrap_erp_url: str = "http://127.0.0.1:3000"
    bootstrap_erp_host: str = "site1.local"
    # the pricing agent's read-only ERP account (M-58): the one place the platform does not act as the signed-in user
    pricing_erp_user: str = ""
    pricing_erp_password: str = ""
    cookie_secure: bool = False
    otel_endpoint: str = ""
    sentry_dsn: str = ""
    session_cookie: str = "cw_session"
    login_attempts: int = 5
    login_window_seconds: int = 600
    # bootstrap for the first model connection (the admin can change it on the Connections page)
    openrouter_api_key: str = Field("", validation_alias=AliasChoices("CW_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"))
    openrouter_base_url: str = Field("https://openrouter.ai/api/v1", validation_alias=AliasChoices("CW_OPENROUTER_BASE_URL", "OPENROUTER_BASE_URL"))


@lru_cache
def get_config() -> Config:
    return Config()
