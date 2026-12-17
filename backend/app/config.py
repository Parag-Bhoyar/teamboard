from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_base_url: str = "http://localhost:5173"
    database_url: str = (
        "postgresql+psycopg://teamboard:teamboard_dev_password@localhost:5432/teamboard"
    )

    session_cookie_name: str = "teamboard_session"
    session_ttl_hours: int = 168
    cookie_secure: bool = False

    password_reset_ttl_minutes: int = 30
    invite_ttl_hours: int = 48

    login_rate_limit_max_attempts: int = 5
    login_rate_limit_window_seconds: int = 300

    upload_dir: str = "./uploads"
    max_attachment_bytes: int = 5 * 1024 * 1024
    digest_interval_seconds: int = 60
    enable_background_worker: bool = True

    gemini_api_key: str = ""
    openai_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
