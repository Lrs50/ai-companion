import asyncio
import contextlib
import hmac
import json
import os
import secrets
import shutil
import sys
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

from ai_companion.domain.agent import (
    AgentEvent,
    AgentTurnRequest,
    ToolExecutionResult,
    ToolExecutor,
)
from ai_companion.domain.companion import CompanionMood

_MAX_HTTP_HEADER_BYTES = 64 * 1024
_MAX_HTTP_BODY_BYTES = 2 * 1024 * 1024
_EXTENSION_PATH = Path(__file__).resolve().parent / "pi_bridge" / "companion_tools.ts"

_TOOL_START_LABELS: dict[str, str] = {
    "list_spaces": "Checking spaces",
    "create_space": "Creating space",
    "rename_space": "Renaming space",
    "delete_space": "Removing space",
    "list_cards": "Checking dashboard",
    "create_card": "Adding card",
    "update_card": "Updating card",
    "move_card": "Moving card",
    "delete_card": "Removing card",
    "add_checklist_item": "Updating checklist",
    "toggle_checklist_item": "Updating checklist",
    "list_memories": "Checking memory",
    "upsert_memory": "Saving memory",
    "clear_memory": "Clearing memory",
    "list_triggers": "Checking reminders",
    "add_card_trigger": "Setting reminder",
    "update_card_trigger": "Updating reminder",
    "delete_card_trigger": "Removing reminder",
    "set_companion_mood": "Shifting mood",
    "web_search": "Checking the web",
}

_TOOL_END_LABELS: dict[str, str] = {
    "list_spaces": "Checked spaces",
    "create_space": "Created space",
    "rename_space": "Renamed space",
    "delete_space": "Removed space",
    "list_cards": "Checked dashboard",
    "create_card": "Added card",
    "update_card": "Updated card",
    "move_card": "Moved card",
    "delete_card": "Removed card",
    "add_checklist_item": "Updated checklist",
    "toggle_checklist_item": "Updated checklist",
    "list_memories": "Checked memory",
    "upsert_memory": "Saved memory",
    "clear_memory": "Cleared memory",
    "list_triggers": "Checked reminders",
    "add_card_trigger": "Set reminder",
    "update_card_trigger": "Updated reminder",
    "delete_card_trigger": "Removed reminder",
    "set_companion_mood": "Updated mood",
    "web_search": "Checked the web",
}

_DIALOG_UI_METHODS = frozenset({"select", "confirm", "input", "editor"})


def human_label_for_tool(tool_name: str, *, completed: bool = False) -> str:
    labels = _TOOL_END_LABELS if completed else _TOOL_START_LABELS
    if tool_name in labels:
        return labels[tool_name]
    cleaned = tool_name.replace("_", " ").strip()
    if not cleaned:
        return "Finished action" if completed else "Working"
    return cleaned.capitalize()


def _parse_companion_mood(raw: object) -> CompanionMood | None:
    if raw == "idle":
        return "idle"
    if raw == "happy":
        return "happy"
    if raw == "alert":
        return "alert"
    if raw == "thinking":
        return "thinking"
    if raw == "watching_city":
        return "watching_city"
    if raw == "sleeping":
        return "sleeping"
    if raw == "talking":
        return "talking"
    return None


