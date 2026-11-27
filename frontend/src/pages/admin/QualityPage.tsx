import clsx from "clsx";
import { AlertTriangle, ExternalLink, Headset, ShieldCheck, ThumbsDown } from "lucide-react";
import { useEffect, useState } from "react";
import { RichText } from "../../components/MessageView";
import { api, type FailedAnswer } from "../../lib/api";
import { Badge, EmptyState, Skeleton, timeAgo } from "../../lib/ui";
import { PageHeader } from "./AdminLayout";

const FILTERS = [
  { key: "all", label: "All issues" },
  { key: "idk", label: "Not in docs" },
  { key: "down", label: "Thumbs down" },
  { key: "escalated", label: "Escalated" },
];

export default function QualityPage() {
  const [rows, setRows] = useState<FailedAnswer[] | null>(null);
  const [filter, setFilter] = useState("all");

  useEffect(() => {
    api.failedAnswers().then(setRows).catch(() => setRows([]));
  }, []);

  const visible = (rows ?? []).filter(
    (r) =>
      filter === "all" ||
      (filter === "idk" && r.answered === false) ||
      (filter === "down" && r.feedback_rating === -1) ||
      (filter === "escalated" && r.escalated),
  );

  return (
    <div className="p-6">
      <PageHeader title="Answer quality" subtitle="Answers that need attention — use them to find gaps in your knowledge base" />
      <div className="mb-4 flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            onClick={() => setFilter(f.key)}
            className={clsx(
              "rounded-full border px-3 py-1 text-xs font-medium transition",
              filter === f.key
                ? "border-brand-600 bg-brand-600 text-white"
                : "border-slate-200 bg-white text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="space-y-3">
        {rows === null && Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-32" />)}
        {rows !== null && visible.length === 0 && (
          <div className="card">
            <EmptyState icon={<ShieldCheck className="h-5 w-5" />} title="Nothing to review" hint="Unanswered questions, thumbs-down and escalations show up here." />
          </div>
        )}
        {visible.map((r) => (
          <div key={r.message_id} className="card p-4">
            <div className="flex flex-wrap items-center gap-2">
              {r.answered === false && (
                <Badge tone="amber">
                  <AlertTriangle className="h-3 w-3" /> Not in docs
                </Badge>
              )}
              {r.feedback_rating === -1 && (
                <Badge tone="red">
                  <ThumbsDown className="h-3 w-3" /> Thumbs down
                </Badge>
              )}
              {r.escalated && (
                <Badge tone="violet">
                  <Headset className="h-3 w-3" /> Escalated
                </Badge>
              )}
              {r.retrieval_score != null && <span className="text-xs text-slate-500">retrieval {r.retrieval_score.toFixed(2)}</span>}
              <span className="ml-auto text-xs text-slate-400">{timeAgo(r.created_at)}</span>
            </div>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50">
                <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">Customer asked</p>
                <p className="text-sm">{r.question ?? "—"}</p>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 text-sm dark:bg-slate-800/50">
                <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">Bot answered</p>
                <RichText text={r.answer} />
              </div>
            </div>
            {r.feedback_comment && (
              <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
                “{r.feedback_comment}”
              </p>
            )}
            <a href={`#/admin/inbox?c=${r.conversation_id}`} className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-400">
              View conversation <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        ))}
      </div>
    </div>
  );
}
