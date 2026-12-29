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

    # 大模型配置（OpenAI 兼容接口）。LLM_API_KEY 为空表示尚未配置模型。
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_TEMPERATURE: float = 0.3
    LLM_TIMEOUT_SECONDS: float = 60.0
    # 数据目录：存放 SQLite 文件、试运行草稿区和项目工作区。
    DATA_DIR: str = "./data"
    SSE_HEARTBEAT_SECONDS: float = 15.0
    """SSE 连接空闲时发送保活注释行的间隔。"""

    # 命令沙箱：整条命令按分隔符拆段后逐段做白名单校验，输出超过上限保留头尾。
    CMD_TIMEOUT_SECONDS: int = 120
    MAX_CMD_CHARS: int = 8000
    # 单个压缩包及其解压后总大小的上限（字节），防止压缩炸弹撑爆磁盘。
    MAX_ZIP_BYTES: int = 20 * 1024 * 1024
    MAX_UNPACKED_BYTES: int = 100 * 1024 * 1024

    @property
    def is_sqlite(self) -> bool:
        """是否使用 SQLite；方言判断只允许出现在 core 层。"""
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    """进程内缓存的配置单例，避免重复解析 .env。"""
    return Settings()
