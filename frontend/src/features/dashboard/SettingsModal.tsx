import { useEffect, useState } from "react";
import { Bell, X } from "lucide-react";
import type { UpdatePreferencesInput, UserPreferences } from "../../api";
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
  preferences: UserPreferences | null;
  onUpdatePreferences: (input: UpdatePreferencesInput) => Promise<void>;
  browserNotificationsEnabled: boolean;
  browserNotificationStatus: string | null;
  onToggleBrowserNotifications: () => Promise<void>;
  onRunTestCheckIn: () => Promise<string>;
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
  preferences,
  onUpdatePreferences,
  browserNotificationsEnabled,
  browserNotificationStatus,
  onToggleBrowserNotifications,
  onRunTestCheckIn,
}: SettingsModalProps) {
  const [quietEnabled, setQuietEnabled] = useState(
    Boolean(preferences?.quiet_hours_start && preferences?.quiet_hours_end),
  );
  const [quietStart, setQuietStart] = useState(preferences?.quiet_hours_start ?? "23:00");
  const [quietEnd, setQuietEnd] = useState(preferences?.quiet_hours_end ?? "07:00");
  const [savingQuiet, setSavingQuiet] = useState(false);
  const [quietStatus, setQuietStatus] = useState<string | null>(null);
  const [testingCheckIn, setTestingCheckIn] = useState(false);
  const [checkInResult, setCheckInResult] = useState<string | null>(null);

  useEffect(() => {
    if (!preferences) {
      return;
    }
    const hasQuiet = Boolean(preferences.quiet_hours_start && preferences.quiet_hours_end);
    setQuietEnabled(hasQuiet);
    if (preferences.quiet_hours_start) {
      setQuietStart(preferences.quiet_hours_start);
    }
    if (preferences.quiet_hours_end) {
      setQuietEnd(preferences.quiet_hours_end);
    }
  }, [preferences]);

  useEffect(() => {
    if (!open) {
      return;
    }
    setCheckInResult(null);
    setQuietStatus(null);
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

  async function saveQuietHours(nextEnabled: boolean, nextStart: string, nextEnd: string) {
    setSavingQuiet(true);
    setQuietStatus(null);
    try {
      await onUpdatePreferences({
        quiet_hours_start: nextEnabled ? nextStart : null,
        quiet_hours_end: nextEnabled ? nextEnd : null,
      });
      setQuietStatus("Saved");
    } catch (err: unknown) {
      setQuietStatus(err instanceof Error ? err.message : "Could not save quiet hours.");
    } finally {
      setSavingQuiet(false);
    }
  }

  async function handleTestCheckIn() {
    if (testingCheckIn) {
      return;
    }
    setTestingCheckIn(true);
    setCheckInResult(null);
    try {
      const summary = await onRunTestCheckIn();
      setCheckInResult(summary);
    } catch (err: unknown) {
      setCheckInResult(err instanceof Error ? err.message : "Could not run check-in.");
    } finally {
      setTestingCheckIn(false);
    }
  }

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
        className="relative w-full max-w-[460px] max-h-[86vh] overflow-y-auto rounded-[6px] bg-elevated border border-border-strong p-5 space-y-5"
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
              className="w-full accent-[var(--color-accent-primary)] cursor-pointer"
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

        <section className="space-y-3 pt-3 border-t border-border-subtle">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-ink-primary">
                Check-Ins &amp; Quiet Hours
              </h3>
              <p className="text-[12px] text-ink-secondary">
                Pause reminders while you sleep or focus.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={quietEnabled}
              disabled={savingQuiet}
              onClick={() => {
                const next = !quietEnabled;
                setQuietEnabled(next);
                void saveQuietHours(next, quietStart, quietEnd);
              }}
              className={`h-7 px-2.5 rounded-[4px] border text-[12px] font-medium transition-colors cursor-pointer shrink-0 disabled:opacity-45 ${
                quietEnabled
                  ? "border-accent text-accent"
                  : "bg-surface border-border-strong text-ink-secondary hover:text-ink-primary"
              }`}
              style={quietEnabled ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
            >
              {quietEnabled ? "Quiet: On" : "Quiet: Off"}
            </button>
          </div>

          {quietEnabled && (
            <div className="flex items-end gap-2.5 flex-wrap">
              <label className="space-y-1">
                <span className="text-[11px] text-ink-secondary block">From</span>
                <input
                  type="time"
                  value={quietStart}
                  onChange={(e) => setQuietStart(e.target.value)}
                  aria-label="Quiet hours start"
                  className="h-8 px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] font-mono tabular-nums text-ink-primary focus:border-border-focus focus:outline-none"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-ink-secondary block">Until</span>
                <input
                  type="time"
                  value={quietEnd}
                  onChange={(e) => setQuietEnd(e.target.value)}
                  aria-label="Quiet hours end"
                  className="h-8 px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] font-mono tabular-nums text-ink-primary focus:border-border-focus focus:outline-none"
                />
              </label>
              <button
                type="button"
                disabled={savingQuiet}
                onClick={() => void saveQuietHours(true, quietStart, quietEnd)}
                className="h-8 px-3 rounded-[4px] bg-surface border border-border-strong text-[12px] font-medium text-ink-primary hover:bg-hover active:scale-[0.98] cursor-pointer disabled:opacity-45"
              >
                {savingQuiet ? "Saving..." : "Save"}
              </button>
              {quietStatus && (
                <span className="text-[11px] text-positive pb-1.5">{quietStatus}</span>
              )}
            </div>
          )}

          <div className="flex items-center justify-between gap-2 pt-2 border-t border-border-subtle">
            <div>
              <p className="text-[13px] font-medium text-ink-primary">Browser notifications</p>
              <p className="text-[12px] text-ink-secondary">
                Show desktop alerts when {companionName} checks in.
              </p>
              {browserNotificationStatus && (
                <p className="text-[11px] text-ink-muted mt-0.5">{browserNotificationStatus}</p>
              )}
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={browserNotificationsEnabled}
              onClick={() => void onToggleBrowserNotifications()}
              className={`h-7 px-2.5 rounded-[4px] border text-[12px] font-medium transition-colors cursor-pointer shrink-0 ${
                browserNotificationsEnabled
                  ? "border-positive text-positive"
                  : "bg-surface border-border-strong text-ink-secondary hover:text-ink-primary"
              }`}
              style={
                browserNotificationsEnabled
                  ? { backgroundColor: "var(--color-status-positive-muted)" }
                  : undefined
              }
            >
              {browserNotificationsEnabled ? "On" : "Off"}
            </button>
          </div>

          <div className="flex items-center justify-between gap-2 pt-2 border-t border-border-subtle">
            <div className="min-w-0">
              <p className="text-[13px] font-medium text-ink-primary">Test a check-in</p>
              <p className="text-[12px] text-ink-secondary">
                {checkInResult ?? `Ask ${companionName} to send a sample reminder now.`}
              </p>
            </div>
            <button
              type="button"
              disabled={testingCheckIn}
              onClick={() => void handleTestCheckIn()}
              className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-[12px] font-medium text-ink-primary hover:bg-hover active:scale-[0.98] inline-flex items-center gap-1.5 cursor-pointer shrink-0 disabled:opacity-45"
            >
              <Bell className="w-3.5 h-3.5" />
              <span>{testingCheckIn ? "Checking..." : "Test check-in"}</span>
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
