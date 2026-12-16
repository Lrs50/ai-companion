---
name: extension-authoring
description: >-
  Rules and workflow for creating or modifying extensions under extensions/<id>/.
  Use whenever adding a new integration, editing manifest.json, extension.py,
  extension pixel icons, or custom extension React widgets.
---

# Extension Authoring & SDK Boundaries

Keep every integration self-contained under `extensions/<id>/` and push shared
machinery (OAuth, encryption, storage, scheduling, standard renderers) into the host.

## 1. Required Layout & Manifest Contract

```text
extensions/<id>/
  manifest.json        # id MUST match folder name
  extension.py         # Decorator hooks only
  assets/icon.png      # 64×64 crisp pixel art (16×16 scaled 4×, integer only)
  frontend/index.tsx   # OPTIONAL — only when a widget uses renderer: "custom"
```

- Prefix every widget ID with `<id>.` (e.g., `gmail.inbox`) and every companion
  state with `<id>:` plus a valid core fallback mood (e.g., `"fallback": "alert"`).
- Prefer standard REST APIs over provider MCP servers so dashboard widgets and
  zero-LLM `WorldStateSlice` background syncs work without spending model tokens.
- For OAuth2 integrations, declare `"auth": { "type": "oauth2", "provider": "google" | "github" | "custom", "scopes": [...] }`
  with minimal safe scopes (e.g., `drive.readonly`, `gmail.compose` draft-only).
  Never handle redirects, PKCE, refresh tokens, or encryption inside `extension.py`.

## 2. Backend (`extension.py`) Rules

- Import **only** Python stdlib and `ai_companion.domain.sdk` (enforced by the AST
  import guard in `backend/tests/test_extension_sdk.py`).
- Use the host decorators: `@sync`, `@summarize`, `@widget("<id>.<name>")`,
  `@widget_action("<action>")`, and `@agent_tool`.
- Always access external I/O through `ctx`: `ctx.http`, `ctx.records`, `ctx.secrets`,
  `ctx.oauth.access_token()`, `ctx.companion`, and `ctx.now()`.
- Keep `WorldStateSlice` summaries concise (~100–200 tokens); expose deeper
  drill-downs and safe writes via `@agent_tool`.

## 3. Frontend & Built-In Renderers

- **Declarative first:** Use built-in renderers (`kpi`, `chart`, `breakdown`, `list`)
  whenever possible. Use `ListItem.href` for clickable external links instead of
  writing a custom React component.
- **Custom React widgets (`frontend/index.tsx`):**
  - Import **only** from `@sdk`, `react`, and `lucide-react` (enforced by ESLint).
  - Export `default` implementing `ExtensionFrontendModule` (`{ widgets: { "<id>.<name>": Component } }`);
    the host wraps it in `WidgetShell` automatically.
  - Tailwind v4 scans `extensions/` via `@source "../../../extensions";` in
    `frontend/src/design/tokens.css`—always restart Vite if a new extension adds
    previously unseen utility classes and verify rendered geometry in the browser.

## 4. Per-Extension Testing & Atomic Commits

- Create one dedicated test file per extension: `backend/tests/test_<id>_extension.py`
  (never bundle multiple extensions into one batch test file).
- Run `just verify` (AST guard, manifest contract test, mypy, pytest, ESLint, Vite build)
  and visually inspect new widgets in the live browser.
- Give each extension its own atomic commit (`extensions/<id>` + `backend/tests/test_<id>_extension.py`).
