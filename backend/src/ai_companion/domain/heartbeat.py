import json
from datetime import datetime, timedelta
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from ai_companion.domain.companion import CompanionMood, CompanionProfile
from ai_companion.domain.dashboard import DashboardCard
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.memory import UserMemory
from ai_companion.domain.triggers import CardTrigger, TriggerImportance, is_trigger_due

NudgeTier = Literal["ambient", "gentle", "important"]
EventOutcome = Literal["engaged", "dismissed", "ignored", "less_like_this"]
HeartbeatRunStatus = Literal["quiet_hours", "no_due_triggers", "suppressed", "silent", "nudged"]

_IMPORTANCE_RANK: dict[TriggerImportance, int] = {
    "high": 3,
    "normal": 2,
    "low": 1,
}

_MOOD_MAP: dict[str, CompanionMood] = {
    "idle": "idle",
    "happy": "happy",
    "alert": "alert",
    "thinking": "thinking",
    "watching_city": "watching_city",
    "sleeping": "sleeping",
    "talking": "talking",
}
_TIER_MAP: dict[str, NudgeTier] = {
    "ambient": "ambient",
    "gentle": "gentle",
    "important": "important",
}


class CompanionEvent(BaseModel):
    id: str
    user_id: str
    event_type: str
    topic: str | None = None
    tier: NudgeTier | None = None
    payload: dict[str, object] = Field(default_factory=dict)
    outcome: EventOutcome | None = None
    created_at: datetime


class DueTriggerCandidate(BaseModel):
    trigger: CardTrigger
    card_title: str
    card_widget_id: str
    card_summary: str
    item_text: str | None = None


class HeartbeatProposal(BaseModel):
    tier: NudgeTier = "gentle"
    topic: str
    message: str
    mood: CompanionMood = "alert"
    card_id: str | None = None
    trigger_id: str | None = None


class GateDecision(BaseModel):
    allowed: bool
    effective_tier: NudgeTier | None = None
    reason: str


class HeartbeatRunRequest(BaseModel):
    force: bool = False


class HeartbeatRunResult(BaseModel):
    status: HeartbeatRunStatus
    evaluated_triggers: int = 0
    event: CompanionEvent | None = None
    reason: str | None = None


class EventFeedbackRequest(BaseModel):
    outcome: EventOutcome


