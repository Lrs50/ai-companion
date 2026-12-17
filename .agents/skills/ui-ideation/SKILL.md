---
name: ui-ideation
description: >-
  Research, visual mockup, and progressive-disclosure workflow for designing or
  redesigning major UI surfaces (tabs, drawers, panels). Use whenever brainstorming
  a new page or layout before writing frontend code.
---

# UI Ideation & Minimal Layout Workflow

When designing a new UI surface or major UX redesign, align on visual layout and
density before writing code:

1. **Research minimal patterns first:** Look up proven, low-chrome interaction patterns
   for the UI category before proposing layouts.
2. **Show visual options grounded in `docs/design.md`:** Generate 2–3 distinct, calm
   mockups using the project's actual design tokens and pixel-art rules so the user
   can compare structure and density visually.
3. **One job per surface:** Separate fast daily actions (e.g., slim quick-access side
   drawer) from deep configuration/health (e.g., dedicated full tab) with direct
   one-click jumps between them. Never duplicate the same global action across
   multiple panels.
4. **Slim density & progressive disclosure:** Keep rows tight, hide empty sections,
   collapse secondary lists by default until clicked (auto-expanding on search),
   and include a compact search input wherever lists can grow.
5. **Lock the plan before coding:** Confirm the refined layout and any stale config
   removals with the user before editing source files.
