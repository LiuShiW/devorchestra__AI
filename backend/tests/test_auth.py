

async def test_register_returns_token(client):
    resp = await client.post("/api/auth/register", json={"username": "alice", "password": "secret-password"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["username"] == "alice"
    assert "password" not in body["user"]


async def test_duplicate_username_is_rejected(client):
    body = {"username": "alice", "password": "secret-password"}
    assert (await client.post("/api/auth/register", json=body)).status_code == 201
    resp = await client.post("/api/auth/register", json=body)
    assert resp.status_code == 409


async def test_weak_username_is_rejected(client):
    resp = await client.post("/api/auth/register", json={"username": "a", "password": "secret-password"})
    assert resp.status_code == 422


async def test_login(client):
    await client.post("/api/auth/register", json={"username": "alice", "password": "secret-password"})
    ok = await client.post("/api/auth/login", json={"username": "alice", "password": "secret-password"})
    assert ok.status_code == 200
    bad = await client.post("/api/auth/login", json={"username": "alice", "password": "wrong-password"})
    assert bad.status_code == 401


async def test_me_requires_valid_token(client, token):
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": "Bearer bad"})).status_code == 401
    resp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["username"] == "alice"


async def test_password_is_not_stored_in_plain_text(session, client):
    await client.post("/api/auth/register", json={"username": "bob", "password": "secret-password"})
    from sqlalchemy import select

    from app.models.user import User

    user = await session.scalar(select(User).where(User.username == "bob"))
    assert "secret-password" not in user.password_hash
