import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Plus, Trash2 } from "lucide-react";
import type { CustomWidgetProps, ExtensionFrontendModule } from "@sdk";

interface CalendarEventItem {
  id: string;
  title: string;
  start: string;
  end: string;
  date: string;
  time: string;
  all_day: boolean;
  source: string;
}

interface MonthPayload {
  month?: string;
  today?: string;
  oauth_connected?: boolean;
  events?: CalendarEventItem[];
}

const WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

function formatMonthLabel(year: number, monthIndex: number): string {
  return new Date(Date.UTC(year, monthIndex, 1)).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

function buildMonthCells(year: number, monthIndex: number): Array<{ iso: string; day: number; inMonth: boolean }> {
  const firstDay = new Date(Date.UTC(year, monthIndex, 1));
  const startOffset = firstDay.getUTCDay();
  const gridStart = new Date(Date.UTC(year, monthIndex, 1 - startOffset));
  const cells: Array<{ iso: string; day: number; inMonth: boolean }> = [];
  for (let i = 0; i < 35; i += 1) {
    const cellDate = new Date(gridStart.getTime() + i * 86400000);
    const iso = cellDate.toISOString().slice(0, 10);
    cells.push({
      iso,
      day: cellDate.getUTCDate(),
      inMonth: cellDate.getUTCMonth() === monthIndex,
    });
  }
  return cells;
}

function CalendarMonthWidget({
  data,
  callAction,
  refresh,
}: CustomWidgetProps<Record<string, unknown>>) {
  const parsed = data as unknown as MonthPayload;
  const todayIso = parsed.today ?? new Date().toISOString().slice(0, 10);
  const initialYear = Number(todayIso.slice(0, 4)) || new Date().getUTCFullYear();
  const initialMonth = (Number(todayIso.slice(5, 7)) || new Date().getUTCMonth() + 1) - 1;

  const [viewYear, setViewYear] = useState(initialYear);
  const [viewMonth, setViewMonth] = useState(initialMonth);
  const [selectedDate, setSelectedDate] = useState(todayIso);
  const [title, setTitle] = useState("");
  const [time, setTime] = useState("");
  const [busy, setBusy] = useState(false);

  const events = useMemo(
    () => (Array.isArray(parsed.events) ? parsed.events : []),
    [parsed.events],
  );

  const eventsByDate = useMemo(() => {
    const map = new Map<string, CalendarEventItem[]>();
    for (const ev of events) {
      const list = map.get(ev.date);
      if (list) {
        list.push(ev);
      } else {
        map.set(ev.date, [ev]);
      }
    }
    return map;
  }, [events]);

  const cells = useMemo(() => buildMonthCells(viewYear, viewMonth), [viewYear, viewMonth]);
  const selectedEvents = eventsByDate.get(selectedDate) ?? [];

  function shiftMonth(delta: number) {
    const next = new Date(Date.UTC(viewYear, viewMonth + delta, 1));
    setViewYear(next.getUTCFullYear());
    setViewMonth(next.getUTCMonth());
  }

  function jumpToToday() {
    setViewYear(initialYear);
    setViewMonth(initialMonth);
    setSelectedDate(todayIso);
  }

  async function handleAddEvent(event: React.FormEvent) {
    event.preventDefault();
    if (!title.trim() || busy) {
      return;
    }
    setBusy(true);
    try {
      await callAction("create_event", {
        title: title.trim(),
        date: selectedDate,
        time: time.trim(),
      });
      setTitle("");
      setTime("");
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteEvent(ev: CalendarEventItem) {
    if (busy) {
      return;
    }
    setBusy(true);
    try {
      await callAction("delete_event", { id: ev.id, source: ev.source });
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-[13px] font-semibold text-ink-primary truncate">
            {formatMonthLabel(viewYear, viewMonth)}
          </span>
          <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] text-ink-muted shrink-0">
            {parsed.oauth_connected ? "Google" : "Local"}
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={jumpToToday}
            className="h-6 px-2 rounded-[4px] bg-inset border border-border-subtle text-[11px] text-ink-secondary hover:text-ink-primary hover:border-border-strong cursor-pointer"
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => shiftMonth(-1)}
            aria-label="Previous month"
            className="w-6 h-6 rounded-[4px] bg-inset border border-border-subtle text-ink-secondary hover:text-ink-primary hover:border-border-strong flex items-center justify-center cursor-pointer"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => shiftMonth(1)}
            aria-label="Next month"
            className="w-6 h-6 rounded-[4px] bg-inset border border-border-subtle text-ink-secondary hover:text-ink-primary hover:border-border-strong flex items-center justify-center cursor-pointer"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-7 gap-0.5 text-center shrink-0">
        {WEEKDAYS.map((day) => (
          <div key={day} className="text-[10px] font-medium text-ink-muted py-0.5">
            {day}
          </div>
        ))}
        {cells.map((cell) => {
          const isSelected = cell.iso === selectedDate;
          const isToday = cell.iso === todayIso;
          const hasEvents = (eventsByDate.get(cell.iso)?.length ?? 0) > 0;
          return (
            <button
              key={cell.iso}
              type="button"
              onClick={() => setSelectedDate(cell.iso)}
              className={`h-7 rounded-[4px] text-[11px] tabular-nums flex flex-col items-center justify-center relative transition-colors cursor-pointer ${
                isSelected
                  ? "bg-accent text-ink-on-accent font-semibold"
                  : isToday
                    ? "bg-elevated text-ink-primary border border-border-focus"
                    : cell.inMonth
                      ? "text-ink-primary hover:bg-hover"
                      : "text-ink-muted/60 hover:bg-hover"
              }`}
            >
              <span className="leading-none">{cell.day}</span>
              {hasEvents && (
                <span
                  className="w-1 h-1 rounded-full mt-0.5"
                  style={{
                    backgroundColor: isSelected
                      ? "var(--color-text-on-accent)"
                      : "var(--color-accent-primary)",
                  }}
                />
              )}
            </button>
          );
        })}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto border-t border-border-subtle pt-1.5 space-y-1">
        {selectedEvents.length === 0 ? (
          <p className="text-[11px] text-ink-muted tabular-nums">
            No events on {selectedDate}.
          </p>
        ) : (
          selectedEvents.map((ev) => (
            <div
              key={ev.id}
              className="group flex items-center justify-between gap-2 px-1.5 py-1 rounded-[4px] bg-inset border border-border-subtle"
            >
              <div className="min-w-0 flex items-center gap-1.5">
                <span className="text-[11px] font-mono text-ink-muted tabular-nums shrink-0">
                  {ev.all_day ? "All day" : ev.time || "--:--"}
                </span>
                <span className="text-[12px] text-ink-primary truncate">{ev.title}</span>
              </div>
              <button
                type="button"
                onClick={() => void handleDeleteEvent(ev)}
                disabled={busy}
                aria-label={`Delete ${ev.title}`}
                className="w-5 h-5 rounded-[2px] text-ink-muted hover:text-danger flex items-center justify-center opacity-70 group-hover:opacity-100 cursor-pointer shrink-0"
              >
                <Trash2 className="w-3 h-3" />
              </button>
            </div>
          ))
        )}
      </div>

      <form onSubmit={(e) => void handleAddEvent(e)} className="flex items-center gap-1.5 shrink-0">
        <input
          type="text"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder={`Add event on ${selectedDate.slice(5)}...`}
          className="flex-1 min-w-0 h-[28px] px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary placeholder:text-ink-muted"
        />
        <input
          type="time"
          value={time}
          onChange={(e) => setTime(e.target.value)}
          aria-label="Event time"
          className="w-[78px] h-[28px] px-1.5 rounded-[4px] bg-inset border border-border-strong text-[11px] text-ink-secondary tabular-nums"
        />
        <button
          type="submit"
          disabled={busy || !title.trim()}
          className="h-[28px] px-2 rounded-[4px] bg-accent text-ink-on-accent font-semibold hover:bg-accent-hover disabled:opacity-45 text-[12px] inline-flex items-center gap-1 shrink-0 cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Add</span>
        </button>
      </form>
    </div>
  );
}

const module: ExtensionFrontendModule = {
  widgets: {
    "calendar.month": CalendarMonthWidget,
  },
};

export default module;
