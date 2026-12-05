---
name: ai-companion-design-system
description: Visual identity, design tokens, component states, pixel-art rules, and layout constraints for AI Companion.
color:
  bg-canvas: "#191514"
  bg-surface: "#221D1C"
  bg-elevated: "#2A2422"
  bg-inset: "#151211"
  bg-hover: "#2E2725"
  bg-scrim: "rgba(10, 7, 6, 0.64)"
  border-default: "#3A322F"
  border-subtle: "#2C2624"
  border-strong: "#807168"
  border-focus: "#E8A849"
  text-primary: "#F4EDE2"
  text-secondary: "#B0A396"
  text-muted: "#9B8D81"
  text-on-accent: "#191514"
  accent-primary: "#E8A849"
  accent-hover: "#F0B862"
  accent-muted: "rgba(232, 168, 73, 0.14)"
  status-positive: "#89B28C"
  status-positive-muted: "rgba(137, 178, 140, 0.14)"
  status-warm: "#E2895E"
  status-warm-muted: "rgba(226, 137, 94, 0.14)"
  status-danger: "#E68686"
  status-danger-muted: "rgba(230, 134, 134, 0.14)"
  chart-series-4: "#9C89B8"
sky:
  morning-top: "#8EB8D4"
  morning-horizon: "#E7DEC8"
  day-top: "#6A9AC4"
  day-horizon: "#C9D8E0"
  golden-top: "#4F3B52"
  golden-mid: "#E2895E"
  golden-horizon: "#F2BE66"
  dusk-top: "#1E223D"
  dusk-horizon: "#69465E"
  night-top: "#111529"
  night-horizon: "#1E2542"
type:
  sans: '"Plus Jakarta Sans", "Inter", system-ui, -apple-system, sans-serif'
  mono: '"JetBrains Mono", ui-monospace, SFMono-Regular, monospace'
  tabular-nums: true
  kpi: "22px/1.15"
  section: "16px/1.30"
  title: "14px/1.30"
  body: "13px/1.45"
  caption: "12px/1.40"
  micro: "11px/1.30"
space:
  viewport-pad: "12px"
  grid-gutter: "10px"
  card-pad: "12px"
  topbar-height: "48px"
  skyline-height: "128px"
  skyline-compact-height: "36px"
  widget-header-height: "32px"
radius:
  xs: "2px"
  sm: "4px"
  md: "6px"
elevation:
  card: "none"
  overlay: "0 8px 24px rgba(10, 7, 6, 0.45)"
  toast: "0 10px 28px rgba(10, 7, 6, 0.55)"
z:
  canvas: 0
  grid: 10
  skyline: 20
  topbar: 30
  companion: 40
  speech-box: 50
  drawer: 60
  toast: 70
  modal: 80
motion:
  fast: "120ms"
  base: "180ms"
  slow: "300ms"
  ease-out: "cubic-bezier(0.16, 1, 0.3, 1)"
pixel:
  rendering: "pixelated"
  scaling: "integer-only"
  icon: "64px"
  icon-display: "24px"
  logo-display: "40px"
  sprite: "64px"
  sprite-display: "96px"
  portrait: "64px"
---

# Visual Identity & Design System

## 1. Visual Theme & Atmosphere

**"Cozy End of Afternoon"** — a warm, grounded desktop dashboard blending a living pixel-art atmosphere with crisp modern data UI.

- **Cozy, not goofy:** Late-afternoon studio warmth paired with serious desktop ergonomics. Comfortable for long daily sessions—never loud arcade colors or bubbly mascots.
- **Pixel = Soul, Modern = Data:** Crisp pixel art owns the skyline, companion sprites, `pixel.icon` widget icons, and small home props. Clean flat UI owns charts, schedules, lists, and forms—united by one warm dusk palette and tight rectilinear corners.
- **Stable workspace, living sky:** Cards stay warm-dark and high-contrast 24/7. Only the panoramic pixel skyline and a faint ambient canvas tint shift through the day.

---

## 2. Color Palette & Roles

