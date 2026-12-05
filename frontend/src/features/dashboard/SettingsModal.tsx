import { useEffect } from "react";
import { X } from "lucide-react";
import {
  formatMinutesHHMM,
  getSkyPhase,
  getSkyPhaseVisual,
  PHASE_PREVIEW_MINUTES,
  type SkyPhase,
} from "../skyline/celestial";

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  liveMinutes: number;
  previewMinutes: number | null;
  onChangePreviewMinutes: (minutes: number | null) => void;
  skylineCompact: boolean;
  onToggleSkylineCompact: () => void;
  companionName: string;
  currentPerchLabel: string;
  currentCatState: string;
  onCallCatToPerch: (perch: "skyline_ledge" | "cozy_corner") => void;
}

const PHASES: ReadonlyArray<{ phase: SkyPhase; label: string }> = [
  { phase: "morning", label: "Morning" },
  { phase: "day", label: "Day" },
  { phase: "golden_hour", label: "Golden Hour" },
  { phase: "dusk", label: "Dusk" },
  { phase: "night", label: "Night" },
];

export function SettingsModal({
  open,
  onClose,
  liveMinutes,
  previewMinutes,
  onChangePreviewMinutes,
  skylineCompact,
  onToggleSkylineCompact,
  companionName,
  currentPerchLabel,
  currentCatState,
  onCallCatToPerch,
}: SettingsModalProps) {
  useEffect(() => {
    if (!open) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const effectiveMinutes = previewMinutes ?? liveMinutes;
  const activePhase = getSkyPhase(effectiveMinutes);
  const activeVisual = getSkyPhaseVisual(activePhase);

  return (
    <div
      className="fixed inset-0 flex items-center justify-center p-4"
      style={{ zIndex: "var(--z-modal)" }}
    >
      <div
        className="fixed inset-0"
        style={{ backgroundColor: "var(--color-bg-scrim)" }}
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Settings"
        className="relative w-full max-w-[440px] rounded-[6px] bg-elevated border border-border-strong p-5 space-y-5"
        style={{ boxShadow: "var(--elevation-toast)" }}
      >
        <div className="flex items-center justify-between border-b border-border-subtle pb-3">
          <h2 className="text-[16px] font-semibold tracking-[-0.015em] text-ink-primary">
            Workspace Settings
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close settings"
            className="w-8 h-8 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-[14px] font-semibold text-ink-primary">Living Window Sky</h3>
              <p className="text-[12px] text-ink-secondary">
                Currently <span className="text-ink-primary">{activeVisual.label}</span> (
                <span className="font-mono tabular-nums">
                  {formatMinutesHHMM(effectiveMinutes)}
                </span>
                )
              </p>
            </div>
            {previewMinutes !== null && (
              <button
                type="button"
                onClick={() => onChangePreviewMinutes(null)}
                className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-[12px] text-ink-primary hover:bg-hover active:scale-[0.98] cursor-pointer"
              >
                Use Live Time
              </button>
            )}
          </div>

          <div className="flex flex-wrap gap-1.5">
            {PHASES.map(({ phase, label }) => {
              const selected = activePhase === phase && previewMinutes !== null;
              return (
                <button
                  key={phase}
                  type="button"
                  onClick={() => onChangePreviewMinutes(PHASE_PREVIEW_MINUTES[phase])}
                  className={`h-7 px-2.5 rounded-[4px] border text-[12px] font-medium active:scale-[0.98] transition-colors cursor-pointer ${
                    selected
                      ? "border-accent text-accent"
                      : "bg-surface border-border-strong text-ink-secondary hover:text-ink-primary hover:bg-hover"
                  }`}
                  style={selected ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
                >
                  {label}
                </button>
              );
            })}
          </div>

          <label className="block space-y-1">
            <div className="flex items-center justify-between text-[11px] text-ink-muted font-mono tabular-nums">
              <span>00:00</span>
              <span>Time scrubber ({formatMinutesHHMM(effectiveMinutes)})</span>
              <span>23:59</span>
            </div>
            <input
              type="range"
              min={0}
              max={1439}
              step={5}
              value={Math.floor(effectiveMinutes)}
              onChange={(e) => onChangePreviewMinutes(Number(e.target.value))}
              aria-label="Preview time of day"
              className="w-full accent-[#E8A849] cursor-pointer"
            />
          </label>

          <div className="flex items-center justify-between pt-1 border-t border-border-subtle">
            <div>
              <p className="text-[13px] font-medium text-ink-primary">Compact window bar</p>
              <p className="text-[12px] text-ink-secondary">
                Shrink the top window to free up space for cards.
              </p>
            </div>
            <button
              type="button"
              onClick={onToggleSkylineCompact}
              aria-pressed={skylineCompact}
              className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-[12px] text-ink-primary hover:bg-hover active:scale-[0.98] cursor-pointer shrink-0"
            >
              {skylineCompact ? "Expand" : "Compact"}
            </button>
          </div>
        </section>

        <section className="space-y-2.5 pt-3 border-t border-border-subtle">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold text-ink-primary">{companionName}</h3>
            <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle font-mono text-[11px] text-ink-secondary">
              {currentPerchLabel} · {currentCatState}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onCallCatToPerch("skyline_ledge")}
              className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-[12px] text-ink-primary hover:bg-hover active:scale-[0.98] cursor-pointer"
            >
              Call to Window Sill
            </button>
            <button
              type="button"
              onClick={() => onCallCatToPerch("cozy_corner")}
              className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-[12px] text-ink-primary hover:bg-hover active:scale-[0.98] cursor-pointer"
            >
              Call to Cozy Corner
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
