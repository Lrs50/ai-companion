import uuid
from datetime import datetime

from ai_companion.domain.dashboard import DashboardRepository
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.triggers import (
    CardTrigger,
    CreateTriggerRequest,
    TriggerRepository,
    UpdateTriggerRequest,
    validate_trigger_schedule,
)


class TriggerService:
    def __init__(
        self,
        trigger_repo: TriggerRepository,
        dashboard_repo: DashboardRepository,
    ) -> None:
        self._trigger_repo = trigger_repo
        self._dashboard_repo = dashboard_repo

    async def list_triggers_for_card(
        self,
        *,
        user_id: str,
        card_id: str,
    ) -> list[CardTrigger]:
        card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
        if card is None:
            raise NotFoundError("Card not found.")
        return await self._trigger_repo.list_triggers_for_card(
            user_id=user_id,
            card_id=card_id,
        )

    async def list_triggers_for_user(self, *, user_id: str) -> list[CardTrigger]:
        return await self._trigger_repo.list_triggers_for_user(user_id=user_id)

    async def create_trigger(
        self,
        *,
        user_id: str,
        card_id: str,
        payload: CreateTriggerRequest,
        now: datetime,
    ) -> CardTrigger:
        card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
        if card is None:
            raise NotFoundError("Card not found.")
        label = payload.label.strip()
        if not label:
            raise ValidationError("Trigger label cannot be empty.")
        validate_trigger_schedule(payload.trigger_kind, payload.schedule)
        item_ref = payload.item_ref.strip() if payload.item_ref is not None else None
        trigger = CardTrigger(
            id=str(uuid.uuid4()),
            user_id=user_id,
            card_id=card_id,
            label=label,
            item_ref=item_ref or None,
            trigger_kind=payload.trigger_kind,
            schedule=payload.schedule,
            importance=payload.importance,
            enabled=payload.enabled,
            last_fired_at=None,
            created_at=now,
        )
        return await self._trigger_repo.create_trigger(trigger)

    async def update_trigger(
        self,
        *,
        user_id: str,
        trigger_id: str,
        payload: UpdateTriggerRequest,
    ) -> CardTrigger:
        existing = await self._trigger_repo.get_trigger(
            user_id=user_id,
            trigger_id=trigger_id,
        )
        if existing is None:
            raise NotFoundError("Trigger not found.")

        fields_set = payload.model_fields_set
        next_label = existing.label
        if "label" in fields_set and payload.label is not None:
            cleaned_label = payload.label.strip()
            if not cleaned_label:
                raise ValidationError("Trigger label cannot be empty.")
            next_label = cleaned_label

        next_item_ref = existing.item_ref
        if "item_ref" in fields_set:
            next_item_ref = (
                payload.item_ref.strip() or None if payload.item_ref is not None else None
            )

        next_kind = (
            payload.trigger_kind if payload.trigger_kind is not None else existing.trigger_kind
        )
        next_schedule = payload.schedule if payload.schedule is not None else existing.schedule
        next_importance = (
            payload.importance if payload.importance is not None else existing.importance
        )
        next_enabled = payload.enabled if payload.enabled is not None else existing.enabled

        validate_trigger_schedule(next_kind, next_schedule)
        updated = CardTrigger(
            id=existing.id,
            user_id=existing.user_id,
            card_id=existing.card_id,
            label=next_label,
            item_ref=next_item_ref,
            trigger_kind=next_kind,
            schedule=next_schedule,
            importance=next_importance,
            enabled=next_enabled,
            last_fired_at=existing.last_fired_at,
            created_at=existing.created_at,
        )
        return await self._trigger_repo.update_trigger(updated)

    async def delete_trigger(self, *, user_id: str, trigger_id: str) -> None:
        deleted = await self._trigger_repo.delete_trigger(
            user_id=user_id,
            trigger_id=trigger_id,
        )
        if not deleted:
            raise NotFoundError("Trigger not found.")
