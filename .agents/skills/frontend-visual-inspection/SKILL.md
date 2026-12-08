---
name: frontend-visual-inspection
description: >-
  Run a thorough live-browser visual and geometric inspection after any frontend
  change. Use before finishing any task that edits UI components, CSS/tokens,
  layouts, or visual assets to catch subtle clipping, sizing, contrast, or
  runtime regressions.
---

# Frontend Visual Inspection

Run this checklist after deterministic checks (`just verify`) pass for any
frontend change.

## Steps

1. **Start the live app reachable by the browser**
   - On Windows, start the dev server (`just run`) outside the sandbox as a
     background daemon so the browser subagent can reach `http://localhost:5173`.
   - Do not probe `localhost` with `curl`/shell scripts before delegating to the
     browser subagent.

2. **Verify computed geometry (never trust CSS class names)**
   - Measure actual rendered `boundingBox()` / `getBoundingClientRect()` and
     `getComputedStyle()` on every new or modified element:
     - Confirm `html` root `font-size` stays at `16px` (`1rem = 16px`, body
       font sizing applied to `body` only) so Tailwind spacing/sizing utilities
       are not silently scaled.
     - Confirm pixel-art sprites and icons render at exact intended pixel sizes
       matching `docs/design.md` and `manifest.json` (e.g., `40×40` brand logo,
       `24×24` widget icons, `96×96` standard companion sprites, `96×132`
       grabbed sprites), with `image-rendering: pixelated` and container/strip
       sizes derived from a single `px` source of truth.
     - Confirm cross-state proportion consistency: new or edited companion
       animations must keep the same canonical character scale (head width and
       line weight) as `idle`—never shrink tall/wide poses into a square box.
     - Confirm structural dimensions match `docs/design.md` (e.g., `48px` top
       bar, `128px` skyline, expected card widths).
   - Check for overflow and clipping:
     - `document.documentElement.scrollWidth <= window.innerWidth` (no unwanted
       horizontal scrollbar).
     - Inspect child/background bounds against containers so sprites, icons, or
       labels are never silently cropped.
     - For draggable companions, inspect a mid-drag frame to confirm the cursor
       anchors cleanly above the head/face (`grab_anchor`) without obstructing
       the eyes.

3. **Inspect full-page AND close-up screenshots**
   - Capture a full desktop viewport screenshot (e.g., `1280×800`) to check
     overall composition, balance, and spacing.
   - Capture zoomed or element-level close-up screenshots of every new or
     changed visual component, pixel-art asset, or dark-on-dark surface, and
     inspect the host-verified screenshot directly via `read_file`.

4. **Verify interactive states & runtime health**
   - Exercise the affected UI flows (click, hover, focus ring, empty/error
     states, live API data rendering).
   - Scan visible labels, badges, and empty states to confirm zero backend or
     architecture jargon (e.g., storage tiers, provider/tool internals, slice
     numbers) leaked into user-facing copy.
   - Confirm zero console errors and zero unexpected failed network requests
     (`4xx`/`5xx` or broken asset loads).

5. **Clean up**
   - Stop the temporary background dev server task once inspection passes.
