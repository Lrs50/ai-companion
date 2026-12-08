---
name: backend-runtime-verification
description: >-
  Run a live-server HTTP and runtime verification check after backend, adapter,
  subprocess, or streaming changes. Use before finishing backend tasks to catch
  event-loop mismatches (such as Windows uvicorn --reload SelectorEventLoop),
  silent exception swallowing, or live HTTP/SSE regressions.
---

# Backend Runtime Verification

Run this checklist after `just verify` passes for any backend change that adds
or modifies routes, SSE/WS streams, external API adapters, or subprocesses.

## Steps

1. **Test against the real dev server (not only in-process `ASGITransport`)**
   - In-process ASGI tests run on Python's default event loop (`ProactorEventLoop`
     on Windows), whereas `just run` / `uvicorn --reload` runs on
     `SelectorEventLoop`.
   - Start the real backend (`uv --directory backend run uvicorn ai_companion.entrypoints.api:app --reload --port <port>`)
     and exercise the affected HTTP/SSE endpoint over `http://127.0.0.1:<port>`
     in the same command, then stop the process cleanly.

2. **Verify Windows `SelectorEventLoop` compatibility for subprocesses & I/O**
   - Never rely on `asyncio.create_subprocess_exec()` on Windows without
     verifying it under `asyncio.SelectorEventLoop` (it raises
     `NotImplementedError` under `uvicorn --reload`). Prefer `subprocess.Popen`
     with daemon reader threads or thread-pool helpers, and keep a
     `SelectorEventLoop` regression test in `backend/tests/`.

3. **Ensure runtime failures are never silently swallowed**
   - Any `except Exception:` block in `adapters/` or `entrypoints/` that
     converts a failure into a user-facing error event or HTTP status must log
     the traceback via `logging.getLogger(__name__).exception(...)` so failures
     are immediately visible in `[API]` logs.

4. **Inspect server logs & response bodies**
   - Confirm expected `2xx` status codes, realistic response payloads/SSE
     events, and zero unexpected tracebacks or `4xx`/`5xx` lines in server logs.
