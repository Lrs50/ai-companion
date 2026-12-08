import asyncio
import contextlib
from collections.abc import AsyncIterator

from pydantic import BaseModel, Field


class LiveEvent(BaseModel):
    event: str
    data: dict[str, object] = Field(default_factory=dict)


class UserEventBroker:
    def __init__(self, max_queue_size: int = 100) -> None:
        self._max_queue_size = max_queue_size
        self._subscribers: dict[str, set[asyncio.Queue[LiveEvent]]] = {}

    async def subscribe(self, user_id: str) -> AsyncIterator[LiveEvent]:
        queue: asyncio.Queue[LiveEvent] = asyncio.Queue(maxsize=self._max_queue_size)
        user_queues = self._subscribers.setdefault(user_id, set())
        user_queues.add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            current_queues = self._subscribers.get(user_id)
            if current_queues is not None:
                current_queues.discard(queue)
                if not current_queues:
                    self._subscribers.pop(user_id, None)

    async def publish(self, user_id: str, event: str, data: dict[str, object]) -> None:
        queues = list(self._subscribers.get(user_id, ()))
        if not queues:
            return

        live_event = LiveEvent(event=event, data=data)
        for queue in queues:
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(live_event)
