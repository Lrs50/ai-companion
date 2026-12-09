import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from ai_companion.adapters.events import LiveEvent, UserEventBroker
from ai_companion.domain.auth import User
from ai_companion.domain.heartbeat import CompanionEvent, EventFeedbackRequest
from ai_companion.entrypoints.deps import (
    get_current_user,
    get_event_broker,
    get_heartbeat_service,
)
from ai_companion.services.heartbeat import HeartbeatService

router = APIRouter(prefix="/api/events", tags=["events"])

_KEEPALIVE_TIMEOUT_SECONDS = 20.0


@router.get("/stream")
async def stream_events(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    event_broker: Annotated[UserEventBroker, Depends(get_event_broker)],
) -> StreamingResponse:
    async def event_stream() -> AsyncIterator[str]:
        subscription = event_broker.subscribe(current_user.id)

        async def _next_event() -> LiveEvent:
            return await anext(subscription)

        pending_task: asyncio.Task[LiveEvent] | None = None
        try:
            while True:
                if await request.is_disconnected():
                    break
                if pending_task is None:
                    pending_task = asyncio.create_task(_next_event())
                done, _ = await asyncio.wait(
                    {pending_task},
                    timeout=_KEEPALIVE_TIMEOUT_SECONDS,
                )
                if pending_task in done:
                    try:
                        event = pending_task.result()
                    except StopAsyncIteration:
                        pending_task = None
                        break
                    pending_task = None
                    payload = json.dumps(event.data)
                    yield f"event: {event.event}\ndata: {payload}\n\n"
                else:
                    if await request.is_disconnected():
                        break
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            return
        finally:
            if pending_task is not None and not pending_task.done():
                pending_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                    await pending_task
            if isinstance(subscription, AsyncGenerator):
                with contextlib.suppress(Exception):
                    await subscription.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/recent", response_model=list[CompanionEvent])
async def list_recent_events(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[HeartbeatService, Depends(get_heartbeat_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[CompanionEvent]:
    return await service.list_recent_events(user_id=current_user.id, limit=limit)


@router.post("/{event_id}/feedback", response_model=CompanionEvent)
async def submit_event_feedback(
    event_id: str,
    payload: EventFeedbackRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[HeartbeatService, Depends(get_heartbeat_service)],
) -> CompanionEvent:
    return await service.record_feedback(
        user_id=current_user.id,
        event_id=event_id,
        outcome=payload.outcome,
    )
