# AGENTS.md

## 1. Architecture & Boundaries
- `backend/src/ai_companion/domain/` — Pure business logic, schemas, and core models. Zero I/O, zero framework imports.
- `backend/src/ai_companion/adapters/` — External integrations (LLMs, DB, HTTP, filesystem, tools).
- `backend/src/ai_companion/entrypoints/` — API routes, WebSockets, and CLI commands.
- `frontend/` — Vite + React + TypeScript (`npm`) UI. Talks to `backend/` only via its API.
- `target/` — Gitignored local data, DBs, and scratch files. Never commit `target/` or `.env`.
- Backend layer boundaries are enforced mechanically by `import-linter` (`backend/pyproject.toml`). Never bypass layer contracts.

## 2. Simplicity & Scope
- **Default to the simplest approach** that solves the current problem. Avoid speculative abstractions, premature wrappers, or extra dependencies.
- Keep changes scoped to the task. Note unrelated tech debt rather than refactoring it silently.
- **No top-of-file comments:** Do not add comments or header docstrings at the top of source files.

## 3. Verification Loop (Required Before Finishing)
1. **Reproduce first:** For bug fixes, write or run a failing test before changing implementation code.
2. **Run deterministic checks:** `just verify` (lint, format, strict typecheck, layer contracts, tests).
3. **Verify runtime behavior:** Static checks alone are not proof—exercise the affected endpoint/UI/CLI with realistic input and include the command and result in your summary.

## 4. Escapes & Escalation (Twice Rule)
- **No escape hatches:** Do not add `# type: ignore`, `# noqa`, `@ts-ignore`, or `any` to silence checks. Fix the root issue.
- **Twice Rule:** The second time a mistake or review correction happens, encode it as a Ruff/ESLint rule, `import-linter` contract, or test invariant—do not expand this file.

## 5. Git & Commits
- Work on `master` by default; do not create branches or run `git commit` unless explicitly asked or agreed by the user.
- At the end of each task, provide the exact `git add <files>` and Conventional Commit (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`) `git commit -m "..."` commands for the user to run.
