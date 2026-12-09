from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport

from ai_companion.adapters.settings import Settings
from ai_companion.domain.agent import AgentEvent, AgentTurnRequest, ToolExecutor
from ai_companion.domain.dashboard import CardConfig, ChecklistItem, DashboardCard
from ai_companion.domain.heartbeat import (
    CompanionEvent,
    HeartbeatProposal,
    evaluate_due_triggers,
    evaluate_interruption_gate,
    is_in_quiet_hours,
    parse_heartbeat_reply,
)
from ai_companion.domain.triggers import CardTrigger, TriggerSchedule
from ai_companion.entrypoints.api import create_app


class _CountingAgentRunner:
    def __init__(self, reply_text: str) -> None:
        self.reply_text = reply_text
        self.calls: list[AgentTurnRequest] = []

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        _ = tool_executor
        self.calls.append(request)
        yield AgentEvent(type="token", text=self.reply_text)
        yield AgentEvent(type="done")

    async def prewarm(self, **kwargs: object) -> None:
        _ = kwargs

    async def abort_turn(self, *, user_id: str) -> bool:
        _ = user_id
        return False

    async def shutdown(self) -> None:
        return None


def _make_card(card_id: str, items: list[ChecklistItem]) -> DashboardCard:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    return DashboardCard(
        id=card_id,
        user_id="user-1",
        space_id="space-1",
        widget_id="core.checklist",
        x=0,
        y=0,
        w=4,
        h=3,
        config=CardConfig(title="Today's Tasks", items=items),
        created_at=now,
        updated_at=now,
    )


def test_quiet_hours_overnight_and_daytime() -> None:
    late = datetime(2026, 12, 8, 23, 30, tzinfo=UTC)
    early = datetime(2026, 12, 9, 6, 45, tzinfo=UTC)
    midday = datetime(2026, 12, 8, 14, 0, tzinfo=UTC)

    assert is_in_quiet_hours(now=late, quiet_hours_start="23:00", quiet_hours_end="07:00") is True
    assert is_in_quiet_hours(now=early, quiet_hours_start="23:00", quiet_hours_end="07:00") is True
    assert (
        is_in_quiet_hours(now=midday, quiet_hours_start="23:00", quiet_hours_end="07:00") is False
    )
    assert is_in_quiet_hours(now=midday, quiet_hours_start="13:00", quiet_hours_end="15:00") is True
    assert is_in_quiet_hours(now=late, quiet_hours_start=None, quiet_hours_end=None) is False


def test_evaluate_due_triggers_respects_unchecked_items_and_priority() -> None:
    now = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
    card = _make_card(
        "card-1",
        [
            ChecklistItem(id="i1", text="Drink water", done=True),
            ChecklistItem(id="i2", text="Bike ride before sunset", done=False),
        ],
    )
    done_trigger = CardTrigger(
        id="t-done",
        user_id="user-1",
        card_id="card-1",
        label="Water check",
        item_ref="Drink water",
        trigger_kind="unchecked_by",
        schedule=TriggerSchedule(time_hhmm="17:30"),
        importance="normal",
        enabled=True,
        created_at=now - timedelta(hours=4),
    )
    unchecked_trigger = CardTrigger(
        id="t-bike",
        user_id="user-1",
        card_id="card-1",
        label="Bike ride",
        item_ref="Bike ride",
        trigger_kind="unchecked_by",
        schedule=TriggerSchedule(time_hhmm="17:30"),
        importance="low",
        enabled=True,
        created_at=now - timedelta(hours=3),
    )
    urgent_trigger = CardTrigger(
        id="t-urgent",
        user_id="user-1",
        card_id="card-1",
        label="Evening stretch",
        trigger_kind="interval",
        schedule=TriggerSchedule(interval_minutes=60),
        importance="high",
        enabled=True,
        created_at=now - timedelta(hours=2),
    )

    due = evaluate_due_triggers(
        [done_trigger, unchecked_trigger, urgent_trigger],
        {"card-1": card},
        now=now,
    )
    assert [candidate.trigger.id for candidate in due] == ["t-urgent", "t-bike"]
    assert due[1].item_text == "Bike ride before sunset"


