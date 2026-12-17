import logging
from datetime import datetime, timedelta
from uuid import uuid4

from ai_companion.domain.agent import (
    AgentRunner,
    AgentTurnRequest,
    ToolExecutionResult,
)
from ai_companion.domain.auth import AuthRepository
from ai_companion.domain.companion import CompanionCatalog, CompanionProfile
from ai_companion.domain.dashboard import DashboardCard, DashboardRepository
from ai_companion.domain.extensions import ExtensionRepository
from ai_companion.domain.heartbeat import (
    CompanionEvent,
    CompanionEventRepository,
    DueTriggerCandidate,
    EventOutcome,
    EventPublisher,
    HeartbeatProposal,
    HeartbeatRunResult,
    build_fallback_nudge_message,
    build_heartbeat_system_prompt,
    build_heartbeat_user_prompt,
    build_trigger_candidate,
    evaluate_due_triggers,
    evaluate_interruption_gate,
    is_in_quiet_hours,
    parse_heartbeat_reply,
    topic_for_trigger,
)
from ai_companion.domain.memory import MemoryRepository
from ai_companion.domain.triggers import CardTrigger, TriggerImportance, TriggerRepository
from ai_companion.services.preferences import PreferencesService

logger = logging.getLogger(__name__)


class _NoOpToolExecutor:
    async def execute_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        _ = (tool_name, arguments)
        return ToolExecutionResult(ok=False, summary="Tools are disabled during heartbeat.")