def _as_str_dict(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        return {}
    result: dict[str, object] = {}
    for key, value in raw.items():
        if isinstance(key, str):
            result[key] = value
    return result


def _extract_companion_signal(
    result: object,
    fallback_args: dict[str, object] | None,
) -> tuple[CompanionMood | None, str | None]:
    result_dict = _as_str_dict(result)
    details = _as_str_dict(result_dict.get("details"))
    data = _as_str_dict(details.get("data"))

    mood: CompanionMood | None = None
    perch: str | None = None

    for candidate in (data, details, fallback_args or {}):
        if mood is None:
            mood = _parse_companion_mood(candidate.get("mood"))
        if perch is None:
            raw_perch = candidate.get("perch")
            if isinstance(raw_perch, str) and raw_perch.strip():
                perch = raw_perch.strip()

    return mood, perch


def _extract_agent_end_error(payload: dict[str, object]) -> str | None:
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return None
    for item in reversed(messages):
        message = _as_str_dict(item)
        if message.get("role") != "assistant":
            continue
        if message.get("stopReason") == "error":
            err = message.get("errorMessage")
            if isinstance(err, str) and err.strip():
                return err.strip()
            return "The model returned an error."
    return None


def _format_prompt_message(request: AgentTurnRequest) -> str:
    if not request.history:
        return request.user_message

    lines = ["Recent conversation:"]
    for item in request.history:
        speaker = "User" if item.role == "user" else "Assistant"
        lines.append(f"{speaker}: {item.content}")
    lines.append("")
    lines.append("Current user message:")
    lines.append(request.user_message)
    return "\n".join(lines)


def _resolve_pi_command(pi_binary: str, args: list[str]) -> list[str]:
    direct = Path(pi_binary)
    resolved = str(direct.resolve()) if direct.is_file() else shutil.which(pi_binary)
    if not resolved:
        raise FileNotFoundError(f"Pi CLI binary not found: {pi_binary}")

    if sys.platform == "win32" and resolved.lower().endswith((".cmd", ".bat")):
        npm_cli = (
            Path(resolved).resolve().parent
            / "node_modules"
            / "@earendil-works"
            / "pi-coding-agent"
            / "dist"
            / "cli.js"
        )
        node_binary = shutil.which("node")
        if npm_cli.is_file() and node_binary:
            return [node_binary, str(npm_cli), *args]
        return ["cmd.exe", "/d", "/c", resolved, *args]

    return [resolved, *args]


@dataclass
class _ActiveTurnContext:
    tool_executor: ToolExecutor
    system_prompt: str
    tool_steps: int = 0


@dataclass
class _PiWorker:
    key: tuple[str, str, bool]
    process: asyncio.subprocess.Process
    worker_token: str
    last_used: float = field(default_factory=time.monotonic)
    turns_completed: int = 0
    stdout_buffer: bytearray = field(default_factory=bytearray)
    stderr_tail: deque[str] = field(default_factory=lambda: deque(maxlen=20))
    stderr_task: asyncio.Task[None] | None = None

    def is_alive(self) -> bool:
        return self.process.returncode is None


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
        self._gemini_api_key = gemini_api_key
        self._sessions_dir = sessions_dir.resolve()
        self._idle_timeout_seconds = idle_timeout_seconds
        self._turn_timeout_seconds = turn_timeout_seconds
        self._max_tool_steps = max_tool_steps

        self._bridge_lock = asyncio.Lock()
        self._bridge_server: asyncio.Server | None = None
        self._bridge_port: int | None = None
        self._active_turns: dict[str, _ActiveTurnContext] = {}

        self._workers_lock = asyncio.Lock()
        self._workers: dict[tuple[str, str, bool], _PiWorker] = {}
        self._key_locks: dict[tuple[str, str, bool], asyncio.Lock] = {}

    async def _ensure_bridge_started(self) -> int:
        if self._bridge_server is not None and self._bridge_port is not None:
            return self._bridge_port

        async with self._bridge_lock:
            if self._bridge_server is not None and self._bridge_port is not None:
                return self._bridge_port

            server = await asyncio.start_server(
                self._handle_bridge_connection,
                host="127.0.0.1",
                port=0,
            )
            sockets = server.sockets
            if not sockets:
                server.close()
                await server.wait_closed()
                raise RuntimeError("Failed to bind local companion bridge server.")
            sockname = sockets[0].getsockname()
            port = int(sockname[1])
            self._bridge_server = server
            self._bridge_port = port
            return port

    def _match_active_turn(self, provided_token: str) -> _ActiveTurnContext | None:
        matched: _ActiveTurnContext | None = None
        for expected_token, context in list(self._active_turns.items()):
            if hmac.compare_digest(expected_token, provided_token):
                matched = context
        return matched

    async def _read_http_request(
        self,
        reader: asyncio.StreamReader,
    ) -> tuple[str, str, dict[str, str], bytes] | None:
        header_buf = bytearray()
        while b"\r\n\r\n" not in header_buf:
            chunk = await asyncio.wait_for(reader.read(4096), timeout=10.0)
            if not chunk:
                return None
            header_buf.extend(chunk)
            if len(header_buf) > _MAX_HTTP_HEADER_BYTES:
                raise ValueError("HTTP headers too large.")

        header_end = header_buf.index(b"\r\n\r\n")
        raw_header_bytes = bytes(header_buf[:header_end])
        body_buf = bytearray(header_buf[header_end + 4 :])

        header_lines = raw_header_bytes.decode("iso-8859-1").split("\r\n")
        if not header_lines:
            return None

        request_parts = header_lines[0].split(" ")
        if len(request_parts) < 2:
            return None
        method = request_parts[0].upper()
        path = request_parts[1].split("?", maxsplit=1)[0]

        headers: dict[str, str] = {}
        for line in header_lines[1:]:
            if ":" not in line:
                continue
            name, value = line.split(":", maxsplit=1)
            headers[name.strip().lower()] = value.strip()

        transfer_encoding = headers.get("transfer-encoding", "").lower()
        if "chunked" in transfer_encoding:
            body_bytes = await self._read_chunked_body(reader, body_buf)
        else:
            content_length = int(headers.get("content-length", "0"))
            if content_length < 0 or content_length > _MAX_HTTP_BODY_BYTES:
                raise ValueError("Invalid content length.")
            while len(body_buf) < content_length:
                remaining = content_length - len(body_buf)
                chunk = await asyncio.wait_for(reader.read(min(65536, remaining)), timeout=10.0)
                if not chunk:
                    break
                body_buf.extend(chunk)
            body_bytes = bytes(body_buf[:content_length])

        return method, path, headers, body_bytes

    async def _read_chunked_body(
        self,
        reader: asyncio.StreamReader,
        initial_buf: bytearray,
    ) -> bytes:
        buf = initial_buf
        decoded = bytearray()
        while True:
            while b"\r\n" not in buf:
                chunk = await asyncio.wait_for(reader.read(4096), timeout=10.0)
                if not chunk:
                    return bytes(decoded)
                buf.extend(chunk)
            line_end = buf.index(b"\r\n")
            size_token = bytes(buf[:line_end]).decode("ascii").split(";", maxsplit=1)[0].strip()
            del buf[: line_end + 2]
            chunk_size = int(size_token, 16)
            if chunk_size == 0:
                return bytes(decoded)
            if len(decoded) + chunk_size > _MAX_HTTP_BODY_BYTES:
                raise ValueError("Chunked body too large.")
            while len(buf) < chunk_size + 2:
                more = await asyncio.wait_for(reader.read(65536), timeout=10.0)
                if not more:
                    break
                buf.extend(more)
            decoded.extend(buf[:chunk_size])
            del buf[: chunk_size + 2]

    async def _write_http_json(
        self,
        writer: asyncio.StreamWriter,
        status_code: int,
        reason: str,
        payload: dict[str, object],
    ) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        response = (
            f"HTTP/1.1 {status_code} {reason}\r\n"
            "Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii") + body
        writer.write(response)
        await writer.drain()

    async def _handle_bridge_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            parsed = await self._read_http_request(reader)
            if parsed is None:
                await self._write_http_json(writer, 400, "Bad Request", {"error": "Malformed"})
                return

            method, path, headers, body_bytes = parsed
            auth_header = headers.get("authorization", "")
            if not auth_header.startswith("Bearer "):
                await self._write_http_json(writer, 401, "Unauthorized", {"error": "Unauthorized"})
                return

            token = auth_header.removeprefix("Bearer ").strip()
            turn_context = self._match_active_turn(token)
            if turn_context is None:
                await self._write_http_json(writer, 401, "Unauthorized", {"error": "Unauthorized"})
                return

            if method == "GET" and path == "/system-prompt":
                await self._write_http_json(
                    writer,
                    200,
                    "OK",
                    {"system_prompt": turn_context.system_prompt},
                )
                return

            if method == "POST" and path == "/tool":
                try:
                    raw_payload: object = json.loads(body_bytes.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    await self._write_http_json(
                        writer,
                        400,
                        "Bad Request",
                        {"ok": False, "summary": "Invalid JSON body.", "data": {}},
                    )
                    return

                payload_dict = _as_str_dict(raw_payload)
                raw_tool_name = payload_dict.get("tool_name")
                if not isinstance(raw_tool_name, str) or not raw_tool_name.strip():
                    await self._write_http_json(
                        writer,
                        400,
                        "Bad Request",
                        {"ok": False, "summary": "Missing tool_name.", "data": {}},
                    )
                    return

                arguments = _as_str_dict(payload_dict.get("arguments"))

                if turn_context.tool_steps >= self._max_tool_steps:
                    limit_result = ToolExecutionResult(
                        ok=False,
                        summary="Tool step limit reached for this turn. Wrap up your reply now.",
                        data={},
                    )
                    await self._write_http_json(writer, 200, "OK", limit_result.model_dump())
                    return

                turn_context.tool_steps += 1
                try:
                    result = await turn_context.tool_executor.execute_tool(
                        tool_name=raw_tool_name.strip(),
                        arguments=arguments,
                    )
                except Exception:
                    result = ToolExecutionResult(
                        ok=False,
                        summary="That action could not be completed.",
                        data={},
                    )

                await self._write_http_json(writer, 200, "OK", result.model_dump())
                return

            await self._write_http_json(writer, 404, "Not Found", {"error": "Not found"})
        except Exception:
            with contextlib.suppress(Exception):
                await self._write_http_json(
                    writer,
                    500,
                    "Internal Server Error",
                    {"ok": False, "summary": "Bridge server error.", "data": {}},
                )
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _drain_stderr(self, worker: _PiWorker) -> None:
        stderr = worker.process.stderr
        if stderr is None:
            return
        try:
            while True:
                line = await stderr.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace").strip()
                if decoded:
                    worker.stderr_tail.append(decoded)
        except asyncio.CancelledError:
            raise
        except Exception:
            return

    async def _spawn_worker(self, key: tuple[str, str, bool]) -> _PiWorker:
        user_id, model, web_search_enabled = key
        port = await self._ensure_bridge_started()

        safe_user_dir = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in user_id)
        agent_dir = self._sessions_dir / (safe_user_dir or "user")
        agent_dir.mkdir(parents=True, exist_ok=True)

        worker_token = secrets.token_urlsafe(32)
        pi_args = [
            "--mode",
            "rpc",
            "--no-session",
            "--no-builtin-tools",
            "--no-extensions",
            "--no-skills",
            "--no-prompt-templates",
            "--no-themes",
            "--no-context-files",
            "--provider",
            "google",
            "--model",
            model,
            "--system-prompt",
            "You are a helpful AI companion.",
            "-e",
            str(_EXTENSION_PATH),
        ]
        cmd = _resolve_pi_command(self._pi_binary, pi_args)

        env = dict(os.environ)
        env["PI_CODING_AGENT_DIR"] = str(agent_dir)
        env["PI_OFFLINE"] = "1"
        env["PI_SKIP_VERSION_CHECK"] = "1"
        env["PI_TELEMETRY"] = "0"
        env["GEMINI_API_KEY"] = self._gemini_api_key
        env["COMPANION_BRIDGE_URL"] = f"http://127.0.0.1:{port}/tool"
        env["COMPANION_BRIDGE_TOKEN"] = worker_token
        env["COMPANION_WEB_SEARCH"] = "1" if web_search_enabled else "0"

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        worker = _PiWorker(key=key, process=process, worker_token=worker_token)
        worker.stderr_task = asyncio.create_task(self._drain_stderr(worker))
        return worker

    async def _terminate_worker(self, worker: _PiWorker) -> None:
        async with self._workers_lock:
            existing = self._workers.get(worker.key)
            if existing is worker:
                self._workers.pop(worker.key, None)

        self._active_turns.pop(worker.worker_token, None)

        stdin = worker.process.stdin
        if stdin is not None:
            with contextlib.suppress(Exception):
                stdin.close()

        if worker.is_alive():
            with contextlib.suppress(ProcessLookupError):
                worker.process.terminate()
            try:
                await asyncio.wait_for(worker.process.wait(), timeout=2.0)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    worker.process.kill()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(worker.process.wait(), timeout=2.0)

        if worker.stderr_task is not None:
            worker.stderr_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await worker.stderr_task

    async def _evict_idle_workers(self) -> None:
        now = time.monotonic()
        stale_workers: list[_PiWorker] = []
        async with self._workers_lock:
            for key, worker in list(self._workers.items()):
                key_lock = self._key_locks.get(key)
                if key_lock is not None and key_lock.locked():
                    continue
                if not worker.is_alive() or (now - worker.last_used) > self._idle_timeout_seconds:
                    stale_workers.append(self._workers.pop(key))

        for worker in stale_workers:
            await self._terminate_worker(worker)

    async def _get_key_lock(self, key: tuple[str, str, bool]) -> asyncio.Lock:
        async with self._workers_lock:
            return self._key_locks.setdefault(key, asyncio.Lock())

    async def _get_or_spawn_worker(self, key: tuple[str, str, bool]) -> _PiWorker:
        async with self._workers_lock:
            existing = self._workers.get(key)
            if existing is not None and existing.is_alive():
                return existing
            if existing is not None:
                self._workers.pop(key, None)

        worker = await self._spawn_worker(key)
        async with self._workers_lock:
            self._workers[key] = worker
            return worker

    async def _send_command(self, worker: _PiWorker, command: dict[str, object]) -> None:
        stdin = worker.process.stdin
        if stdin is None or not worker.is_alive():
            raise RuntimeError("Pi worker process is not running.")
        encoded = (json.dumps(command, separators=(",", ":")) + "\n").encode("utf-8")
        stdin.write(encoded)
        await stdin.drain()

    async def _read_jsonl_event(
        self,
        worker: _PiWorker,
        deadline: float,
    ) -> dict[str, object] | None:
        stdout = worker.process.stdout
        if stdout is None:
            return None

        while True:
            newline_index = worker.stdout_buffer.find(b"\n")
            if newline_index != -1:
                raw_line = bytes(worker.stdout_buffer[:newline_index])
                del worker.stdout_buffer[: newline_index + 1]
                cleaned = raw_line.removesuffix(b"\r")
                if not cleaned.strip():
                    continue
                try:
                    parsed: object = json.loads(cleaned.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    continue
                if isinstance(parsed, dict):
                    return _as_str_dict(parsed)
                continue

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for Pi RPC output.")

            chunk = await asyncio.wait_for(stdout.read(65536), timeout=remaining)
            if not chunk:
                if worker.stdout_buffer:
                    trailing = bytes(worker.stdout_buffer).removesuffix(b"\r")
                    worker.stdout_buffer.clear()
                    if trailing.strip():
                        try:
                            parsed_tail: object = json.loads(trailing.decode("utf-8"))
                        except (UnicodeDecodeError, ValueError):
                            return None
                        if isinstance(parsed_tail, dict):
                            return _as_str_dict(parsed_tail)
                return None
            worker.stdout_buffer.extend(chunk)

    async def _reset_worker_session(self, worker: _PiWorker, deadline: float) -> bool:
        req_id = f"reset-{uuid.uuid4().hex}"
        try:
            await self._send_command(worker, {"id": req_id, "type": "new_session"})
            while True:
                event = await self._read_jsonl_event(worker, deadline)
                if event is None:
                    return False
                if event.get("type") == "response" and event.get("id") == req_id:
                    if event.get("success") is not True:
                        return False
                    data = _as_str_dict(event.get("data"))
                    return data.get("cancelled") is not True
        except Exception:
            return False

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        await self._evict_idle_workers()
        key = (request.user_id, request.model, request.web_search_enabled)
        key_lock = await self._get_key_lock(key)

        async with key_lock:
            try:
                worker = await self._get_or_spawn_worker(key)
            except FileNotFoundError:
                yield AgentEvent(
                    type="error",
                    error="The Pi agent CLI could not be found on this machine.",
                )
                return
            except Exception:
                yield AgentEvent(
                    type="error",
                    error="Could not start the companion runtime right now.",
                )
                return

            worker_broken = False
            deadline = time.monotonic() + float(self._turn_timeout_seconds)

            if worker.turns_completed > 0:
                reset_ok = await self._reset_worker_session(worker, deadline)
                if not reset_ok:
                    await self._terminate_worker(worker)
                    try:
                        worker = await self._get_or_spawn_worker(key)
                    except Exception:
                        yield AgentEvent(
                            type="error",
                            error="Could not restart the companion runtime right now.",
                        )
                        return

            turn_context = _ActiveTurnContext(
                tool_executor=tool_executor,
                system_prompt=request.system_prompt,
            )
            self._active_turns[worker.worker_token] = turn_context

            try:
                prompt_req_id = f"prompt-{uuid.uuid4().hex}"
                prompt_cmd: dict[str, object] = {
                    "id": prompt_req_id,
                    "type": "prompt",
                    "message": _format_prompt_message(request),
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

                await self._send_command(worker, prompt_cmd)

                tool_call_args: dict[str, dict[str, object]] = {}
                emitted_text = False
                last_error: str | None = None

                while True:
                    event = await self._read_jsonl_event(worker, deadline)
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
                            and method in _DIALOG_UI_METHODS
                            and isinstance(req_id, str)
                        ):
                            await self._send_command(
                                worker,
                                {
                                    "type": "extension_ui_response",
                                    "id": req_id,
                                    "cancelled": True,
                                },
                            )
                        continue

                    if event_type == "message_update":
                        assistant_event = _as_str_dict(event.get("assistantMessageEvent"))
                        delta_type = assistant_event.get("type")
                        if delta_type == "text_delta":
                            delta = assistant_event.get("delta")
                            if isinstance(delta, str) and delta:
                                emitted_text = True
                                yield AgentEvent(type="token", text=delta)
                        elif delta_type == "error":
                            err_obj = _as_str_dict(assistant_event.get("error"))
                            raw_err_msg = err_obj.get("errorMessage") or assistant_event.get(
                                "reason"
                            )
                            err_text = (
                                raw_err_msg.strip()
                                if isinstance(raw_err_msg, str) and raw_err_msg.strip()
                                else "The companion ran into a model error."
                            )
                            worker_broken = True
                            yield AgentEvent(type="error", error=err_text)
                            return
                        continue

                    if event_type == "tool_execution_start":
                        raw_tool = event.get("toolName")
                        if isinstance(raw_tool, str) and raw_tool:
                            tool_call_id = event.get("toolCallId")
                            if isinstance(tool_call_id, str) and tool_call_id:
                                tool_call_args[tool_call_id] = _as_str_dict(event.get("args"))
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
                                mood, perch = _extract_companion_signal(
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
                        agent_end_error = _extract_agent_end_error(event)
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
                    await self._send_command(worker, {"type": "abort"})
                yield AgentEvent(
                    type="error",
                    error="The companion took too long to respond.",
                )
            except Exception:
                worker_broken = True
                yield AgentEvent(
                    type="error",
                    error="The companion could not finish that reply.",
                )
            finally:
                self._active_turns.pop(worker.worker_token, None)
                worker.last_used = time.monotonic()
                if worker_broken:
                    await self._terminate_worker(worker)

    async def shutdown(self) -> None:
        async with self._workers_lock:
            workers = list(self._workers.values())
            self._workers.clear()
            self._key_locks.clear()

        for worker in workers:
            await self._terminate_worker(worker)

        self._active_turns.clear()

        async with self._bridge_lock:
            server = self._bridge_server
            self._bridge_server = None
            self._bridge_port = None

        if server is not None:
            server.close()
            await server.wait_closed()
