"""Database engine and session helpers.

This is the only module allowed to contain dialect-specific code.
Models must stick to generic SQLAlchemy types (JSON, DateTime(timezone=True), ...).
"""

from collections.abc import AsyncIterator
from datetime import timezone
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, NullPool, StaticPool, TypeDecorator, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC timestamp that behaves the same on every backend."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def prepare_url(url: str) -> str:
    """Side effects needed before a engine can open ``url`` (e.g. creating directories)."""
    if url.startswith("sqlite"):
        if url in ("sqlite+aiosqlite://", "sqlite+aiosqlite:///:memory:"):
            return url
        else:
            database_path = url.split("///", 1)[1]
            if "/" in database_path or "\\" in database_path:
                Path(database_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    return url


def create_db_engine(url: str) -> AsyncEngine:
    """Create an engine for ``url`` handling the few dialect-specific needs."""
    prepare_url(url)
    kwargs: dict[str, Any] = {}
    if url.startswith("sqlite"):
        if url in ("sqlite+aiosqlite://", "sqlite+aiosqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        kwargs["connect_args"] = {"timeout": 30}
        engine = create_async_engine(url, **kwargs)

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    if url.startswith("postgresql"):
        kwargs["pool_pre_ping"] = True
        return create_async_engine(url, **kwargs)
    raise ValueError(f"Unsupported database backend: {url}")


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_db_engine(get_settings().DATABASE_URL)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


def reset_engine() -> None:
    """Drop cached engine/session factory (used by tests)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session
