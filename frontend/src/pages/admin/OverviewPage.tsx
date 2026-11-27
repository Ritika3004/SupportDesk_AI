import clsx from "clsx";
import { Bot, CircleDollarSign, Gauge, Headset, MessagesSquare, RefreshCw, Smile, Star, Timer } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Conversation, type Stats } from "../../lib/api";
import { ChannelIcon, STAR_LABELS, Skeleton, Stars, StatusBadge, channelMeta, humanize, timeAgo, usePolling } from "../../lib/ui";
import { PageHeader } from "./AdminLayout";

// Reference data-viz palette (categorical slots 1-2), light & dark steps.
const SERIES = {
  light: { answered: "#257de0", failed: "#f47230", grid: "#e2e8f0", axis: "#64748b", surface: "#ffffff" },
  dark: { answered: "#338ced", failed: "#e76624", grid: "#1e293b", axis: "#94a3b8", surface: "#0f172a" },
};

function useIsDark() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    const obs = new MutationObserver(() => setDark(document.documentElement.classList.contains("dark")));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => obs.disconnect();
  }, []);
  return dark;
}

function Kpi({ icon: Icon, label, value, sub, tone = "brand" }: { icon: typeof Bot; label: string; value: string; sub?: string; tone?: "brand" | "emerald" | "rose" | "amber" }) {
  const tones = {
    brand: "bg-brand-50 text-brand-600 dark:bg-brand-950 dark:text-brand-300",
    emerald: "bg-emerald-50 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-300",
    rose: "bg-rose-50 text-rose-600 dark:bg-rose-950 dark:text-rose-300",
    amber: "bg-amber-50 text-amber-600 dark:bg-amber-950 dark:text-amber-300",
  };
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <p className="text-xs font-medium text-slate-500 dark:text-slate-400">{label}</p>
        <div className={clsx("rounded-lg p-1.5", tones[tone])}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{sub}</p>}
    </div>
  );
}

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg dark:border-slate-700 dark:bg-slate-900">
      <p className="mb-1 font-medium">{label}</p>
      {payload.map((p) => (
        <p key={p.name} className="flex items-center gap-2 text-slate-600 dark:text-slate-300">
          <span className="h-2 w-2 rounded-sm" style={{ background: p.color }} />
          {p.name}: <span className="font-semibold tabular-nums text-slate-900 dark:text-white">{p.value}</span>
        </p>
      ))}
    </div>
  );
}

