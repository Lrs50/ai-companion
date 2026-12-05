from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.entrypoints.api import create_app
from ai_companion.entrypoints.cli import seed_dev_user


async def test_register_me_logout_login_flow(client: AsyncClient) -> None:
    unauth = await client.get("/api/auth/me")
    assert unauth.status_code == 401

    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "Alice@Example.com",
            "password": "strongpassword",
            "display_name": "Alice",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["email"] == "alice@example.com"
    assert reg.json()["user"]["display_name"] == "Alice"
    set_cookie = reg.headers.get("set-cookie", "")
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()

    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "alice@example.com"

    spaces = await client.get("/api/spaces")
    assert spaces.status_code == 200
    assert [space["name"] for space in spaces.json()] == ["Home"]

    duplicate = await client.post(
        "/api/auth/register",
        json={
            "email": "alice@example.com",
            "password": "anotherpassword",
            "display_name": "Alice 2",
        },
    )
    assert duplicate.status_code == 409

    logout = await client.post("/api/auth/logout")
    assert logout.status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401

    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    good_login = await client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "strongpassword"},
    )
    assert good_login.status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_multi_user_isolation(test_settings: Settings) -> None:
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_b,
    ):
        assert (
            await client_a.post(
                "/api/auth/register",
                json={"email": "a@example.com", "password": "password123", "display_name": "A"},
            )
        ).status_code == 201
        assert (
            await client_b.post(
                "/api/auth/register",
                json={"email": "b@example.com", "password": "password123", "display_name": "B"},
            )
        ).status_code == 201

        space_a = (await client_a.get("/api/spaces")).json()[0]
        card_a = (
            await client_a.post(
                f"/api/spaces/{space_a['id']}/cards",
                json={"widget_id": "core.note", "config": {"content": "secret note"}},
            )
        ).json()
        await client_a.put("/api/memories/profile", json={"content_md": "Alice secret memory"})
        await client_a.post("/api/chat/messages", json={"content": "Private chat from Alice"})

        assert (await client_b.get(f"/api/spaces/{space_a['id']}/cards")).status_code == 404
        assert (
            await client_b.patch(f"/api/spaces/{space_a['id']}", json={"name": "Hijacked"})
        ).status_code == 404
        assert (await client_b.delete(f"/api/spaces/{space_a['id']}")).status_code == 404
        assert (
            await client_b.patch(f"/api/cards/{card_a['id']}", json={"x": 2})
        ).status_code == 404
        assert (await client_b.delete(f"/api/cards/{card_a['id']}")).status_code == 404

        memories_b = (await client_b.get("/api/memories")).json()
        assert all("Alice" not in mem["content_md"] for mem in memories_b)
        assert (await client_b.get("/api/chat/messages")).json() == []


async def test_seed_dev_user_is_idempotent(test_settings: Settings) -> None:
    created_first = await seed_dev_user(settings=test_settings)
    created_second = await seed_dev_user(settings=test_settings)
    assert created_first is True
    assert created_second is False
