"""角色接口的集成测试：增删改查、用户隔离和输入校验。"""

import pytest
from httpx import AsyncClient

from tests.conftest import auth

pytestmark = pytest.mark.asyncio


async def test_role_crud(client: AsyncClient, token: str):
    """新建、查询、更新、删除一个角色。"""
    headers = auth(token)
    body = {
        "name": "reviewer",
        "display_name": "评审员",
        "prompt": "检查 {{project.requirement}}",
        "tools": ["read_file"],
    }
    created = await client.post("/api/roles", json=body, headers={"Authorization": f"Bearer {token}"})
    assert created.status_code == 201, created.text
    role_id = created.json()["id"]
    assert created.json()["tools"] == ["read_file"]

    listed = await client.get("/api/roles", headers={"Authorization": f"Bearer {token}"})
    assert [r["id"] for r in listed.json()] == [role_id]

    updated = await client.patch(
        f"/api/roles/{role_id}", json={"display_name": "终审"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "终审"
    # 未传的字段保持不变。
    assert updated.json()["name"] == "reviewer"

    deleted = await client.delete(f"/api/roles/{role_id}", headers={"Authorization": f"Bearer {token}"})
    assert deleted.status_code == 204
    assert (await client.get(f"/api/roles/{role_id}", headers={"Authorization": f"Bearer {token}"})).status_code == 404


async def test_duplicate_name_returns_409(client: AsyncClient, token: str):
    """同一用户下重名返回 409。"""
    headers = {"Authorization": f"Bearer {token}"}
    body = {"name": "qa", "display_name": "测试"}
    assert (await client.post("/api/roles", json=body, headers=headers)).status_code == 201
    assert (await client.post("/api/roles", json=body, headers=headers)).status_code == 409


async def test_roles_are_isolated_between_users(client: AsyncClient, token: str, session):
    """其他用户看不到也改不了这个角色。"""
    headers = {"Authorization": f"Bearer {token}"}
    role_id = (await client.post("/api/roles", json={"name": "pm", "display_name": "产品"}, headers=headers)).json()[
        "id"
    ]
    resp = await client.post("/api/auth/register", json={"username": "bob", "password": "secret-password"})
    assert resp.status_code == 201
    other = auth(resp.json()["access_token"])
    assert (await client.get("/api/roles", headers=other)).json() == []
    assert (await client.get(f"/api/roles/{role_id}", headers=other)).status_code == 404
    assert (await client.delete(f"/api/roles/{role_id}", headers=other)).status_code == 404
    # 另一个用户可以使用相同的角色名。
    same_name = await client.post("/api/roles", json={"name": "pm", "display_name": "产品"}, headers=other)
    assert same_name.status_code == 201
    # 草稿工作区下不会因为用户 id 相同而串数据，此处只验证接口层隔离已完成。


async def test_invalid_input_is_rejected(client: AsyncClient, token: str):
    """非 ASCII 角色名和不存在的工具都会被拒绝。"""
    headers = auth(token)
    bad_name = await client.post("/api/roles", json={"name": "评审员", "display_name": "x"}, headers=headers)
    assert bad_name.status_code == 422
    bad_tool = await client.post(
        "/api/roles", json={"name": "dev", "display_name": "x", "tools": ["delete_everything"]}, headers=headers
    )
    assert bad_tool.status_code == 400


async def test_templates_endpoint(client: AsyncClient, token: str):
    """内置模板列表包含 6 个角色，名称全部为 ASCII。"""
    response = await client.get("/api/roles/templates", headers=auth(token))
    assert response.status_code == 200
    names = [r["name"] for r in response.json()]
    assert names == ["pm", "architect", "backend", "frontend", "reviewer", "qa"]
    assert all(r["is_builtin"] for r in response.json())


async def test_tools_endpoint(client: AsyncClient, token: str):
    """工具清单接口返回可用工具。"""
    response = await client.get("/api/roles/tools", headers=auth(token))
    assert response.status_code == 200
    assert set(response.json()) == {"list_files", "read_file", "write_file", "run_cmd"}
