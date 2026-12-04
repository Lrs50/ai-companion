---
name: ai-companion-architecture
description: System architecture, layer contracts, extension SDK, multi-tenant data model, agent runtime, and code principles for AI Companion.
related:
  - AGENTS.md
  - docs/design.md
  - docs/ideas.md
layers:
  backend:
    - domain
    - services
    - adapters
    - entrypoints
  extensions-dir: "extensions"
  frontend:
    - design
    - sdk
    - features
    - api
backend:
  python: ">=3.12"
  api: "fastapi"
  orm: "sqlalchemy-2-async"
  migrations: "alembic"
  auth-hash: "pwdlib-argon2"
  session-cookie: "httponly-samesite-lax"
  agent-runtime: "pi-rpc-mcp"
frontend:
  stack: "vite-react-ts"
  package-manager: "npm"
  widget-renderers:
    - kpi
    - chart
    - breakdown
    - list
database:
  local: "sqlite+aiosqlite"
  production: "postgresql+asyncpg"
  local-path: "target/companion.db"
---

# System Architecture & Code Principles

Architectural blueprint for **ai-companion**—designed to run as a simple local demo today and scale cleanly into a multi-user product without rewrites. Visual identity lives in [design.md](design.md); future exploration lives in [ideas.md](ideas.md).

---

## 1. Repository & Runtime Topology

```text
ai-companion/
  backend/src/ai_companion/   # Core Python host
    domain/                   # Pure logic, SDK contracts, ports
    services/                 # Use-case orchestration
    adapters/                 # External I/O implementations
    entrypoints/              # HTTP/SSE/WS, scheduler, CLI, wiring
  extensions/                 # Top-level self-contained vertical slices
    <name>/
      manifest.json           # Shared source of truth (backend & frontend)
      extension.py            # Directed Python hooks (sync, summarize, @widget, @agent_tool)
      assets/                 # Pixel icons + optional companion state sprites
      frontend/               # OPTIONAL: bespoke UI beyond built-in renderers
  frontend/src/               # Vite + React + TypeScript host (npm)
    design/                   # CSS tokens mapped 1:1 from docs/design.md
    sdk/                      # WidgetShell, built-in renderers, data hooks
    features/                 # auth/, dashboard/, skyline/, companion/, notifications/
    api/                      # Typed REST client + SSE/WS live event stream
  docs/                       # design.md, architecture.md, ideas.md
  target/                     # Gitignored local DB (target/companion.db) and scratch files
```

- **Local runtime:** One FastAPI (Python ≥3.12) process serving REST endpoints, an SSE/WebSocket event stream (live chat tokens, companion state/perch updates, proactive nudges), and an in-process `asyncio` scheduler for extension syncs and heartbeats—zero external queues or brokers needed locally.

---

## 2. Layer Boundaries & Dependency Contracts

Backend boundaries are enforced mechanically by `import-linter` (`backend/pyproject.toml`); top-level `extensions/` isolation is enforced during `just verify` via `import-linter` (with repo root on `PYTHONPATH`) or a `pytest` AST import guard.

| Layer | Responsibility | Allowed Internal Imports |
| :--- | :--- | :--- |
| `domain` | Pure business logic, schemas, Extension SDK & `ExtensionRegistry` / `ExtensionContext` protocols | None (zero I/O, zero framework imports) |
| `services` | Multi-step workflows (`auth`, `dashboard`, `extensions`, `chat`, `heartbeat`) | `domain` only |
| `adapters` | Concrete implementations of `domain` ports (SQLAlchemy DB, Pi RPC, MCP, HTTP, crypto) | `domain` only |
| `entrypoints` | Composition root (wires `adapters` and `extensions` into `services`), FastAPI routes, SSE/WS, scheduler, CLI | `domain`, `services`, `adapters`, `extensions` registry |
| `extensions/<name>` | Self-contained integration slice | `domain` (Extension SDK) only — never host internals or other extensions |

- **Wiring rule:** `entrypoints/` discovers and registers extensions at startup into an `ExtensionRegistry` implementation (defined as a `Protocol` in `domain/`) and injects it into `services/` and the MCP adapter so neither violates layer boundaries.
- **Frontend boundary:** `frontend/` talks to `backend/` exclusively via HTTP/SSE/WS (`api/`). Optional `extensions/*/frontend/` modules are loaded via explicit path aliases (`@extensions/*`, `@sdk/*`) with strict TypeScript and ESLint checks, and may import **only** `@sdk/*` and `design/` tokens—never host `features/`, raw `api/`, or other extensions.

