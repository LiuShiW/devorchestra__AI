"""Application settings.

``DATABASE_URL`` is the single entry point for the database backend:

* SQLite (default):      ``sqlite+aiosqlite:///./data/app.db``
* PostgreSQL (phase 2):   ``postgresql+psycopg://user:pass@host:5432/devorchestra``

Switching backends must only require changing this value; business code
never reads the dialect.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    DATABASE_URL: str = "sqlite+aiosqlite:///./data/app.db"
    SECRET_KEY: str = "dev-only-secret-key-change-me-0123456789abcdef"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
