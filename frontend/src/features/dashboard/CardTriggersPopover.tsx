import { type FormEvent, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Bell, Plus, Trash2, X } from "lucide-react";
import {
  type CardTrigger,
  type ChecklistItem,
  createCardTrigger,
  deleteCardTrigger,
  type TriggerImportance,
  type TriggerKind,
  updateCardTrigger,
} from "../../api";

interface CardTriggersPopoverProps {
  cardId: string;
  cardTitle: string;
  isChecklist: boolean;
  checklistItems: ChecklistItem[];
  triggers: CardTrigger[];
  onTriggersChanged: () => Promise<void>;
}

const INTERVAL_PRESETS: ReadonlyArray<{ minutes: number; label: string }> = [
  { minutes: 30, label: "30m" },
  { minutes: 60, label: "1h" },
  { minutes: 120, label: "2h" },
  { minutes: 180, label: "3h" },
];

function formatScheduleSummary(trigger: CardTrigger): string {
  if (trigger.trigger_kind === "interval") {
    const mins = trigger.schedule.interval_minutes ?? 60;
    if (mins % 60 === 0) {
      const hours = mins / 60;
      return hours === 1 ? "Every hour" : `Every ${hours} hours`;
    }
    return `Every ${mins} min`;
  }
  const time = trigger.schedule.time_hhmm ?? "17:30";
  if (trigger.trigger_kind === "unchecked_by") {
    return trigger.item_ref ? `If "${trigger.item_ref}" unchecked by ${time}` : `If unchecked by ${time}`;
  }
  return `Daily at ${time}`;
}

