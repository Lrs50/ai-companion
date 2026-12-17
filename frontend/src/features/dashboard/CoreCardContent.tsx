import { type FormEvent, useEffect, useRef, useState } from "react";
import { Check, Plus, Trash2 } from "lucide-react";
import type {
  CardConfig,
  CardTrigger,
  ChecklistItem,
  DashboardCard,
  UserMemory,
} from "../../api";
import { WidgetShell } from "../../sdk";
import { CardTriggersPopover } from "./CardTriggersPopover";

interface CoreCardProps {
  card: DashboardCard;
  customizeMode: boolean;
  onUpdateConfig: (cardId: string, config: CardConfig) => Promise<void>;
  onDeleteCard: (cardId: string) => Promise<void>;
  memories: UserMemory[];
  onSaveMemory: (category: string, contentMd: string) => Promise<void>;
  triggers: CardTrigger[];
  onTriggersChanged: () => Promise<void>;
}

function NoteCard({
  card,
  customizeMode,
  onUpdateConfig,
  onDeleteCard,
  triggers,
  onTriggersChanged,
}: Pick<
  CoreCardProps,
  "card" | "customizeMode" | "onUpdateConfig" | "onDeleteCard" | "triggers" | "onTriggersChanged"
>) {
  const [content, setContent] = useState(card.config.content ?? "");
  const [saveLabel, setSaveLabel] = useState("Saved");
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    setContent(card.config.content ?? "");
  }, [card.config.content]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  function handleChange(next: string) {
    setContent(next);
    setSaveLabel("Saving...");
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      void onUpdateConfig(card.id, { ...card.config, content: next })
        .then(() => setSaveLabel("Saved"))
        .catch(() => setSaveLabel("Error"));
    }, 450);
  }

  const title = card.config.title ?? "Quick Note";

  return (
    <WidgetShell
      title={title}
      iconSrc="/assets/icons/note.png"
      metaText={saveLabel}
      customizeMode={customizeMode}
      onRename={(nextTitle) => void onUpdateConfig(card.id, { ...card.config, title: nextTitle })}
      onRemove={() => void onDeleteCard(card.id)}
      headerActions={
        <CardTriggersPopover
          cardId={card.id}
          cardTitle={title}
          isChecklist={false}
          checklistItems={[]}
          triggers={triggers}
          onTriggersChanged={onTriggersChanged}
        />
      }
    >
      <textarea
        value={content}
        onChange={(e) => handleChange(e.target.value)}
        placeholder="Write something..."
        aria-label={card.config.title ?? "Quick Note"}
        className="flex-1 w-full resize-none rounded-[4px] bg-inset border border-border-subtle p-2.5 text-[13px] leading-[1.45] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
      />
    </WidgetShell>
  );
}

