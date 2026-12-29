"""pytest 公共夹具：数据库会话、HTTP 客户端和已登录令牌。"""

import asyncio
import os
import sys
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.schema import CreateSchema, DropSchema
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import create_db_engine, get_session
from app.core.events import bus
from app.core.config import Settings, get_settings
from app.main import app
from app.models.base import Base
from app.services import workflow_service

# 设置 TEST_DATABASE_URL 可让同一套测试跑在其他数据库上（CI 用它跑 PostgreSQL）。
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if sys.platform == "win32" and (TEST_DATABASE_URL or "").startswith("postgresql"):
    # psycopg 的异步驱动在 Windows 上需要选择器事件循环；pytest 默认用的是 Proactor。
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Windows + PostgreSQL 时只能用选择器事件循环（见上），而它在 Windows 上不支持启动子进程，
# 所以 run_cmd 相关的三个用例在本地这种组合下跳过；它们不涉及数据库，CI（Linux）和本地 SQLite 下照常运行。
WINDOWS_PG_SUBPROCESS_TESTS = {
    "tests/test_workspace.py::test_run_cmd_truncates_output",
    "tests/test_workspace.py::test_run_cmd_runs_in_workspace",
    "tests/test_workspace.py::test_run_command_endpoint",
}


def pytest_collection_modifyitems(config, items) -> None:
    if sys.platform == "win32" and (TEST_DATABASE_URL or "").startswith("postgresql"):
        skip = pytest.mark.skip(reason="Windows 上以 PostgreSQL 跑测试需要选择器事件循环，它不支持子进程")
        for item in items:
            if item.nodeid.replace("\\", "/") in WINDOWS_PG_SUBPROCESS_TESTS:
                item.add_marker(skip)


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch) -> None:
    """每个测试把 DATA_DIR 指到临时目录，避免工作区文件在测试之间残留。"""
    original = Settings.model_fields["DATA_DIR"].default
    Settings.model_fields["DATA_DIR"].default = str(tmp_path / "data")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    yield
    Settings.model_fields["DATA_DIR"].default = original
    get_settings.cache_clear()

@pytest.fixture
async def session(tmp_path, monkeypatch) -> AsyncIterator[AsyncSession]:
    """每个测试新建一个干净的数据库并建好全部表，测试之间互不影响。"""
    # 用文件数据库而不是内存数据库：内存库只能共用一个连接，后台运行、事件写入各自开会话时会互相干扰
    # （Linux 上表现为事件落库和运行结果被回滚）；文件库和实际部署一致。
    url = TEST_DATABASE_URL or f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
    # 每个测试都是全新数据库，运行 ID 从 1 重新开始，事件总线也要清空，避免重放上一个测试的事件。
    bus.clear()
    # create_all 仅用于测试；生产的表结构由 Alembic 迁移管理。
    schema = None
    if url.startswith("postgresql"):
        # PostgreSQL 上没法每个测试换一个库：改用每个测试一个独立的 schema，测试结束再删掉。
        schema = f"test_{uuid.uuid4().hex}"
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(CreateSchema(schema))
        await admin.dispose()
        engine = create_async_engine(
            url,
            connect_args={"options": f"-csearch_path={schema}"},
            execution_options={"schema_translate_map": {None: schema}},
        )
    else:
        engine = create_db_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    # 后台运行（stream 模式）自己开会话，必须和本测试用同一个数据库。
    monkeypatch.setattr(workflow_service, "background_session_factory", lambda: factory)
    async with factory() as s:
        yield s
    await engine.dispose()
    if schema is not None:
        async with admin.begin() as conn:
            await conn.execute(DropSchema(schema, cascade=True))
        await admin.dispose()


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """HTTP 客户端；把应用的数据库会话替换为本测试的会话。"""
    async def override() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = override
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture
async def token(client: AsyncClient) -> str:
    """注册一个用户并返回其访问令牌。"""
    resp = await client.post("/api/auth/register", json={"username": "alice", "password": "secret-password"})
    assert resp.status_code == 201, resp.text
    return resp.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    """构造带 Bearer 令牌的请求头。"""
    return {"Authorization": f"Bearer {token}"}