def test_interruption_gate_allows_low_in_quiet_stretch_and_suppresses_when_busy() -> None:
    now = datetime(2026, 12, 8, 16, 0, tzinfo=UTC)
    proposal = HeartbeatProposal(
        tier="gentle",
        topic="trigger:water",
        message="Have a glass of water.",
        mood="alert",
    )

    quiet_decision = evaluate_interruption_gate(
        proposal,
        importance="low",
        recent_events=[],
        now=now,
    )
    assert quiet_decision.allowed is True
    assert quiet_decision.reason == "quiet_stretch_low_allowed"

    recent_other = CompanionEvent(
        id="ev-1",
        user_id="user-1",
        event_type="companion_nudge",
        topic="trigger:other",
        tier="gentle",
        payload={"message": "Earlier nudge"},
        outcome=None,
        created_at=now - timedelta(minutes=45),
    )
    busy_decision = evaluate_interruption_gate(
        proposal,
        importance="low",
        recent_events=[recent_other],
        now=now,
    )
    assert busy_decision.allowed is False
    assert busy_decision.reason == "busy_suppress_low"

    old_other = recent_other.model_copy(update={"created_at": now - timedelta(minutes=150)})
    quiet_again = evaluate_interruption_gate(
        proposal,
        importance="low",
        recent_events=[old_other],
        now=now,
    )
    assert quiet_again.allowed is True


def test_interruption_gate_honors_feedback_and_daily_budget() -> None:
    now = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
    proposal = HeartbeatProposal(
        tier="gentle",
        topic="trigger:water",
        message="Have some water.",
        mood="alert",
    )
    muted_event = CompanionEvent(
        id="ev-muted",
        user_id="user-1",
        event_type="companion_nudge",
        topic="trigger:water",
        tier="gentle",
        payload={"message": "Water"},
        outcome="less_like_this",
        created_at=now - timedelta(hours=5),
    )
    muted = evaluate_interruption_gate(
        proposal,
        importance="normal",
        recent_events=[muted_event],
        now=now,
    )
    assert muted.allowed is False
    assert muted.reason == "topic_muted_by_feedback"

    six_events = [
        CompanionEvent(
            id=f"ev-{idx}",
            user_id="user-1",
            event_type="companion_nudge",
            topic=f"trigger:other-{idx}",
            tier="gentle",
            payload={"message": "hi"},
            outcome="engaged",
            created_at=now - timedelta(hours=idx + 1),
        )
        for idx in range(6)
    ]
    capped = evaluate_interruption_gate(
        proposal,
        importance="normal",
        recent_events=six_events,
        now=now,
    )
    assert capped.allowed is False
    assert capped.reason == "daily_budget_reached"

    high_override = evaluate_interruption_gate(
        proposal.model_copy(update={"tier": "important"}),
        importance="high",
        recent_events=six_events,
        now=now,
    )
    assert high_override.allowed is True


def test_parse_heartbeat_reply_handles_ok_and_json() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    card = _make_card("card-1", [ChecklistItem(id="i1", text="Bike ride", done=False)])
    trigger = CardTrigger(
        id="t1",
        user_id="user-1",
        card_id="card-1",
        label="Bike ride",
        trigger_kind="interval",
        schedule=TriggerSchedule(interval_minutes=60),
        importance="low",
        enabled=True,
        created_at=now,
    )
    due = evaluate_due_triggers([trigger], {"card-1": card}, now=now)
    assert parse_heartbeat_reply("HEARTBEAT_OK", primary_candidate=due[0], candidates=due) is None

    reply_json = (
        '{"message": "Go take that bike ride.", '
        '"mood": "alert", "tier": "gentle", "trigger_id": "t1"}'
    )
    parsed = parse_heartbeat_reply(
        reply_json,
        primary_candidate=due[0],
        candidates=due,
    )
    assert parsed is not None
    assert parsed.message == "Go take that bike ride."
    assert parsed.trigger_id == "t1"


