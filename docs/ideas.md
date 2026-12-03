---
title: Product & Architecture Ideas
status: working-draft
related: docs/design.md
---

# Product & Architecture Ideas

Product vision, companion mechanics, architecture choices, and integration notes for **ai-companion**. Visual identity and UI rules live in [design.md](design.md).

---

## 1. Core Vision

- **Extension-first desktop dashboard:** Starts nearly empty; users assemble their workspace from integration widgets (Hevy, Calendar, Galaxy Watch, Email, Memory) and custom user cards (notes, checklists, links, personal metrics), organized into topic tabs (`Home`, `Fitness`, `Work`, `+`).
- **"The Dashboard Is the Cat's Home":** A detached animated pixel-art companion (v1: a **black cat**) inhabits the dashboard—moving calmly across home spots, unlocking new states from extensions, talking via a click-to-open cartoon speech box, and surfacing proactive desktop nudges.

---

## 2. Architecture (Path B: Python Backend + `pi.dev` RPC)

- **Python `backend/`:** Owns integration sync, SQLite storage (`target/`), deterministic baselines and World State snapshots, heartbeat scheduling, interruption guardrails, and REST + WebSocket/SSE APIs—strictly respecting the `domain/` → `adapters/` → `entrypoints/` boundaries in `AGENTS.md`.
- **`pi.dev` (`pi --mode rpc`) behind `adapters/`:** Acts as the reasoning and conversation runtime while keeping `domain/` pure, framework-free Python.
- **Tools & memory boundary:** Expose Python data/nudge tools to Pi via a local **MCP server** (avoiding duplicated TS integration code). Give Pi a sandboxed `target/memory/` markdown folder (`PROFILE.md`, `PREFERENCES.md`, `OBSERVATIONS.md`, `HEARTBEAT.md`) and disable arbitrary shell tools (`bash`) to mitigate prompt injection from external data like email.

---

## 3. Proactive Intelligence (Useful Without Being Noisy)

- **Distill before prompting:** Deterministic `domain/` code computes rolling baselines and deltas (typical workout schedule, 14-day sleep average vs. last night, days since last lift, upcoming key events). Pi sees a compact **World State** and calls query tools only when deeper detail is needed—enabling cross-source insights (e.g., poor sleep + usual morning lift → lighter session or rest day).
- **Heartbeat + `HEARTBEAT_OK` suppression:** Periodic checks (e.g., hourly) start with a zero-token deterministic diff check. If nothing changed, skip the LLM. When Pi evaluates `HEARTBEAT.md`, most ticks resolve silently (`HEARTBEAT_OK`) or only update the cat's ambient mood/perch.
- **Deterministic Interruption Gate (`domain/`):**
  - Hard guardrails: quiet hours (night + calendar Focus/Meeting blocks), daily popup budget, per-topic cooldowns, and deduplication.
  - 3 delivery tiers: `ambient` (silent sprite/perch update), `gentle` (toast subject to budget/cooldown), `important` (time-sensitive insight allowed to bypass cooldown, e.g., key meeting in 30m).
- **Adaptive learning from feedback:** Log `Engaged`, `Dismissed`, `Ignored`, and `Less like this` on nudges to:
  1. *Adjust pacing deterministically* (dismissals stretch cooldowns and raise thresholds).
  2. *Learn topic preferences* in memory (stop nudging categories the user repeatedly dismisses).
- **Draft-first nudges:** Suggest concrete next steps (*"Slept 5h + usual Push Day — want a lighter 30m routine?"*) instead of bare status alerts (*"You slept 5h"*).

---

## 4. Companion Mechanics & Living Atmosphere

- **Swappable companion packs:** Package the companion behind a simple asset/manifest contract (`sprites`, `states`, `portraits`, optional tone config) so future pets drop in alongside the default Black Cat without refactoring.
- **Core + extension states:** Built-in states (`idle`, `walking`, `alert`, `thinking`, `happy`, `sleeping`, `watching_city`) plus extension-contributed states (`hevy:workout`, `watch:sleepy_coffee`, `calendar:meeting_soon`, `email:mail`), each declaring a core fallback state.
- **Named home spots:** `skyline_ledge` (watching the city/sky), `cozy_corner` (bottom-right cushion + night lamp), and `card_edge` (perching atop a relevant card such as Hevy or Calendar).
- **Editable memory widget:** Expose learned profile facts, preferences, and interaction habits directly on the dashboard so the user can inspect and edit them.
- **Continuous celestial arc:** Sun and moon position computed from local clock time across the panoramic skyline, with a Settings time-scrubber and optional phase pinning (e.g., pin Golden Hour).

---

## 5. Integrations & Delivery Path

- **Hevy (first integration):** REST API key auth; workouts, volume, muscle splits, streaks; unlocks `hevy:workout`.
- **Calendar & Email:** Schedule timeline, pre-meeting prep nudges, priority inbox digest.
- **Galaxy Watch (future bridge):** Samsung Health lacks an open personal web REST API; plan to bridge via Android **Health Connect** (sync app or Home Assistant).
- **Desktop notifications:**
  - *Phase 1:* Browser Web Notifications API over WebSocket/SSE with the cat's pixel portrait (click focuses dashboard + opens speech box with context).
  - *Phase 2 (optional later):* Wrap the Vite/React app in **Tauri** for a lightweight Windows tray daemon and corner overlay when the browser is closed.
