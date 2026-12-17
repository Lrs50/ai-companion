import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime, timedelta

from ai_companion.domain.actions import CompanionAction, CompanionActionPublic, to_public_action
from ai_companion.domain.agent import (
    AgentHistoryItem,
    AgentRunner,
    AgentTurnRequest,
    ToolExecutor,
    WebSearcher,
)
from ai_companion.domain.auth import User
from ai_companion.domain.chat import (
    ChatAttachmentMeta,
    ChatMessage,
    ChatRepository,
    ChatThread,
    ChatTurnResponse,
    CreateThreadRequest,
    RenameThreadRequest,
    SendChatRequest,
    build_stub_companion_reply,
)
from ai_companion.domain.companion import (
    CompanionCatalog,
    CompanionMood,
    CompanionProfile,
    build_companion_system_prompt,
    choose_thinking_level,
    should_suggest_full_chat,
)
from ai_companion.domain.dashboard import DashboardRepository
from ai_companion.domain.errors import DomainError, NotFoundError, ValidationError
from ai_companion.domain.memory import MemoryRepository
from ai_companion.domain.triggers import TriggerRepository
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.automations import AutomationService
from ai_companion.services.chat_helpers import (
    ChatStreamEvent,
    ChatStreamEventType,
    _auto_thread_title,
    _default_companion_profile,
    _NoopToolExecutor,
    build_dashboard_summary,
)
from ai_companion.services.extensions import ExtensionService
from ai_companion.services.preferences import PreferencesService
from ai_companion.services.tools import CompanionToolExecutor, get_core_tool_schemas

__all__ = ["ChatService", "ChatStreamEvent", "ChatStreamEventType"]


