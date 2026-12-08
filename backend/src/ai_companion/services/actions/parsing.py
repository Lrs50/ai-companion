import uuid

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from ai_companion.domain.dashboard import (
    CORE_WIDGET_IDS,
    GRID_COLUMNS,
    ChecklistItem,
    CoreWidgetId,
)
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.memory import normalize_category
from ai_companion.domain.triggers import (
    TriggerImportance,
    TriggerKind,
    TriggerSchedule,
)

_CORE_WIDGET_ADAPTER: TypeAdapter[CoreWidgetId] = TypeAdapter(CoreWidgetId)
_TRIGGER_KIND_ADAPTER: TypeAdapter[TriggerKind] = TypeAdapter(TriggerKind)
_TRIGGER_IMPORTANCE_ADAPTER: TypeAdapter[TriggerImportance] = TypeAdapter(TriggerImportance)


def require_str(params: dict[str, object], key: str, *, max_length: int | None = None) -> str:
    raw = params.get(key)
    if not isinstance(raw, str):
        raise ValidationError(f"Parameter '{key}' must be a string.")
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError(f"Parameter '{key}' cannot be empty.")
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationError(f"Parameter '{key}' cannot exceed {max_length} characters.")
    return cleaned


def optional_str(
    params: dict[str, object],
    key: str,
    *,
    max_length: int | None = None,
) -> str | None:
    raw = params.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"Parameter '{key}' must be a string.")
    cleaned = raw.strip()
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationError(f"Parameter '{key}' cannot exceed {max_length} characters.")
    return cleaned


def optional_int(params: dict[str, object], key: str) -> int | None:
    raw = params.get(key)
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValidationError(f"Parameter '{key}' must be an integer.")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float) and raw.is_integer():
        return int(raw)
    raise ValidationError(f"Parameter '{key}' must be an integer.")


def optional_bool(params: dict[str, object], key: str) -> bool | None:
    raw = params.get(key)
    if raw is None:
        return None
    if not isinstance(raw, bool):
        raise ValidationError(f"Parameter '{key}' must be a boolean.")
    return raw


def validate_card_bounds(*, x: int, y: int, w: int, h: int) -> None:
    if not (0 <= x < GRID_COLUMNS):
        raise ValidationError(f"Card x must be between 0 and {GRID_COLUMNS - 1}.")
    if not (0 <= y <= 200):
        raise ValidationError("Card y must be between 0 and 200.")
    if not (2 <= w <= GRID_COLUMNS):
        raise ValidationError(f"Card w must be between 2 and {GRID_COLUMNS}.")
    if not (1 <= h <= 20):
        raise ValidationError("Card h must be between 1 and 20.")
    if x + w > GRID_COLUMNS:
        raise ValidationError(f"Card x + w ({x + w}) exceeds {GRID_COLUMNS} grid columns.")


def parse_checklist_items(raw: object) -> list[ChecklistItem]:
    if not isinstance(raw, list):
        raise ValidationError("Checklist items must be a list.")
    items: list[ChecklistItem] = []
    for entry in raw:
        if isinstance(entry, str):
            text = entry.strip()
            if text:
                items.append(ChecklistItem(id=str(uuid.uuid4()), text=text, done=False))
        elif isinstance(entry, dict):
            text_val = entry.get("text")
            if not isinstance(text_val, str) or not text_val.strip():
                raise ValidationError("Each checklist item must include non-empty text.")
            id_val = entry.get("id")
            item_id = (
                id_val.strip() if isinstance(id_val, str) and id_val.strip() else str(uuid.uuid4())
            )
            done_val = entry.get("done", False)
            if not isinstance(done_val, bool):
                raise ValidationError("Checklist item 'done' must be a boolean.")
            items.append(ChecklistItem(id=item_id, text=text_val.strip(), done=done_val))
        else:
            raise ValidationError("Each checklist item must be a string or object.")
    return items


def parse_widget_id(raw: object) -> CoreWidgetId:
    if raw is None:
        return "core.note"
    if not isinstance(raw, str) or raw not in CORE_WIDGET_IDS:
        raise ValidationError(
            "widget_id must be one of 'core.note', 'core.checklist', 'core.memory'."
        )
    return _CORE_WIDGET_ADAPTER.validate_python(raw)


def parse_trigger_kind(raw: object) -> TriggerKind:
    try:
        return _TRIGGER_KIND_ADAPTER.validate_python(raw)
    except PydanticValidationError as exc:
        raise ValidationError(
            "trigger_kind must be one of 'time_of_day', 'interval', or 'unchecked_by'."
        ) from exc


def parse_trigger_importance(raw: object) -> TriggerImportance:
    if raw is None:
        return "low"
    try:
        return _TRIGGER_IMPORTANCE_ADAPTER.validate_python(raw)
    except PydanticValidationError as exc:
        raise ValidationError("importance must be one of 'low', 'normal', or 'high'.") from exc


def parse_trigger_schedule(
    params: dict[str, object],
    *,
    base: TriggerSchedule | None = None,
) -> TriggerSchedule:
    raw_schedule = params.get("schedule")
    if isinstance(raw_schedule, dict):
        try:
            return TriggerSchedule.model_validate(raw_schedule)
        except PydanticValidationError as exc:
            raise ValidationError(f"Invalid trigger schedule: {exc}") from exc

    time_hhmm = base.time_hhmm if base is not None else None
    interval_minutes = base.interval_minutes if base is not None else None
    days_of_week = base.days_of_week if base is not None else None

    if "time_hhmm" in params:
        time_hhmm = optional_str(params, "time_hhmm")
    if "interval_minutes" in params:
        interval_minutes = optional_int(params, "interval_minutes")
    if "days_of_week" in params:
        raw_days = params.get("days_of_week")
        if raw_days is None:
            days_of_week = None
        elif isinstance(raw_days, list) and all(
            isinstance(d, int) and not isinstance(d, bool) for d in raw_days
        ):
            days_of_week = list(raw_days)
        else:
            raise ValidationError("days_of_week must be a list of integers (0-6).")

    try:
        return TriggerSchedule(
            time_hhmm=time_hhmm,
            interval_minutes=interval_minutes,
            days_of_week=days_of_week,
        )
    except PydanticValidationError as exc:
        raise ValidationError(f"Invalid trigger schedule: {exc}") from exc


def normalize_memory_category(raw: str) -> str:
    try:
        return normalize_category(raw)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