---

## 3. Extension Architecture (Declarative-First)

**Core rule:** Push ~90% of machinery into the Host so each extension under `extensions/` stays tiny, directed, and declarative.

### Built-In Standard Widget Renderers
`frontend/src/sdk/` implements four standard renderers natively styled to [design.md](design.md) (`loading`, `empty`, `stale`, and `error` handled automatically):
- **`kpi`** — Hero metric, unit, delta, optional mini sparkline.
- **`chart`** — Bar, line, or combo series with summary header.
- **`breakdown`** — Labeled horizontal progress bars.
- **`list`** — Compact rows or vertical timeline.

Extensions pick one of these renderers in `manifest.json` and return typed data from Python—requiring **zero `frontend/` code** unless a widget genuinely needs a bespoke interactive view.

### The 5-Part Extension Contract
1. **Identity & Setup (`manifest.json`):** Static metadata (`id`, `name`, `description`, `pixel_icon`, `sync_interval`) and declarative `config_fields` (e.g., `secret: true` API keys) so the UI auto-renders setup forms.
2. **Declared Data Catalog (`data_capabilities`):** Explicit list of record types and schemas the extension retrieves (e.g., `workouts`, `weekly_volume`, `muscle_split`) so both users and the agent know exactly what data exists.
3. **Widget Catalog (`widgets[]`):** One extension can declare multiple default widgets, each specifying its `renderer`, grid bounds (`default_w/h`, `min_w/h`, `max_w/h`), and per-card `config_schema` (e.g., time range `7d | 30d | 90d`, metric selector).
4. **Two-Tier Agent Data Access (`extension.py`):**
   - *Tier 1 — Passive awareness (`summarize(ctx, now)`):* Returns a compact `WorldStateSlice` (~100–200 tokens of baselines and deltas) injected automatically into heartbeats and chat.
   - *Tier 2 — Full drill-down (`@agent_tool`):* Plain typed Python functions whose schemas are inferred from type hints and auto-exposed to the agent via MCP, pre-bound to `user_id`.
5. **Companion Integration (`companion_states[]`):** Declares optional domain cat states (each with a required fallback core state) and perch hints.

### Host-Scoped `ExtensionContext` & Shift-Left Validation
Extensions never touch raw SQL, auth, encryption, or Pi directly. Every hook (`sync`, `summarize`, `@widget`, `@agent_tool`) receives a `user_id`-scoped `ExtensionContext` (a `domain/` protocol):
- `ctx.http` — Managed async HTTP client with timeouts, retries, and error normalization.
- `ctx.records` — Scoped idempotent `upsert()` and `query()` over `extension_records`.
- `ctx.secrets` — Read decrypted per-user credentials for this extension only.
- `ctx.companion` — Emit structured state/signal hints to the central World State (extensions never call each other or trigger notifications directly).

A `pytest` contract test validates every `extensions/*/manifest.json` (schema, renderer names, fallback core states, matching Python handlers) on every `just verify` run.

---

## 4. Auth & Multi-Tenant Data Model

### Authentication From Day 1
- **Tables:** `users (id, email, password_hash, created_at)` and `sessions (token_hash, user_id, expires_at)`.
- **Mechanism:** Passwords hashed with Argon2 (`pwdlib`); browser sessions issued via `HttpOnly`, `SameSite=Lax` cookies.
- **Tenant scoping:** A FastAPI `get_current_user()` dependency injects `user_id` into every HTTP route, SSE/WS connection, and service call. **Every user-owned table and query filters strictly by `user_id`.**

### Portable Storage (SQLAlchemy 2.0 Async + Alembic)
- **Local demo:** SQLite (`sqlite+aiosqlite`) at `target/companion.db` (zero external DB setup).
- **Multi-user product:** Switch `DATABASE_URL` to PostgreSQL (`postgresql+asyncpg`) with no application-layer rewrite.