class ChatService:
    def __init__(
        self,
        repo: ChatRepository,
        *,
        dashboard_repo: DashboardRepository | None = None,
        memory_repo: MemoryRepository | None = None,
        trigger_repo: TriggerRepository | None = None,
        action_service: CompanionActionService | None = None,
        preferences_service: PreferencesService | None = None,
        companion_catalog: CompanionCatalog | None = None,
        agent_runner: AgentRunner | None = None,
        web_searcher: WebSearcher | None = None,
        extension_service: ExtensionService | None = None,
        automation_service: AutomationService | None = None,
        default_chat_model: str = "gemini-flash-latest",
        commit_fn: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._repo = repo
        self._dashboard_repo = dashboard_repo
        self._memory_repo = memory_repo
        self._trigger_repo = trigger_repo
        self._action_service = action_service
        self._preferences_service = preferences_service
        self._companion_catalog = companion_catalog
        self._commit_fn = commit_fn
        self._agent_runner = agent_runner
        self._web_searcher = web_searcher
        self._extension_service = extension_service
        self._automation_service = automation_service
        self._default_chat_model = default_chat_model

    async def get_thread(self, *, user_id: str, thread_id: str) -> ChatThread:
        thread = await self._repo.get_thread(user_id=user_id, thread_id=thread_id)
        if thread is None:
            raise NotFoundError("Thread not found.")
        return thread

    async def list_threads(
        self,
        *,
        user_id: str,
        now: datetime | None = None,
    ) -> list[ChatThread]:
        if now is not None:
            await self._repo.get_or_create_quick_chat_thread(user_id=user_id, now=now)
        return await self._repo.list_threads(user_id=user_id)

    async def get_or_create_quick_chat(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> ChatThread:
        return await self._repo.get_or_create_quick_chat_thread(user_id=user_id, now=now)

    async def reset_quick_chat(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> ChatThread:
        current = await self._repo.get_or_create_quick_chat_thread(user_id=user_id, now=now)
        existing = await self._repo.list_messages(
            user_id=user_id,
            thread_id=current.id,
            limit=50,
        )
        if not existing:
            return current

        archived_title: str | None = None
        if current.title == "Quick Chat":
            first_user_msg = next((m for m in existing if m.role == "user"), None)
            archived_title = (
                _auto_thread_title(first_user_msg.content)
                if first_user_msg is not None
                else "Previous Quick Chat"
            )

        await self._repo.demote_quick_chat_thread(
            user_id=user_id,
            thread_id=current.id,
            title=archived_title,
            updated_at=now,
        )
        fresh = ChatThread(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title="Quick Chat",
            is_default_quick_chat=True,
            created_at=now,
            updated_at=now,
        )
        return await self._repo.create_thread(fresh)

    async def create_thread(
        self,
        *,
        user_id: str,
        payload: CreateThreadRequest,
        now: datetime,
    ) -> ChatThread:
        title = payload.title.strip()
        if not title:
            raise ValidationError("Thread title cannot be empty.")
        thread = ChatThread(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title=title,
            is_default_quick_chat=False,
            created_at=now,
            updated_at=now,
        )
        return await self._repo.create_thread(thread)

    async def rename_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        payload: RenameThreadRequest,
        now: datetime,
    ) -> ChatThread:
        title = payload.title.strip()
        if not title:
            raise ValidationError("Thread title cannot be empty.")
        updated = await self._repo.rename_thread(
            user_id=user_id,
            thread_id=thread_id,
            title=title,
            updated_at=now,
        )
        if updated is None:
            raise NotFoundError("Thread not found.")
        return updated

    async def delete_thread(self, *, user_id: str, thread_id: str) -> None:
        thread = await self._repo.get_thread(user_id=user_id, thread_id=thread_id)
        if thread is None:
            raise NotFoundError("Thread not found.")
        if thread.is_default_quick_chat:
            raise ValidationError("Cannot delete the default Quick Chat thread.")
        await self._repo.delete_thread(user_id=user_id, thread_id=thread_id)

    async def list_thread_messages(
        self,
        *,
        user_id: str,
        thread_id: str,
        limit: int = 100,
    ) -> list[ChatMessage]:
        thread = await self._repo.get_thread(user_id=user_id, thread_id=thread_id)
        if thread is None:
            raise NotFoundError("Thread not found.")
        messages = await self._repo.list_messages(
            user_id=user_id,
            thread_id=thread_id,
            limit=limit,
        )
        return await self._attach_actions_to_messages(
            user_id=user_id,
            thread_id=thread_id,
            messages=messages,
        )

    async def list_messages(
        self,
        *,
        user_id: str,
        limit: int = 50,
        now: datetime | None = None,
    ) -> list[ChatMessage]:
        if now is not None:
            quick_chat = await self._repo.get_or_create_quick_chat_thread(
                user_id=user_id,
                now=now,
            )
            return await self.list_thread_messages(
                user_id=user_id,
                thread_id=quick_chat.id,
                limit=limit,
            )
        threads = await self._repo.list_threads(user_id=user_id)
        quick_chat_opt = next((t for t in threads if t.is_default_quick_chat), None)
        if quick_chat_opt is not None:
            return await self.list_thread_messages(
                user_id=user_id,
                thread_id=quick_chat_opt.id,
                limit=limit,
            )
        return await self._repo.list_messages(user_id=user_id, limit=limit)

    async def send_message(
        self,
        *,
        user: User,
        payload: SendChatRequest,
        now: datetime,
        thread_id: str | None = None,
    ) -> ChatTurnResponse:
        final_turn: ChatTurnResponse | None = None
        last_error: str | None = None
        async for event in self.stream_turn(
            user=user,
            thread_id=thread_id,
            payload=payload,
            now=now,
        ):
            if event.type == "error" and event.error:
                last_error = event.error
            elif event.type == "done" and event.turn is not None:
                final_turn = event.turn
        if final_turn is None:
            raise DomainError(last_error or "Chat turn failed before producing a reply.")
        return final_turn

    async def stream_turn(
        self,
        *,
        user: User,
        thread_id: str | None,
        payload: SendChatRequest,
        now: datetime,
    ) -> AsyncIterator[ChatStreamEvent]:
        content = payload.content.strip()
        if not content:
            raise ValidationError("Message cannot be empty.")

        if thread_id is None:
            thread = await self._repo.get_or_create_quick_chat_thread(
                user_id=user.id,
                now=now,
            )
        else:
            found_thread = await self._repo.get_thread(user_id=user.id, thread_id=thread_id)
            if found_thread is None:
                raise NotFoundError("Thread not found.")
            thread = found_thread

        prior_messages = await self._repo.list_messages(
            user_id=user.id,
            thread_id=thread.id,
            limit=20,
        )
        attachments = [
            ChatAttachmentMeta(name=image.name, mime_type=image.mime_type)
            for image in payload.images
        ]
        user_msg = await self._repo.create_message(
            ChatMessage(
                id=str(uuid.uuid4()),
                user_id=user.id,
                thread_id=thread.id,
                role="user",
                content=content,
                attachments=attachments,
                created_at=now,
            )
        )

        recent_user_turns = sum(1 for msg in prior_messages if msg.role == "user") + 1

        if self._agent_runner is None:
            reply_text = build_stub_companion_reply(
                user_message=content,
                display_name=user.display_name,
                now=now,
            )
            yield ChatStreamEvent(type="token", text=reply_text)
            assistant_msg = await self._repo.create_message(
                ChatMessage(
                    id=str(uuid.uuid4()),
                    user_id=user.id,
                    thread_id=thread.id,
                    role="assistant",
                    content=reply_text,
                    created_at=now + timedelta(milliseconds=1),
                )
            )
            await self._finalize_thread_metadata(
                user_id=user.id,
                thread=thread,
                first_user_message=content,
                updated_at=now + timedelta(milliseconds=1),
            )
            suggest = should_suggest_full_chat(
                surface=payload.surface,
                recent_user_turns=recent_user_turns,
                latest_user_message=content,
                reply_length=len(reply_text),
            )
            turn = ChatTurnResponse(
                thread_id=thread.id,
                user_message=user_msg,
                assistant_message=assistant_msg,
                actions=[],
                suggest_full_chat=suggest,
            )
            yield ChatStreamEvent(type="done", turn=turn, dashboard_mutated=False)
            return

        companion_profile, model = await self._resolve_companion_and_model(
            user_id=user.id,
            now=now,
        )
        memories = (
            await self._memory_repo.list_memories(user.id) if self._memory_repo is not None else []
        )
        spaces_summary = await self._build_dashboard_summary(user_id=user.id)
        extension_slices = (
            await self._extension_service.list_world_state_slices(user_id=user.id)
            if self._extension_service is not None
            else []
        )
        extension_events = (
            await self._extension_service.list_active_events_for_user(user_id=user.id)
            if self._extension_service is not None
            else []
        )
        system_prompt = build_companion_system_prompt(
            companion=companion_profile,
            display_name=user.display_name,
            memories=memories,
            spaces_summary=spaces_summary,
            now=now,
            surface=payload.surface,
            web_search_enabled=payload.web_search,
            extension_summaries=[(s.extension_id, s.summary) for s in extension_slices],
            extension_events=extension_events,
        )
        history = [AgentHistoryItem(role=msg.role, content=msg.content) for msg in prior_messages]
        thinking_level = choose_thinking_level(
            surface=payload.surface,
            message=content,
            has_images=bool(payload.images),
            think_deeper=payload.think_deeper,
        )
        tool_schemas = get_core_tool_schemas(web_search_enabled=payload.web_search)
        if self._extension_service is not None:
            ext_tools = await self._extension_service.list_active_tools_for_user(user_id=user.id)
            tool_schemas.extend(tool.schema for tool in ext_tools)
        request = AgentTurnRequest(
            user_id=user.id,
            thread_id=thread.id,
            model=model,
            system_prompt=system_prompt,
            history=history,
            user_message=content,
            images=payload.images,
            web_search_enabled=payload.web_search,
            thinking_level=thinking_level,
            tools=tool_schemas,
        )

        companion_tools: CompanionToolExecutor | None = None
        if (
            self._dashboard_repo is not None
            and self._memory_repo is not None
            and self._trigger_repo is not None
            and self._action_service is not None
        ):
            companion_tools = CompanionToolExecutor(
                user_id=user.id,
                thread_id=thread.id,
                now=now,
                dashboard_repo=self._dashboard_repo,
                memory_repo=self._memory_repo,
                trigger_repo=self._trigger_repo,
                action_service=self._action_service,
                web_searcher=self._web_searcher,
                web_search_enabled=payload.web_search,
                extension_service=self._extension_service,
                automation_service=self._automation_service,
                commit_fn=self._commit_fn,
            )
        tool_executor: ToolExecutor = (
            companion_tools if companion_tools is not None else _NoopToolExecutor()
        )
        if self._commit_fn is not None:
            await self._commit_fn()

        chunks: list[str] = []
        error_seen = False
        last_emitted_signal: tuple[CompanionMood | None, str | None] = (None, None)

        async for agent_event in self._agent_runner.stream_turn(request, tool_executor):
            if agent_event.type == "thinking_start":
                yield ChatStreamEvent(type="thinking_start")
            elif agent_event.type == "thinking_end":
                yield ChatStreamEvent(type="thinking_end")
            elif agent_event.type == "token":
                if agent_event.text:
                    chunks.append(agent_event.text)
                    yield ChatStreamEvent(type="token", text=agent_event.text)
            elif agent_event.type == "tool_start":
                yield ChatStreamEvent(
                    type="tool_start",
                    tool_name=agent_event.tool_name,
                    tool_label=agent_event.tool_label,
                )
            elif agent_event.type == "tool_end":
                yield ChatStreamEvent(
                    type="tool_end",
                    tool_name=agent_event.tool_name,
                    tool_label=agent_event.tool_label,
                )
                if companion_tools is not None and companion_tools.latest_mood is not None:
                    current_signal = (companion_tools.latest_mood, companion_tools.latest_perch)
                    if current_signal != last_emitted_signal:
                        last_emitted_signal = current_signal
                        yield ChatStreamEvent(
                            type="companion_signal",
                            mood=companion_tools.latest_mood,
                            perch=companion_tools.latest_perch,
                        )
            elif agent_event.type == "companion_signal":
                last_emitted_signal = (agent_event.mood, agent_event.perch)
                yield ChatStreamEvent(
                    type="companion_signal",
                    mood=agent_event.mood,
                    perch=agent_event.perch,
                )
            elif agent_event.type == "error":
                error_seen = True
                yield ChatStreamEvent(
                    type="error",
                    error=agent_event.error or "The companion ran into an error.",
                )

        created_actions: list[CompanionAction] = (
            companion_tools.created_actions if companion_tools is not None else []
        )
        tool_badges: list[str] = (
            list(companion_tools.tool_badges) if companion_tools is not None else []
        )
        dashboard_mutated = (
            companion_tools.dashboard_mutated if companion_tools is not None else False
        )

        reply_text = "".join(chunks).strip()
        if error_seen and not reply_text and not created_actions:
            await self._finalize_thread_metadata(
                user_id=user.id,
                thread=thread,
                first_user_message=content,
                updated_at=now + timedelta(milliseconds=1),
            )
            return

        if not reply_text:
            reply_text = (
                "All set."
                if created_actions
                else "I didn't have anything to add just now. Try asking again."
            )

        assistant_created_at = now + timedelta(milliseconds=1)
        assistant_msg = await self._repo.create_message(
            ChatMessage(
                id=str(uuid.uuid4()),
                user_id=user.id,
                thread_id=thread.id,
                role="assistant",
                content=reply_text,
                tool_badges=tool_badges,
                created_at=assistant_created_at,
            )
        )

        public_actions: list[CompanionActionPublic] = []
        if self._action_service is not None and created_actions:
            attached = await self._action_service.attach_actions_to_message(
                user_id=user.id,
                action_ids=[action.id for action in created_actions],
                message_id=assistant_msg.id,
            )
            public_actions = [to_public_action(action) for action in attached]
            assistant_msg = assistant_msg.model_copy(update={"actions": public_actions})

        await self._finalize_thread_metadata(
            user_id=user.id,
            thread=thread,
            first_user_message=content,
            updated_at=assistant_created_at,
        )
        suggest = should_suggest_full_chat(
            surface=payload.surface,
            recent_user_turns=recent_user_turns,
            latest_user_message=content,
            reply_length=len(reply_text),
        )
        turn = ChatTurnResponse(
            thread_id=thread.id,
            user_message=user_msg,
            assistant_message=assistant_msg,
            actions=public_actions,
            suggest_full_chat=suggest,
        )
        yield ChatStreamEvent(
            type="done",
            turn=turn,
            dashboard_mutated=dashboard_mutated,
        )

    async def resolve_chat_model(self, *, user_id: str, now: datetime) -> str:
        _, model = await self._resolve_companion_and_model(user_id=user_id, now=now)
        return model

    async def prewarm_companion(self, *, user_id: str, now: datetime) -> None:
        if self._agent_runner is None:
            return
        _, model = await self._resolve_companion_and_model(user_id=user_id, now=now)
        tools = get_core_tool_schemas(web_search_enabled=True)
        if self._extension_service is not None:
            ext_tools = await self._extension_service.list_active_tools_for_user(user_id=user_id)
            tools.extend(tool.schema for tool in ext_tools)
        await self._agent_runner.prewarm(
            user_id=user_id,
            model=model,
            tools=tools,
        )

    async def abort_turn(self, *, user_id: str) -> bool:
        if self._agent_runner is None:
            return False
        return await self._agent_runner.abort_turn(user_id=user_id)

    async def _attach_actions_to_messages(
        self,
        *,
        user_id: str,
        thread_id: str,
        messages: list[ChatMessage],
    ) -> list[ChatMessage]:
        if self._action_service is None or not messages:
            return messages
        actions = await self._action_service.list_actions_for_thread(
            user_id=user_id,
            thread_id=thread_id,
            limit=200,
        )
        by_message: dict[str, list[CompanionActionPublic]] = {}
        for action in actions:
            if action.message_id is None:
                continue
            by_message.setdefault(action.message_id, []).append(to_public_action(action))
        return [msg.model_copy(update={"actions": by_message.get(msg.id, [])}) for msg in messages]

    async def _finalize_thread_metadata(
        self,
        *,
        user_id: str,
        thread: ChatThread,
        first_user_message: str,
        updated_at: datetime,
    ) -> None:
        if not thread.is_default_quick_chat and thread.title == "New Talk":
            await self._repo.rename_thread(
                user_id=user_id,
                thread_id=thread.id,
                title=_auto_thread_title(first_user_message),
                updated_at=updated_at,
            )
            return
        await self._repo.touch_thread(
            user_id=user_id,
            thread_id=thread.id,
            updated_at=updated_at,
        )

    async def _resolve_companion_and_model(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> tuple[CompanionProfile, str]:
        active_companion_id = "nebi"
        model = self._default_chat_model
        if self._preferences_service is not None:
            prefs = await self._preferences_service.get_preferences(user_id=user_id, now=now)
            active_companion_id = prefs.active_companion_id
            if prefs.chat_model:
                model = prefs.chat_model

        profile: CompanionProfile | None = None
        if self._companion_catalog is not None:
            profile = self._companion_catalog.get_companion(active_companion_id)
            if profile is None and active_companion_id != "nebi":
                profile = self._companion_catalog.get_companion("nebi")
        if profile is None:
            profile = _default_companion_profile()
        return profile, model

    async def _build_dashboard_summary(self, user_id: str) -> str:
        return await build_dashboard_summary(
            dashboard_repo=self._dashboard_repo,
            trigger_repo=self._trigger_repo,
            user_id=user_id,
        )
