import clsx from "clsx";
import { Camera, ExternalLink, Ticket as TicketIcon } from "lucide-react";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { api, type Ticket } from "../../lib/api";
import { ChatImage } from "../../lib/media";
import { Badge, EmptyState, Modal, Skeleton, StatusBadge, humanize, timeAgo, usePolling, useToast } from "../../lib/ui";

const KIND: Record<string, { label: string; tone: "red" | "blue" | "amber" }> = {
  escalation: { label: "Escalation", tone: "red" },
  customer_request: { label: "Customer request", tone: "blue" },
  damage_claim: { label: "Damage claim", tone: "amber" },
};
import { PageHeader } from "./AdminLayout";

const STATUSES = ["open", "in_progress", "resolved", "closed"];

export default function TicketsPage() {
  const toast = useToast();
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [status, setStatus] = useState("all");
  const [kind, setKind] = useState("all");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [photo, setPhoto] = useState<string | null>(null);

  const load = useCallback(() => {
    api.tickets().then(setTickets).catch(() => setTickets([]));
  }, []);
  useEffect(load, [load]);
  usePolling(load, 10000);

  const update = async (t: Ticket, next: string) => {
    setTickets((all) => all?.map((x) => (x.id === t.id ? { ...x, status: next } : x)) ?? null);
    try {
      await api.updateTicket(t.id, next);
      toast(`Ticket moved to ${humanize(next)}`);
    } catch (e) {
      toast((e as Error).message, "error");
      load();
    }
  };

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: tickets?.length ?? 0 };
    tickets?.forEach((t) => (c[t.status] = (c[t.status] ?? 0) + 1));
    return c;
  }, [tickets]);

  const rows = (tickets ?? []).filter((t) => (status === "all" || t.status === status) && (kind === "all" || t.kind === kind));

  return (
    <div className="p-6">
      <PageHeader title="Tickets" subtitle="Customer requests the bot created, and escalations handed to your team" />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {["all", ...STATUSES].map((s) => (
          <button
            key={s}
            onClick={() => setStatus(s)}
            className={clsx(
              "rounded-full border px-3 py-1 text-xs font-medium transition",
              status === s
                ? "border-brand-600 bg-brand-600 text-white"
                : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300",
            )}
          >
            {s === "all" ? "All" : humanize(s)} <span className="ml-1 opacity-70">{counts[s] ?? 0}</span>
          </button>
        ))}
        <select className="input ml-auto !w-auto !py-1.5 text-xs" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="all">All types</option>
          <option value="escalation">Escalations</option>
          <option value="customer_request">Customer requests</option>
          <option value="damage_claim">Damage claims</option>
        </select>
      </div>

      <div className="card overflow-hidden">
        <table className="w-full">
          <thead className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/60">
            <tr>
              <th className="th">Subject</th>
              <th className="th">Type</th>
              <th className="th">Priority</th>
              <th className="th">Order</th>
              <th className="th">Created</th>
              <th className="th">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {tickets === null &&
              Array.from({ length: 5 }).map((_, i) => (
                <tr key={i}>
                  <td colSpan={6} className="td">
                    <Skeleton className="h-6" />
                  </td>
                </tr>
              ))}
            {tickets !== null && rows.length === 0 && (
              <tr>
                <td colSpan={6}>
                  <EmptyState icon={<TicketIcon className="h-5 w-5" />} title="No tickets here" />
                </td>
              </tr>
            )}
            {rows.map((t) => (
              <Fragment key={t.id}>
                <tr className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40" onClick={() => setExpanded((x) => (x === t.id ? null : t.id))}>
                  <td className="td max-w-xs">
                    <p className="truncate font-medium">{t.subject}</p>
                    <p className="font-mono text-[11px] text-slate-400">#{t.id.slice(0, 8)}</p>
                  </td>
                  <td className="td">
                    <span className="inline-flex items-center gap-1.5">
                      <Badge tone={KIND[t.kind]?.tone ?? "slate"}>{KIND[t.kind]?.label ?? humanize(t.kind)}</Badge>
                      {t.attachment_id && <Camera className="h-3.5 w-3.5 text-slate-400" aria-label="Has photo" />}
                    </span>
                  </td>
                  <td className="td">
                    <StatusBadge status={t.priority} />
                  </td>
                  <td className="td font-mono text-xs">{t.order_number ?? "—"}</td>
                  <td className="td text-slate-500">{timeAgo(t.created_at)}</td>
                  <td className="td" onClick={(e) => e.stopPropagation()}>
                    <select className="input !w-auto !py-1 text-xs" value={t.status} onChange={(e) => update(t, e.target.value)}>
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {humanize(s)}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
                {expanded === t.id && (
                  <tr className="bg-slate-50/60 dark:bg-slate-900/40">
                    <td colSpan={6} className="px-4 pb-4 pt-1">
                      <p className="whitespace-pre-wrap text-sm text-slate-600 dark:text-slate-300">{t.description}</p>
                      {t.attachment_id && (
                        <button
                          className="mr-4 mt-2 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-400"
                          onClick={() => setPhoto(t.attachment_id ?? null)}
                        >
                          <Camera className="h-3 w-3" /> View photo
                        </button>
                      )}
                      {t.conversation_id && (
                        <a href={`#/admin/inbox?c=${t.conversation_id}`} className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-400">
                          Open conversation <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    <Modal open={photo !== null} onClose={() => setPhoto(null)} title="Damage photo" wide>
        {photo && <ChatImage attachmentId={photo} className="mx-auto w-fit" />}
      </Modal>
    </div>
  );
}
