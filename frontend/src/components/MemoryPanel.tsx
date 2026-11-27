import { Brain, History, ShieldCheck, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, type Memory } from "../lib/api";
import { EmptyState, Skeleton, timeAgo, useToast } from "../lib/ui";

export function MemoryPanel({ refreshKey }: { refreshKey: number }) {
  const toast = useToast();
  const [items, setItems] = useState<Memory[] | null>(null);

  const load = useCallback(() => {
    api.memory().then(setItems).catch(() => setItems([]));
  }, []);
  useEffect(load, [load, refreshKey]);

  const remove = async (m: Memory) => {
    setItems((all) => all?.filter((x) => x.id !== m.id) ?? null);
    try {
      await api.deleteMemory(m.id);
    } catch (e) {
      toast((e as Error).message, "error");
      load();
    }
  };

  const clearAll = async () => {
    if (!confirm("Forget everything SupportDesk remembers about you?")) return;
    try {
      await api.clearMemory();
      setItems([]);
      toast("Memory cleared");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const facts = items?.filter((m) => m.kind === "fact") ?? [];
  const convs = items?.filter((m) => m.kind === "conversation") ?? [];

  return (
    <div className="flex h-full flex-col">
      <div className="mx-3 mb-3 flex gap-2 rounded-lg bg-slate-50 p-2.5 text-xs text-slate-600 dark:bg-slate-800/60 dark:text-slate-300">
        <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-500" />
        SupportDesk remembers these to personalise answers. You're in control.
      </div>
      <div className="scrollbar-thin flex-1 space-y-4 overflow-y-auto px-3 pb-4">
        {items === null && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14" />)}
        {items?.length === 0 && (
          <EmptyState icon={<Brain className="h-5 w-5" />} title="Nothing remembered yet" hint="Tell the assistant your preferences (e.g. “I prefer email updates”) and it will remember." />
        )}
        {facts.length > 0 && (
          <section>
            <p className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Facts about you</p>
            <div className="space-y-1.5">
              {facts.map((m) => (
                <MemoryRow key={m.id} m={m} icon={<Brain className="h-4 w-4 text-brand-500" />} onDelete={() => remove(m)} />
              ))}
            </div>
          </section>
        )}
        {convs.length > 0 && (
          <section>
            <p className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Past conversations</p>
            <div className="space-y-1.5">
              {convs.map((m) => (
                <MemoryRow key={m.id} m={m} icon={<History className="h-4 w-4 text-slate-400" />} onDelete={() => remove(m)} />
              ))}
            </div>
          </section>
        )}
      </div>
      {!!items?.length && (
        <div className="border-t border-slate-200 p-3 dark:border-slate-800">
          <button className="btn-ghost w-full text-xs text-rose-600 dark:text-rose-400" onClick={clearAll}>
            <Trash2 className="h-4 w-4" /> Clear all memory
          </button>
        </div>
      )}
    </div>
  );
}

function MemoryRow({ m, icon, onDelete }: { m: Memory; icon: React.ReactNode; onDelete: () => void }) {
  return (
    <div className="group flex gap-2.5 rounded-lg border border-slate-200 p-2.5 dark:border-slate-800">
      <div className="mt-0.5">{icon}</div>
      <div className="min-w-0 flex-1">
        <p className="text-sm leading-snug">{m.content}</p>
        <p className="mt-0.5 text-[11px] text-slate-400">{timeAgo(m.created_at)}</p>
      </div>
      <button
        className="h-fit rounded p-1 text-slate-400 opacity-0 transition hover:bg-rose-50 hover:text-rose-600 group-hover:opacity-100 dark:hover:bg-rose-950"
        onClick={onDelete}
        title="Forget this"
        aria-label="Forget this"
      >
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
