# AGENTS.md

## 1. Architecture & Boundaries
- `backend/src/ai_companion/domain/` — Pure business logic, schemas, Extension SDK contracts, and `Protocol` ports. Zero I/O, zero framework imports.
- `backend/src/ai_companion/services/` — Thin use-case orchestration (auth, dashboard, extensions, chat, heartbeat). Depends only on `domain/`.
- `backend/src/ai_companion/adapters/` — External integrations (SQLAlchemy DB, Pi RPC, MCP, HTTP, crypto). Depends only on `domain/`.
- `backend/src/ai_companion/entrypoints/` — Thin delivery shells (FastAPI routes, SSE/WS, scheduler, CLI) and wiring.
- `companion/<name>/` — Self-contained companion packs (`manifest.json`, `personality.md`, `assets/`), discovered and served by the backend via `/api/companions`.
- `extensions/<name>/` — Self-contained vertical slices (`manifest.json`, `extension.py`, `assets/`, `tests/`, optional `frontend/`). Backend extension code may import only `ai_companion.domain`.
- `frontend/` — Vite + React + TypeScript (`npm`) UI. Talks to `backend/` only via its API.
- `docs/` — Project specs (`design.md`, `architecture.md`, `ideas.md`).
- `target/` — Gitignored local data, DBs, and scratch files. Never commit `target/` or `.env`.
- Backend and extension layer boundaries are enforced mechanically by `import-linter` (`backend/pyproject.toml`). Never bypass layer contracts.

## 2. Simplicity & Scope
- **Default to the simplest approach** that solves the current problem. Avoid speculative abstractions, premature wrappers, or extra dependencies.
- Keep changes scoped to the task. Note unrelated tech debt rather than refactoring it silently.
- **Keep modules focused & single-source-of-truth:** Split growing files by domain package before one file mixes unrelated concerns (~400–500 lines), and avoid duplicating schemas across Python and TypeScript.
- **No top-of-file comments:** Do not add comments or header docstrings at the top of source files.
- **Natural user-facing copy:** Follow the `humanizer` skill for UI labels, empty states, and companion dialogue; avoid em-dash filler, forced triads, sales adjectives, and any internal roadmap or backend/architecture jargon (e.g., "Slice N", "1-Tier Memory", tool/provider names).

## 3. Verification Loop (Required Before Finishing)
1. **Reproduce first:** For bug fixes, write or run a failing test before changing implementation code.
2. **Run deterministic checks:** `just verify` (lint, format, strict typecheck, layer contracts, tests).
3. **Verify runtime behavior:** Static checks and in-process `ASGITransport` tests alone are not proof—for backend/runtime changes, follow the `backend-runtime-verification` skill (exercise the real running `uvicorn --reload` server over HTTP and log any caught adapter/runtime exceptions) and include the command and result in your summary.
4. **Inspect frontend visually:** For any frontend change, follow the `frontend-visual-inspection` skill—open the running app in the browser and verify computed element geometry, zero clipping/overflow, zoomed close-ups of changed visuals/pixel art, interactive states, and console/network health before finishing.
5. **Audit against guidelines:** After implementing or refactoring code, follow the `guideline-audit` skill on all touched/created files (size cap, zero escape hatches, data-driven companion names, destructive tool confirmation guards, design tokens, and layer boundaries) before finishing.

## 4. Escapes & Escalation (Twice Rule)
- **No escape hatches:** Do not add `# type: ignore`, `# noqa`, `@ts-ignore`, or `any` to silence checks. Fix the root issue.
- **Twice Rule:** The second time a mistake or review correction happens, encode it as a Ruff/ESLint rule, `import-linter` contract, or test invariant—do not expand this file.

## 5. Git & Commits
- Work on `master` by default; do not create branches or run `git commit` unless explicitly asked or agreed by the user.
- At the end of each task, group related changes into logical commits and provide exact `git add <files>` and short, direct Conventional Commit (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`) `git commit -m "..."` commands for the user to run. Present all suggested commit commands together in one single copiable `bash` code block chained with `&&` (standard terminal syntax, not PowerShell `;`).
- Keep commits atomic by vertical slice: never bundle separate extensions or unrelated features into one commit or one shared batch test file (keep each extension's tests inside `extensions/<id>/tests/` and commit each extension separately).