Target a **65–25–10 balance** (~65% calm dark surfaces, ~25% warm borders and secondary ink, ≤10% accents). Map every frontmatter token 1:1 to a CSS custom property using `--<group>-<key>` (e.g., `--color-bg-canvas`, `--space-card-pad`, `--radius-md`, `--z-speech-box`).

### Workspace Colors
| Token (`color.*`) | Color Name | Value | Usage |
| :--- | :--- | :--- | :--- |
| `bg-canvas` | Warm Espresso | `#191514` | Root background behind the grid |
| `bg-surface` | Roasted Charcoal | `#221D1C` | Widget cards, top bar, slide-over drawers |
| `bg-elevated` | Soft Umber | `#2A2422` | Floating speech box, popovers, toasts, modals |
| `bg-inset` | Deep Roast | `#151211` | Inputs, chart wells, progress tracks |
| `bg-hover` | Warm Cocoa | `#2E2725` | Hovered rows, tabs, secondary buttons |
| `bg-scrim` | Espresso Dim | `rgba(10, 7, 6, 0.64)` | Modal backdrop overlay |
| `border-default` | Smoked Clay | `#3A322F` | Structural `1px` card and drawer framing |
| `border-subtle` | Dark Clay | `#2C2624` | Internal dividers, dot grid, chart gridlines |
| `border-strong` | Warm Taupe | `#807168` | Interactive control borders (≥3:1 contrast) & drag outlines |
| `border-focus` | Golden Amber | `#E8A849` | Keyboard focus rings & active input/speech-box frames |
| `text-primary` | Warm Cream | `#F4EDE2` | Titles, KPI numbers, body copy, chat |
| `text-secondary` | Warm Stone | `#B0A396` | Labels, subtitles, timestamps |
| `text-muted` | Soft Driftwood | `#9B8D81` | Placeholders, axis ticks, empty/stale metadata (≥4.5:1 AA) |
| `text-on-accent` | Warm Espresso | `#191514` | High-contrast ink on `accent-primary` fills |
| `accent-primary` | Golden Amber | `#E8A849` | Primary CTA, active tab, cat eyes, chart series 1 |
| `accent-hover` | Honey Gold | `#F0B862` | Primary button hover |
| `accent-muted` | Amber Wash (14%) | `rgba(232, 168, 73, 0.14)` | Active row highlight, focus halo |
| `status-positive` | Muted Sage | `#89B28C` | Healthy/completed states, chart series 2 |
| `status-positive-muted` | Sage Wash (14%) | `rgba(137, 178, 140, 0.14)` | Positive badge or row tint |
| `status-warm` | Soft Apricot | `#E2895E` | Streaks, gentle nudges, chart series 3 |
| `status-warm-muted` | Apricot Wash (14%) | `rgba(226, 137, 94, 0.14)` | Warm nudge badge or row tint |
| `status-danger` | Dusk Rose | `#E68686` | Errors, failed syncs, destructive actions |
| `status-danger-muted` | Rose Wash (14%) | `rgba(230, 134, 134, 0.14)` | Inline error banner and danger badge fill |
| `chart-series-4` | Muted Lavender | `#9C89B8` | Optional 4th data series |

- Never use saturated accents as full card backgrounds (use `-muted` tints for rows/banners).
- Never signal status by color alone; pair with a concise text label or `pixel.icon`.

### Time-of-Day Sky Palette (`sky.*`, Skyline & Faint Canvas Wash Only)
| Phase | Sky Colors (Top → Horizon) | Celestial Look |
| :--- | :--- | :--- |
| **Morning** | Soft Sky Blue `#8EB8D4` → Pale Parchment `#E7DEC8` | Bright sun rising left, light pixel clouds |
| **Day** | Clear Slate Blue `#6A9AC4` → Mist Blue `#C9D8E0` | High sun near zenith, calm open sky |
| **Golden Hour** *(signature)* | Dusk Plum `#4F3B52` → Soft Apricot `#E2895E` → Sunlit Gold `#F2BE66` | Low sun descending right, dithered warm glow |
| **Dusk** | Twilight Indigo `#1E223D` → Dusty Mauve `#69465E` | First pixel stars; cozy corner lamp turns on |
| **Night** | Midnight Navy `#111529` → Deep Indigo `#1E2542` | Crescent moon, twinkling stars, soft amber lamp glow |

