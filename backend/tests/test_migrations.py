import asyncio
import sqlite3

from alembic import command

from app.core.config import get_settings
from app.core.db import create_db_engine
from app.init_db import alembic_config
from app.models.base import Base


def _with_database(monkeypatch, path) -> str:
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
    get_settings.cache_clear()
    return str(path)


def _tables(path: str) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    finally:
        con.close()


def test_alembic_upgrade_creates_every_table(tmp_path, monkeypatch):
    db = _with_database(monkeypatch, tmp_path / "mig.db")
    command.upgrade(alembic_config(), "head")
    migrated = _tables(db) - {"alembic_version"}
    assert migrated == set(Base.metadata.tables)


def test_models_match_migrated_schema(tmp_path, monkeypatch):
    """create_all() must not add tables the migration missed."""
    db = _with_database(monkeypatch, tmp_path / "mig.db")
    command.upgrade(alembic_config(), "head")
    before = _tables(db)

    asyncio.run(_create_all(get_settings().DATABASE_URL))
    get_settings.cache_clear()

    assert _tables(db) == before


async def _create_all(url: str) -> None:
    engine = create_db_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()


def test_alembic_downgrade_is_clean(tmp_path, monkeypatch):
    db = _with_database(monkeypatch, tmp_path / "mig.db")
    cfg = alembic_config()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    get_settings.cache_clear()
    assert _tables(db) - {"alembic_version"} == set()