@pytest.mark.asyncio
async def test_heartbeat_api_lifecycle_and_tenant_isolation(tmp_path: Path) -> None:
    db_path = (tmp_path / "heartbeat_test.db").as_posix()
    settings = Settings(database_url=f"sqlite+aiosqlite:///{db_path}")
    runner_reply = (
        '{"message": "Grab a glass of water before you get stuck staring at the screen.", '
        '"mood": "alert", "tier": "gentle"}'
    )
    runner = _CountingAgentRunner(runner_reply)
    app = create_app(
        settings=settings,
        auto_create_tables=True,
        agent_runner=runner,
        enable_scheduler=False,
    )

    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client_a,
    ):
        reg_a = await client_a.post(
            "/api/auth/register",
            json={
                "email": "alice@test.local",
                "display_name": "Alice",
                "password": "password123",
            },
        )
        assert reg_a.status_code == 201

        pref_res = await client_a.patch(
            "/api/preferences",
            json={"quiet_hours_start": None, "quiet_hours_end": None},
        )
        assert pref_res.status_code == 200

        idle_res = await client_a.post("/api/heartbeat/run", json={"force": False})
        assert idle_res.status_code == 200
        assert idle_res.json()["status"] == "no_due_triggers"
        assert len(runner.calls) == 0

        spaces = (await client_a.get("/api/spaces")).json()
        space_id = spaces[0]["id"]
        card_res = await client_a.post(
            f"/api/spaces/{space_id}/cards",
            json={
                "widget_id": "core.checklist",
                "x": 0,
                "y": 0,
                "w": 4,
                "h": 3,
                "config": {
                    "title": "Health",
                    "items": [{"id": "w1", "text": "Drink water", "done": False}],
                },
            },
        )
        assert card_res.status_code == 201
        card_id = card_res.json()["id"]

        trig_res = await client_a.post(
            f"/api/cards/{card_id}/triggers",
            json={
                "label": "Drink water",
                "trigger_kind": "interval",
                "schedule": {"interval_minutes": 120},
                "importance": "low",
                "enabled": True,
            },
        )
        assert trig_res.status_code == 201

        run_res = await client_a.post("/api/heartbeat/run", json={"force": False})
        assert run_res.status_code == 200
        run_body = run_res.json()
        assert run_body["status"] == "nudged"
        assert len(runner.calls) == 1
        event_id = run_body["event"]["id"]
        assert "water" in run_body["event"]["payload"]["message"].lower()

        recent_res = await client_a.get("/api/events/recent")
        assert recent_res.status_code == 200
        assert len(recent_res.json()) == 1
        assert recent_res.json()[0]["id"] == event_id

        fb_res = await client_a.post(
            f"/api/events/{event_id}/feedback",
            json={"outcome": "less_like_this"},
        )
        assert fb_res.status_code == 200
        assert fb_res.json()["outcome"] == "less_like_this"

        again_res = await client_a.post("/api/heartbeat/run", json={"force": False})
        assert again_res.status_code == 200
        assert again_res.json()["status"] == "no_due_triggers"
        assert len(runner.calls) == 1

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client_b:
            reg_b = await client_b.post(
                "/api/auth/register",
                json={
                    "email": "bob@test.local",
                    "display_name": "Bob",
                    "password": "password123",
                },
            )
            assert reg_b.status_code == 201

            bob_events = await client_b.get("/api/events/recent")
            assert bob_events.status_code == 200
            assert bob_events.json() == []

            bob_fb = await client_b.post(
                f"/api/events/{event_id}/feedback",
                json={"outcome": "dismissed"},
            )
            assert bob_fb.status_code == 404
