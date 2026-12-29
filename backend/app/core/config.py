"""应用配置。

``DATABASE_URL`` 是数据库后端的唯一入口：

* SQLite（默认）： ``sqlite+aiosqlite:///./data/app.db``
* PostgreSQL（第二期）： ``postgresql+psycopg://user:pass@host:5432/devorchestra``

切换数据库后端只需修改这个值；业务代码不得判断方言。
配置来源优先级：环境变量 > .env 文件 > 默认值。
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全部可配置项。新增配置一律加在这里，禁止在别处读取环境变量。"""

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
        """是否使用 SQLite；方言判断只允许出现在 core 层。"""
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    """进程内缓存的配置单例，避免重复解析 .env。"""
    return Settings()
