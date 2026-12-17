import asyncio
import json
from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.domain.agent import AgentEvent, AgentTurnRequest, ToolExecutor, ToolSchema
from ai_companion.entrypoints.api import create_app


async def _register_user(
    client: AsyncClient,
    *,
    email: str,
    display_name: str,
    password: str = "password123",
) -> None:
    res = await client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert res.status_code == 201


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = ""
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_lines.append(line.removeprefix("data:").strip())
        assert event_name, f"Missing SSE event name in block: {block!r}"
        assert data_lines, f"Missing SSE data in block: {block!r}"
        raw_payload: object = json.loads("\n".join(data_lines))
        assert isinstance(raw_payload, dict)
        payload: dict[str, object] = {
            key: value for key, value in raw_payload.items() if isinstance(key, str)
        }
        events.append((event_name, payload))
    return events


class _ScriptedAgentRunner:
    def __init__(
        self,
        *,
        card_space_id: str,
        delete_space_id: str,
        cancel_space_id: str | None = None,
    ) -> None:
        self.card_space_id = card_space_id
        self.delete_space_id = delete_space_id
        self.cancel_space_id = cancel_space_id
        self.requests: list[AgentTurnRequest] = []
        self.prewarm_calls: list[tuple[str, str, list[ToolSchema]]] = []
        self.prewarm_event = asyncio.Event()
        self.aborted_users: list[str] = []
        self.shutdown_called = False

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        self.requests.append(request)

        if request.thinking_level != "off":
            yield AgentEvent(type="thinking_start")
            yield AgentEvent(type="thinking_end")

        if "think-only" in request.user_message:
            yield AgentEvent(type="token", text="Thought carefully about that.")
            yield AgentEvent(type="done")
            return

        if "cancel-test" in request.user_message and self.cancel_space_id is not None:
            yield AgentEvent(
                type="tool_start",
                tool_name="delete_space",
                tool_label="Proposing workspace removal",
            )
            stage_res = await tool_executor.execute_tool(
                tool_name="delete_space",
                arguments={"space_id": self.cancel_space_id},
            )
            assert stage_res.ok
            yield AgentEvent(
                type="tool_end",
                tool_name="delete_space",
                tool_label=stage_res.summary,
            )
            yield AgentEvent(type="token", text="Ready to remove that workspace when you say so.")
            yield AgentEvent(type="done")
            return

        yield AgentEvent(
            type="tool_start",
            tool_name="create_card",
            tool_label="Creating note card",
        )
        create_res = await tool_executor.execute_tool(
            tool_name="create_card",
            arguments={
                "space_id": self.card_space_id,
                "widget_id": "core.note",
                "title": "Evening Plan",
                "content": "Stretch and read before bed",
            },
        )
        assert create_res.ok
        yield AgentEvent(
            type="tool_end",
            tool_name="create_card",
            tool_label=create_res.summary,
        )

        yield AgentEvent(
            type="tool_start",
            tool_name="set_companion_mood",
            tool_label="Updating mood",
        )
        mood_res = await tool_executor.execute_tool(
            tool_name="set_companion_mood",
            arguments={"mood": "happy", "perch": "window"},
        )
        assert mood_res.ok
        yield AgentEvent(
            type="tool_end",
            tool_name="set_companion_mood",
            tool_label=mood_res.summary,
        )

        yield AgentEvent(
            type="tool_start",
            tool_name="delete_space",
            tool_label="Proposing workspace deletion",
        )
        delete_res = await tool_executor.execute_tool(
            tool_name="delete_space",
            arguments={"space_id": self.delete_space_id},
        )
        assert delete_res.ok
        yield AgentEvent(
            type="tool_end",
            tool_name="delete_space",
            tool_label=delete_res.summary,
        )

        yield AgentEvent(type="token", text="Added Evening Plan ")
        yield AgentEvent(type="token", text="and staged the workspace deletion.")
        yield AgentEvent(type="done")

    async def prewarm(
        self,
        *,
        user_id: str,
        model: str,
        tools: list[ToolSchema],
    ) -> None:
        self.prewarm_calls.append((user_id, model, tools))
        self.prewarm_event.set()

    async def abort_turn(self, *, user_id: str) -> bool:
        self.aborted_users.append(user_id)
        return True

    async def shutdown(self) -> None:
        self.shutdown_called = True


