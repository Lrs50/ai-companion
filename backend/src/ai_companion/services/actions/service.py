import uuid
from datetime import datetime

from ai_companion.domain.actions import (
    ActionRepository,
    ActionType,
    CompanionAction,
    is_destructive_action,
)
from ai_companion.domain.dashboard import DashboardRepository
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.memory import MemoryRepository
from ai_companion.domain.triggers import TriggerRepository
from ai_companion.services.actions import cards, memories, spaces, triggers


class CompanionActionService:
    def __init__(
        self,
        *,
        action_repo: ActionRepository,
        dashboard_repo: DashboardRepository,
        memory_repo: MemoryRepository,
        trigger_repo: TriggerRepository,
    ) -> None:
        self._action_repo = action_repo
        self._dashboard_repo = dashboard_repo
        self._memory_repo = memory_repo
        self._trigger_repo = trigger_repo

    async def get_action(self, *, user_id: str, action_id: str) -> CompanionAction | None:
        return await self._action_repo.get_action(user_id=user_id, action_id=action_id)

    async def list_actions_for_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        limit: int = 50,
    ) -> list[CompanionAction]:
        return await self._action_repo.list_actions_for_thread(
            user_id=user_id,
            thread_id=thread_id,
            limit=limit,
        )

    async def execute_or_stage(
        self,
        *,
        user_id: str,
        thread_id: str,
        action_type: ActionType,
        params: dict[str, object],
        now: datetime,
    ) -> CompanionAction:
        if is_destructive_action(action_type):
            return await self._stage_destructive(
                user_id=user_id,
                thread_id=thread_id,
                action_type=action_type,
                params=params,
                now=now,
            )

        summary, normalized_params, undo_snapshot = await self._apply_non_destructive(
            user_id=user_id,
            action_type=action_type,
            params=params,
            now=now,
        )
        action = CompanionAction(
            id=str(uuid.uuid4()),
            user_id=user_id,
            thread_id=thread_id,
            message_id=None,
            action_type=action_type,
            summary=summary,
            is_destructive=False,
            status="applied",
            params=normalized_params,
            undo_snapshot=undo_snapshot,
            created_at=now,
            resolved_at=now,
        )
        return await self._action_repo.create_action(action)

    async def confirm_action(
        self,
        *,
        user_id: str,
        action_id: str,
        now: datetime,
    ) -> CompanionAction:
        action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
        if action is None:
            raise NotFoundError("Action not found.")
        if action.status != "pending":
            raise ValidationError(f"Action cannot be confirmed from status '{action.status}'.")

        summary, undo_snapshot = await self._apply_destructive(
            user_id=user_id,
            action_type=action.action_type,
            params=action.params,
        )
        updated = action.model_copy(
            update={
                "summary": summary,
                "status": "applied",
                "undo_snapshot": undo_snapshot,
                "resolved_at": now,
            }
        )
        return await self._action_repo.update_action(updated)

    async def cancel_action(
        self,
        *,
        user_id: str,
        action_id: str,
        now: datetime,
    ) -> CompanionAction:
        action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
        if action is None:
            raise NotFoundError("Action not found.")
        if action.status != "pending":
            raise ValidationError(f"Action cannot be cancelled from status '{action.status}'.")

        updated = action.model_copy(
            update={
                "status": "cancelled",
                "resolved_at": now,
            }
        )
        return await self._action_repo.update_action(updated)

    async def undo_action(
        self,
        *,
        user_id: str,
        action_id: str,
        now: datetime,
    ) -> CompanionAction:
        action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
        if action is None:
            raise NotFoundError("Action not found.")
        if action.status != "applied":
            raise ValidationError(f"Action cannot be undone from status '{action.status}'.")

        await self._revert_snapshot(
            user_id=user_id,
            action_type=action.action_type,
            snapshot=action.undo_snapshot,
            now=now,
        )
        updated = action.model_copy(
            update={
                "status": "reverted",
                "resolved_at": now,
            }
        )
        return await self._action_repo.update_action(updated)

    async def attach_actions_to_message(
        self,
        *,
        user_id: str,
        action_ids: list[str],
        message_id: str,
    ) -> list[CompanionAction]:
        attached: list[CompanionAction] = []
        for action_id in action_ids:
            action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
            if action is None:
                continue
            updated = await self._action_repo.update_action(
                action.model_copy(update={"message_id": message_id})
            )
            attached.append(updated)
        return attached

    async def _stage_destructive(
        self,
        *,
        user_id: str,
        thread_id: str,
        action_type: ActionType,
        params: dict[str, object],
        now: datetime,
    ) -> CompanionAction:
        if action_type == "delete_space":
            summary, staged_params = await spaces.stage_delete_space(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
            )
        elif action_type == "delete_card":
            summary, staged_params = await cards.stage_delete_card(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
            )
        elif action_type == "clear_memory":
            summary, staged_params = await memories.stage_clear_memory(
                memory_repo=self._memory_repo,
                user_id=user_id,
                params=params,
            )
        else:
            raise ValidationError(f"Unsupported destructive action '{action_type}'.")

        action = CompanionAction(
            id=str(uuid.uuid4()),
            user_id=user_id,
            thread_id=thread_id,
            message_id=None,
            action_type=action_type,
            summary=summary,
            is_destructive=True,
            status="pending",
            params=staged_params,
            undo_snapshot={},
            created_at=now,
            resolved_at=None,
        )
        return await self._action_repo.create_action(action)

    async def _apply_destructive(
        self,
        *,
        user_id: str,
        action_type: ActionType,
        params: dict[str, object],
    ) -> tuple[str, dict[str, object]]:
        if action_type == "delete_space":
            return await spaces.apply_delete_space(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                params=params,
            )
        if action_type == "delete_card":
            return await cards.apply_delete_card(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                params=params,
            )
        if action_type == "clear_memory":
            return await memories.apply_clear_memory(
                memory_repo=self._memory_repo,
                user_id=user_id,
                params=params,
            )
        raise ValidationError(f"Unsupported destructive action '{action_type}'.")

    async def _apply_non_destructive(
        self,
        *,
        user_id: str,
        action_type: ActionType,
        params: dict[str, object],
        now: datetime,
    ) -> tuple[str, dict[str, object], dict[str, object]]:
        if action_type == "create_space":
            return await spaces.apply_create_space(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "rename_space":
            return await spaces.apply_rename_space(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
            )
        if action_type == "create_card":
            return await cards.apply_create_card(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "update_card":
            return await cards.apply_update_card(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "move_card":
            return await cards.apply_move_card(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "add_checklist_item":
            return await cards.apply_add_checklist_item(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "toggle_checklist_item":
            return await cards.apply_toggle_checklist_item(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "upsert_memory":
            return await memories.apply_upsert_memory(
                memory_repo=self._memory_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "add_trigger":
            return await triggers.apply_add_trigger(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                params=params,
                now=now,
            )
        if action_type == "update_trigger":
            return await triggers.apply_update_trigger(
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                params=params,
            )
        if action_type == "delete_trigger":
            return await triggers.apply_delete_trigger(
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                params=params,
            )
        raise ValidationError(f"Unsupported action type '{action_type}'.")

    async def _revert_snapshot(
        self,
        *,
        user_id: str,
        action_type: ActionType,
        snapshot: dict[str, object],
        now: datetime,
    ) -> None:
        if action_type == "create_space":
            await spaces.revert_create_space(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "rename_space":
            await spaces.revert_rename_space(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "delete_space":
            await spaces.revert_delete_space(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "create_card":
            await cards.revert_create_card(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type in {"update_card", "add_checklist_item", "toggle_checklist_item"}:
            await cards.revert_card_state(
                dashboard_repo=self._dashboard_repo,
                user_id=user_id,
                snapshot=snapshot,
                now=now,
            )
            return
        if action_type == "move_card":
            await cards.revert_move_card(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                snapshot=snapshot,
                now=now,
            )
            return
        if action_type == "delete_card":
            await cards.revert_delete_card(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "upsert_memory":
            await memories.revert_upsert_memory(
                memory_repo=self._memory_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "clear_memory":
            await memories.revert_clear_memory(
                memory_repo=self._memory_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "add_trigger":
            await triggers.revert_add_trigger(
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        if action_type == "update_trigger":
            await triggers.revert_update_trigger(
                trigger_repo=self._trigger_repo,
                snapshot=snapshot,
            )
            return
        if action_type == "delete_trigger":
            await triggers.revert_delete_trigger(
                dashboard_repo=self._dashboard_repo,
                trigger_repo=self._trigger_repo,
                user_id=user_id,
                snapshot=snapshot,
            )
            return
        raise ValidationError(f"Cannot undo action type '{action_type}'.")