class HeartbeatService:
    def __init__(
        self,
        *,
        auth_repo: AuthRepository,
        dashboard_repo: DashboardRepository,
        memory_repo: MemoryRepository,
        trigger_repo: TriggerRepository,
        event_repo: CompanionEventRepository,
        preferences_service: PreferencesService,
        companion_catalog: CompanionCatalog,
        event_publisher: EventPublisher,
        agent_runner: AgentRunner | None,
        default_heartbeat_model: str,
        extension_repo: ExtensionRepository | None = None,
    ) -> None:
        self._auth_repo = auth_repo
        self._dashboard_repo = dashboard_repo
        self._memory_repo = memory_repo
        self._trigger_repo = trigger_repo
        self._event_repo = event_repo
        self._preferences_service = preferences_service
        self._companion_catalog = companion_catalog
        self._event_publisher = event_publisher
        self._agent_runner = agent_runner
        self._default_heartbeat_model = default_heartbeat_model
        self._extension_repo = extension_repo

    async def list_recent_events(
        self,
        *,
        user_id: str,
        limit: int = 20,
    ) -> list[CompanionEvent]:
        clamped_limit = max(1, min(limit, 100))
        return await self._event_repo.list_recent_events(user_id=user_id, limit=clamped_limit)

    async def record_feedback(
        self,
        *,
        user_id: str,
        event_id: str,
        outcome: EventOutcome,
    ) -> CompanionEvent:
        return await self._event_repo.update_event_outcome(
            user_id=user_id,
            event_id=event_id,
            outcome=outcome,
        )

    async def _load_user_cards(self, user_id: str) -> dict[str, DashboardCard]:
        spaces = await self._dashboard_repo.list_spaces(user_id)
        cards_by_id: dict[str, DashboardCard] = {}
        for space in spaces:
            for card in await self._dashboard_repo.list_cards(user_id=user_id, space_id=space.id):
                cards_by_id[card.id] = card
        return cards_by_id

    def _resolve_companion(self, companion_id: str) -> CompanionProfile:
        profile = self._companion_catalog.get_companion(companion_id)
        if profile is not None:
            return profile
        fallback = self._companion_catalog.get_companion("nebi")
        if fallback is not None:
            return fallback
        return CompanionProfile(
            id="default",
            name="Companion",
            personality_md="You are an observant, helpful desktop companion.",
            asset_base_url="/api/companions/nebi/assets",
            manifest_json={},
        )

    async def _generate_proposal(
        self,
        *,
        user_id: str,
        display_name: str,
        companion: CompanionProfile,
        model: str,
        candidates: list[DueTriggerCandidate],
        primary_candidate: DueTriggerCandidate | None,
        recent_events: list[CompanionEvent],
        now: datetime,
        force: bool,
    ) -> HeartbeatProposal | None:
        if self._agent_runner is None:
            fallback_msg = build_fallback_nudge_message(primary_candidate)
            if primary_candidate is not None:
                return HeartbeatProposal(
                    tier="gentle",
                    topic=topic_for_trigger(primary_candidate.trigger),
                    message=fallback_msg,
                    mood="alert",
                    card_id=primary_candidate.trigger.card_id,
                    trigger_id=primary_candidate.trigger.id,
                )
            return HeartbeatProposal(
                tier="gentle",
                topic="checkin:manual",
                message=fallback_msg,
                mood="happy",
            )

        memories = await self._memory_repo.list_memories(user_id)
        slices = (
            await self._extension_repo.list_world_state_slices(user_id=user_id)
            if self._extension_repo is not None
            else []
        )
        system_prompt = build_heartbeat_system_prompt(
            companion=companion,
            display_name=display_name,
            memories=memories,
            now=now,
        )
        user_prompt = build_heartbeat_user_prompt(
            candidates=candidates,
            recent_events=recent_events,
            now=now,
            extension_summaries=[(s.extension_id, s.summary) for s in slices],
        )
        request = AgentTurnRequest(
            user_id=user_id,
            thread_id=f"heartbeat:{user_id}",
            model=model,
            system_prompt=system_prompt,
            history=[],
            user_message=user_prompt,
            web_search_enabled=False,
            thinking_level="low",
            tools=[],
        )

        chunks: list[str] = []
        try:
            async for event in self._agent_runner.stream_turn(request, _NoOpToolExecutor()):
                if event.type == "token" and event.text:
                    chunks.append(event.text)
                elif event.type == "error":
                    logger.warning(
                        "Heartbeat model returned error for user %s: %s",
                        user_id,
                        event.error,
                    )
                    break
        except Exception:
            logger.exception("Heartbeat runner failed for user %s", user_id)

        raw_reply = "".join(chunks).strip()
        proposal = parse_heartbeat_reply(
            raw_reply,
            primary_candidate=primary_candidate,
            candidates=candidates,
        )
        if proposal is None and force:
            fallback_msg = build_fallback_nudge_message(primary_candidate)
            if primary_candidate is not None:
                return HeartbeatProposal(
                    tier="gentle",
                    topic=topic_for_trigger(primary_candidate.trigger),
                    message=fallback_msg,
                    mood="alert",
                    card_id=primary_candidate.trigger.card_id,
                    trigger_id=primary_candidate.trigger.id,
                )
            return HeartbeatProposal(
                tier="gentle",
                topic="checkin:manual",
                message=fallback_msg,
                mood="happy",
            )
        return proposal

    async def run_for_user(
        self,
        *,
        user_id: str,
        now: datetime,
        force: bool = False,
    ) -> HeartbeatRunResult:
        prefs = await self._preferences_service.get_preferences(user_id=user_id, now=now)
        if not force and is_in_quiet_hours(
            now=now,
            quiet_hours_start=prefs.quiet_hours_start,
            quiet_hours_end=prefs.quiet_hours_end,
        ):
            return HeartbeatRunResult(
                status="quiet_hours",
                evaluated_triggers=0,
                reason="quiet_hours",
            )

        triggers = await self._trigger_repo.list_triggers_for_user(user_id=user_id)
        cards_by_id = await self._load_user_cards(user_id)
        due_candidates = evaluate_due_triggers(triggers, cards_by_id, now=now)

        candidates = due_candidates
        triggered_real_due = bool(due_candidates)
        recent_events = await self._event_repo.list_recent_events(
            user_id=user_id,
            since=now - timedelta(hours=24),
            limit=50,
        )

        extension_insight_mode = False
        if not candidates:
            if not force:
                slices = (
                    await self._extension_repo.list_world_state_slices(user_id=user_id)
                    if self._extension_repo is not None
                    else []
                )
                fresh_slices = [
                    s
                    for s in slices
                    if s.summary.strip() and now - s.updated_at <= timedelta(hours=2)
                ]
                if not fresh_slices:
                    return HeartbeatRunResult(
                        status="no_due_triggers",
                        evaluated_triggers=len(triggers),
                        reason="no_due_triggers",
                    )
                ext_probe = HeartbeatProposal(
                    tier="ambient",
                    topic="extension:insight",
                    message="Extension update check",
                )
                ext_gate = evaluate_interruption_gate(
                    ext_probe,
                    importance="normal",
                    recent_events=recent_events,
                    now=now,
                )
                if not ext_gate.allowed:
                    return HeartbeatRunResult(
                        status="suppressed",
                        evaluated_triggers=len(triggers),
                        reason=ext_gate.reason,
                    )
                extension_insight_mode = True
            else:
                for trigger in triggers:
                    if trigger.enabled and trigger.card_id in cards_by_id:
                        candidates = [
                            build_trigger_candidate(trigger, cards_by_id[trigger.card_id])
                        ]
                        break

        selected_candidate: DueTriggerCandidate | None = None
        if not force and not extension_insight_mode:
            last_reason = "suppressed"
            for candidate in candidates:
                probe = HeartbeatProposal(
                    tier="important" if candidate.trigger.importance == "high" else "gentle",
                    topic=topic_for_trigger(candidate.trigger),
                    message=candidate.trigger.label,
                    card_id=candidate.trigger.card_id,
                    trigger_id=candidate.trigger.id,
                )
                pre_decision = evaluate_interruption_gate(
                    probe,
                    importance=candidate.trigger.importance,
                    recent_events=recent_events,
                    now=now,
                )
                if pre_decision.allowed:
                    selected_candidate = candidate
                    break
                last_reason = pre_decision.reason
            if selected_candidate is None:
                return HeartbeatRunResult(
                    status="suppressed",
                    evaluated_triggers=len(due_candidates),
                    reason=last_reason,
                )
        else:
            selected_candidate = candidates[0] if candidates else None

        user = await self._auth_repo.get_user_by_id(user_id)
        display_name = user.display_name if user is not None else "there"
        companion = self._resolve_companion(prefs.active_companion_id)
        model = prefs.heartbeat_model or self._default_heartbeat_model

        proposal = await self._generate_proposal(
            user_id=user_id,
            display_name=display_name,
            companion=companion,
            model=model,
            candidates=candidates,
            primary_candidate=selected_candidate,
            recent_events=recent_events,
            now=now,
            force=force,
        )
        if proposal is None:
            return HeartbeatRunResult(
                status="silent",
                evaluated_triggers=len(due_candidates),
                reason="heartbeat_ok",
            )
        if extension_insight_mode and proposal.topic == "checkin:manual":
            proposal = proposal.model_copy(update={"topic": "extension:insight"})

        chosen_trigger: CardTrigger | None = None
        if proposal.trigger_id is not None:
            for candidate in candidates:
                if candidate.trigger.id == proposal.trigger_id:
                    chosen_trigger = candidate.trigger
                    break
        if chosen_trigger is None and selected_candidate is not None:
            chosen_trigger = selected_candidate.trigger

        importance: TriggerImportance = (
            chosen_trigger.importance if chosen_trigger is not None else "normal"
        )
        effective_tier = proposal.tier
        gate_reason = "forced"
        if not force:
            decision = evaluate_interruption_gate(
                proposal,
                importance=importance,
                recent_events=recent_events,
                now=now,
            )
            if not decision.allowed:
                return HeartbeatRunResult(
                    status="suppressed",
                    evaluated_triggers=len(due_candidates),
                    reason=decision.reason,
                )
            effective_tier = decision.effective_tier or proposal.tier
            gate_reason = decision.reason

        card_title: str | None = None
        if chosen_trigger is not None and chosen_trigger.card_id in cards_by_id:
            card_title = cards_by_id[chosen_trigger.card_id].config.title

        payload: dict[str, object] = {
            "message": proposal.message,
            "mood": proposal.mood,
            "tier": effective_tier,
            "card_id": proposal.card_id,
            "card_title": card_title,
            "trigger_id": proposal.trigger_id,
            "trigger_label": chosen_trigger.label if chosen_trigger is not None else None,
            "companion_id": companion.id,
            "companion_name": companion.name,
        }
        stored_event = await self._event_repo.create_event(
            CompanionEvent(
                id=str(uuid4()),
                user_id=user_id,
                event_type="companion_nudge",
                topic=proposal.topic,
                tier=effective_tier,
                payload=payload,
                outcome=None,
                created_at=now,
            )
        )

        if chosen_trigger is not None and triggered_real_due:
            updated_trigger = chosen_trigger.model_copy(update={"last_fired_at": now})
            await self._trigger_repo.update_trigger(updated_trigger)

        await self._event_publisher.publish(
            user_id,
            "companion_nudge",
            {
                "event_id": stored_event.id,
                "topic": stored_event.topic,
                "tier": effective_tier,
                "created_at": stored_event.created_at.isoformat(),
                **payload,
            },
        )
        await self._event_publisher.publish(
            user_id,
            "companion_mood",
            {
                "mood": proposal.mood,
                "perch": None,
            },
        )
        return HeartbeatRunResult(
            status="nudged",
            evaluated_triggers=len(due_candidates),
            event=stored_event,
            reason=gate_reason,
        )