async def test_companion_endpoints_are_public_and_block_traversal(client: AsyncClient) -> None:
    listed = await client.get("/api/companions")
    assert listed.status_code == 200
    companions = listed.json()
    nebi = next((item for item in companions if item["id"] == "nebi"), None)
    assert nebi is not None
    assert nebi["name"] == "Nebi"
    assert nebi["asset_base_url"] == "/api/companions/nebi/assets"

    detail = await client.get("/api/companions/nebi")
    assert detail.status_code == 200
    manifest = detail.json()
    assert manifest["id"] == "nebi"
    assert manifest["name"] == "Nebi"
    assert isinstance(manifest["states"], dict)
    assert "idle" in manifest["states"]
    assert manifest["asset_base_url"] == "/api/companions/nebi/assets"

    asset = await client.get("/api/companions/nebi/assets/idle.png")
    assert asset.status_code == 200
    assert asset.headers["content-type"].startswith("image/png")
    assert asset.content.startswith(b"\x89PNG")

    missing = await client.get("/api/companions/does-not-exist")
    assert missing.status_code == 404

    traversal = await client.get("/api/companions/nebi/assets/../../pyproject.toml")
    assert traversal.status_code == 404

    encoded_traversal = await client.get("/api/companions/nebi/assets/%2e%2e/%2e%2e/pyproject.toml")
    assert encoded_traversal.status_code == 404

    missing_asset = await client.get("/api/companions/nebi/assets/missing.png")
    assert missing_asset.status_code == 404


async def test_preferences_crud_validation_and_user_isolation(test_settings: Settings) -> None:
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_b,
    ):
        assert (await client_a.get("/api/preferences")).status_code == 401

        await _register_user(client_a, email="pref-a@example.com", display_name="User A")
        await _register_user(client_b, email="pref-b@example.com", display_name="User B")

        default_a = await client_a.get("/api/preferences")
        assert default_a.status_code == 200
        body_a = default_a.json()
        assert body_a["active_companion_id"] == "nebi"
        assert body_a["quiet_hours_start"] == "23:00"
        assert body_a["quiet_hours_end"] == "07:00"
        assert body_a["chat_model"] is None

        updated = await client_a.patch(
            "/api/preferences",
            json={
                "quiet_hours_start": "22:30",
                "quiet_hours_end": "06:15",
                "chat_model": "gemini-2.5-flash",
                "heartbeat_model": "gemini-2.5-flash-lite",
            },
        )
        assert updated.status_code == 200
        updated_body = updated.json()
        assert updated_body["active_companion_id"] == "nebi"
        assert updated_body["quiet_hours_start"] == "22:30"
        assert updated_body["quiet_hours_end"] == "06:15"
        assert updated_body["chat_model"] == "gemini-2.5-flash"
        assert updated_body["heartbeat_model"] == "gemini-2.5-flash-lite"

        reloaded_a = await client_a.get("/api/preferences")
        assert reloaded_a.status_code == 200
        assert reloaded_a.json()["quiet_hours_start"] == "22:30"
        assert reloaded_a.json()["chat_model"] == "gemini-2.5-flash"

        default_b = await client_b.get("/api/preferences")
        assert default_b.status_code == 200
        body_b = default_b.json()
        assert body_b["active_companion_id"] == "nebi"
        assert body_b["quiet_hours_start"] == "23:00"
        assert body_b["quiet_hours_end"] == "07:00"
        assert body_b["chat_model"] is None
        assert body_b["heartbeat_model"] is None

        invalid_companion = await client_a.patch(
            "/api/preferences",
            json={"active_companion_id": "nonexistent-companion"},
        )
        assert invalid_companion.status_code in {404, 422}

        invalid_quiet_hours = await client_a.patch(
            "/api/preferences",
            json={"quiet_hours_start": "25:99"},
        )
        assert invalid_quiet_hours.status_code == 422


