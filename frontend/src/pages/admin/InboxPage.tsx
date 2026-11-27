import clsx from "clsx";
import { CheckCheck, Coins, Headset, Inbox, Search, Send, Sparkles } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { MessageView } from "../../components/MessageView";
import { api, type Conversation, type ConversationDetail } from "../../lib/api";
import {
  Avatar,
  Badge,
  ChannelIcon,
  EmptyState,
  Skeleton,
  Spinner,
  Stars,
  StatusBadge,
  humanize,
  navigate,
  timeAgo,
  usePolling,
  useToast,
} from "../../lib/ui";

const TABS = [
  { key: "escalated", label: "Needs human" },
  { key: "open", label: "AI handling" },
  { key: "", label: "All" },
];

export default function InboxPage({ route, onChange }: { route: string; onChange: () => void }) {
  const toast = useToast();
  const selected = new URLSearchParams(route.split("?")[1] ?? "").get("c");
  const [tab, setTab] = useState(selected ? "" : "escalated");
  const [list, setList] = useState<Conversation[] | null>(null);
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [query, setQuery] = useState("");
  const [reply, setReply] = useState("");
  const [sending, setSending] = useState(false);
  const [drafting, setDrafting] = useState(false);

  const draftWithAi = async () => {
    if (!selected) return;
    setDrafting(true);
    try {
      const d = await api.draftReply(selected);
      setReply(d.draft);
      toast("Draft ready — review before sending", "info");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setDrafting(false);
    }
  };

  const loadList = useCallback(() => {
    api.conversations(tab || undefined).then(setList).catch(() => setList([]));
  }, [tab]);
  const loadDetail = useCallback(() => {
    if (selected) api.conversation(selected).then(setDetail).catch(() => setDetail(null));
  }, [selected]);

  useEffect(() => {
    setList(null);
    loadList();
  }, [loadList]);
  useEffect(() => {
    setDetail(null);
    loadDetail();
  }, [loadDetail]);
  usePolling(loadList, 6000);
  usePolling(loadDetail, 4000, !!selected);

  const filtered = useMemo(
    () =>
      (list ?? []).filter((c) =>
        `${c.title} ${c.customer_email} ${c.last_message}`.toLowerCase().includes(query.toLowerCase()),
      ),
    [list, query],
  );

  const send = async () => {
    if (!selected || !reply.trim()) return;
    setSending(true);
    try {
      await api.agentReply(selected, reply.trim());
      setReply("");
      loadDetail();
      loadList();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setSending(false);
    }
  };

  const resolve = async () => {
    if (!selected) return;
    try {
      await api.resolve(selected);
      toast("Conversation handed back to the AI assistant");
      loadDetail();
      loadList();
      onChange();
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  return (
    <div className="flex h-full min-h-[600px]">
      {/* List */}
      <div className="flex w-full max-w-sm shrink-0 flex-col border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="space-y-3 p-4">
          <h1 className="text-lg font-semibold">Inbox</h1>
          <div className="flex rounded-lg bg-slate-100 p-0.5 dark:bg-slate-800">
            {TABS.map((t) => (
              <button
                key={t.key}
                onClick={() => setTab(t.key)}
                className={clsx(
                  "flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition",
                  tab === t.key ? "bg-white text-slate-900 shadow-sm dark:bg-slate-950 dark:text-white" : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input pl-8" placeholder="Search customer or message" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
        </div>
        <div className="scrollbar-thin flex-1 overflow-y-auto border-t border-slate-100 dark:border-slate-800">
          {list === null && Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="m-3 h-14" />)}
          {list?.length === 0 && <EmptyState icon={<Inbox className="h-5 w-5" />} title="All caught up" hint="No conversations in this view." />}
          {filtered.map((c) => (
            <button
              key={c.id}
              onClick={() => navigate(`/admin/inbox?c=${c.id}`)}
              className={clsx(
                "flex w-full gap-3 border-b border-slate-100 px-4 py-3 text-left transition dark:border-slate-800",
                c.id === selected ? "bg-brand-50 dark:bg-brand-950/50" : "hover:bg-slate-50 dark:hover:bg-slate-800/40",
              )}
            >
              <Avatar name={c.customer_email ?? "?"} tone="slate" />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <ChannelIcon channel={c.channel} />
                    <span className="truncate text-sm font-medium">{c.customer_email}</span>
                  </span>
                  <span className="shrink-0 text-[11px] text-slate-400">{timeAgo(c.updated_at ?? c.created_at)}</span>
                </div>
                <p className="truncate text-xs text-slate-500 dark:text-slate-400">{c.last_message || c.title}</p>
                {c.status === "escalated" && (
                  <div className="mt-1.5">
                    <Badge tone="red" dot>
                      {humanize(c.escalation_reason)}
                    </Badge>
                  </div>
                )}
                {c.csat_score != null && (
                  <div className="mt-1.5">
                    <Stars value={c.csat_score} />
                  </div>
                )}
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Detail */}
      <div className="flex min-w-0 flex-1 flex-col bg-slate-50 dark:bg-slate-950">
        {!selected ? (
          <div className="m-auto">
            <EmptyState icon={<Headset className="h-5 w-5" />} title="Select a conversation" hint="Escalated chats wait here for a human. Reply directly and the customer sees it live." />
          </div>
        ) : !detail ? (
          <div className="space-y-4 p-6">
            <Skeleton className="h-10 w-1/2" />
            <Skeleton className="h-32" />
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-5 py-3 dark:border-slate-800 dark:bg-slate-900">
              <Avatar name={detail.customer_email ?? "?"} tone="slate" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{detail.customer_email}</p>
                <p className="flex items-center gap-1.5 truncate text-xs text-slate-500">
                  <ChannelIcon channel={detail.channel} withLabel /> · {detail.title}
                </p>
              </div>
              <StatusBadge status={detail.status} />
              {detail.escalation_reason && detail.status === "escalated" && <Badge tone="red">{humanize(detail.escalation_reason)}</Badge>}
              <span className="flex items-center gap-1 text-xs text-slate-500" title="Tokens and LLM cost for this conversation">
                <Coins className="h-3.5 w-3.5" />
                {(detail.total_input_tokens + detail.total_output_tokens).toLocaleString()} tok · ${Number(detail.total_cost_usd).toFixed(4)}
              </span>
              {detail.status === "escalated" && (
                <button className="btn-secondary !py-1.5 text-xs" onClick={resolve}>
                  <CheckCheck className="h-4 w-4" /> Resolve & return to AI
                </button>
              )}
            </div>
            {detail.csat_score != null && (
              <div className="flex items-center gap-3 border-b border-amber-200 bg-amber-50 px-5 py-2.5 text-sm dark:border-amber-900 dark:bg-amber-950/30">
                <Stars value={detail.csat_score} size="md" />
                <span className="font-medium">{detail.csat_score}/5</span>
                {detail.csat_comment && <span className="truncate text-slate-600 dark:text-slate-300">“{detail.csat_comment}”</span>}
              </div>
            )}
            <div className="scrollbar-thin flex-1 overflow-y-auto">
              <div className="mx-auto flex max-w-3xl flex-col gap-6 p-6">
                {detail.messages.map((m) => (
                  <MessageView key={m.id} message={m} userLabel={detail.customer_email ?? "Customer"} showDiagnostics />
                ))}
              </div>
            </div>
            <div className="border-t border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="mx-auto max-w-3xl">
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs text-slate-500">Reply as a human agent</span>
                  <button className="btn-secondary !py-1 text-xs" onClick={draftWithAi} disabled={drafting}>
                    {drafting ? <Spinner className="h-3.5 w-3.5" /> : <Sparkles className="h-3.5 w-3.5 text-brand-500" />}
                    Draft with AI
                  </button>
                </div>
                <div className="flex items-end gap-2 rounded-xl border border-emerald-200 bg-white p-2 focus-within:ring-4 focus-within:ring-emerald-500/10 dark:border-emerald-900 dark:bg-slate-950">
                  <textarea
                    rows={reply.length > 160 ? 5 : 2}
                    className="flex-1 resize-none bg-transparent px-2 py-1 text-sm outline-none placeholder:text-slate-400"
                    placeholder="Reply to the customer as a support agent…"
                    value={reply}
                    onChange={(e) => setReply(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
                    }}
                  />
                  <button className="btn !bg-emerald-600 !text-white hover:!bg-emerald-700" disabled={!reply.trim() || sending} onClick={send}>
                    {sending ? <Spinner /> : <Send className="h-4 w-4" />} Reply
                  </button>
                </div>
                <p className="mt-1.5 text-[11px] text-slate-400">Ctrl+Enter to send · the customer sees agent replies in real time</p>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
