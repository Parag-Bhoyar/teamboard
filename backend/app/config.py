from functools import lru_cache
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_base_url: str = "http://localhost:5173"
    render_external_url: str = ""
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
    static_dir: str = ""
    max_attachment_bytes: int = 5 * 1024 * 1024
    digest_interval_seconds: int = 60
    enable_background_worker: bool = True

    gemini_api_key: str = ""
    openai_api_key: str = ""

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Ensure managed Postgres URLs use the psycopg v3 SQLAlchemy driver."""
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+psycopg://" + value[len("postgres://") :]
            if value.startswith("postgresql://"):
                return "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @model_validator(mode="after")
    def _apply_render_defaults(self) -> "Settings":
        """Use RENDER_EXTERNAL_URL as app_base_url when APP_BASE_URL is not overridden."""
        if self.render_external_url and self.app_base_url == "http://localhost:5173":
            self.app_base_url = self.render_external_url.rstrip("/")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
