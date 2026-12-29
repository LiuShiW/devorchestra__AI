"""Alembic 迁移测试：迁移结果必须与模型定义一致，且可完整回退。"""

import asyncio
import sqlite3

from alembic import command

from app.core.config import get_settings
from app.core.db import create_db_engine
from app.init_db import alembic_config
from app.models.base import Base


def _with_database(monkeypatch, path) -> str:
    """让配置指向临时数据库文件，并清掉配置缓存使其生效。"""
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
    get_settings.cache_clear()
    return str(path)


def _tables(path: str) -> set[str]:
    """直接用 sqlite3 读出库里的表名（异步引擎在同步测试里不方便使用）。"""
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    finally:
        con.close()


def test_alembic_upgrade_creates_every_table(tmp_path, monkeypatch):
    """迁移到最新版本后，表与模型定义完全一致。"""
    db = _with_database(monkeypatch, tmp_path / "mig.db")
    command.upgrade(alembic_config(), "head")
    migrated = _tables(db) - {"alembic_version"}
    assert migrated == set(Base.metadata.tables)


def test_models_match_migrated_schema(tmp_path, monkeypatch):
    """迁移建出的表不能少于模型（防止新增模型却忘记写迁移）。"""
    db = _with_database(monkeypatch, tmp_path / "mig.db")
    command.upgrade(alembic_config(), "head")
    before = _tables(db)

    asyncio.run(_create_all(get_settings().DATABASE_URL))
    get_settings.cache_clear()

    assert _tables(db) == before


async def _create_all(url: str) -> None:
    """用模型建表，随后与迁移结果对比。"""
    engine = create_db_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()


def test_alembic_downgrade_is_clean(tmp_path, monkeypatch):
    """回退到最初版本后所有业务表都被删除（alembic_version 是版本记录表，保留属正常）。"""
    db = _with_database(monkeypatch, tmp_path / "mig.db")
    cfg = alembic_config()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    get_settings.cache_clear()
    assert _tables(db) - {"alembic_version"} == set()
