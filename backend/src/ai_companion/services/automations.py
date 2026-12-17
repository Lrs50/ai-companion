import logging
from datetime import UTC, datetime
from uuid import uuid4

from ai_companion.domain.agent import (
    AgentRunner,
    AgentTurnRequest,
    ToolExecutionResult,
)
from ai_companion.domain.automations import (
    AutomationRepository,
    AutomationRule,
    build_automation_system_prompt,
    build_automation_user_prompt,
)
from ai_companion.domain.companion import CompanionCatalog
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.heartbeat import EventPublisher
from ai_companion.domain.sdk import ExtensionEvent
from ai_companion.services.extensions import ExtensionService

logger = logging.getLogger(__name__)


class _AutomationToolExecutor:
    def __init__(
        self,
        *,
        user_id: str,
        now: datetime,
        extension_service: ExtensionService,
    ) -> None:
        self._user_id = user_id
        self._now = now
        self._extension_service = extension_service
        self.called_tools: list[str] = []

    async def execute_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        if not tool_name.startswith("ext_"):
            return ToolExecutionResult(
                ok=False,
                summary=f"Tool '{tool_name}' is not available in background automations.",
            )
        ext_result = await self._extension_service.execute_agent_tool(
            user_id=self._user_id,
            tool_name=tool_name,
            arguments=arguments,
            now=self._now,
            dispatch_automations=False,
        )
        if ext_result is None:
            return ToolExecutionResult(ok=False, summary=f"Unknown extension tool '{tool_name}'.")
        _, result = ext_result
        if result.ok:
            self.called_tools.append(tool_name)
        return result


class AutomationService:
    def __init__(
        self,
        *,
        repo: AutomationRepository,
        extension_service: ExtensionService,
        agent_runner: AgentRunner | None,
        default_model: str,
        companion_catalog: CompanionCatalog,
        event_publisher: EventPublisher | None = None,
    ) -> None:
        self._repo = repo
        self._extension_service = extension_service
        self._agent_runner = agent_runner
        self._default_model = default_model
        self._companion_catalog = companion_catalog
        self._event_publisher = event_publisher

    async def list_rules(self, *, user_id: str) -> list[AutomationRule]:
        return await self._repo.list_rules(user_id=user_id)

    async def create_rule(
        self,
        *,
        user_id: str,
        name: str,
        event_source: str,
        event_type: str,
        instruction: str,
        now: datetime,
    ) -> AutomationRule:
        cleaned_name = name.strip()
        cleaned_source = event_source.strip().lower()
        cleaned_type = event_type.strip().lower()
        cleaned_instruction = instruction.strip()
        if not cleaned_name:
            raise ValidationError("Automation name cannot be empty.")
        if not cleaned_source:
            raise ValidationError("Automation event_source cannot be empty.")
        if not cleaned_type:
            raise ValidationError("Automation event_type cannot be empty.")
        if not cleaned_instruction:
            raise ValidationError("Automation instruction cannot be empty.")

        rule = AutomationRule(
            id=str(uuid4()),
            user_id=user_id,
            name=cleaned_name[:120],
            event_source=cleaned_source[:64],
            event_type=cleaned_type[:64],
            instruction=cleaned_instruction[:1200],
            enabled=True,
            last_triggered_at=None,
            created_at=now,
            updated_at=now,
        )
        return await self._repo.create_rule(rule)

    async def delete_rule(self, *, user_id: str, rule_id: str) -> None:
        deleted = await self._repo.delete_rule(user_id=user_id, rule_id=rule_id)
        if not deleted:
            raise NotFoundError(f"Automation rule '{rule_id}' was not found.")

    def _resolve_companion_name(self) -> tuple[str, str]:
        companions = self._companion_catalog.list_companions()
        if companions:
            return companions[0].id, companions[0].name
        return "default", "Companion"

    async def dispatch_event(
        self,
        *,
        user_id: str,
        event: ExtensionEvent,
    ) -> int:
        matching = await self._repo.list_matching_rules(
            user_id=user_id,
            event_source=event.extension_id.lower(),
            event_type=event.event_type.lower(),
        )
        if not matching or self._agent_runner is None:
            return 0

        now = datetime.now(UTC)
        active_tools = await self._extension_service.list_active_tools_for_user(user_id=user_id)
        tool_schemas = [tool.schema for tool in active_tools]
        companion_id, companion_name = self._resolve_companion_name()
        executed_count = 0

        for rule in matching:
            try:
                executor = _AutomationToolExecutor(
                    user_id=user_id,
                    now=now,
                    extension_service=self._extension_service,
                )
                request = AgentTurnRequest(
                    user_id=user_id,
                    thread_id=f"automation:{user_id}:{rule.id}",
                    model=self._default_model,
                    system_prompt=build_automation_system_prompt(
                        companion_name=companion_name,
                        display_name="the user",
                        now=now,
                    ),
                    history=[],
                    user_message=build_automation_user_prompt(rule=rule, event=event),
                    web_search_enabled=False,
                    thinking_level="low",
                    tools=tool_schemas,
                )
                chunks: list[str] = []
                async for turn_event in self._agent_runner.stream_turn(request, executor):
                    if turn_event.type == "token" and turn_event.text:
                        chunks.append(turn_event.text)
                    elif turn_event.type == "error":
                        logger.warning(
                            "Automation '%s' error for user %s: %s",
                            rule.name,
                            user_id,
                            turn_event.error,
                        )
                        break

                await self._repo.update_rule(
                    rule.model_copy(update={"last_triggered_at": now, "updated_at": now})
                )
                executed_count += 1

                reply = "".join(chunks).strip()
                if (
                    self._event_publisher is not None
                    and reply
                    and reply.upper() != "NO_ACTION"
                    and executor.called_tools
                ):
                    await self._event_publisher.publish(
                        user_id,
                        "companion_nudge",
                        {
                            "event_id": str(uuid4()),
                            "topic": f"automation:{rule.id}",
                            "tier": "ambient",
                            "message": reply[:240],
                            "mood": "happy",
                            "card_id": None,
                            "card_title": None,
                            "trigger_id": None,
                            "trigger_label": rule.name,
                            "companion_id": companion_id,
                            "companion_name": companion_name,
                            "created_at": now.isoformat(),
                        },
                    )
            except Exception:
                logger.exception(
                    "Automation rule '%s' failed for user %s on event %s.%s",
                    rule.name,
                    user_id,
                    event.extension_id,
                    event.event_type,
                )
        return executed_count