---

## 3. Typography

Use `type.sans` for all UI and dialogue, and `type.mono` for clocks, tags, and technical strings. Never use pixel fonts for paragraphs or dense data. Enforce `type.tabular-nums` (`font-variant-numeric: tabular-nums`) on all metrics, timestamps, and chart axes.

| Token (`type.*`) | Weight | Tracking | Usage |
| :--- | :--- | :--- | :--- |
| `kpi` | `600` | `-0.02em` | Hero figures in KPI tiles |
| `section` | `600` | `-0.015em` | Drawer and modal headings |
| `title` | `600` | `-0.01em` | Widget card headers |
| `body` | `400` | `0` | Lists, checklists, companion dialogue |
| `caption` | `400` | `0` | Subtitles, quick-reply chips, timestamps |
| `micro` | `500` | `0.02em` | Badges, chart ticks, sync status |

---

## 4. Components & Interactive States

**Shared Interactive Rules:** Unless overridden below, every interactive control inherits:
- **Press (`:active`):** subtle `scale(0.98)`.
- **Focus (`:focus-visible`):** `2px solid color.border-focus` outline with `2px` offset.
- **Disabled:** `opacity: 0.45; pointer-events: none`.

### Controls & Surfaces
- **Buttons (`28px` compact / `32px` default, `radius.sm`):**
  - *Primary:* `color.accent-primary` fill, `color.text-on-accent` text; hover `color.accent-hover`.
  - *Secondary:* `color.bg-surface` fill, `1px solid color.border-strong`, `color.text-primary`; hover `color.bg-hover`.
  - *Ghost:* transparent fill, `color.text-secondary`; hover `color.bg-hover` + `color.text-primary`.
- **Inputs (`30px` height, `radius.sm`):** `color.bg-inset` fill, `1px solid color.border-strong`, `color.text-muted` placeholder. Focus replaces default outline with `color.border-focus` + `0 0 0 2px color.accent-muted`. Error uses `color.status-danger` border + `color.status-danger-muted` halo. Disabled drops border to `color.border-subtle`.
- **Top Bar Tabs (`space.topbar-height`):** `color.text-secondary`; hover `color.text-primary`; selected `color.text-primary` with `2px` bottom bar in `color.accent-primary`.
- **Badges & Quick-Reply Chips:**
  - *Badge (`radius.xs`, `type.micro`):* `color.bg-inset` + `1px solid color.border-subtle` (or semantic `-muted` fill + matching status ink).
  - *Quick-reply chip (`radius.sm`, `type.caption`):* `color.bg-surface` + `1px solid color.border-strong`; hover `color.border-focus` + `color.text-primary`.
- **Shared Widget Card Shell (`radius.md`, `space.card-pad`, `elevation.card`):**
  - `color.bg-surface` + `1px solid color.border-default`.
  - Header (`≤space.widget-header-height`): `pixel.icon` (displayed at `pixel.icon-display`) + `type.title` left; muted metadata or hover-only actions right.
  - Charts: clean SVG/Canvas using strictly `color.accent-primary`, `color.status-positive`, `color.status-warm`, `color.chart-series-4`, and `color.border-subtle` gridlines.
  - Required states: `ready`, `loading` (`color.bg-elevated`/`color.bg-hover` skeleton pulse), `empty` (`color.text-muted` 1-line prompt), `stale` (`color.text-muted` timestamp), `error` (`color.status-danger-muted` banner with `1px solid color.status-danger` + retry).
- **Companion Sprite & Speech Box:**
  - *Companion Sprite (Black Cat, `pixel.sprite` base):* Crisp dark silhouette with warm charcoal rim highlights and `color.accent-primary` eyes. Hover adds subtle `1px` warm rim lift / cursor pointer; press triggers `:active` feedback.
  - *Speech Box:* Floating `color.bg-elevated` card (`280px–340px` wide, `radius.md`, `elevation.overlay`, `1px solid color.border-focus` when active) with directional pointer tail toward the cat, quick-reply chips, compact `color.bg-inset` reply input, and expand toggle. Auto-flips inside viewport; closes on `Esc` or outside click.
