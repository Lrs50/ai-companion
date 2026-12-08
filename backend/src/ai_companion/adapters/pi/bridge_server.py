import asyncio
import contextlib
import hmac
import json
import logging
from dataclasses import dataclass

from ai_companion.adapters.pi.events import as_str_dict
from ai_companion.domain.agent import ToolExecutionResult, ToolExecutor, ToolSchema

_logger = logging.getLogger(__name__)

_MAX_HTTP_HEADER_BYTES = 64 * 1024
_MAX_HTTP_BODY_BYTES = 2 * 1024 * 1024


@dataclass
class ActiveTurnContext:
    tool_executor: ToolExecutor
    system_prompt: str
    tool_steps: int = 0


class LoopbackBridgeServer:
    def __init__(self, *, max_tool_steps: int = 12) -> None:
        self._max_tool_steps = max_tool_steps
        self._lock = asyncio.Lock()
        self._server: asyncio.Server | None = None
        self._port: int | None = None
        self._worker_tools: dict[str, list[ToolSchema]] = {}
        self._active_turns: dict[str, ActiveTurnContext] = {}

    def register_worker_tools(self, worker_token: str, tools: list[ToolSchema]) -> None:
        self._worker_tools[worker_token] = list(tools)

    def unregister_worker(self, worker_token: str) -> None:
        self._worker_tools.pop(worker_token, None)
        self._active_turns.pop(worker_token, None)

    def set_active_turn(self, worker_token: str, context: ActiveTurnContext) -> None:
        self._active_turns[worker_token] = context

    def clear_active_turn(self, worker_token: str) -> None:
        self._active_turns.pop(worker_token, None)

    async def ensure_started(self) -> int:
        if self._server is not None and self._port is not None:
            return self._port

        async with self._lock:
            if self._server is not None and self._port is not None:
                return self._port

            server = await asyncio.start_server(
                self._handle_connection,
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
            self._server = server
            self._port = port
            return port

    async def close(self) -> None:
        self._active_turns.clear()
        self._worker_tools.clear()

        async with self._lock:
            server = self._server
            self._server = None
            self._port = None

        if server is not None:
            server.close()
            await server.wait_closed()

    def _match_worker_tools(self, provided_token: str) -> list[ToolSchema] | None:
        matched: list[ToolSchema] | None = None
        for expected_token, tools in list(self._worker_tools.items()):
            if hmac.compare_digest(expected_token, provided_token):
                matched = tools
        return matched

    def _match_active_turn(self, provided_token: str) -> ActiveTurnContext | None:
        matched: ActiveTurnContext | None = None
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

    async def _handle_connection(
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

            if method == "GET" and path == "/tools":
                tools = self._match_worker_tools(token)
                if tools is None:
                    await self._write_http_json(
                        writer, 401, "Unauthorized", {"error": "Unauthorized"}
                    )
                    return
                await self._write_http_json(
                    writer,
                    200,
                    "OK",
                    {"tools": [schema.model_dump() for schema in tools]},
                )
                return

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

                payload_dict = as_str_dict(raw_payload)
                raw_tool_name = payload_dict.get("tool_name")
                if not isinstance(raw_tool_name, str) or not raw_tool_name.strip():
                    await self._write_http_json(
                        writer,
                        400,
                        "Bad Request",
                        {"ok": False, "summary": "Missing tool_name.", "data": {}},
                    )
                    return

                arguments = as_str_dict(payload_dict.get("arguments"))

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
                    _logger.exception("Bridge tool execution failed for tool=%s", raw_tool_name)
                    result = ToolExecutionResult(
                        ok=False,
                        summary="That action could not be completed.",
                        data={},
                    )

                await self._write_http_json(writer, 200, "OK", result.model_dump())
                return

            await self._write_http_json(writer, 404, "Not Found", {"error": "Not found"})
        except Exception:
            _logger.exception("Companion bridge connection failed")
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
