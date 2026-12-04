---
name: ai-companion-ideas
description: Exploratory product concepts, companion experience ideas, planned integrations, and post-MVP scaling paths for AI Companion.
status: working-draft
related:
  - docs/design.md
  - docs/architecture.md
---

# Product & Future Ideas

Exploratory product concepts, companion experience ideas, upcoming integrations, and post-MVP scaling paths for **ai-companion**. Approved system rules live in [architecture.md](architecture.md); visual identity lives in [design.md](design.md).

---

## 1. Product Experience & Companion Concepts

- **"The Dashboard Is the Cat's Home":** The companion inhabits an empty-by-default desktop workspace organized into user-created topic tabs (`Home`, `Fitness`, `Work`, `+`).
- **Named Home Spots (Perches):**
  - `skyline_ledge` — watching the city skyline and continuous sun/moon celestial arc.
  - `cozy_corner` — compact bottom-right cushion + tiny desk lamp that turns on at dusk/night.
  - `card_edge` — casually perching on top of a relevant widget card (e.g., atop Hevy after a logged workout, or Calendar before a meeting).
- **Swappable Companion Packs:** v1 ships with the Black Cat behind a simple pack manifest (`sprites`, `states`, `portraits`, optional tone config) so users can swap to other pets later without refactoring.
- **Core + Extension Pet States:** Built-in states (`idle`, `walking`, `alert`, `thinking`, `happy`, `sleeping`, `watching_city`) expanded by extensions (`hevy:workout`, `watch:sleepy_coffee`, `calendar:meeting_soon`, `email:mail`).
- **Click-to-Talk Dialogue & Memory Widget:** Clicking the cat opens its floating cartoon speech box (quick-reply chips, inline reply, expandable thread); a companion memory widget lets users directly inspect and edit their `user_memories` preferences and learned habits.
- **Living Time-of-Day Controls:** Continuous sun/moon arc tied to local clock time, plus a Settings preview scrubber and optional phase pinning (e.g., pin permanent Golden Hour).

---

## 2. Proactive Companion Intelligence Ideas

- **Cross-Source Synthesis:** Combine signals across extensions rather than surfacing single-source status dumps (e.g., poor sleep + usual morning lift → suggest caffeine, a lighter 30-minute session, or a rest day; long sedentary stretch → suggest stepping outside; key meeting ahead → offer a prep checklist).
- **Draft-First Actionable Nudges:** Present a concrete next step (*"Want a lighter 30m push routine?"*) instead of a bare observation (*"You slept 5h"*).
- **Adaptive Feedback Learning:** Use logged `companion_events` feedback in two loops:
  1. *Deterministic pacing:* Repeated dismissals stretch cooldowns and raise interruption thresholds.
  2. *Topic memory:* Periodically summarize which categories the user engages with vs. dismisses into `user_memories` so suggestions get sharper over time.

---

## 3. Planned Integrations & Custom Cards

- **Hevy (first extension):** API-key sync of workouts, sets, volume, muscle splits, and streaks; unlocks `hevy:workout` and multiple default widgets (`hevy.streak`, `hevy.weekly_volume`, `hevy.muscle_split`, `hevy.recent_workouts`).
- **Calendar & Email:** Daily timeline, pre-meeting prep nudges, priority inbox digest.
- **Galaxy Watch:** Samsung Health lacks an open personal web REST API; explore bridging via Android **Health Connect** (sync app or Home Assistant).
- **User-Created Custom Cards:** Notes, checklists, bookmarks—and later, no-code custom KPI/chart cards bound directly to any extension's declared `data_capabilities`.

---

## 4. Future Delivery & SaaS Scaling Ideas

- **Desktop Notifications Progression:**
  - *Phase 1:* Browser Web Notifications API over SSE/WS with the cat's pixel portrait (click focuses the dashboard and opens the speech box with context).
  - *Phase 2:* Wrap the Vite/React app in **Tauri** for a lightweight Windows tray daemon and corner desktop overlay when the browser is closed.
- **Auth Upgrades:** Layer Google/GitHub OAuth, Passkeys, or external IAM on top of the existing `users` + `get_current_user()` boundary.
- **Database Scale-Up (PostgreSQL):** Enable Row-Level Security (`RLS`) on `user_id`, `JSONB` indexes and table partitioning on `extension_records`, and `pgvector` if semantic memory retrieval is ever needed.
- **Multi-User Agent Scale-Up:** Swap or scale the `AgentRunner` adapter via a distributed job queue (ARQ/Temporal), direct async LLM gateway (e.g., LiteLLM) for zero subprocess RAM overhead, or isolated containerized Pi workers.
- **Public Extension Packaging:** Once internal extensions prove the SDK contract, optionally publish the Extension SDK as an external package/template for third-party or community extensions.