async def test_multi_trigger_endpoints_and_user_isolation(test_settings: Settings) -> None:
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_b,
    ):
        await _register_user(client_a, email="trig-a@example.com", display_name="User A")
        await _register_user(client_b, email="trig-b@example.com", display_name="User B")

        space_a = (await client_a.get("/api/spaces")).json()[0]
        card_res = await client_a.post(
            f"/api/spaces/{space_a['id']}/cards",
            json={
                "widget_id": "core.checklist",
                "x": 0,
                "y": 0,
                "w": 4,
                "h": 3,
                "config": {
                    "title": "Evening Routine",
                    "items": [
                        {"id": "item-1", "text": "Take vitamins", "done": False},
                        {"id": "item-2", "text": "Stretch", "done": False},
                    ],
                },
            },
        )
        assert card_res.status_code == 201
        card_id = card_res.json()["id"]

        unchecked_res = await client_a.post(
            f"/api/cards/{card_id}/triggers",
            json={
                "label": "Vitamins before bed",
                "item_ref": "item-1",
                "trigger_kind": "unchecked_by",
                "schedule": {"time_hhmm": "21:30"},
                "importance": "normal",
            },
        )
        assert unchecked_res.status_code == 201
        unchecked_trigger = unchecked_res.json()
        assert unchecked_trigger["card_id"] == card_id
        assert unchecked_trigger["trigger_kind"] == "unchecked_by"
        assert unchecked_trigger["enabled"] is True

        interval_res = await client_a.post(
            f"/api/cards/{card_id}/triggers",
            json={
                "label": "Hydration check",
                "trigger_kind": "interval",
                "schedule": {"interval_minutes": 90},
                "importance": "low",
            },
        )
        assert interval_res.status_code == 201
        interval_trigger = interval_res.json()
        assert interval_trigger["card_id"] == card_id
        assert interval_trigger["trigger_kind"] == "interval"
        assert interval_trigger["enabled"] is True

        card_triggers = await client_a.get(f"/api/cards/{card_id}/triggers")
        assert card_triggers.status_code == 200
        assert {item["id"] for item in card_triggers.json()} == {
            unchecked_trigger["id"],
            interval_trigger["id"],
        }

        all_triggers = await client_a.get("/api/triggers")
        assert all_triggers.status_code == 200
        assert {item["id"] for item in all_triggers.json()} == {
            unchecked_trigger["id"],
            interval_trigger["id"],
        }

        toggled = await client_a.patch(
            f"/api/triggers/{unchecked_trigger['id']}",
            json={"enabled": False},
        )
        assert toggled.status_code == 200
        assert toggled.json()["enabled"] is False

        assert (await client_b.get("/api/triggers")).json() == []
        assert (await client_b.get(f"/api/cards/{card_id}/triggers")).status_code == 404
        assert (
            await client_b.post(
                f"/api/cards/{card_id}/triggers",
                json={
                    "label": "Hijack reminder",
                    "trigger_kind": "interval",
                    "schedule": {"interval_minutes": 30},
                },
            )
        ).status_code == 404
        assert (
            await client_b.patch(
                f"/api/triggers/{unchecked_trigger['id']}",
                json={"enabled": True},
            )
        ).status_code == 404
        assert (await client_b.delete(f"/api/triggers/{interval_trigger['id']}")).status_code == 404

        deleted = await client_a.delete(f"/api/triggers/{interval_trigger['id']}")
        assert deleted.status_code == 204

        remaining_card_triggers = (await client_a.get(f"/api/cards/{card_id}/triggers")).json()
        assert [item["id"] for item in remaining_card_triggers] == [unchecked_trigger["id"]]
        assert remaining_card_triggers[0]["enabled"] is False

        remaining_user_triggers = (await client_a.get("/api/triggers")).json()
        assert [item["id"] for item in remaining_user_triggers] == [unchecked_trigger["id"]]


