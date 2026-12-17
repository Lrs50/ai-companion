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
  tests/test_<id>.py   # Extension unit/API tests (self-contained in extension folder)
  frontend/index.tsx   # OPTIONAL — only when a widget uses renderer: "custom"
```

- **Minimal extension contract** (enforced by `loader.py` and `test_extension_sdk.py`): every extension MUST provide `manifest.json`, `assets/icon.png`, `@sync`, `@summarize`, `@widget` handlers for every declared widget, and `tests/test_<id>.py`. The host exposes uniform routes (`/sync`, `/widgets/{id}/data`, `/actions/{name}`, `/assets/{path}`, `/oauth/*`) automatically.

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
  `ctx.oauth.access_token()`, `ctx.companion`, `ctx.events`, and `ctx.now()`.
- **Emit domain facts, never cross-extension reactions:** Declare automation events in
  `manifest.json` under `"events": ["<snake_case_event>", ...]` and emit them via
  `await ctx.events.emit("<event>", {...})` on meaningful state transitions (e.g.,
  `task_completed`, `email_received`, `transaction_added`). Never couple extensions to
  each other—the host and companion bridge events to automation rules. In `@sync` diffs,
  always guard against an empty initial record store (and cap per-sync emissions) so first
  connect never triggers a burst of historical events.
- Keep `WorldStateSlice` summaries concise (~100–200 tokens); expose deeper
  drill-downs and safe writes via `@agent_tool`.
- **Keep code structural, never hardcoded to user wording:** Never embed language- or
  sheet-specific keyword dictionaries in `extension.py` to guess user semantics. Deduce
  user-specific labels once via the companion and store them in the saved Blueprint; use
  pure structural signals (formulas, data types, empty boundaries) in Python.
- **Design `@agent_tool`s for fast, safe execution:** Keep tool parameters flat and
  compact (avoid deeply nested JSON DSLs that cause models to loop or time out), and
  return explicit, non-ambiguous errors on mismatch so the companion reports the issue
  instead of retrying blind writes.
- **Empower the companion safely within authorized scopes:** Expose the practical API
  operations the user expects (creating, reading, updating, organizing) via `@agent_tool`
  instead of forcing manual steps when the declared OAuth scope supports them. For any
  destructive, irreversible, or overwriting operation, enforce a mechanical confirmation
  guard (`confirmed: bool = False` returning a preview of affected data) so the companion
  must present the impact and wait for explicit user confirmation first.
- **Keep extension modules focused (~400–500 lines):** Split growing extensions into
  sibling Python modules inside `extensions/<id>/` (imported via relative imports, with
  `extension.py` as a thin hook entry point) and split large test suites into focused
  files under `extensions/<id>/tests/`.
- **Preserve data fidelity:** Keep numeric signs intact through parsing and aggregation
  (negative values may be refunds, splits, or adjustments), sort activity queries
  explicitly by recency rather than assuming store order, and never fabricate dates when
  a source does not provide them.

## 3. Design Principles: Config, Widgets & AI-Native Reuse

- **Separate configuration from workspace UI:** One-time setup (auth, resource links,
  credentials, preferences) belongs in `manifest.json` `config_fields` and OAuth—never
  as a form inside a dashboard widget. Widgets exist strictly for glanceable insight or
  recurring daily actions.
- **Never ask for config the companion can infer:** Omit static format or preference
  fields from `config_fields` (such as currency, locale, or layout labels) whenever
  the companion can deduce them directly from the connected source and store them in
  the Blueprint. Reserve `config_fields` strictly for values that cannot be inferred
  (e.g., resource links, credentials, or explicit user filters).
- **Keep every widget distinct and scannable:** Each widget should serve one clear role
  without duplicating sibling widgets. Prefer compact view/filter controls or an inline
  capture bar inside a primary overview card over dedicating a whole card to a single
  input, keep header labels concise so titles do not truncate, and render honest empty
  states instead of placeholder values.
- **Discovery-first blueprint—investigate once, reuse until drift:** When integrating with
  variable or human-authored sources (sheets, notes, boards, folders), never hardcode
  user-language labels or force users to reformat their source:
  1. **Investigate once:** Let the companion inspect the whole source (values, formulas/links,
     tabs/structure) via `@agent_tool` and save a lightweight **Blueprint** covering what
     exists, how sections connect (raw inputs vs. derived/read-only), and how to interact
     safely, alongside a structure fingerprint in `ctx.records`.
  2. **Progressive binding (3 tiers):** Define a **bare minimum** (the smallest useful slice
     so widgets always work and degrade cleanly when optional data is absent), **optional
     enrichments** that light up automatically when present, and an **unmapped/custom lane**
     so important user-specific sections aren't discarded—let the companion pick once from
     a small set of curated presentation presets (e.g. `summary_breakdown`, `progress`,
     `stat_grid`, `list`) plus headline KPI labels so extra sections render natively at
     zero runtime LLM cost.
  3. **Deterministic runtime:** Run `@sync`, `@summarize`, widgets, and safe writes from the
     saved Blueprint with zero LLM cost; on structural drift, pause blind writes and surface
     a one-click path for the companion to re-investigate.
  4. **Natural interaction:** Use `askCompanion(prompt)` inline in custom widgets whenever
     plain-text input or clarifying follow-ups beat a rigid multi-field form. Keep widget
     prompts in plain human language—never embed internal tool names or duplicate backend
     parameter schemas in frontend prompt strings.

## 4. Frontend & Built-In Renderers

- **Declarative first:** Use built-in renderers (`kpi`, `chart`, `breakdown`, `list`)
  whenever possible. Use `ListItem.href` for clickable external links instead of
  writing a custom React component.
- **Custom React widgets (`frontend/index.tsx`):**
  - Import **only** from `@sdk`, `react`, and `lucide-react` (enforced by ESLint).
  - Export `default` implementing `ExtensionFrontendModule` (`{ widgets: { "<id>.<name>": Component } }`);
    the host wraps it in `WidgetShell` automatically. Split multiple or complex custom
    widgets into sibling `.tsx` files under `extensions/<id>/frontend/` with `index.tsx`
    as thin wiring.
  - Tailwind v4 scans `extensions/` via `@source "../../../extensions";` in
    `frontend/src/design/tokens.css`—always restart Vite if a new extension adds
    previously unseen utility classes and verify rendered geometry in the browser.

## 5. Per-Extension Testing & Atomic Commits

- Keep every extension's tests inside `extensions/<id>/tests/test_<id>.py`
  (never place extension tests in `backend/tests/` or bundle multiple extensions into one shared test file).
- Run `just verify` (AST guard, minimal contract test, ruff, mypy across `backend/` and `extensions/`, pytest, ESLint, Vite build)
  and visually inspect new widgets in the live browser.
- Give each extension its own atomic commit (`extensions/<id>`).
