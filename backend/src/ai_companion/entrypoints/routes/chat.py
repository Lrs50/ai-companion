import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.events import UserEventBroker
from ai_companion.domain.actions import CompanionActionPublic, to_public_action
from ai_companion.domain.agent import AgentRunner, ToolSchema
from ai_companion.domain.auth import User
from ai_companion.domain.chat import (
    ChatMessage,
    ChatThread,
    ChatTurnResponse,
    CreateThreadRequest,
    RenameThreadRequest,
    SendChatRequest,
)
from ai_companion.domain.errors import DomainError, ValidationError
from ai_companion.entrypoints.deps import (
    RuntimeDeps,
    build_chat_service,
    build_extension_service,
    get_action_service,
    get_chat_service,
    get_current_user,
    get_db_session,
    get_event_broker,
    get_runtime_deps,
)
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.chat import ChatService, ChatStreamEvent
from ai_companion.services.tools import get_core_tool_schemas

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])
_prewarm_tasks: set[asyncio.Task[None]] = set()


async def _run_prewarm(
    *,
    runner: AgentRunner,
    user_id: str,
    model: str,
    tools: list[ToolSchema],
) -> None:
    try:
        await runner.prewarm(user_id=user_id, model=model, tools=tools)
    except Exception:
        logger.exception("Failed to prewarm companion worker for user %s", user_id)


@router.post("/prewarm", status_code=status.HTTP_202_ACCEPTED)
async def prewarm_companion(
    current_user: Annotated[User, Depends(get_current_user)],
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
) -> dict[str, str]:
    runner = deps.agent_runner
    if runner is not None:
        async with deps.session_factory() as session:
            service = build_chat_service(deps, session)
            model = await service.resolve_chat_model(
                user_id=current_user.id,
                now=datetime.now(UTC),
            )
        tools = get_core_tool_schemas(web_search_enabled=True)
        ext_tools = await build_extension_service(deps).list_active_tools_for_user(
            user_id=current_user.id
        )
        tools.extend(tool.schema for tool in ext_tools)
        task = asyncio.create_task(
            _run_prewarm(
                runner=runner,
                user_id=current_user.id,
                model=model,
                tools=tools,
            )
        )
        _prewarm_tasks.add(task)
        task.add_done_callback(_prewarm_tasks.discard)
    return {"status": "warming"}


