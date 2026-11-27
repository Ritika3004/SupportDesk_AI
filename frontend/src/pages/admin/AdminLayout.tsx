import clsx from "clsx";
import { BookOpen, Gauge, Inbox, Lightbulb, PieChart, Radio, ShieldAlert, Ticket } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { TopBar } from "../../components/TopBar";
import { api } from "../../lib/api";
import { usePolling } from "../../lib/ui";
import ChannelsPage from "./ChannelsPage";
import DocumentsPage from "./DocumentsPage";
import GapsPage from "./GapsPage";
import InboxPage from "./InboxPage";
import InsightsPage from "./InsightsPage";
import OverviewPage from "./OverviewPage";
import QualityPage from "./QualityPage";
import TicketsPage from "./TicketsPage";

const NAV = [
  { path: "/admin", label: "Overview", icon: Gauge },
  { path: "/admin/insights", label: "Insights", icon: PieChart },
  { path: "/admin/inbox", label: "Inbox", icon: Inbox },
  { path: "/admin/tickets", label: "Tickets", icon: Ticket },
  { path: "/admin/knowledge", label: "Knowledge base", icon: BookOpen },
  { path: "/admin/gaps", label: "Knowledge gaps", icon: Lightbulb },
  { path: "/admin/quality", label: "Answer quality", icon: ShieldAlert },
  { path: "/admin/channels", label: "Channels", icon: Radio },
];

export default function AdminLayout({ route }: { route: string }) {
  const [escalated, setEscalated] = useState(0);
  const base = route.split("?")[0];
  const refresh = useCallback(() => {
    api.conversations("escalated").then((c) => setEscalated(c.length)).catch(() => {});
  }, []);
  useEffect(refresh, [refresh, route]);
  usePolling(refresh, 8000);

  const page = (() => {
    if (base.startsWith("/admin/inbox")) return <InboxPage route={route} onChange={refresh} />;
    if (base.startsWith("/admin/knowledge")) return <DocumentsPage />;
    if (base.startsWith("/admin/tickets")) return <TicketsPage />;
    if (base.startsWith("/admin/quality")) return <QualityPage />;
    if (base.startsWith("/admin/insights")) return <InsightsPage />;
    if (base.startsWith("/admin/gaps")) return <GapsPage />;
    if (base.startsWith("/admin/channels")) return <ChannelsPage />;
    return <OverviewPage />;
  })();

  return (
    <div className="flex h-full flex-col">
      <TopBar />
      <div className="flex min-h-0 flex-1">
        <nav className="hidden w-56 shrink-0 flex-col gap-0.5 border-r border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900 md:flex">
          <p className="px-3 pb-2 pt-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Workspace</p>
          {NAV.map((n) => {
            const active = n.path === "/admin" ? base === "/admin" : base.startsWith(n.path);
            return (
              <a
                key={n.path}
                href={`#${n.path}`}
                className={clsx(
                  "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition",
                  active
                    ? "bg-brand-50 text-brand-700 dark:bg-brand-950/60 dark:text-brand-200"
                    : "text-slate-600 hover:bg-slate-50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-white",
                )}
              >
                <n.icon className="h-4 w-4" />
                <span className="flex-1">{n.label}</span>
                {n.path === "/admin/inbox" && escalated > 0 && (
                  <span className="rounded-full bg-rose-500 px-1.5 py-0.5 text-[10px] font-semibold leading-none text-white">{escalated}</span>
                )}
              </a>
            );
          })}
        </nav>
        {/* Mobile nav */}
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-2 py-2 dark:border-slate-800 dark:bg-slate-900 md:hidden">
            {NAV.map((n) => (
              <a key={n.path} href={`#${n.path}`} className="btn-ghost shrink-0 !px-2.5 !py-1.5 text-xs">
                <n.icon className="h-3.5 w-3.5" /> {n.label}
              </a>
            ))}
          </div>
          <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">{page}</div>
        </div>
      </div>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 pb-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}
