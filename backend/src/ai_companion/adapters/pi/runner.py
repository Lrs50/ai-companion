import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from ai_companion.adapters.pi.bridge_server import ActiveTurnContext, LoopbackBridgeServer
from ai_companion.adapters.pi.events import (
    DIALOG_UI_METHODS,
    as_str_dict,
    extract_agent_end_error,
    extract_companion_signal,
    format_prompt_message,
    human_label_for_tool,
    parse_message_update_event,
)
from ai_companion.adapters.pi.worker_pool import PiWorkerPool, compute_tools_signature
from ai_companion.domain.agent import (
    AgentEvent,
    AgentTurnRequest,
    ToolExecutor,
    ToolSchema,
)

_logger = logging.getLogger(__name__)


class PiRpcAgentRunner:
    def __init__(
        self,
        pi_binary: str,
        gemini_api_key: str,
        sessions_dir: Path,
        idle_timeout_seconds: int = 300,
        turn_timeout_seconds: int = 90,
        max_tool_steps: int = 12,
    ) -> None:
        self._pi_binary = pi_binary
        self._turn_timeout_seconds = turn_timeout_seconds
        self._bridge_server = LoopbackBridgeServer(max_tool_steps=max_tool_steps)
        self._worker_pool = PiWorkerPool(
            pi_binary=pi_binary,
            gemini_api_key=gemini_api_key,
            sessions_dir=sessions_dir,
            bridge_server=self._bridge_server,
            idle_timeout_seconds=idle_timeout_seconds,
        )

    async def prewarm(
        self,
        *,
        user_id: str,
        model: str,
        tools: list[ToolSchema],
    ) -> None:
        await self._worker_pool.evict_idle_workers()
        key = (user_id, model, compute_tools_signature(tools))
        key_lock = await self._worker_pool.get_key_lock(key)

        async with key_lock:
            try:
                worker = await self._worker_pool.get_or_spawn_worker(key, tools)
                deadline = time.monotonic() + min(20.0, float(self._turn_timeout_seconds))
                ready = await self._worker_pool.probe_worker_ready(worker, deadline)
                worker.last_used = time.monotonic()
                if not ready:
                    await self._worker_pool.terminate_worker(worker)
            except FileNotFoundError:
                _logger.warning("Pi CLI binary not found during prewarm: %s", self._pi_binary)
            except Exception:
                _logger.exception("Pi worker prewarm failed for key=%s", key)

    async def abort_turn(self, *, user_id: str) -> bool:
        return await self._worker_pool.abort_user_workers(user_id)

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        await self._worker_pool.evict_idle_workers()
        key = (request.user_id, request.model, compute_tools_signature(request.tools))
        key_lock = await self._worker_pool.get_key_lock(key)

        async with key_lock:
            try:
                worker = await self._worker_pool.get_or_spawn_worker(key, request.tools)
            except FileNotFoundError:
                _logger.warning("Pi CLI binary not found: %s", self._pi_binary)
                yield AgentEvent(
                    type="error",
                    error="The Pi agent CLI could not be found on this machine.",
                )
                return
            except Exception:
                _logger.exception("Failed to spawn Pi worker for key=%s", key)
                yield AgentEvent(
                    type="error",
                    error="Could not start the companion runtime right now.",
                )
                return

            worker_broken = False
            deadline = time.monotonic() + float(self._turn_timeout_seconds)

            if worker.turns_completed > 0:
                reset_ok = await self._worker_pool.reset_worker_session(worker, deadline)
                if not reset_ok:
                    await self._worker_pool.terminate_worker(worker)
                    try:
                        worker = await self._worker_pool.get_or_spawn_worker(key, request.tools)
                    except Exception:
                        _logger.exception(
                            "Failed to restart Pi worker after reset failure for key=%s", key
                        )
                        yield AgentEvent(
                            type="error",
                            error="Could not restart the companion runtime right now.",
                        )
                        return

            thinking_ok = await self._worker_pool.set_thinking_level(
                worker,
                request.thinking_level,
                deadline,
            )
            if not thinking_ok:
                await self._worker_pool.terminate_worker(worker)
                try:
                    worker = await self._worker_pool.get_or_spawn_worker(key, request.tools)
                    await self._worker_pool.set_thinking_level(
                        worker,
                        request.thinking_level,
                        deadline,
                    )
                except Exception:
                    _logger.exception(
                        "Failed to restart Pi worker after thinking sync failure for key=%s",
                        key,
                    )
                    yield AgentEvent(
                        type="error",
                        error="Could not restart the companion runtime right now.",
                    )
                    return

            turn_context = ActiveTurnContext(
                tool_executor=tool_executor,
                system_prompt=request.system_prompt,
            )
            self._bridge_server.set_active_turn(worker.worker_token, turn_context)

            try:
                prompt_req_id = f"prompt-{uuid.uuid4().hex}"
                prompt_cmd: dict[str, object] = {
                    "id": prompt_req_id,
                    "type": "prompt",
                    "message": format_prompt_message(request),
                }
                if request.images:
                    prompt_cmd["images"] = [
                        {
                            "type": "image",
                            "data": img.data_base64,
                            "mimeType": img.mime_type,
                        }
                        for img in request.images
                    ]

                await self._worker_pool.send_command(worker, prompt_cmd)

                tool_call_args: dict[str, dict[str, object]] = {}
                emitted_text = False
                last_error: str | None = None

                while True:
                    event = await self._worker_pool.read_jsonl_event(worker, deadline)
                    if event is None:
                        worker_broken = True
                        error_detail = last_error or "The companion process stopped unexpectedly."
                        yield AgentEvent(type="error", error=error_detail)
                        return

                    event_type = event.get("type")

                    if event_type == "response":
                        if event.get("id") == prompt_req_id and event.get("success") is False:
                            raw_err = event.get("error")
                            err_text = (
                                raw_err.strip()
                                if isinstance(raw_err, str) and raw_err.strip()
                                else "The companion could not start that reply."
                            )
                            worker_broken = True
                            yield AgentEvent(type="error", error=err_text)
                            return
                        continue

                    if event_type == "extension_ui_request":
                        method = event.get("method")
                        req_id = event.get("id")
                        if (
                            isinstance(method, str)
                            and method in DIALOG_UI_METHODS
                            and isinstance(req_id, str)
                        ):
                            await self._worker_pool.send_command(
                                worker,
                                {
                                    "type": "extension_ui_response",
                                    "id": req_id,
                                    "cancelled": True,
                                },
                            )
                        continue

                    if event_type == "message_update":
                        parsed_event = parse_message_update_event(event)
                        if parsed_event is not None:
                            if parsed_event.type == "token":
                                emitted_text = True
                                yield parsed_event
                            elif parsed_event.type in ("thinking_start", "thinking_end"):
                                yield parsed_event
                            elif parsed_event.type == "error":
                                worker_broken = True
                                yield parsed_event
                                return
                        continue

                    if event_type == "tool_execution_start":
                        raw_tool = event.get("toolName")
                        if isinstance(raw_tool, str) and raw_tool:
                            tool_call_id = event.get("toolCallId")
                            if isinstance(tool_call_id, str) and tool_call_id:
                                tool_call_args[tool_call_id] = as_str_dict(event.get("args"))
                            yield AgentEvent(
                                type="tool_start",
                                tool_name=raw_tool,
                                tool_label=human_label_for_tool(raw_tool, completed=False),
                            )
                        continue

                    if event_type == "tool_execution_end":
                        raw_tool = event.get("toolName")
                        if isinstance(raw_tool, str) and raw_tool:
                            tool_call_id = event.get("toolCallId")
                            saved_args = (
                                tool_call_args.pop(tool_call_id, None)
                                if isinstance(tool_call_id, str)
                                else None
                            )
                            yield AgentEvent(
                                type="tool_end",
                                tool_name=raw_tool,
                                tool_label=human_label_for_tool(raw_tool, completed=True),
                            )
                            if (
                                raw_tool == "set_companion_mood"
                                and event.get("isError") is not True
                            ):
                                mood, perch = extract_companion_signal(
                                    event.get("result"),
                                    saved_args,
                                )
                                if mood is not None:
                                    yield AgentEvent(
                                        type="companion_signal",
                                        mood=mood,
                                        perch=perch,
                                    )
                        continue

                    if event_type == "auto_retry_end" and event.get("success") is False:
                        final_err = event.get("finalError")
                        if isinstance(final_err, str) and final_err.strip():
                            last_error = final_err.strip()
                        continue

                    if event_type == "extension_error":
                        ext_err = event.get("error")
                        if isinstance(ext_err, str) and ext_err.strip():
                            last_error = ext_err.strip()
                        continue

                    if event_type == "agent_end":
                        agent_end_error = extract_agent_end_error(event)
                        if agent_end_error is not None and not emitted_text:
                            worker_broken = True
                            yield AgentEvent(type="error", error=agent_end_error)
                            return
                        worker.turns_completed += 1
                        yield AgentEvent(type="done")
                        return

            except TimeoutError:
                worker_broken = True
                with contextlib.suppress(Exception):
                    await self._worker_pool.send_command(worker, {"type": "abort"})
                yield AgentEvent(
                    type="error",
                    error="The companion took too long to respond.",
                )
            except Exception:
                _logger.exception("Pi RPC turn failed for key=%s", key)
                worker_broken = True
                yield AgentEvent(
                    type="error",
                    error="The companion could not finish that reply.",
                )
            finally:
                self._bridge_server.clear_active_turn(worker.worker_token)
                worker.last_used = time.monotonic()
                if worker_broken:
                    await self._worker_pool.terminate_worker(worker)

    async def shutdown(self) -> None:
        await self._worker_pool.shutdown()
        await self._bridge_server.close()
