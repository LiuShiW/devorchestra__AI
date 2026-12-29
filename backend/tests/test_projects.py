"""项目接口测试。"""

from tests.conftest import auth


async def test_projects_require_login(client):
    """未登录不能访问项目列表。"""
    assert (await client.get("/api/projects")).status_code == 401


async def test_project_crud(client, token):
    """项目的完整增删改查流程。"""
    headers = auth(token)
    created = await client.post(
        "/api/projects", json={"name": "Demo", "description": "first"}, headers=headers
    )
    assert created.status_code == 201
    project = created.json()
    assert project["status"] == "active"

    listed = await client.get("/api/projects", headers=headers)
    assert [p["id"] for p in listed.json()] == [project["id"]]

    fetched = await client.get(f"/api/projects/{project['id']}", headers=headers)
    assert fetched.json()["name"] == "Demo"

    updated = await client.patch(
        f"/api/projects/{project['id']}", json={"status": "archived"}, headers=headers
    )
    assert updated.json()["status"] == "archived"

    assert (await client.delete(f"/api/projects/{project['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"/api/projects/{project['id']}", headers=headers)).status_code == 404


async def test_project_is_invisible_to_other_users(client, token):
    """用户看不到其他用户的项目。"""
    created = await client.post("/api/projects", json={"name": "Private"}, headers=auth(token))
    project_id = created.json()["id"]

    other = (
        await client.post("/api/auth/register", json={"username": "mallory", "password": "secret-password"})
    ).json()["access_token"]
    assert (await client.get(f"/api/projects/{project_id}", headers=auth(other))).status_code == 404
    assert (await client.get("/api/projects", headers=auth(other))).json() == []


async def test_health(client):
    """健康检查接口返回 ok。"""
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
