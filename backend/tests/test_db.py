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
    engine = create_db_engine(TEST_DATABASE_URL or "sqlite+aiosqlite:///:memory:")
    try:
        async with engine.connect() as conn:
            name = (await conn.execute(text("select 1"))).scalar()
        assert name == 1
    finally:
        await engine.dispose()


def test_unknown_backend_is_rejected():
    with pytest.raises(ValueError):
        create_db_engine("mysql+aiomysql://u:p@db/x")


async def test_timestamps_round_trip_as_utc(session):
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
    session.add(Project(user_id=999999, name="orphan"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


async def test_naive_datetime_is_stored_as_utc(session):
    session.add(User(username="u", password_hash="x", created_at=datetime(2026, 1, 2, 3, 4, 5)))
    await session.commit()
    loaded = await session.scalar(select(User).where(User.username == "u"))
    assert loaded.created_at.tzinfo is not None
