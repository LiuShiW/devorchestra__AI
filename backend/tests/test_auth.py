"""认证接口测试。"""

async def test_register_returns_token(client):
    """注册成功返回令牌，且响应里不包含密码。"""
    resp = await client.post("/api/auth/register", json={"username": "alice", "password": "secret-password"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["username"] == "alice"
    assert "password" not in body["user"]


async def test_duplicate_username_is_rejected(client):
    """重复用户名返回 409。"""
    body = {"username": "alice", "password": "secret-password"}
    assert (await client.post("/api/auth/register", json=body)).status_code == 201
    resp = await client.post("/api/auth/register", json=body)
    assert resp.status_code == 409


async def test_weak_username_is_rejected(client):
    """不符合用户名规则的请求返回 422。"""
    resp = await client.post("/api/auth/register", json={"username": "a", "password": "secret-password"})
    assert resp.status_code == 422


async def test_login(client):
    """正确密码登录成功，错误密码返回 401。"""
    await client.post("/api/auth/register", json={"username": "alice", "password": "secret-password"})
    ok = await client.post("/api/auth/login", json={"username": "alice", "password": "secret-password"})
    assert ok.status_code == 200
    bad = await client.post("/api/auth/login", json={"username": "alice", "password": "wrong-password"})
    assert bad.status_code == 401


async def test_me_requires_valid_token(client, token):
    """/me 接口：无令牌或无效令牌返回 401，有效令牌返回用户信息。"""
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": "Bearer bad"})).status_code == 401
    resp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["username"] == "alice"


async def test_password_is_not_stored_in_plain_text(session, client):
    """数据库里保存的是密码哈希而不是明文。"""
    await client.post("/api/auth/register", json={"username": "bob", "password": "secret-password"})
    from sqlalchemy import select

    from app.models.user import User

    user = await session.scalar(select(User).where(User.username == "bob"))
    assert "secret-password" not in user.password_hash
