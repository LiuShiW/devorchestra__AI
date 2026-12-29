"""数据库层测试：引擎创建、时间类型、JSON 字段、外键约束。"""

import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.db import create_db_engine
from app.models.project import Project
from app.models.role import Role
from app.models.user import User
from tests.conftest import TEST_DATABASE_URL


async def test_engine_accepts_configured_backend():
    """引擎能连上配置的数据库并执行查询。"""
    engine = create_db_engine(TEST_DATABASE_URL or "sqlite+aiosqlite:///:memory:")
    try:
        async with engine.connect() as conn:
            name = (await conn.execute(text("select 1"))).scalar()
        assert name == 1
    finally:
        await engine.dispose()


def test_unknown_backend_is_rejected():
    """不支持的数据库后端直接报错。"""
    with pytest.raises(ValueError):
        create_db_engine("mysql+aiomysql://u:p@db/x")


async def test_timestamps_round_trip_as_utc(session):
    """时间字段写入再读出后仍带 UTC 时区。"""
    user = User(username="u", password_hash="x")
    session.add(user)
    await session.flush()
    project = Project(user_id=user.id, name="p")
    session.add(project)
    await session.commit()
    loaded = await session.get(Project, project.id)
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.utcoffset() == timezone.utc.utcoffset(loaded.created_at)


async def test_json_field_round_trip(session):
    """JSON 字段（列表）能正确写入和读回。"""
    user = User(username="u", password_hash="x")
    session.add(user)
    await session.flush()
    role = Role(
        user_id=user.id,
        name="reviewer",
        display_name="评审",
        tools=["read_file", "write_file"],
        handoff_targets=["backend"],
    )
    session.add(role)
    await session.commit()
    loaded = await session.get(Role, role.id)
    assert loaded.tools == ["read_file", "write_file"]
    assert loaded.handoff_targets == ["backend"]


async def test_foreign_keys_are_enforced(session):
    """外键必须生效：引用不存在的用户 ID 时提交失败。"""
    session.add(Project(user_id=999999, name="orphan"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


async def test_naive_datetime_is_stored_as_utc(session):
    """写入没有时区的时间，读出时会被补成 UTC。"""
    session.add(User(username="u", password_hash="x", created_at=datetime(2026, 1, 2, 3, 4, 5)))
    await session.commit()
    loaded = await session.scalar(select(User).where(User.username == "u"))
    assert loaded.created_at.tzinfo is not None
