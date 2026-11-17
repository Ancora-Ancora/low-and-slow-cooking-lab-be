from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+psycopg://low_and_slow:low_and_slow@localhost:5432/low-and-slow-cooking-lab-dev"
    )
    test_database_url: str = "postgresql+psycopg://low_and_slow:low_and_slow@localhost:5432/low-and-slow-cooking-lab-test"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["text", "json"] = "text"

    oidc_issuer: str = "http://localhost:9400"
    oidc_client_id: str = "low-and-slow-dev"
    oidc_client_secret: str = "dev-secret"
    public_origin: str = "http://localhost:5173"
    session_cookie_secure: bool = True

    @property
    def redirect_uri(self) -> str:
        return f"{self.public_origin}/api/auth/callback"

    @field_validator("public_origin")
    @classmethod
    def _strip_trailing_slashes(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_case_log_level(cls, value: object) -> object:
        # logging.config only accepts upper-case level names.
        return value.upper() if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
