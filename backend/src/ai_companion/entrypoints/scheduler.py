import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from ai_companion.adapters.db.repositories import (
    SqlExtensionRepository,
    SqlTriggerRepository,
)
from ai_companion.entrypoints.deps import (
    RuntimeDeps,
    build_extension_service,
    build_heartbeat_service,
)

logger = logging.getLogger(__name__)


class HeartbeatScheduler:
    def __init__(
        self,
        *,
        deps: RuntimeDeps,
        interval_seconds: int = 60,
    ) -> None:
        self._deps = deps
        self._interval_seconds = max(5, interval_seconds)
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="companion-heartbeat-scheduler")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def run_once(self) -> None:
        now = datetime.now(UTC)
        try:
            ext_service = build_extension_service(self._deps)
            await ext_service.sync_due_extensions(now=now)
        except Exception:
            logger.exception("Scheduled extension sync failed")

        async with self._deps.session_factory() as session:
            trigger_repo = SqlTriggerRepository(session)
            trigger_user_ids = await trigger_repo.list_user_ids_with_enabled_triggers()

        ext_repo = SqlExtensionRepository(self._deps.session_factory)
        enabled_ext_rows = await ext_repo.list_enabled_user_extensions()
        user_ids = list(
            dict.fromkeys(
                [
                    *trigger_user_ids,
                    *(row.user_id for row in enabled_ext_rows),
                ]
            )
        )

        for user_id in user_ids:
            try:
                async with self._deps.session_factory() as session:
                    service = build_heartbeat_service(self._deps, session)
                    await service.run_for_user(user_id=user_id, now=now, force=False)
                    await session.commit()
            except Exception:
                logger.exception("Scheduled heartbeat tick failed for user %s", user_id)

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=float(self._interval_seconds),
                )
                break
            except TimeoutError:
                pass
            try:
                await self.run_once()
            except Exception:
                logger.exception("Heartbeat scheduler cycle failed")
