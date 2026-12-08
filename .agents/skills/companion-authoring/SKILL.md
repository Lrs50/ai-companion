---
name: companion-authoring
description: >-
  Rules and workflow for creating or modifying companions, companion sprites,
  animations, grab physics, and dashboard navigation. Use whenever editing
  companion assets, manifest.json, sprite playback, or movement behavior.
---

# Companion Authoring & Engine Boundaries

Keep companion code split cleanly between the shared engine and each
companion's own package (`companion/<id>/`, containing `manifest.json`,
`personality.md`, and `assets/`).

## General Engine Rules (Apply to Every Companion)

1. **Data-driven identity & personality**
   - Never hardcode a companion's name (e.g., `"Black Cat"` or `"Nebi"`) in
     shared UI components. Read `name`, `states`, `grab_anchor`, `locomotion`,
     and future personality fields from `manifest.json`.
2. **Canonical sprite scale across all states**
   - Every animation for a companion must preserve the same canonical character
     scale (matching `idle`'s head width and line weight).
   - If a pose is taller or wider than `64×64` (e.g., dangling when grabbed),
     declare per-state `frame_width` and `frame_height` in `manifest.json`
     instead of shrinking the character to fit a square frame.
   - Always verify new sprite strips side-by-side against `idle.png` frame 0 at
     identical zoom before wiring them into the UI.
3. **Organic animation timing**
   - Avoid fixed-FPS linear loops when a pose needs natural rhythm:
     - `idle` should rest on neutral frames with subtle sway and blink on a
       randomized multi-second interval (not every 2 seconds).
     - `walking` speed must match stride linearly so paws do not skate.
     - Action animations (`stretch`, `groom`, `play`) should hold key peak
       frames rather than zipping uniformly through every frame.
     - Jumps should play ground crouch -> parabolic arc (`jumping` -> `landing`
       descending) -> ground landing frames.
4. **Unobstructed drag-and-drop with gravity**
   - Anchor drags using `manifest.grab_anchor` near the top edge above the face
     so the cursor never covers the companion's eyes, with light damped sway
     from that pivot and zero extra drag-target UI chrome.
   - On release, drop with gravity to the closest anchor surface below
     (`skyline_ledge`, `card_edge`, `cozy_corner`) or `page_bottom` if none is
     underneath.
5. **Step-by-step platform navigation**
   - Plan multi-step paths (`walk -> short hop`) across live anchor surfaces
     bounded by the companion's `locomotion` limits rather than single-arc
     cross-screen leaps.

## Per-Companion Data (Unique to Each Companion, e.g., Nebi)

- `name` (`"Nebi"`), personality prompt (`personality.md`), sprite strips and
  portraits (`assets/`), `baseline_y`, `grab_anchor`, `locomotion` reach
  profile, and weighted `idle_variations` pool live strictly inside
  `companion/<id>/` and its `manifest.json`.
