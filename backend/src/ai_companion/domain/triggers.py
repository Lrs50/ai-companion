from datetime import datetime, timedelta
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from ai_companion.domain.errors import ValidationError

TriggerKind = Literal["time_of_day", "interval", "unchecked_by"]
TriggerImportance = Literal["low", "normal", "high"]


class TriggerSchedule(BaseModel):
    time_hhmm: str | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=1440)
    days_of_week: list[int] | None = None


class CardTrigger(BaseModel):
    id: str
    user_id: str
    card_id: str
    label: str
    item_ref: str | None = None
    trigger_kind: TriggerKind
    schedule: TriggerSchedule
    importance: TriggerImportance = "low"
    enabled: bool = True
    last_fired_at: datetime | None = None
    created_at: datetime


class CreateTriggerRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    item_ref: str | None = Field(default=None, max_length=120)
    trigger_kind: TriggerKind
    schedule: TriggerSchedule
    importance: TriggerImportance = "low"
    enabled: bool = True


class UpdateTriggerRequest(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    item_ref: str | None = Field(default=None, max_length=120)
    trigger_kind: TriggerKind | None = None
    schedule: TriggerSchedule | None = None
    importance: TriggerImportance | None = None
    enabled: bool | None = None


def _parse_hhmm(value: str) -> tuple[int, int]:
    if len(value) != 5 or value[2] != ":":
        raise ValidationError("Time must be formatted as HH:MM (24-hour).")
    hour_str, minute_str = value[:2], value[3:]
    if not (hour_str.isdigit() and minute_str.isdigit()):
        raise ValidationError("Time must be formatted as HH:MM (24-hour).")
    hour = int(hour_str)
    minute = int(minute_str)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValidationError("Time must be between 00:00 and 23:59.")
    return hour, minute


def validate_trigger_schedule(kind: TriggerKind, schedule: TriggerSchedule) -> None:
    if schedule.days_of_week is not None:
        if not schedule.days_of_week:
            raise ValidationError("days_of_week cannot be empty when provided.")
        if any(day < 0 or day > 6 for day in schedule.days_of_week):
            raise ValidationError("days_of_week values must be between 0 (Mon) and 6 (Sun).")

    if kind in {"time_of_day", "unchecked_by"}:
        if schedule.time_hhmm is None:
            raise ValidationError(f"Trigger kind '{kind}' requires schedule.time_hhmm.")
        _parse_hhmm(schedule.time_hhmm)
        return

    if schedule.interval_minutes is None:
        raise ValidationError("Trigger kind 'interval' requires schedule.interval_minutes.")
    if not (15 <= schedule.interval_minutes <= 1440):
        raise ValidationError("schedule.interval_minutes must be between 15 and 1440.")


def is_trigger_due(trigger: CardTrigger, *, now: datetime) -> bool:
    if not trigger.enabled:
        return False

    days = trigger.schedule.days_of_week
    if days is not None and now.weekday() not in days:
        return False

    if trigger.trigger_kind == "interval":
        interval_minutes = trigger.schedule.interval_minutes
        if interval_minutes is None:
            return False
        if trigger.last_fired_at is None:
            return True
        return now - trigger.last_fired_at >= timedelta(minutes=interval_minutes)

    if trigger.schedule.time_hhmm is None:
        return False
    try:
        hour, minute = _parse_hhmm(trigger.schedule.time_hhmm)
    except ValidationError:
        return False

    scheduled_today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now < scheduled_today:
        return False
    return not (trigger.last_fired_at is not None and trigger.last_fired_at >= scheduled_today)


class TriggerRepository(Protocol):
    async def list_triggers_for_card(
        self,
        *,
        user_id: str,
        card_id: str,
    ) -> list[CardTrigger]: ...
    async def list_triggers_for_user(self, *, user_id: str) -> list[CardTrigger]: ...
    async def list_user_ids_with_enabled_triggers(self) -> list[str]: ...
    async def get_trigger(self, *, user_id: str, trigger_id: str) -> CardTrigger | None: ...
    async def create_trigger(self, trigger: CardTrigger) -> CardTrigger: ...
    async def update_trigger(self, trigger: CardTrigger) -> CardTrigger: ...
    async def delete_trigger(self, *, user_id: str, trigger_id: str) -> bool: ...