export default function OverviewPage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [recent, setRecent] = useState<Conversation[] | null>(null);
  const [showTable, setShowTable] = useState(false);
  const dark = useIsDark();
  const c = dark ? SERIES.dark : SERIES.light;

  const load = useCallback(() => {
    api.stats().then(setStats).catch(() => {});
    api.conversations().then((r) => setRecent(r.slice(0, 6))).catch(() => {});
  }, []);
  useEffect(load, [load]);
  usePolling(load, 10000);

  if (!stats)
    return (
      <div className="p-6">
        <Skeleton className="mb-6 h-8 w-48" />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      </div>
    );

  const csatTotal = stats.feedback.up + stats.feedback.down;
  const daily = stats.daily.map((d) => ({
    day: new Date(d.day).toLocaleDateString(undefined, { month: "short", day: "numeric" }),
    Answered: d.answers - d.failed,
    "Not answered": d.failed,
  }));
  const reasons = Object.entries(stats.escalation_reasons).sort((a, b) => b[1] - a[1]);
  const maxReason = Math.max(1, ...reasons.map((r) => r[1]));
  const docsTotal = Object.values(stats.documents).reduce((a, b) => a + b, 0);

  return (
    <div className="p-6">
      <PageHeader
        title="Overview"
        subtitle="Live performance of your AI support agent"
        actions={
          <button className="btn-secondary" onClick={load}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        }
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi icon={MessagesSquare} label="Conversations" value={stats.conversations.toLocaleString()} sub={`${stats.answers} AI answers`} />
        <Kpi
          icon={Bot}
          label="AI resolution rate"
          value={stats.answer_rate == null ? "—" : `${Math.round(stats.answer_rate * 100)}%`}
          sub={`${stats.unanswered} answers not found in docs`}
          tone="emerald"
        />
        <Kpi
          icon={Headset}
          label="Escalated to humans"
          value={stats.escalated_conversations.toLocaleString()}
          sub={stats.conversations ? `${Math.round((stats.escalated_conversations / stats.conversations) * 100)}% of conversations` : undefined}
          tone="rose"
        />
        <Kpi
          icon={Smile}
          label="Customer satisfaction"
          value={csatTotal ? `${Math.round((stats.feedback.up / csatTotal) * 100)}%` : "—"}
          sub={`${stats.feedback.up} 👍 · ${stats.feedback.down} 👎`}
          tone="amber"
        />
        <Kpi icon={CircleDollarSign} label="LLM spend" value={`$${Number(stats.cost_usd).toFixed(4)}`} sub={`${(stats.tokens.input + stats.tokens.output).toLocaleString()} tokens`} />
        <Kpi icon={Timer} label="Avg response time" value={stats.avg_latency_ms ? `${(stats.avg_latency_ms / 1000).toFixed(2)}s` : "—"} sub="end-to-end per answer" />
        <Kpi icon={Gauge} label="Avg retrieval score" value={stats.avg_retrieval_score?.toFixed(2) ?? "—"} sub="cosine similarity of top source" />
        <Kpi icon={MessagesSquare} label="Knowledge base" value={`${stats.documents.ready ?? 0}/${docsTotal}`} sub="documents ready" tone="emerald" />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="card flex flex-wrap items-center gap-6 p-5">
          <div>
            <p className="text-xs font-medium text-slate-500 dark:text-slate-400">CSAT (end-of-chat survey)</p>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-3xl font-semibold tabular-nums tracking-tight">{stats.csat?.average != null ? stats.csat.average.toFixed(1) : "—"}</span>
              <span className="text-sm text-slate-500">/ 5</span>
            </div>
            <div className="mt-1 flex items-center gap-2">
              <Stars value={stats.csat?.average ?? 0} size="md" />
              <span className="text-xs text-slate-500">
                {stats.csat?.count ?? 0} rating{stats.csat?.count === 1 ? "" : "s"}
              </span>
            </div>
          </div>
          <div className="min-w-[180px] flex-1 space-y-1">
            {[5, 4, 3, 2, 1].map((n) => {
              const count = stats.csat?.distribution?.[String(n)] ?? 0;
              const total = stats.csat?.count || 1;
              return (
                <div key={n} className="flex items-center gap-2 text-xs" title={`${STAR_LABELS[n - 1]}: ${count}`}>
                  <span className="w-3 tabular-nums text-slate-500">{n}</span>
                  <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                  <div className="h-1.5 flex-1 rounded-full bg-slate-100 dark:bg-slate-800">
                    <div className="h-1.5 rounded-full bg-amber-400" style={{ width: `${(count / total) * 100}%` }} />
                  </div>
                  <span className="w-6 text-right tabular-nums text-slate-500">{count}</span>
                </div>
              );
            })}
          </div>
        </div>
        <div className="card p-5">
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">Conversations by channel</p>
          <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(["web", "widget", "email", "whatsapp"] as const).map((ch) => {
              const m = channelMeta(ch);
              return (
                <div key={ch} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <m.icon className={`h-4 w-4 ${m.tone}`} />
                  <p className="mt-2 text-xl font-semibold tabular-nums">{stats.channels?.[ch] ?? 0}</p>
                  <p className="text-xs text-slate-500">{m.label}</p>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <div className="card p-5 xl:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Daily AI answers</h2>
              <p className="text-xs text-slate-500">Answered from docs vs. "I don't know"</p>
            </div>
            <button className="btn-ghost !py-1 text-xs" onClick={() => setShowTable((s) => !s)}>
              {showTable ? "Show chart" : "Show table"}
            </button>
          </div>
          {daily.length === 0 ? (
            <p className="py-16 text-center text-sm text-slate-500">No answers yet — try the customer chat.</p>
          ) : showTable ? (
            <table className="w-full">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800">
                  <th className="th">Day</th>
                  <th className="th text-right">Answered</th>
                  <th className="th text-right">Not answered</th>
                </tr>
              </thead>
              <tbody>
                {daily.map((d) => (
                  <tr key={d.day} className="border-b border-slate-100 dark:border-slate-800/60">
                    <td className="td">{d.day}</td>
                    <td className="td text-right tabular-nums">{d.Answered}</td>
                    <td className="td text-right tabular-nums">{d["Not answered"]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={daily} barCategoryGap="30%" margin={{ left: -16, right: 8, top: 8 }}>
                  <CartesianGrid vertical={false} stroke={c.grid} />
                  <XAxis dataKey="day" tickLine={false} axisLine={false} tick={{ fontSize: 12, fill: c.axis }} />
                  <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 12, fill: c.axis }} />
                  <Tooltip content={<ChartTooltip />} cursor={{ fill: dark ? "#1e293b80" : "#f1f5f9" }} />
                  <Legend iconType="square" iconSize={10} wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Answered" stackId="a" fill={c.answered} stroke={c.surface} strokeWidth={2} maxBarSize={40} />
                  <Bar dataKey="Not answered" stackId="a" fill={c.failed} stroke={c.surface} strokeWidth={2} radius={[4, 4, 0, 0]} maxBarSize={40} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold">Why conversations escalate</h2>
          <p className="text-xs text-slate-500">Hand-offs to a human, by trigger</p>
          <div className="mt-5 space-y-3.5">
            {reasons.length === 0 && <p className="py-10 text-center text-sm text-slate-500">No escalations yet</p>}
            {reasons.map(([reason, n]) => (
              <div key={reason} className="group" title={`${humanize(reason)}: ${n}`}>
                <div className="mb-1 flex justify-between text-xs">
                  <span className="text-slate-600 dark:text-slate-300">{humanize(reason)}</span>
                  <span className="font-semibold tabular-nums">{n}</span>
                </div>
                <div className="h-2 rounded-full bg-slate-100 dark:bg-slate-800">
                  <div className="h-2 rounded-full transition-all group-hover:opacity-80" style={{ width: `${(n / maxReason) * 100}%`, background: c.answered }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="card mt-6">
        <div className="flex items-center justify-between px-5 py-4">
          <h2 className="text-sm font-semibold">Recent conversations</h2>
          <a href="#/admin/inbox" className="text-xs font-medium text-brand-600 hover:underline dark:text-brand-400">
            Open inbox →
          </a>
        </div>
        <div className="divide-y divide-slate-100 dark:divide-slate-800">
          {recent?.length === 0 && <p className="px-5 pb-6 text-sm text-slate-500">No conversations yet.</p>}
          {recent?.map((r) => (
            <a key={r.id} href={`#/admin/inbox?c=${r.id}`} className="flex items-center gap-4 px-5 py-3 hover:bg-slate-50 dark:hover:bg-slate-800/40">
              <ChannelIcon channel={r.channel} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{r.title || "Untitled"}</p>
                <p className="truncate text-xs text-slate-500">
                  {r.customer_email} · {r.last_message}
                </p>
              </div>
              <StatusBadge status={r.status} />
              <span className="w-16 text-right text-xs text-slate-400">{timeAgo(r.updated_at ?? r.created_at)}</span>
            </a>
          ))}
        </div>
      </div>
    </div>
  );
}
