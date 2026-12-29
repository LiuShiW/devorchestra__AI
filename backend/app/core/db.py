"""数据库引擎与会话管理。

全项目唯一允许出现方言相关代码的模块（SQLite 外键开关、内存库连接池等）。
模型必须只用通用 SQLAlchemy 类型，这样同一套模型可以跑在 SQLite 和 PostgreSQL 上。
"""

from collections.abc import AsyncIterator
from datetime import timezone
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, NullPool, StaticPool, TypeDecorator, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine: AsyncEngine | None = None
# 进程级单例引擎：惰性创建，避免 import 时就连接数据库。
_session_factory: async_sessionmaker[AsyncSession] | None = None


class UTCDateTime(TypeDecorator):
    """统一带时区的 UTC 时间类型。

    SQLite 存取后不保留时区信息，这里在写入和读取时补上 UTC，
    保证各后端读出来的都是带时区的 datetime。
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        """写入前：没有时区的时间按 UTC 处理。"""
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        """读取后：SQLite 返回的朴素时间补成 UTC。"""
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def prepare_url(url: str) -> str:
    """建引擎前的准备工作：SQLite 文件数据库需要先确保目录存在。"""
    if url.startswith("sqlite"):
        if url in ("sqlite+aiosqlite://", "sqlite+aiosqlite:///:memory:"):
            return url
        else:
            database_path = url.split("///", 1)[1]
            if "/" in database_path or "\\" in database_path:
                Path(database_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    return url


def create_db_engine(url: str) -> AsyncEngine:
    """按 URL 创建异步引擎，并处理各方言的少量差异。"""
    prepare_url(url)
    kwargs: dict[str, Any] = {}
    if url.startswith("sqlite"):
        # 内存库必须共用同一个连接，否则每次连接都是一个新的空库。
        if url in ("sqlite+aiosqlite://", "sqlite+aiosqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        kwargs["connect_args"] = {"timeout": 30}
        engine = create_async_engine(url, **kwargs)

        # SQLite 默认不强制外键，必须在每个连接上手动打开。
        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    if url.startswith("postgresql"):
        # 取连接前先探活，避免拿到已被数据库断开的连接。
        kwargs["pool_pre_ping"] = True
        return create_async_engine(url, **kwargs)
    # 明确拒绝不支持的数据库，避免问题在运行中途才暴露。
    raise ValueError(f"Unsupported database backend: {url}")


def get_engine() -> AsyncEngine:
    """获取进程级单例引擎。"""
    global _engine
    if _engine is None:
        _engine = create_db_engine(get_settings().DATABASE_URL)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """获取会话工厂；expire_on_commit=False 让提交后对象仍可读取属性（异步下避免隐式 IO）。"""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


def reset_engine() -> None:
    """清空缓存的引擎和会话工厂（测试切换数据库时使用）。"""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：为每个请求提供一个会话，请求结束后自动关闭。"""
    async with get_session_factory()() as session:
        yield session
