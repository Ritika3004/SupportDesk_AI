import { Languages, PieChart, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type TopicsReport } from "../../lib/api";
import { CATEGORICAL, CHART_CHROME, useIsDark } from "../../lib/chart";
import { EmptyState, Skeleton, Stars } from "../../lib/ui";
import { PageHeader } from "./AdminLayout";

const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

function LineTooltip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg dark:border-slate-700 dark:bg-slate-900">
      <p className="mb-1 font-medium">{label}</p>
      {[...payload]
        .sort((a, b) => b.value - a.value)
        .map((p) => (
          <p key={p.name} className="flex items-center gap-2 text-slate-600 dark:text-slate-300">
            <span className="h-0.5 w-3 rounded" style={{ background: p.color }} />
            {p.name}: <span className="font-semibold tabular-nums text-slate-900 dark:text-white">{p.value}</span>
          </p>
        ))}
    </div>
  );
}

export default function InsightsPage() {
  const [data, setData] = useState<TopicsReport | null>(null);
  const [error, setError] = useState(false);
  const [showTable, setShowTable] = useState(false);
  const dark = useIsDark();
  const palette = dark ? CATEGORICAL.dark : CATEGORICAL.light;
  const chrome = dark ? CHART_CHROME.dark : CHART_CHROME.light;

  const load = useCallback(() => {
    api
      .topics()
      .then((d) => {
        setData(d);
        setError(false);
      })
      .catch(() => setError(true));
  }, []);
  useEffect(load, [load]);

  if (error && !data)
    return (
      <div className="p-6">
        <PageHeader title="Insights" />
        <div className="card">
          <EmptyState icon={<PieChart className="h-5 w-5" />} title="Insights unavailable" hint="The topic analytics endpoint didn't respond." />
        </div>
      </div>
    );
  if (!data)
    return (
      <div className="space-y-4 p-6">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    );

  const topics = [...data.topics].sort((a, b) => b.count - a.count);
  const max = Math.max(1, ...topics.map((t) => t.count));
  const top5 = topics.filter((t) => t.count > 0).slice(0, 5);
  const daily: Record<string, string | number>[] = data.daily.map((d) => ({
    ...d,
    label: new Date(`${d.day}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" }),
  }));
  const langTotal = data.languages.reduce((a, l) => a + l.count, 0) || 1;
  const barColor = palette[0];

  return (
    <div className="p-6">
      <PageHeader
        title="Insights"
        subtitle="What customers ask about, and how well each topic is handled"
        actions={
          <button className="btn-secondary" onClick={load}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        }
      />

      <div className="grid gap-6 xl:grid-cols-5">
        <div className="card p-5 xl:col-span-2">
          <h2 className="text-sm font-semibold">Questions by topic</h2>
          <p className="text-xs text-slate-500">Customer messages, classified automatically</p>
          <div className="mt-5 space-y-3.5">
            {topics.length === 0 && <p className="py-10 text-center text-sm text-slate-500">No data yet</p>}
            {topics.map((t) => (
              <div key={t.topic} className="group" title={`${t.label}: ${t.count}`}>
                <div className="mb-1 flex justify-between text-xs">
                  <span className="text-slate-600 dark:text-slate-300">{t.label}</span>
                  <span className="font-semibold tabular-nums">{t.count}</span>
                </div>
                <div className="h-2 rounded-full bg-slate-100 dark:bg-slate-800">
                  <div className="h-2 rounded-full transition-all group-hover:opacity-80" style={{ width: `${(t.count / max) * 100}%`, background: barColor }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="card p-5 xl:col-span-3">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Daily volume — top {top5.length || 5} topics</h2>
              <p className="text-xs text-slate-500">Questions per day</p>
            </div>
            <button className="btn-ghost !py-1 text-xs" onClick={() => setShowTable((s) => !s)}>
              {showTable ? "Show chart" : "Show table"}
            </button>
          </div>
          {daily.length === 0 || top5.length === 0 ? (
            <p className="py-16 text-center text-sm text-slate-500">No daily data yet.</p>
          ) : showTable ? (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800">
                    <th className="th">Day</th>
                    {top5.map((t) => (
                      <th key={t.topic} className="th text-right">
                        {t.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {daily.map((d) => (
                    <tr key={d.day} className="border-b border-slate-100 dark:border-slate-800/60">
                      <td className="td">{d.label}</td>
                      {top5.map((t) => (
                        <td key={t.topic} className="td text-right tabular-nums">
                          {Number(d[t.topic] ?? 0)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={daily} margin={{ left: -16, right: 12, top: 8 }}>
                  <CartesianGrid vertical={false} stroke={chrome.grid} />
                  <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 12, fill: chrome.axis }} />
                  <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 12, fill: chrome.axis }} />
                  <Tooltip content={<LineTooltip />} cursor={{ stroke: chrome.axis, strokeDasharray: "3 3" }} />
                  <Legend iconType="plainline" iconSize={14} wrapperStyle={{ fontSize: 12 }} />
                  {top5.map((t, i) => (
                    <Line
                      key={t.topic}
                      type="monotone"
                      dataKey={t.topic}
                      name={t.label}
                      stroke={palette[i]}
                      strokeWidth={2}
                      dot={{ r: 4, strokeWidth: 2, stroke: chrome.surface, fill: palette[i] }}
                      activeDot={{ r: 5, strokeWidth: 2, stroke: chrome.surface }}
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-5">
        <div className="card overflow-hidden xl:col-span-3">
          <div className="px-5 py-4">
            <h2 className="text-sm font-semibold">Topic performance</h2>
            <p className="text-xs text-slate-500">Where the AI does well, and where humans are needed</p>
          </div>
          <table className="w-full">
            <thead className="border-y border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/60">
              <tr>
                <th className="th">Topic</th>
                <th className="th text-right">Questions</th>
                <th className="th text-right">AI answered</th>
                <th className="th text-right">Escalated</th>
                <th className="th">CSAT</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {topics.map((t) => (
                <tr key={t.topic} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="td font-medium">{t.label}</td>
                  <td className="td text-right tabular-nums">{t.count}</td>
                  <td className="td text-right tabular-nums">{pct(t.answer_rate)}</td>
                  <td className="td text-right tabular-nums">{pct(t.escalation_rate)}</td>
                  <td className="td">
                    {t.csat == null ? (
                      <span className="text-slate-400">—</span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5">
                        <Stars value={t.csat} /> <span className="text-xs tabular-nums text-slate-500">{t.csat.toFixed(1)}</span>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="card p-5 xl:col-span-2">
          <div className="flex items-center gap-2">
            <Languages className="h-4 w-4 text-brand-500" />
            <h2 className="text-sm font-semibold">Languages</h2>
          </div>
          <p className="text-xs text-slate-500">Detected language of customer messages</p>
          <div className="mt-4 divide-y divide-slate-100 dark:divide-slate-800">
            {data.languages.length === 0 && <p className="py-8 text-center text-sm text-slate-500">No data yet</p>}
            {data.languages.map((l) => (
              <div key={l.language} className="flex items-center gap-3 py-2.5">
                <span className="w-9 rounded bg-slate-100 py-0.5 text-center font-mono text-[11px] font-semibold uppercase dark:bg-slate-800">{l.language}</span>
                <span className="flex-1 text-sm">{l.label}</span>
                <span className="text-xs text-slate-500">{Math.round((l.count / langTotal) * 100)}%</span>
                <span className="w-10 text-right text-sm font-semibold tabular-nums">{l.count}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
