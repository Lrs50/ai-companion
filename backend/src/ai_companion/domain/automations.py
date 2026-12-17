from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field

from ai_companion.domain.sdk import ExtensionEvent


class AutomationRule(BaseModel):
    id: str
    user_id: str
    name: str = Field(min_length=1, max_length=120)
    event_source: str = Field(min_length=1, max_length=64)
    event_type: str = Field(min_length=1, max_length=64)
    instruction: str = Field(min_length=1, max_length=1200)
    enabled: bool = True
    last_triggered_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AutomationRepository(Protocol):
    async def list_rules(self, *, user_id: str) -> list[AutomationRule]: ...

    async def list_matching_rules(
        self,
        *,
        user_id: str,
        event_source: str,
        event_type: str,
    ) -> list[AutomationRule]: ...

    async def create_rule(self, rule: AutomationRule) -> AutomationRule: ...

    async def get_rule(self, *, user_id: str, rule_id: str) -> AutomationRule | None: ...

    async def update_rule(self, rule: AutomationRule) -> AutomationRule: ...

    async def delete_rule(self, *, user_id: str, rule_id: str) -> bool: ...


class AutomationDispatcher(Protocol):
    async def dispatch_event(
        self,
        *,
        user_id: str,
        event: ExtensionEvent,
    ) -> int: ...


def build_automation_system_prompt(
    *,
    companion_name: str,
    display_name: str,
    now: datetime,
) -> str:
    return (
        f"You are {companion_name}, running a background automation rule for {display_name}.\n"
        f"Current timestamp: {now.isoformat()}.\n"
        "Execute the user's automation instruction using the available extension tools.\n"
        "Rules:\n"
        "- Call the needed tool(s) directly without asking follow-up questions.\n"
        "- Do not perform destructive actions unless the rule explicitly asks for it.\n"
        "- After calling the tool(s), reply with one short plain-text sentence confirming "
        "what you did (no markdown). If no action was needed, reply with NO_ACTION."
    )


def build_automation_user_prompt(
    *,
    rule: AutomationRule,
    event: ExtensionEvent,
) -> str:
    payload_lines = [f"- {key}: {value}" for key, value in event.payload.items()]
    payload_block = "\n".join(payload_lines) if payload_lines else "- (no extra fields)"
    return (
        f"Automation rule: {rule.name}\n"
        f"Instruction: {rule.instruction}\n\n"
        f"Triggering event:\n"
        f"- source: {event.extension_id}\n"
        f"- type: {event.event_type}\n"
        f"- occurred_at: {event.occurred_at.isoformat()}\n"
        f"Event data:\n{payload_block}"
    )