async def test_threads_sse_stream_actions_and_user_isolation(test_settings: Settings) -> None:
    runner = _ScriptedAgentRunner(card_space_id="", delete_space_id="")
    app = create_app(test_settings, agent_runner=runner)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_b,
    ):
        await _register_user(client_a, email="chat-a@example.com", display_name="Alice")
        await _register_user(client_b, email="chat-b@example.com", display_name="Bob")

        home_space = (await client_a.get("/api/spaces")).json()[0]
        extra_space = (await client_a.post("/api/spaces", json={"name": "Archive"})).json()
        cancel_space = (await client_a.post("/api/spaces", json={"name": "Scratch"})).json()
        runner.card_space_id = home_space["id"]
        runner.delete_space_id = extra_space["id"]
        runner.cancel_space_id = cancel_space["id"]

        threads_res = await client_a.get("/api/chat/threads")
        assert threads_res.status_code == 200
        threads = threads_res.json()
        assert len(threads) == 1
        quick_chat = threads[0]
        assert quick_chat["title"] == "Quick Chat"
        assert quick_chat["is_default_quick_chat"] is True

        delete_quick_chat = await client_a.delete(f"/api/chat/threads/{quick_chat['id']}")
        assert delete_quick_chat.status_code == 422

        created_thread = await client_a.post("/api/chat/threads", json={"title": "Planning"})
        assert created_thread.status_code == 201
        thread_id = created_thread.json()["id"]
        assert created_thread.json()["title"] == "Planning"
        assert created_thread.json()["is_default_quick_chat"] is False

        renamed_thread = await client_a.patch(
            f"/api/chat/threads/{thread_id}",
            json={"title": "Evening Planning"},
        )
        assert renamed_thread.status_code == 200
        assert renamed_thread.json()["title"] == "Evening Planning"

        temp_thread = (await client_a.post("/api/chat/threads", json={"title": "Temp"})).json()
        assert (await client_a.delete(f"/api/chat/threads/{temp_thread['id']}")).status_code == 204
        assert (
            await client_a.get(f"/api/chat/threads/{temp_thread['id']}/messages")
        ).status_code == 404

        stream_res = await client_a.post(
            f"/api/chat/threads/{thread_id}/stream",
            json={"content": "Set up my evening card and clean up Archive", "surface": "chat_page"},
        )
        assert stream_res.status_code == 200
        assert stream_res.headers["content-type"].startswith("text/event-stream")

        sse_events = _parse_sse_events(stream_res.text)
        event_names = [name for name, _ in sse_events]
        assert "tool_start" in event_names
        assert "tool_end" in event_names
        assert "companion_signal" in event_names
        assert "token" in event_names
        assert event_names[-1] == "done"

        signal_payload = next(payload for name, payload in sse_events if name == "companion_signal")
        assert signal_payload["mood"] == "happy"
        assert signal_payload["perch"] == "window"

        token_text = "".join(
            str(payload.get("text", "")) for name, payload in sse_events if name == "token"
        )
        assert token_text == "Added Evening Plan and staged the workspace deletion."

        done_payload = sse_events[-1][1]
        assert done_payload["dashboard_mutated"] is True
        turn_obj = done_payload["turn"]
        assert isinstance(turn_obj, dict)
        actions_obj = turn_obj["actions"]
        assert isinstance(actions_obj, list)
        assert len(actions_obj) == 2

        create_action = next(
            action for action in actions_obj if action["action_type"] == "create_card"
        )
        delete_action = next(
            action for action in actions_obj if action["action_type"] == "delete_space"
        )
        assert create_action["status"] == "applied"
        assert create_action["can_undo"] is True
        assert delete_action["status"] == "pending"
        assert delete_action["is_destructive"] is True
        assert delete_action["can_undo"] is False

        create_action_id = str(create_action["id"])
        delete_action_id = str(delete_action["id"])

        cards_after_create = (await client_a.get(f"/api/spaces/{home_space['id']}/cards")).json()
        assert len(cards_after_create) == 1
        assert cards_after_create[0]["config"]["title"] == "Evening Plan"

        spaces_while_pending = (await client_a.get("/api/spaces")).json()
        assert extra_space["id"] in {space["id"] for space in spaces_while_pending}

        # User B isolation checks on User A's thread and actions
        assert (await client_b.get(f"/api/chat/threads/{thread_id}/messages")).status_code == 404
        assert (
            await client_b.post(
                f"/api/chat/threads/{thread_id}/stream",
                json={"content": "Trying to read Alice's thread"},
            )
        ).status_code == 404
        assert (
            await client_b.patch(
                f"/api/chat/threads/{thread_id}",
                json={"title": "Hijacked"},
            )
        ).status_code == 404
        assert (await client_b.delete(f"/api/chat/threads/{thread_id}")).status_code == 404
        assert (
            await client_b.post(f"/api/chat/actions/{delete_action_id}/confirm")
        ).status_code == 404
        assert (
            await client_b.post(f"/api/chat/actions/{delete_action_id}/cancel")
        ).status_code == 404
        assert (
            await client_b.post(f"/api/chat/actions/{create_action_id}/undo")
        ).status_code == 404

        # Undo create_card -> card disappears
        undo_create = await client_a.post(f"/api/chat/actions/{create_action_id}/undo")
        assert undo_create.status_code == 200
        assert undo_create.json()["status"] == "reverted"
        assert undo_create.json()["can_undo"] is False
        assert (await client_a.get(f"/api/spaces/{home_space['id']}/cards")).json() == []

        # Confirm delete_space -> workspace is deleted
        confirm_delete = await client_a.post(f"/api/chat/actions/{delete_action_id}/confirm")
        assert confirm_delete.status_code == 200
        assert confirm_delete.json()["status"] == "applied"
        assert confirm_delete.json()["can_undo"] is True
        spaces_after_confirm = (await client_a.get("/api/spaces")).json()
        assert extra_space["id"] not in {space["id"] for space in spaces_after_confirm}

        # Undo delete_space -> workspace is restored
        undo_delete = await client_a.post(f"/api/chat/actions/{delete_action_id}/undo")
        assert undo_delete.status_code == 200
        assert undo_delete.json()["status"] == "reverted"
        assert undo_delete.json()["can_undo"] is False
        spaces_after_undo = (await client_a.get("/api/spaces")).json()
        restored_space = next(
            (space for space in spaces_after_undo if space["id"] == extra_space["id"]),
            None,
        )
        assert restored_space is not None
        assert restored_space["name"] == "Archive"

        # Cancel flow on a staged destructive action
        cancel_stream = await client_a.post(
            f"/api/chat/threads/{thread_id}/stream",
            json={"content": "cancel-test delete Scratch", "surface": "chat_page"},
        )
        assert cancel_stream.status_code == 200
        cancel_events = _parse_sse_events(cancel_stream.text)
        cancel_done_turn = cancel_events[-1][1]["turn"]
        assert isinstance(cancel_done_turn, dict)
        cancel_actions = cancel_done_turn["actions"]
        assert isinstance(cancel_actions, list)
        cancel_action_id = str(cancel_actions[0]["id"])

        cancelled = await client_a.post(f"/api/chat/actions/{cancel_action_id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["can_undo"] is False
        assert (
            await client_a.post(f"/api/chat/actions/{cancel_action_id}/confirm")
        ).status_code == 422
        assert cancel_space["id"] in {
            space["id"] for space in (await client_a.get("/api/spaces")).json()
        }

        # Thread message history includes persisted actions
        messages = (await client_a.get(f"/api/chat/threads/{thread_id}/messages")).json()
        assert len(messages) == 4
        assert messages[1]["role"] == "assistant"
        assert len(messages[1]["actions"]) == 2
        assert len(messages[1]["tool_badges"]) >= 1

    assert runner.shutdown_called is True


async def test_chat_prewarm_abort_and_think_deeper_streaming(test_settings: Settings) -> None:
    runner = _ScriptedAgentRunner(card_space_id="", delete_space_id="")
    app = create_app(test_settings, agent_runner=runner)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.post("/api/chat/prewarm")).status_code == 401
        assert (await client.post("/api/chat/abort")).status_code == 401

        await _register_user(client, email="prewarm@example.com", display_name="Clara")

        pref_res = await client.patch(
            "/api/preferences",
            json={"chat_model": "gemini-2.5-pro"},
        )
        assert pref_res.status_code == 200

        prewarm_res = await client.post("/api/chat/prewarm")
        assert prewarm_res.status_code == 202
        assert prewarm_res.json() == {"status": "warming"}

        await asyncio.wait_for(runner.prewarm_event.wait(), timeout=2.0)
        assert len(runner.prewarm_calls) == 1
        _, prewarm_model, prewarm_tools = runner.prewarm_calls[0]
        assert prewarm_model == "gemini-2.5-pro"
        assert len(prewarm_tools) == 23

        abort_res = await client.post("/api/chat/abort")
        assert abort_res.status_code == 200
        assert abort_res.json() == {"aborted": True}
        assert len(runner.aborted_users) == 1

        threads = (await client.get("/api/chat/threads")).json()
        thread_id = threads[0]["id"]

        stream_res = await client.post(
            f"/api/chat/threads/{thread_id}/stream",
            json={
                "content": "think-only quick note",
                "surface": "speech_box",
                "think_deeper": True,
                "web_search": False,
            },
        )
        assert stream_res.status_code == 200
        sse_events = _parse_sse_events(stream_res.text)
        event_names = [name for name, _ in sse_events]
        assert "thinking_start" in event_names
        assert "thinking_end" in event_names
        assert event_names.index("thinking_start") < event_names.index("thinking_end")
        assert event_names[-1] == "done"

        assert len(runner.requests) == 1
        assert runner.requests[0].thinking_level == "medium"
        assert len(runner.requests[0].tools) == 22
        assert "web_search" not in {tool.name for tool in runner.requests[0].tools}

    assert runner.shutdown_called is True