### Hybrid Relational + Generic Record Schema
| Table | Purpose, Key Columns & Constraints |
| :--- | :--- |
| `users`, `sessions` | Account credentials and active session tokens |
| `dashboard_spaces` | Per-user workspace tabs (`id`, `user_id`, `name`, `position`) |
| `dashboard_cards` | Placed cards decoupled from extension connections (`id`, `user_id`, `space_id`, `extension_id` nullable for core custom cards such as `core.note` whose content lives in `card_config_json`, `widget_id`, `x`, `y`, `w`, `h`, `card_config_json`) |
| `user_extensions` | Per-user enabled extensions, encrypted config/secrets, sync status, `last_synced_at`; unique `(user_id, extension_id)` |
| `extension_records` | Generic indexed time-series store (`id`, `user_id`, `extension_id`, `record_type`, `occurred_at`, `external_id`, `payload_json`, `synced_at`); unique `(user_id, extension_id, external_id)` + index `(user_id, extension_id, record_type, occurred_at DESC)` |
| `world_state_slices` | Precomputed compact summaries per `(user_id, extension_id)` (`summary_json`, `content_hash`, `updated_at`) for zero-token heartbeat diffs |
| `user_memories` | Per-user editable markdown memory (`user_id`, `category`, `content_md`, `updated_at`); unique `(user_id, category)` — no shared local memory files |
| `chat_messages` | Persistent conversation history (`id`, `user_id`, `role`, `content`, `tool_calls_json`, `created_at`) |
| `companion_events` | Audit trail of heartbeats, proposed/delivered nudges, and user feedback (`engaged`, `dismissed`, `ignored`, `less_like_this`) |

---

## 5. Agent Runtime, Heartbeat Pipeline & Multi-User Scaling

- **Swappable runtime (`AgentRunner` Protocol in `domain/`):** Isolates agent execution behind `adapters/` so scaling from local demo to SaaS is an adapter swap.
- **Local execution (`pi --mode rpc` + local MCP):** Per-user, idle-evicting `pi --mode rpc` subprocesses with `bash` disabled (preventing prompt-injection shell execution from external data). Each per-user worker connects to our local Python MCP tool server bound strictly to that single `user_id` (or passes per-turn signed user context over HTTP MCP)—never sharing a static user-bound session across tenants.
- **Stateless sessions:** Conversation history (`chat_messages`), memory (`user_memories`), and `world_state_slices` live in the database—never trapped in long-lived subprocess RAM.
- **Deterministic-First Heartbeat & Interruption Gate:**
  1. Pure `domain/` diff compares `world_state_slices.content_hash` and checks quiet hours/cooldown—skipping the LLM entirely when nothing changed.
  2. If triggered, the agent evaluates the compact World State; returning `HEARTBEAT_OK` suppresses output silently.
  3. Any proposed nudge passes through a deterministic `domain/` **Interruption Gate** enforcing daily budgets, per-topic cooldowns, deduplication, and 3-tier delivery (`ambient` sprite/perch update, `gentle` gated toast, `important` time-sensitive alert).
- **Multi-user cost & loop guardrails:** Enforce per-user token budgets, rate limits, and max-tool-step circuit breakers on every agent turn.

---

## 6. Code Principles

Supplements [AGENTS.md](../AGENTS.md) with architecture-specific engineering rules:

- **Functional Core, Imperative Shell:** Keep baselines, World State diffing, interruption pacing, and manifest validation as pure `domain/` functions with explicit inputs (pass `now: datetime` explicitly; never call `datetime.now()` inside `domain/`). Apply the same pure-function rule to client-side utilities (such as the skyline celestial arc calculation).
- **Strict Boundary Schemas:** Validate every external payload (extension APIs, Pi RPC JSONL, HTTP requests, DB rows) into typed models at adapter/entrypoint edges; never pass untyped `dict[str, Any]` across layers.
- **Fault Isolation:** Isolate extension syncs, widget queries, and agent turns at the host boundary so a failing API or restarted Pi worker degrades only that card to `stale`/`error` without disrupting the dashboard.
- **Inspectable Companion Decisions:** Record every heartbeat and nudge outcome in `companion_events` so proactive behavior is debuggable and tunable.
- **Rule of Three Before Externalizing:** Keep the Extension SDK inside the repo (`domain/` + `frontend/src/sdk/`) until 2–3 real extensions prove the interface before extracting standalone packages.
