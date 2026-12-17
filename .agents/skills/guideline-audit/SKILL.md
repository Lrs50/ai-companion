---
name: guideline-audit
description: >-
  Run a fast post-implementation guideline audit on all created or modified files
  before finishing any feature, refactor, or extension change. Catches oversized
  files, hardcoded companion names, missing confirmation guards, escape hatches,
  and design-token drift early.
---

# Post-Implementation Guideline Audit

Before declaring any implementation task complete, audit every file you created or
modified against the checklist below. Fix any violations immediately before running
the final `just verify`.

## Checklist (Run on Touched & Created Files)

1. **Module size & focus (`AGENTS.md` §2):**
   - Check line counts of every created/modified file. If a file exceeds ~450–500 lines
     and mixes distinct concerns (e.g., list rail + detail pane + row component, or
     tool schemas + executor), split it into focused sibling modules right away.
2. **Zero escape hatches & no top-of-file comments (`AGENTS.md` §2 & §4):**
   - Confirm zero `# type: ignore`, `# noqa`, `@ts-ignore`, `@ts-expect-error`,
     `eslint-disable`, or explicit `any` casts/annotations.
   - Confirm zero top-of-file header comments or module docstrings.
3. **Data-driven companion identity (`companion-authoring` Rule 1):**
   - Confirm no shared UI component or backend service hardcodes a specific companion
     name (e.g., `"Nebi"`, `"Black Cat"`). Read identity dynamically from the active
     companion manifest/profile, using a neutral fallback (`"Companion"`) only before load.
4. **Mechanical safety guards on destructive/overwriting tools (`extension-authoring` §2):**
   - Every `@agent_tool` that deletes, clears, or overwrites existing user data must
     enforce `confirmed: bool = False` and return a preview (`needs_confirmation: True`)
     before mutating.
   - Tool parameters stay flat and compact; frontend `askCompanion` prompts stay in
     plain human language (no internal tool names or duplicated parameter schemas).
5. **Design tokens & natural copy (`docs/design.md` & `AGENTS.md` §2):**
   - Use CSS/Tailwind design tokens instead of raw hex colors or generic `shadow-*`
     utilities (use `var(--elevation-overlay)` for overlays/tooltips).
   - Keep `PixelIcon` sizes strictly integer-scaled (`24 | 32 | 40 | 64`).
   - Keep user-facing copy concise and natural (no internal roadmap/architecture jargon).
6. **Boundaries & test placement (`AGENTS.md` §1 & `extension-authoring` §5):**
   - Extension tests live inside `extensions/<id>/tests/`, never bundled in `backend/tests/`.
   - Extension backend code imports only stdlib + `ai_companion.domain.sdk`; custom
     extension React widgets import only `@sdk`, `react`, and `lucide-react`.

## Broad Codebase Audits (Full-Repo Pass)

When auditing the whole repository rather than just touched files:
- Fan out parallel read-only `research` subagents on a lightweight model (`flash_lite`),
  partitioned by architectural slice (backend core & tests, extensions, frontend core,
  companion/chat, and repo hygiene/tooling).
- Cross-check subagent reports before presenting findings so host-framework tests or
  intentional fallbacks are not misclassified as violations.
- Never modify files during an audit unless the user explicitly asks to apply fixes.