export function CardTriggersPopover({
  cardId,
  cardTitle,
  isChecklist,
  checklistItems,
  triggers,
  onTriggersChanged,
}: CardTriggersPopoverProps) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<TriggerKind>(isChecklist ? "unchecked_by" : "interval");
  const [label, setLabel] = useState("");
  const [itemRef, setItemRef] = useState("");
  const [timeHhmm, setTimeHhmm] = useState("17:30");
  const [intervalMinutes, setIntervalMinutes] = useState(120);
  const [importance, setImportance] = useState<TriggerImportance>("low");
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  const enabledCount = triggers.filter((trigger) => trigger.enabled).length;

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const resolvedLabel =
      label.trim() ||
      (kind === "unchecked_by" && itemRef.trim() ? itemRef.trim() : `${cardTitle} check-in`);

    const schedule =
      kind === "interval"
        ? { interval_minutes: Math.max(15, Math.min(1440, Math.round(intervalMinutes))) }
        : { time_hhmm: timeHhmm };

    setSubmitting(true);
    try {
      await createCardTrigger(cardId, {
        label: resolvedLabel,
        item_ref: kind === "unchecked_by" && itemRef.trim() ? itemRef.trim() : null,
        trigger_kind: kind,
        schedule,
        importance,
        enabled: true,
      });
      setLabel("");
      setItemRef("");
      await onTriggersChanged();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not save reminder.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggle(trigger: CardTrigger) {
    setBusyId(trigger.id);
    setError(null);
    try {
      await updateCardTrigger(trigger.id, { enabled: !trigger.enabled });
      await onTriggersChanged();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not update reminder.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(triggerId: string) {
    setBusyId(triggerId);
    setError(null);
    try {
      await deleteCardTrigger(triggerId);
      await onTriggersChanged();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not delete reminder.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`Reminders for ${cardTitle}`}
        title={enabledCount > 0 ? `${enabledCount} active reminder(s)` : "Set reminders"}
        className={`h-6 px-1.5 rounded-[4px] border flex items-center gap-1 text-[11px] font-medium transition-colors cursor-pointer ${
          enabledCount > 0
            ? "border-accent/60 text-accent"
            : "border-transparent text-ink-muted hover:text-ink-primary hover:bg-hover"
        }`}
        style={
          enabledCount > 0 ? { backgroundColor: "var(--color-accent-muted)" } : undefined
        }
      >
        <Bell className="w-3 h-3" />
        {triggers.length > 0 && <span className="tabular-nums">{triggers.length}</span>}
      </button>

      {open &&
        createPortal(
          <div
            className="fixed inset-0 flex items-center justify-center p-4"
            style={{ zIndex: "var(--z-modal)" }}
          >
          <div
            className="fixed inset-0"
            style={{ backgroundColor: "var(--color-bg-scrim)" }}
            onClick={() => setOpen(false)}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Reminders for ${cardTitle}`}
            className="relative w-full max-w-[440px] max-h-[85vh] overflow-y-auto rounded-[6px] bg-elevated border border-border-strong p-4 space-y-4"
            style={{ boxShadow: "var(--elevation-toast)" }}
          >
            <div className="flex items-center justify-between gap-2 border-b border-border-subtle pb-2.5">
              <div className="min-w-0">
                <h2 className="text-[15px] font-semibold text-ink-primary truncate">
                  Reminders · {cardTitle}
                </h2>
                <p className="text-[11px] text-ink-secondary">
                  Add one or more check-in rules for this card.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close reminders"
                className="w-7 h-7 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {error && (
              <p
                role="alert"
                className="rounded-[4px] border border-danger/50 px-2.5 py-1.5 text-[12px] text-danger"
                style={{ backgroundColor: "var(--color-status-danger-muted)" }}
              >
                {error}
              </p>
            )}

            <div className="space-y-2">
              {triggers.length === 0 ? (
                <p className="rounded-[4px] bg-inset border border-border-subtle px-3 py-2.5 text-[12px] text-ink-muted">
                  No reminders on this card yet. Add one below so your companion knows when to check
                  in.
                </p>
              ) : (
                triggers.map((trigger) => {
                  const isBusy = busyId === trigger.id;
                  return (
                    <div
                      key={trigger.id}
                      className="rounded-[4px] bg-surface border border-border-default px-2.5 py-2 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span
                            className={`text-[12px] font-medium truncate ${
                              trigger.enabled ? "text-ink-primary" : "text-ink-muted line-through"
                            }`}
                          >
                            {trigger.label}
                          </span>
                          <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] uppercase tracking-[0.04em] text-ink-muted shrink-0">
                            {trigger.importance}
                          </span>
                        </div>
                        <p className="text-[11px] text-ink-secondary truncate">
                          {formatScheduleSummary(trigger)}
                        </p>
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          role="switch"
                          aria-checked={trigger.enabled}
                          aria-label={`${trigger.enabled ? "Disable" : "Enable"} ${trigger.label}`}
                          disabled={isBusy}
                          onClick={() => void handleToggle(trigger)}
                          className={`h-6 px-2 rounded-[4px] border text-[11px] font-medium transition-colors cursor-pointer disabled:opacity-45 ${
                            trigger.enabled
                              ? "border-positive/60 text-positive"
                              : "bg-inset border-border-default text-ink-muted hover:text-ink-primary"
                          }`}
                          style={
                            trigger.enabled
                              ? { backgroundColor: "var(--color-status-positive-muted)" }
                              : undefined
                          }
                        >
                          {trigger.enabled ? "On" : "Off"}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleDelete(trigger.id)}
                          aria-label={`Delete ${trigger.label}`}
                          className="w-6 h-6 rounded-[4px] text-ink-muted hover:text-danger hover:bg-hover flex items-center justify-center cursor-pointer disabled:opacity-45"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            <form
              onSubmit={(e) => void handleCreate(e)}
              className="space-y-3 pt-3 border-t border-border-subtle"
            >
              <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-ink-secondary">
                Add reminder
              </h3>

              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    ...(isChecklist
                      ? [{ id: "unchecked_by" as const, label: "If unchecked by" }]
                      : []),
                    { id: "time_of_day" as const, label: "At a time" },
                    { id: "interval" as const, label: "Repeating" },
                  ] as const
                ).map((option) => {
                  const selected = kind === option.id;
                  return (
                    <button
                      key={option.id}
                      type="button"
                      onClick={() => setKind(option.id)}
                      className={`h-7 px-2.5 rounded-[4px] border text-[12px] font-medium transition-colors cursor-pointer ${
                        selected
                          ? "border-accent text-accent"
                          : "bg-surface border-border-default text-ink-secondary hover:text-ink-primary hover:bg-hover"
                      }`}
                      style={
                        selected ? { backgroundColor: "var(--color-accent-muted)" } : undefined
                      }
                    >
                      {option.label}
                    </button>
                  );
                })}
              </div>

              {kind === "unchecked_by" && isChecklist && (
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-ink-secondary">Checklist item</span>
                  <select
                    value={itemRef}
                    onChange={(e) => {
                      const chosen = e.target.value;
                      setItemRef(chosen);
                      if (!label.trim() && chosen) {
                        setLabel(chosen);
                      }
                    }}
                    className="w-full h-8 px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary focus:border-border-focus focus:outline-none"
                  >
                    <option value="">Any unchecked item on this card</option>
                    {checklistItems.map((item) => (
                      <option key={item.id} value={item.text}>
                        {item.text}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-ink-secondary">Label</span>
                <input
                  type="text"
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  maxLength={120}
                  placeholder={
                    kind === "interval"
                      ? "Drink water"
                      : kind === "unchecked_by"
                        ? "Bike ride before sunset"
                        : "Evening review"
                  }
                  className="w-full h-8 px-2.5 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
                />
              </label>

              {kind === "interval" ? (
                <div className="space-y-1.5">
                  <span className="text-[11px] font-medium text-ink-secondary block">
                    Repeat every
                  </span>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {INTERVAL_PRESETS.map((preset) => (
                      <button
                        key={preset.minutes}
                        type="button"
                        onClick={() => setIntervalMinutes(preset.minutes)}
                        className={`h-7 px-2.5 rounded-[4px] border text-[12px] tabular-nums cursor-pointer ${
                          intervalMinutes === preset.minutes
                            ? "border-accent text-accent"
                            : "bg-surface border-border-default text-ink-secondary hover:text-ink-primary"
                        }`}
                        style={
                          intervalMinutes === preset.minutes
                            ? { backgroundColor: "var(--color-accent-muted)" }
                            : undefined
                        }
                      >
                        {preset.label}
                      </button>
                    ))}
                    <div className="flex items-center gap-1 ml-auto">
                      <input
                        type="number"
                        min={15}
                        max={1440}
                        step={15}
                        value={intervalMinutes}
                        onChange={(e) => setIntervalMinutes(Number(e.target.value) || 60)}
                        aria-label="Interval minutes"
                        className="w-16 h-7 px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] font-mono tabular-nums text-ink-primary focus:border-border-focus focus:outline-none"
                      />
                      <span className="text-[11px] text-ink-muted">min</span>
                    </div>
                  </div>
                </div>
              ) : (
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-ink-secondary">
                    Time (24-hour)
                  </span>
                  <input
                    type="time"
                    value={timeHhmm}
                    onChange={(e) => setTimeHhmm(e.target.value)}
                    className="h-8 px-2.5 rounded-[4px] bg-inset border border-border-strong text-[12px] font-mono tabular-nums text-ink-primary focus:border-border-focus focus:outline-none"
                  />
                </label>
              )}

              <div className="flex items-center justify-between gap-2 pt-1">
                <div className="flex items-center gap-1">
                  <span className="text-[11px] text-ink-secondary mr-1">Priority:</span>
                  {(["low", "normal", "high"] as const).map((level) => (
                    <button
                      key={level}
                      type="button"
                      onClick={() => setImportance(level)}
                      className={`h-6 px-2 rounded-[4px] border text-[11px] capitalize cursor-pointer ${
                        importance === level
                          ? "border-accent text-accent"
                          : "bg-surface border-border-default text-ink-muted hover:text-ink-primary"
                      }`}
                      style={
                        importance === level
                          ? { backgroundColor: "var(--color-accent-muted)" }
                          : undefined
                      }
                    >
                      {level}
                    </button>
                  ))}
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="h-8 px-3 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[12px] hover:bg-accent-hover active:scale-[0.98] disabled:opacity-45 inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{submitting ? "Adding..." : "Add reminder"}</span>
                </button>
              </div>
            </form>
          </div>
        </div>,
          document.body,
        )}
    </>
  );
}
