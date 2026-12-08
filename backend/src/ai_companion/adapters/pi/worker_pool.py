import asyncio
import contextlib
import hashlib
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from ai_companion.adapters.pi.bridge_server import LoopbackBridgeServer
from ai_companion.adapters.pi.events import as_str_dict
from ai_companion.domain.agent import ToolSchema

_logger = logging.getLogger(__name__)

_EXTENSION_PATH = Path(__file__).resolve().parent / "companion_tools.ts"

WorkerKey = tuple[str, str, str]


def compute_tools_signature(tools: list[ToolSchema]) -> str:
    joined = "\n".join(sorted(tool.name for tool in tools))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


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
class PiWorker:
    key: WorkerKey
    process: subprocess.Popen[bytes]
    worker_token: str
    stdout_queue: asyncio.Queue[bytes | None]
    last_used: float = field(default_factory=time.monotonic)
    turns_completed: int = 0
    current_thinking_level: str | None = None
    stdout_buffer: bytearray = field(default_factory=bytearray)
    stderr_tail: deque[str] = field(default_factory=lambda: deque(maxlen=20))
    stdout_thread: threading.Thread | None = None
    stderr_thread: threading.Thread | None = None
    write_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def is_alive(self) -> bool:
        return self.process.poll() is None


class PiWorkerPool:
    def __init__(
        self,
        *,
        pi_binary: str,
        gemini_api_key: str,
        sessions_dir: Path,
        bridge_server: LoopbackBridgeServer,
        idle_timeout_seconds: int = 300,
    ) -> None:
        self._pi_binary = pi_binary
        self._gemini_api_key = gemini_api_key
        self._sessions_dir = sessions_dir.resolve()
        self._bridge_server = bridge_server
        self._idle_timeout_seconds = idle_timeout_seconds

        self._workers_lock = asyncio.Lock()
        self._workers: dict[WorkerKey, PiWorker] = {}
        self._key_locks: dict[WorkerKey, asyncio.Lock] = {}

    @staticmethod
    def _pump_stdout_thread(
        process: subprocess.Popen[bytes],
        loop: asyncio.AbstractEventLoop,
        queue: asyncio.Queue[bytes | None],
    ) -> None:
        stdout = process.stdout
        if stdout is None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(queue.put_nowait, None)
            return
        try:
            fd = stdout.fileno()
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(queue.put_nowait, chunk)
        except OSError:
            pass
        finally:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(queue.put_nowait, None)

    @staticmethod
    def _pump_stderr_thread(worker: PiWorker) -> None:
        stderr = worker.process.stderr
        if stderr is None:
            return
        try:
            for raw_line in iter(stderr.readline, b""):
                decoded = raw_line.decode("utf-8", errors="replace").strip()
                if decoded:
                    worker.stderr_tail.append(decoded)
        except OSError:
            return

    async def get_key_lock(self, key: WorkerKey) -> asyncio.Lock:
        async with self._workers_lock:
            return self._key_locks.setdefault(key, asyncio.Lock())

    async def get_or_spawn_worker(
        self,
        key: WorkerKey,
        tools: list[ToolSchema],
    ) -> PiWorker:
        async with self._workers_lock:
            existing = self._workers.get(key)
            if existing is not None and existing.is_alive():
                return existing
            if existing is not None:
                self._workers.pop(key, None)
                self._bridge_server.unregister_worker(existing.worker_token)

        worker = await self._spawn_worker(key, tools)
        async with self._workers_lock:
            self._workers[key] = worker
            return worker

    async def _spawn_worker(self, key: WorkerKey, tools: list[ToolSchema]) -> PiWorker:
        user_id, model, _tools_sig = key
        port = await self._bridge_server.ensure_started()

        safe_user_dir = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in user_id)
        agent_dir = self._sessions_dir / (safe_user_dir or "user")
        agent_dir.mkdir(parents=True, exist_ok=True)

        worker_token = secrets.token_urlsafe(32)
        self._bridge_server.register_worker_tools(worker_token, tools)

        pi_args = [
            "--mode",
            "rpc",
            "--no-session",
            "--session-dir",
            str(agent_dir),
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
            "--thinking",
            "off",
            "--system-prompt",
            "You are a helpful AI companion.",
            "-e",
            str(_EXTENSION_PATH),
        ]

        try:
            cmd = _resolve_pi_command(self._pi_binary, pi_args)

            env = dict(os.environ)
            env["PI_CODING_AGENT_DIR"] = str(agent_dir)
            env["PI_OFFLINE"] = "1"
            env["PI_SKIP_VERSION_CHECK"] = "1"
            env["PI_TELEMETRY"] = "0"
            env["GEMINI_API_KEY"] = self._gemini_api_key
            env["COMPANION_BRIDGE_URL"] = f"http://127.0.0.1:{port}/tool"
            env["COMPANION_BRIDGE_TOKEN"] = worker_token

            process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(agent_dir),
                env=env,
                bufsize=0,
            )
        except Exception:
            self._bridge_server.unregister_worker(worker_token)
            raise

        loop = asyncio.get_running_loop()
        stdout_queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        worker = PiWorker(
            key=key,
            process=process,
            worker_token=worker_token,
            stdout_queue=stdout_queue,
        )
        worker.stdout_thread = threading.Thread(
            target=self._pump_stdout_thread,
            args=(process, loop, stdout_queue),
            name=f"pi-stdout-{safe_user_dir[:12]}",
            daemon=True,
        )
        worker.stderr_thread = threading.Thread(
            target=self._pump_stderr_thread,
            args=(worker,),
            name=f"pi-stderr-{safe_user_dir[:12]}",
            daemon=True,
        )
        worker.stdout_thread.start()
        worker.stderr_thread.start()
        return worker

    async def send_command(self, worker: PiWorker, command: dict[str, object]) -> None:
        stdin = worker.process.stdin
        if stdin is None or not worker.is_alive():
            raise RuntimeError("Pi worker process is not running.")
        encoded = (json.dumps(command, separators=(",", ":")) + "\n").encode("utf-8")

        def _write() -> None:
            stdin.write(encoded)
            stdin.flush()

        async with worker.write_lock:
            await asyncio.to_thread(_write)

    async def read_jsonl_event(
        self,
        worker: PiWorker,
        deadline: float,
    ) -> dict[str, object] | None:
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
                    return as_str_dict(parsed)
                continue

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for Pi RPC output.")

            chunk = await asyncio.wait_for(worker.stdout_queue.get(), timeout=remaining)
            if chunk is None:
                if worker.stdout_buffer:
                    trailing = bytes(worker.stdout_buffer).removesuffix(b"\r")
                    worker.stdout_buffer.clear()
                    if trailing.strip():
                        try:
                            parsed_tail: object = json.loads(trailing.decode("utf-8"))
                        except (UnicodeDecodeError, ValueError):
                            return None
                        if isinstance(parsed_tail, dict):
                            return as_str_dict(parsed_tail)
                return None
            worker.stdout_buffer.extend(chunk)

    async def probe_worker_ready(self, worker: PiWorker, deadline: float) -> bool:
        req_id = f"state-{uuid.uuid4().hex}"
        try:
            await self.send_command(worker, {"id": req_id, "type": "get_state"})
            while True:
                event = await self.read_jsonl_event(worker, deadline)
                if event is None:
                    return False
                if event.get("type") == "response" and event.get("id") == req_id:
                    return event.get("success") is True
        except Exception:
            _logger.exception("Pi worker readiness probe failed for key=%s", worker.key)
            return False

    async def reset_worker_session(self, worker: PiWorker, deadline: float) -> bool:
        req_id = f"reset-{uuid.uuid4().hex}"
        try:
            await self.send_command(worker, {"id": req_id, "type": "new_session"})
            while True:
                event = await self.read_jsonl_event(worker, deadline)
                if event is None:
                    return False
                if event.get("type") == "response" and event.get("id") == req_id:
                    if event.get("success") is not True:
                        return False
                    data = as_str_dict(event.get("data"))
                    return data.get("cancelled") is not True
        except Exception:
            _logger.exception("Pi worker session reset failed for key=%s", worker.key)
            return False

    async def set_thinking_level(
        self,
        worker: PiWorker,
        level: str,
        deadline: float,
    ) -> bool:
        if worker.current_thinking_level == level:
            return True

        req_id = f"thinking-{uuid.uuid4().hex}"
        try:
            await self.send_command(
                worker,
                {"id": req_id, "type": "set_thinking_level", "level": level},
            )
            while True:
                event = await self.read_jsonl_event(worker, deadline)
                if event is None:
                    return False
                if event.get("type") == "response" and event.get("id") == req_id:
                    if event.get("success") is not True:
                        _logger.debug(
                            "Pi worker ignored set_thinking_level=%s for key=%s: %s",
                            level,
                            worker.key,
                            event.get("error"),
                        )
                    worker.current_thinking_level = level
                    return True
        except Exception:
            _logger.exception("Pi worker set_thinking_level failed for key=%s", worker.key)
            return False

    async def abort_user_workers(self, user_id: str) -> bool:
        async with self._workers_lock:
            matching = [
                worker
                for worker in self._workers.values()
                if worker.key[0] == user_id and worker.is_alive()
            ]

        aborted_any = False
        for worker in matching:
            try:
                await self.send_command(worker, {"type": "abort"})
                aborted_any = True
            except Exception:
                _logger.exception("Failed to send abort to Pi worker for key=%s", worker.key)
        return aborted_any

    async def evict_idle_workers(self) -> None:
        now = time.monotonic()
        stale_workers: list[PiWorker] = []
        async with self._workers_lock:
            for key, worker in list(self._workers.items()):
                key_lock = self._key_locks.get(key)
                if key_lock is not None and key_lock.locked():
                    continue
                if not worker.is_alive() or (now - worker.last_used) > self._idle_timeout_seconds:
                    stale_workers.append(self._workers.pop(key))

        for worker in stale_workers:
            await self.terminate_worker(worker)

    async def terminate_worker(self, worker: PiWorker) -> None:
        async with self._workers_lock:
            existing = self._workers.get(worker.key)
            if existing is worker:
                self._workers.pop(worker.key, None)

        self._bridge_server.unregister_worker(worker.worker_token)

        def _stop_process() -> None:
            stdin = worker.process.stdin
            if stdin is not None:
                with contextlib.suppress(Exception):
                    stdin.close()

            if worker.process.poll() is None:
                with contextlib.suppress(ProcessLookupError, OSError):
                    worker.process.terminate()
                try:
                    worker.process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError, OSError):
                        worker.process.kill()
                    with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                        worker.process.wait(timeout=2.0)

            for stream in (worker.process.stdout, worker.process.stderr):
                if stream is not None:
                    with contextlib.suppress(Exception):
                        stream.close()

        await asyncio.to_thread(_stop_process)

    async def shutdown(self) -> None:
        async with self._workers_lock:
            workers = list(self._workers.values())
            self._workers.clear()
            self._key_locks.clear()

        for worker in workers:
            await self.terminate_worker(worker)
