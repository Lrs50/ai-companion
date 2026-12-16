import { useMemo, useState } from "react";
import { Check, Plus, Trash2 } from "lucide-react";
import type { CustomWidgetProps, ExtensionFrontendModule } from "@sdk";

interface TaskListOption {
  id: string;
  title: string;
}

interface TaskItem {
  id: string;
  google_id: string;
  list_id: string;
  list_title: string;
  title: string;
  notes: string;
  due_date: string;
  completed: boolean;
  source: string;
}

interface TasksPayload {
  today?: string;
  oauth_connected?: boolean;
  lists?: TaskListOption[];
  tasks?: TaskItem[];
}

function GoogleTasksWidget({
  data,
  callAction,
  refresh,
}: CustomWidgetProps<Record<string, unknown>>) {
  const parsed = data as unknown as TasksPayload;
  const lists = useMemo(
    () =>
      Array.isArray(parsed.lists) && parsed.lists.length > 0
        ? parsed.lists
        : [{ id: "@default", title: "My Tasks" }],
    [parsed.lists],
  );
  const allTasks = useMemo(
    () => (Array.isArray(parsed.tasks) ? parsed.tasks : []),
    [parsed.tasks],
  );

  const [selectedListId, setSelectedListId] = useState<string>(lists[0]?.id ?? "@default");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);

  const activeListId = lists.some((l) => l.id === selectedListId)
    ? selectedListId
    : (lists[0]?.id ?? "@default");

  const visibleTasks = useMemo(
    () =>
      allTasks.filter((t) => lists.length === 1 || t.list_id === activeListId),
    [activeListId, allTasks, lists.length],
  );

  const openCount = visibleTasks.filter((t) => !t.completed).length;

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    if (!title.trim() || busy) {
      return;
    }
    setBusy(true);
    try {
      await callAction("create_task", {
        title: title.trim(),
        list_id: activeListId,
      });
      setTitle("");
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function handleToggle(task: TaskItem) {
    if (busy) {
      return;
    }
    setBusy(true);
    try {
      await callAction("toggle_task", {
        id: task.id,
        completed: !task.completed,
      });
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(task: TaskItem) {
    if (busy) {
      return;
    }
    setBusy(true);
    try {
      await callAction("delete_task", {
        id: task.id,
        list_id: task.list_id,
        google_id: task.google_id,
        source: task.source,
      });
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 shrink-0">
        {lists.length > 1 ? (
          <select
            aria-label="Task list"
            value={activeListId}
            onChange={(e) => setSelectedListId(e.target.value)}
            className="h-6 px-1.5 rounded-[4px] bg-inset border border-border-subtle text-[12px] text-ink-primary cursor-pointer max-w-[160px]"
          >
            {lists.map((tl) => (
              <option key={tl.id} value={tl.id}>
                {tl.title}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-[12px] font-medium text-ink-secondary truncate">
            {lists[0]?.title ?? "My Tasks"}
          </span>
        )}

        <div className="flex items-center gap-1.5 shrink-0">
          <span className="text-[11px] text-ink-muted tabular-nums">{openCount} open</span>
          <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] text-ink-muted">
            {parsed.oauth_connected ? "Google" : "Local"}
          </span>
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto space-y-1 pr-0.5">
        {visibleTasks.length === 0 ? (
          <p className="text-[12px] text-ink-muted py-2 text-center">
            No tasks yet. Add one below or connect Google Tasks.
          </p>
        ) : (
          visibleTasks.map((task) => {
            const isOverdue =
              !task.completed &&
              Boolean(task.due_date) &&
              Boolean(parsed.today) &&
              task.due_date <= (parsed.today ?? "");
            return (
              <div
                key={task.id}
                className="group flex items-center justify-between gap-2 px-2 py-1.5 rounded-[4px] bg-inset border border-border-subtle"
              >
                <button
                  type="button"
                  onClick={() => void handleToggle(task)}
                  disabled={busy}
                  aria-label={task.completed ? `Uncheck ${task.title}` : `Complete ${task.title}`}
                  className="flex items-center gap-2 min-w-0 flex-1 text-left cursor-pointer"
                >
                  <span
                    className={`w-4 h-4 rounded-[3px] border flex items-center justify-center shrink-0 transition-colors ${
                      task.completed
                        ? "bg-positive border-positive text-ink-on-accent"
                        : "border-border-strong bg-surface"
                    }`}
                  >
                    {task.completed && <Check className="w-3 h-3" />}
                  </span>
                  <span
                    className={`text-[12px] truncate ${
                      task.completed ? "line-through text-ink-muted" : "text-ink-primary"
                    }`}
                  >
                    {task.title}
                  </span>
                </button>

                <div className="flex items-center gap-1.5 shrink-0">
                  {task.due_date && (
                    <span
                      className="px-1.5 py-0.5 rounded-[2px] text-[10px] font-mono tabular-nums"
                      style={
                        isOverdue
                          ? {
                              color: "var(--color-status-warm)",
                              backgroundColor: "var(--color-status-warm-muted)",
                            }
                          : {
                              color: "var(--color-text-muted)",
                              backgroundColor: "var(--color-bg-surface)",
                            }
                      }
                    >
                      {task.due_date.slice(5)}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleDelete(task)}
                    disabled={busy}
                    aria-label={`Delete ${task.title}`}
                    className="w-5 h-5 rounded-[2px] text-ink-muted hover:text-danger flex items-center justify-center opacity-70 group-hover:opacity-100 cursor-pointer"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <form onSubmit={(e) => void handleCreate(e)} className="flex items-center gap-1.5 shrink-0">
        <input
          type="text"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Add a task..."
          className="flex-1 min-w-0 h-[28px] px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary placeholder:text-ink-muted"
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
    "google_tasks.list": GoogleTasksWidget,
  },
};

export default module;
