import { useEffect, useState } from "react";
import { fetchHealth, type HealthStatus } from "./api/health";

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; health: HealthStatus }
  | { kind: "error"; message: string };

export function App() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then((health) => setState({ kind: "ready", health }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        const message = err instanceof Error ? err.message : "Backend unreachable";
        setState({ kind: "error", message });
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="min-h-full bg-canvas text-ink-primary flex flex-col">
      <header
        className="flex items-center justify-between px-3 bg-surface border-b border-border-subtle"
        style={{ height: "var(--space-topbar-height)" }}
      >
        <div className="flex items-center gap-2">
          <img
            src="/assets/icons/cat_mini.png"
            alt=""
            className="w-6 h-6 pixelated"
            width={24}
            height={24}
          />
          <span className="text-[14px] font-semibold tracking-[-0.01em]">AI Companion</span>
        </div>

        <div className="flex items-center gap-2 font-mono text-[11px] tabular-nums">
          {state.kind === "loading" && (
            <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-ink-muted">
              Connecting...
            </span>
          )}
          {state.kind === "ready" && (
            <span
              className="px-1.5 py-0.5 rounded-[2px] border border-border-subtle text-positive"
              style={{ backgroundColor: "var(--color-status-positive-muted)" }}
            >
              API {state.health.status} · v{state.health.version} · {state.health.database_dialect}
            </span>
          )}
          {state.kind === "error" && (
            <span
              className="px-1.5 py-0.5 rounded-[2px] border border-danger text-danger"
              style={{ backgroundColor: "var(--color-status-danger-muted)" }}
            >
              {state.message}
            </span>
          )}
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center p-3">
        <div
          className="w-full max-w-md rounded-[6px] bg-surface border border-border-default p-4 flex items-center gap-4"
        >
          <div
            className="w-16 h-16 shrink-0 pixelated"
            role="img"
            aria-label="Black Cat Companion"
            style={{
              backgroundImage: "url(/assets/companions/black-cat/idle.png)",
              backgroundPosition: "0 0",
              backgroundSize: "384px 64px",
              backgroundRepeat: "no-repeat",
            }}
          />
          <div className="space-y-1">
            <h1 className="text-[14px] font-semibold tracking-[-0.01em] text-ink-primary">
              Foundation Ready
            </h1>
            <p className="text-[12px] text-ink-secondary">
              Slice 1 workspace shell is online. Design tokens, strict checks, and API proxy are
              wired.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
