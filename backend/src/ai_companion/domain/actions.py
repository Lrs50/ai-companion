from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

ActionStatus = Literal["pending", "applied", "cancelled", "reverted"]
ActionType = Literal[
    "create_space",
    "rename_space",
    "delete_space",
    "create_card",
    "update_card",
    "move_card",
    "delete_card",
    "add_checklist_item",
    "toggle_checklist_item",
    "upsert_memory",
    "clear_memory",
    "add_trigger",
    "update_trigger",
    "delete_trigger",
]

DESTRUCTIVE_ACTION_TYPES: frozenset[ActionType] = frozenset(
    {
        "delete_space",
        "delete_card",
        "clear_memory",
    }
)


def is_destructive_action(action_type: ActionType) -> bool:
    return action_type in DESTRUCTIVE_ACTION_TYPES


class CompanionAction(BaseModel):
    id: str
    user_id: str
    thread_id: str
    message_id: str | None = None
    action_type: ActionType
    summary: str
    is_destructive: bool
    status: ActionStatus
    params: dict[str, object] = Field(default_factory=dict)
    undo_snapshot: dict[str, object] = Field(default_factory=dict)
    created_at: datetime
    resolved_at: datetime | None = None


class CompanionActionPublic(BaseModel):
    id: str
    thread_id: str
    message_id: str | None = None
    action_type: ActionType
    summary: str
    is_destructive: bool
    status: ActionStatus
    can_undo: bool
    created_at: datetime
    resolved_at: datetime | None = None


def to_public_action(action: CompanionAction) -> CompanionActionPublic:
    return CompanionActionPublic(
        id=action.id,
        thread_id=action.thread_id,
        message_id=action.message_id,
        action_type=action.action_type,
        summary=action.summary,
        is_destructive=action.is_destructive,
        status=action.status,
        can_undo=action.status == "applied",
        created_at=action.created_at,
        resolved_at=action.resolved_at,
    )


class ActionRepository(Protocol):
    async def create_action(self, action: CompanionAction) -> CompanionAction: ...
    async def get_action(self, *, user_id: str, action_id: str) -> CompanionAction | None: ...
    async def list_actions_for_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        limit: int = 50,
    ) -> list[CompanionAction]: ...
    async def update_action(self, action: CompanionAction) -> CompanionAction: ...