- **Notification Toast:** `color.bg-elevated` (`radius.md`, `space.card-pad`, `elevation.toast`), `1px solid color.border-default` with `2px` `color.accent-primary` top bar, square `pixel.portrait` cat icon left, concise copy + Primary/Ghost actions right.
- **Modal:** Centered `color.bg-elevated` card (`radius.md`, `elevation.toast`, `1px solid color.border-strong`, `type.section` header) over `color.bg-scrim` backdrop (`z.modal`). Closes on `Esc` or scrim click.

---

## 5. Layout, Layering & Responsive Grid

Built desktop-first (`1024px–2560px`, full-bleed on ultrawide) with tight space discipline:

- **Chrome budget:** `space.topbar-height` top bar + `space.skyline-height` panoramic wooden window (`space.skyline-compact-height` compact mode) keeps **≥84% of a 1080p viewport** for widgets.
- **Full-width 12-column grid:** Spans `100%` width (`space.viewport-pad` outer padding, `space.grid-gutter` gaps). Never reserve blank columns for the companion, speech box, or compact corner prop (`≤64×48px`).
- **Typical card footprints:** KPI (`2×1` or `3×1`, `72–84px` tall), Chart/Feed (`4×2` or `6×2`), Timeline/List (`4×3` or `6×3`).
- **Empty canvas & drawers:** Subtle `1px` `color.border-subtle` dot grid (`24px` pitch) with one centered `1px dashed color.border-strong` starter slot; slide-over drawers float right at `340px–380px` (`elevation.overlay`).
- **Layering (`z.*` frontmatter):** Cards stay flat (`elevation.card`); shadows apply strictly to overlays (`z.speech-box`, `z.drawer`, `z.toast`, `z.modal`). The `z.companion` layer uses `pointer-events: none` on its wrapper and `pointer-events: auto` only on the sprite, perched strictly on ledges, corners, or top card borders.

| Breakpoint | Width | Columns | Adjustments |
| :--- | :--- | :--- | :--- |
| Wide Desktop | `≥1440px` | `12` | Full density, `space.skyline-height` |
| Standard Desktop | `1024px–1439px` | `12` | `space.grid-gutter`, KPI min `3` cols |
| Tablet | `640px–1023px` | `6` | `space.skyline-compact-height` default |
| Mobile | `<640px` | `1` | Stacked cards, bottom-sheet overlays, `44×44px` touch targets |

---

## 6. Motion, Pixel Discipline & Accessibility

- **Motion:** Apply `motion.ease-out` across all UI transitions—`motion.fast` for hover/border feedback, `motion.base` for speech box/popovers, `motion.slow` for drawers. Keep companion sprites calm (gentle breathing, occasional blink/tail flick, unhurried moves).
- **Reduced motion:** Honor `@media (prefers-reduced-motion: reduce)`—hold a clean static idle sprite frame and replace slides/scales with opacity fades.
- **Pixel art (`pixel.*`):** Source all pixel assets on a unified `64×64` grid (`pixel.icon`, `pixel.sprite`, `pixel.portrait`). Enforce `image-rendering: pixelated` with **integer scaling (`1×`, `2×`, `3×`)** on sprites, portraits, props, and skyline tiles; render `pixel.icon` with bold silhouettes so it stays crisp at `pixel.icon-display` (`24px` headers / `32px` drawers) as well as full `64px`. Zero mixed pixel densities ("mixels").
- **Accessibility:** Maintain WCAG AA contrast (`≥4.5:1` for all text tokens including `color.text-muted` and status text on `-muted` tints; `≥3:1` for `color.border-strong`, focus rings, and icons), and enforce `≥32×32px` desktop hit targets (`44×44px` on touch).

---

## 7. Explicit Anti-Patterns

- **No cold SaaS / AI defaults:** Never introduce cool blue-gray surfaces, electric blue buttons, or purple/cyan gradients.
- **No soft bloat:** Never use glassmorphism (`backdrop-filter: blur`) or `16px–24px` pill card corners.
- **No decorative noise in data:** Never place pixel textures or ornamental borders inside charts, tables, or readable text blocks.
- **No static chat sidebars:** Keep companion chat inside the floating speech box rather than pinning a permanent chat column.
