from httpx import AsyncClient


async def _register_default(client: AsyncClient) -> str:
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "lucas@example.com",
            "password": "password123",
            "display_name": "Lucas",
        },
    )
    assert res.status_code == 201
    spaces = (await client.get("/api/spaces")).json()
    return str(spaces[0]["id"])


async def test_spaces_and_cards_crud_and_layout(client: AsyncClient) -> None:
    home_id = await _register_default(client)

    cannot_delete_last = await client.delete(f"/api/spaces/{home_id}")
    assert cannot_delete_last.status_code == 422

    created_space = await client.post("/api/spaces", json={"name": "Fitness"})
    assert created_space.status_code == 201
    fitness_id = created_space.json()["id"]

    renamed = await client.patch(f"/api/spaces/{fitness_id}", json={"name": "Training"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Training"

    note_res = await client.post(
        f"/api/spaces/{home_id}/cards",
        json={
            "widget_id": "core.note",
            "x": 0,
            "y": 0,
            "w": 4,
            "h": 3,
            "config": {"title": "Scratchpad", "content": "Warm dusk ideas"},
        },
    )
    assert note_res.status_code == 201
    note_card = note_res.json()
    assert note_card["config"]["title"] == "Scratchpad"

    checklist_res = await client.post(
        f"/api/spaces/{home_id}/cards",
        json={
            "widget_id": "core.checklist",
            "x": 4,
            "y": 0,
            "w": 4,
            "h": 3,
            "config": {
                "title": "Evening",
                "items": [{"id": "1", "text": "Stretch", "done": False}],
            },
        },
    )
    assert checklist_res.status_code == 201
    checklist_card = checklist_res.json()

    oob = await client.post(
        f"/api/spaces/{home_id}/cards",
        json={"widget_id": "core.memory", "x": 10, "y": 0, "w": 4, "h": 3},
    )
    assert oob.status_code == 422

    layout = await client.put(
        f"/api/spaces/{home_id}/layout",
        json={
            "items": [
                {"id": note_card["id"], "x": 6, "y": 1, "w": 6, "h": 4},
                {"id": checklist_card["id"], "x": 0, "y": 0, "w": 6, "h": 3},
            ]
        },
    )
    assert layout.status_code == 200
    by_id = {c["id"]: c for c in layout.json()}
    assert by_id[note_card["id"]]["x"] == 6
    assert by_id[note_card["id"]]["w"] == 6

    updated_note = await client.patch(
        f"/api/cards/{note_card['id']}",
        json={"config": {"title": "Scratchpad", "content": "Updated text"}},
    )
    assert updated_note.status_code == 200
    assert updated_note.json()["config"]["content"] == "Updated text"

    assert (await client.delete(f"/api/cards/{checklist_card['id']}")).status_code == 204
    assert len((await client.get(f"/api/spaces/{home_id}/cards")).json()) == 1
    assert (await client.delete(f"/api/spaces/{fitness_id}")).status_code == 204


async def test_memories_and_stub_chat(client: AsyncClient) -> None:
    await _register_default(client)

    initial_memories = (await client.get("/api/memories")).json()
    assert [m["category"] for m in initial_memories] == ["profile"]

    saved = await client.put(
        "/api/memories/Profile",
        json={"content_md": "- Prefers quiet evenings\n- Trains 4x/week"},
    )
    assert saved.status_code == 200
    assert saved.json()["category"] == "profile"
    assert "quiet evenings" in saved.json()["content_md"]

    bad_cat = await client.put("/api/memories/bad!category", json={"content_md": "nope"})
    assert bad_cat.status_code == 422

    turn = await client.post("/api/chat/messages", json={"content": "Hey there!"})
    assert turn.status_code == 201
    body = turn.json()
    assert body["user_message"]["role"] == "user"
    assert body["assistant_message"]["role"] == "assistant"
    assert "Lucas" in body["assistant_message"]["content"]

    history = (await client.get("/api/chat/messages")).json()
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[1]["role"] == "assistant"