@router.post("/abort", status_code=status.HTTP_200_OK)
async def abort_chat_turn(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> dict[str, bool]:
    aborted = await service.abort_turn(user_id=current_user.id)
    return {"aborted": aborted}


@router.get("/messages", response_model=list[ChatMessage])
async def list_messages(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ChatMessage]:
    return await service.list_messages(user_id=current_user.id, limit=limit)


@router.post("/messages", response_model=ChatTurnResponse, status_code=status.HTTP_201_CREATED)
async def send_message(
    payload: SendChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatTurnResponse:
    return await service.send_message(
        user=current_user,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.get("/threads", response_model=list[ChatThread])
async def list_threads(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> list[ChatThread]:
    return await service.list_threads(user_id=current_user.id, now=datetime.now(UTC))


@router.post("/threads", response_model=ChatThread, status_code=status.HTTP_201_CREATED)
async def create_thread(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
    payload: CreateThreadRequest | None = None,
) -> ChatThread:
    return await service.create_thread(
        user_id=current_user.id,
        payload=payload or CreateThreadRequest(),
        now=datetime.now(UTC),
    )


@router.post("/threads/quick-chat/reset", response_model=ChatThread)
async def reset_quick_chat(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatThread:
    return await service.reset_quick_chat(
        user_id=current_user.id,
        now=datetime.now(UTC),
    )


@router.patch("/threads/{thread_id}", response_model=ChatThread)
async def rename_thread(
    thread_id: str,
    payload: RenameThreadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatThread:
    return await service.rename_thread(
        user_id=current_user.id,
        thread_id=thread_id,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.delete("/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> Response:
    await service.delete_thread(user_id=current_user.id, thread_id=thread_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/threads/{thread_id}/messages", response_model=list[ChatMessage])
async def list_thread_messages(
    thread_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
    limit: int = Query(default=100, ge=1, le=200),
) -> list[ChatMessage]:
    return await service.list_thread_messages(
        user_id=current_user.id,
        thread_id=thread_id,
        limit=limit,
    )


@router.post(
    "/threads/{thread_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_thread_message(
    thread_id: str,
    payload: SendChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatTurnResponse:
    return await service.send_message(
        user=current_user,
        payload=payload,
        now=datetime.now(UTC),
        thread_id=thread_id,
    )


@router.post("/threads/{thread_id}/stream")
async def stream_thread_message(
    thread_id: str,
    payload: SendChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
) -> StreamingResponse:
    if not payload.content.strip():
        raise ValidationError("Message cannot be empty.")
    async with deps.session_factory() as check_session:
        check_service = build_chat_service(deps, check_session)
        await check_service.get_thread(user_id=current_user.id, thread_id=thread_id)

    async def event_stream() -> AsyncIterator[str]:
        async with deps.session_factory() as session:
            service = build_chat_service(deps, session)
            committed = False
            try:
                async for event in service.stream_turn(
                    user=current_user,
                    thread_id=thread_id,
                    payload=payload,
                    now=datetime.now(UTC),
                ):
                    if event.type == "companion_signal":
                        await deps.event_broker.publish(
                            current_user.id,
                            "companion_mood",
                            {"mood": event.mood, "perch": event.perch},
                        )
                    if event.type == "done":
                        await session.commit()
                        committed = True
                        if event.dashboard_mutated:
                            await deps.event_broker.publish(
                                current_user.id,
                                "dashboard_updated",
                                {"thread_id": thread_id},
                            )
                    yield f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"
                if not committed:
                    await session.commit()
                    committed = True
            except asyncio.CancelledError:
                await session.rollback()
                raise
            except DomainError as exc:
                await session.rollback()
                error_event = ChatStreamEvent(type="error", error=exc.message)
                yield f"event: error\ndata: {error_event.model_dump_json()}\n\n"
            except Exception:
                await session.rollback()
                error_event = ChatStreamEvent(
                    type="error",
                    error="The companion could not finish that reply.",
                )
                yield f"event: error\ndata: {error_event.model_dump_json()}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/actions/{action_id}/confirm", response_model=CompanionActionPublic)
async def confirm_action(
    action_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    action_service: Annotated[CompanionActionService, Depends(get_action_service)],
    event_broker: Annotated[UserEventBroker, Depends(get_event_broker)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanionActionPublic:
    action = await action_service.confirm_action(
        user_id=current_user.id,
        action_id=action_id,
        now=datetime.now(UTC),
    )
    await session.commit()
    await event_broker.publish(
        current_user.id,
        "dashboard_updated",
        {"action_id": action.id, "action_type": action.action_type},
    )
    return to_public_action(action)


@router.post("/actions/{action_id}/cancel", response_model=CompanionActionPublic)
async def cancel_action(
    action_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    action_service: Annotated[CompanionActionService, Depends(get_action_service)],
) -> CompanionActionPublic:
    action = await action_service.cancel_action(
        user_id=current_user.id,
        action_id=action_id,
        now=datetime.now(UTC),
    )
    return to_public_action(action)


@router.post("/actions/{action_id}/undo", response_model=CompanionActionPublic)
async def undo_action(
    action_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    action_service: Annotated[CompanionActionService, Depends(get_action_service)],
    event_broker: Annotated[UserEventBroker, Depends(get_event_broker)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanionActionPublic:
    action = await action_service.undo_action(
        user_id=current_user.id,
        action_id=action_id,
        now=datetime.now(UTC),
    )
    await session.commit()
    await event_broker.publish(
        current_user.id,
        "dashboard_updated",
        {"action_id": action.id, "action_type": action.action_type},
    )
    return to_public_action(action)