class CompanionEventRepository(Protocol):
    async def create_event(self, event: CompanionEvent) -> CompanionEvent: ...
    async def get_event(self, *, user_id: str, event_id: str) -> CompanionEvent | None: ...
    async def list_recent_events(
        self,
        *,
        user_id: str,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[CompanionEvent]: ...
    async def update_event_outcome(
        self,
        *,
        user_id: str,
        event_id: str,
        outcome: EventOutcome,
    ) -> CompanionEvent: ...


class EventPublisher(Protocol):
    async def publish(self, user_id: str, event: str, data: dict[str, object]) -> None: ...


def _parse_hhmm_minutes(value: str) -> int | None:
    if len(value) != 5 or value[2] != ":":
        return None
    hour_str, minute_str = value[:2], value[3:]
    if not (hour_str.isdigit() and minute_str.isdigit()):
        return None
    hour = int(hour_str)
    minute = int(minute_str)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def is_in_quiet_hours(
    *,
    now: datetime,
    quiet_hours_start: str | None,
    quiet_hours_end: str | None,
) -> bool:
    if not quiet_hours_start or not quiet_hours_end:
        return False
    start_min = _parse_hhmm_minutes(quiet_hours_start)
    end_min = _parse_hhmm_minutes(quiet_hours_end)
    if start_min is None or end_min is None or start_min == end_min:
        return False

    current_min = now.hour * 60 + now.minute
    if start_min < end_min:
        return start_min <= current_min < end_min
    return current_min >= start_min or current_min < end_min


def _match_unchecked_item(
    card: DashboardCard,
    item_ref: str | None,
) -> tuple[bool, str | None]:
    items = card.config.items or []
    if not items:
        return False, None

    if item_ref:
        needle = item_ref.strip().lower()
        for item in items:
            item_id = item.id.strip().lower()
            item_text = item.text.strip()
            if needle and (item_id == needle or needle in item_text.lower()):
                if not item.done:
                    return True, item_text or item_ref
                return False, None
        return False, None

    for item in items:
        if not item.done:
            return True, item.text.strip() or None
    return False, None


def _summarize_card(card: DashboardCard) -> tuple[str, str]:
    raw_title = card.config.title
    title = (
        raw_title.strip()
        if raw_title and raw_title.strip()
        else ("Checklist" if card.widget_id == "core.checklist" else "Quick Note")
    )
    if card.widget_id == "core.checklist":
        items = card.config.items or []
        remaining = [item.text.strip() for item in items if not item.done and item.text.strip()]
        if remaining:
            preview = ", ".join(remaining[:4])
            return title, f"Unchecked items ({len(remaining)}): {preview}"
        return title, "All checklist items are done."

    content = card.config.content.strip() if card.config.content else ""
    return title, content[:180] if content else "Empty note."


def build_trigger_candidate(
    trigger: CardTrigger,
    card: DashboardCard,
    *,
    item_text: str | None = None,
) -> DueTriggerCandidate:
    title, summary = _summarize_card(card)
    return DueTriggerCandidate(
        trigger=trigger,
        card_title=title,
        card_widget_id=card.widget_id,
        card_summary=summary,
        item_text=item_text,
    )


def evaluate_due_triggers(
    triggers: list[CardTrigger],
    cards_by_id: dict[str, DashboardCard],
    *,
    now: datetime,
) -> list[DueTriggerCandidate]:
    due: list[DueTriggerCandidate] = []
    for trigger in triggers:
        card = cards_by_id.get(trigger.card_id)
        if card is None:
            continue
        if not is_trigger_due(trigger, now=now):
            continue

        item_text: str | None = None
        if trigger.trigger_kind == "unchecked_by":
            is_unchecked, matched_text = _match_unchecked_item(card, trigger.item_ref)
            if not is_unchecked:
                continue
            item_text = matched_text

        due.append(build_trigger_candidate(trigger, card, item_text=item_text))

    due.sort(
        key=lambda candidate: (
            -_IMPORTANCE_RANK.get(candidate.trigger.importance, 1),
            candidate.trigger.created_at,
        )
    )
    return due


def topic_for_trigger(trigger: CardTrigger) -> str:
    return f"trigger:{trigger.id}"


def evaluate_interruption_gate(
    proposal: HeartbeatProposal,
    *,
    importance: TriggerImportance,
    recent_events: list[CompanionEvent],
    now: datetime,
    daily_budget: int = 6,
    quiet_stretch_minutes: int = 120,
) -> GateDecision:
    nudges_24h = [
        event
        for event in recent_events
        if event.event_type == "companion_nudge" and now - event.created_at <= timedelta(hours=24)
    ]

    same_topic_events = [event for event in nudges_24h if event.topic == proposal.topic]
    same_topic_events.sort(key=lambda event: event.created_at, reverse=True)
    if same_topic_events:
        latest_same = same_topic_events[0]
        if latest_same.outcome == "less_like_this":
            return GateDecision(allowed=False, reason="topic_muted_by_feedback")
        if latest_same.outcome in {"dismissed", "ignored"} and now - latest_same.created_at < (
            timedelta(hours=4)
        ):
            return GateDecision(allowed=False, reason="topic_dismissed_cooldown")
        min_topic_gap = timedelta(minutes=20) if importance == "high" else timedelta(minutes=60)
        if now - latest_same.created_at < min_topic_gap:
            return GateDecision(allowed=False, reason="topic_cooldown")

    visible_nudges = [event for event in nudges_24h if event.tier in {"gentle", "important"}]
    if importance == "high":
        if len(visible_nudges) >= daily_budget + 2:
            return GateDecision(allowed=False, reason="daily_budget_reached")
        return GateDecision(
            allowed=True,
            effective_tier="important" if proposal.tier == "important" else "gentle",
            reason="high_importance_allowed",
        )

    if len(visible_nudges) >= daily_budget:
        return GateDecision(allowed=False, reason="daily_budget_reached")

    visible_nudges.sort(key=lambda event: event.created_at, reverse=True)
    minutes_since_last: float | None = None
    if visible_nudges:
        minutes_since_last = (now - visible_nudges[0].created_at).total_seconds() / 60.0

    if importance == "low":
        if minutes_since_last is not None and minutes_since_last < quiet_stretch_minutes:
            return GateDecision(allowed=False, reason="busy_suppress_low")
        return GateDecision(
            allowed=True,
            effective_tier="gentle" if proposal.tier != "ambient" else "ambient",
            reason="quiet_stretch_low_allowed",
        )

    if minutes_since_last is not None and minutes_since_last < 30.0:
        return GateDecision(allowed=False, reason="recent_nudge_spacing")

    return GateDecision(
        allowed=True,
        effective_tier=proposal.tier,
        reason="normal_importance_allowed",
    )


def build_heartbeat_system_prompt(
    *,
    companion: CompanionProfile,
    display_name: str,
    memories: list[UserMemory],
    now: datetime,
) -> str:
    memory_lines = [
        f"### {memory.category}\n{memory.content_md.strip()}"
        for memory in memories
        if memory.content_md.strip()
    ]
    memories_section = "\n\n".join(memory_lines) if memory_lines else "No saved memories yet."

    return "\n\n".join(
        [
            companion.personality_md.strip(),
            (
                "## Proactive Check-In Rules\n"
                "- You are deciding whether to send a brief, helpful nudge to the user.\n"
                "- Reply in plain text inside JSON only, never use markdown formatting, em dashes, "
                "or double dashes.\n"
                "- Keep the message natural, direct, and 1 to 2 short sentences.\n"
                "- If nothing actually needs mentioning right now, reply with exactly: "
                "HEARTBEAT_OK\n"
                "- Otherwise reply with a compact JSON object only:\n"
                '  {"message": "...", "mood": "alert", "tier": "gentle", "trigger_id": "..."}'
            ),
            (
                "## Current Context\n"
                f"- Companion: {companion.name}\n"
                f"- User: {display_name}\n"
                f"- Current timestamp: {now.isoformat()}"
            ),
            f"## Saved User Memories\n{memories_section}",
        ]
    )


def build_heartbeat_user_prompt(
    *,
    candidates: list[DueTriggerCandidate],
    recent_events: list[CompanionEvent],
    now: datetime,
    extension_summaries: list[tuple[str, str]] | None = None,
) -> str:
    candidate_lines: list[str] = []
    for candidate in candidates:
        item_note = f" | Unchecked item: {candidate.item_text}" if candidate.item_text else ""
        candidate_lines.append(
            f"- trigger_id={candidate.trigger.id} | importance={candidate.trigger.importance} "
            f"| kind={candidate.trigger.trigger_kind} | label={candidate.trigger.label} "
            f"| card={candidate.card_title} ({candidate.card_summary}){item_note}"
        )

    recent_lines: list[str] = []
    for event in recent_events[:6]:
        if event.event_type != "companion_nudge":
            continue
        age_min = max(0, int((now - event.created_at).total_seconds() // 60))
        msg = str(event.payload.get("message", ""))[:100]
        outcome = event.outcome or "unanswered"
        recent_lines.append(f"- {age_min}m ago ({outcome}): {msg}")

    history_block = "\n".join(recent_lines) if recent_lines else "No recent nudges sent."
    candidates_block = "\n".join(candidate_lines) if candidate_lines else "Manual check-in."
    ext_section = ""
    if extension_summaries:
        ext_lines = [
            f"- {ext_id}: {summary.strip()}"
            for ext_id, summary in extension_summaries
            if summary.strip()
        ]
        if ext_lines:
            ext_section = "\n\nConnected extension status:\n" + "\n".join(ext_lines)
    return (
        "Due reminder candidates:\n"
        f"{candidates_block}"
        f"{ext_section}\n\n"
        "Recent nudges you already sent:\n"
        f"{history_block}\n\n"
        "Pick the single best reminder to mention right now (or reply HEARTBEAT_OK if better to "
        "stay quiet)."
    )


def build_fallback_nudge_message(candidate: DueTriggerCandidate | None) -> str:
    if candidate is None:
        return "Just checking in. Everything on your dashboard is quiet for now."
    if candidate.trigger.trigger_kind == "unchecked_by" and candidate.item_text:
        return (
            f"You still haven't checked off '{candidate.item_text}' on {candidate.card_title}. "
            "Don't leave it hanging all evening."
        )
    return f"Quick reminder about '{candidate.trigger.label}' on {candidate.card_title}."


def parse_heartbeat_reply(
    raw_text: str,
    *,
    primary_candidate: DueTriggerCandidate | None,
    candidates: list[DueTriggerCandidate],
) -> HeartbeatProposal | None:
    cleaned = raw_text.strip()
    if not cleaned or cleaned.upper() == "HEARTBEAT_OK":
        return None

    candidate_by_id = {candidate.trigger.id: candidate for candidate in candidates}
    parsed: dict[str, object] | None = None
    json_blob = cleaned
    if "{" in cleaned and "}" in cleaned:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < end:
            json_blob = cleaned[start : end + 1]
    try:
        loaded = json.loads(json_blob)
        if isinstance(loaded, dict):
            parsed = loaded
    except json.JSONDecodeError:
        parsed = None

    if parsed is not None:
        raw_message = parsed.get("message")
        message = raw_message.strip() if isinstance(raw_message, str) else ""
        if not message or message.upper() == "HEARTBEAT_OK":
            return None
        raw_trigger_id = parsed.get("trigger_id")
        chosen = (
            candidate_by_id.get(raw_trigger_id)
            if isinstance(raw_trigger_id, str)
            else primary_candidate
        ) or primary_candidate

        raw_mood = parsed.get("mood")
        mood: CompanionMood = (
            _MOOD_MAP.get(raw_mood, "alert") if isinstance(raw_mood, str) else "alert"
        )
        raw_tier = parsed.get("tier")
        tier: NudgeTier = (
            _TIER_MAP.get(raw_tier, "gentle") if isinstance(raw_tier, str) else "gentle"
        )
    else:
        message = cleaned[:280]
        chosen = primary_candidate
        mood = "alert"
        tier = "gentle"

    if chosen is not None:
        return HeartbeatProposal(
            tier=tier,
            topic=topic_for_trigger(chosen.trigger),
            message=message,
            mood=mood,
            card_id=chosen.trigger.card_id,
            trigger_id=chosen.trigger.id,
        )

    return HeartbeatProposal(
        tier=tier,
        topic="checkin:manual",
        message=message,
        mood=mood,
    )


def validate_quiet_hours_pair(start_hhmm: str | None, end_hhmm: str | None) -> None:
    if start_hhmm is not None and _parse_hhmm_minutes(start_hhmm) is None:
        raise ValidationError("quiet_hours_start must be formatted as HH:MM (24-hour).")
    if end_hhmm is not None and _parse_hhmm_minutes(end_hhmm) is None:
        raise ValidationError("quiet_hours_end must be formatted as HH:MM (24-hour).")