function ChecklistCard({
  card,
  customizeMode,
  onUpdateConfig,
  onDeleteCard,
  triggers,
  onTriggersChanged,
}: Pick<
  CoreCardProps,
  "card" | "customizeMode" | "onUpdateConfig" | "onDeleteCard" | "triggers" | "onTriggersChanged"
>) {
  const [items, setItems] = useState<ChecklistItem[]>(card.config.items ?? []);
  const [draft, setDraft] = useState("");

  useEffect(() => {
    setItems(card.config.items ?? []);
  }, [card.config.items]);

  async function persist(nextItems: ChecklistItem[]) {
    setItems(nextItems);
    await onUpdateConfig(card.id, { ...card.config, items: nextItems });
  }

  function handleAdd(event: FormEvent) {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) {
      return;
    }
    const nextItems: ChecklistItem[] = [
      ...items,
      { id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, text: trimmed, done: false },
    ];
    setDraft("");
    void persist(nextItems);
  }

  function toggleItem(id: string) {
    const nextItems = items.map((item) =>
      item.id === id ? { ...item, done: !item.done } : item,
    );
    void persist(nextItems);
  }

  function removeItem(id: string) {
    const nextItems = items.filter((item) => item.id !== id);
    void persist(nextItems);
  }

  const doneCount = items.filter((item) => item.done).length;
  const title = card.config.title ?? "Today's Tasks";

  return (
    <WidgetShell
      title={title}
      iconSrc="/assets/icons/checklist.png"
      metaText={`${doneCount}/${items.length}`}
      customizeMode={customizeMode}
      onRename={(nextTitle) => void onUpdateConfig(card.id, { ...card.config, title: nextTitle })}
      onRemove={() => void onDeleteCard(card.id)}
      headerActions={
        <CardTriggersPopover
          cardId={card.id}
          cardTitle={title}
          isChecklist={true}
          checklistItems={items}
          triggers={triggers}
          onTriggersChanged={onTriggersChanged}
        />
      }
    >
      <div className="flex-1 flex flex-col gap-2 min-h-0">
        <div className="flex-1 overflow-y-auto space-y-1.5 pr-0.5">
          {items.length === 0 ? (
            <p className="text-[12px] text-ink-muted py-2">
              No tasks yet. Add your first item below.
            </p>
          ) : (
            items.map((item) => (
              <div
                key={item.id}
                className="group flex items-center gap-2 rounded-[4px] px-1.5 py-1 hover:bg-hover transition-colors"
              >
                <button
                  type="button"
                  role="checkbox"
                  aria-checked={item.done}
                  onClick={() => toggleItem(item.id)}
                  className={`w-4 h-4 rounded-[2px] border flex items-center justify-center shrink-0 transition-colors cursor-pointer ${
                    item.done
                      ? "border-positive text-ink-on-accent bg-positive"
                      : "border-border-strong bg-inset hover:border-border-focus"
                  }`}
                >
                  {item.done && <Check className="w-3 h-3 stroke-[3]" />}
                </button>
                <span
                  className={`flex-1 text-[13px] break-words ${
                    item.done ? "line-through text-ink-muted" : "text-ink-primary"
                  }`}
                >
                  {item.text}
                </span>
                <button
                  type="button"
                  onClick={() => removeItem(item.id)}
                  aria-label={`Remove ${item.text}`}
                  className="opacity-0 group-hover:opacity-100 focus:opacity-100 w-6 h-6 rounded-[4px] text-ink-muted hover:text-danger flex items-center justify-center transition-opacity cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            ))
          )}
        </div>

        <form onSubmit={handleAdd} className="flex items-center gap-1.5 shrink-0">
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Add a task..."
            aria-label="Add checklist task"
            className="flex-1 h-[30px] px-2.5 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
          />
          <button
            type="submit"
            aria-label="Add task"
            className="h-[30px] w-[30px] rounded-[4px] bg-surface border border-border-strong text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center cursor-pointer shrink-0"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
        </form>
      </div>
    </WidgetShell>
  );
}

function MemoryCard({
  card,
  customizeMode,
  onUpdateConfig,
  onDeleteCard,
  memories,
  onSaveMemory,
}: Pick<
  CoreCardProps,
  "card" | "customizeMode" | "onUpdateConfig" | "onDeleteCard" | "memories" | "onSaveMemory"
>) {
  const category = card.config.category ?? "profile";
  const matching = memories.find((m) => m.category === category);
  const [contentMd, setContentMd] = useState(matching?.content_md ?? "");
  const [saveLabel, setSaveLabel] = useState("Synced");
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    setContentMd(matching?.content_md ?? "");
  }, [matching?.content_md]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  function handleChange(next: string) {
    setContentMd(next);
    setSaveLabel("Saving...");
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      void onSaveMemory(category, next)
        .then(() => setSaveLabel("Synced"))
        .catch(() => setSaveLabel("Error"));
    }, 500);
  }

  return (
    <WidgetShell
      title={card.config.title ?? "Companion Memory"}
      iconSrc="/assets/icons/memory.png"
      metaText={`${category} · ${saveLabel}`}
      customizeMode={customizeMode}
      onRename={(nextTitle) => void onUpdateConfig(card.id, { ...card.config, title: nextTitle })}
      onRemove={() => void onDeleteCard(card.id)}
    >
      <textarea
        value={contentMd}
        onChange={(e) => handleChange(e.target.value)}
        placeholder="Notes to remember about you..."
        aria-label={`Companion memory (${category})`}
        className="flex-1 w-full resize-none rounded-[4px] bg-inset border border-border-subtle p-2.5 font-mono text-[12px] leading-[1.45] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
      />
    </WidgetShell>
  );
}

export function CoreCard(props: CoreCardProps) {
  if (props.card.widget_id === "core.note") {
    return <NoteCard {...props} />;
  }
  if (props.card.widget_id === "core.checklist") {
    return <ChecklistCard {...props} />;
  }
  return <MemoryCard {...props} />;
}
