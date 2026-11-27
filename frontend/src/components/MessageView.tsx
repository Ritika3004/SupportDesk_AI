import clsx from "clsx";
import {
  AlertTriangle,
  Bot,
  Brain,
  Camera,
  Languages,
  Check,
  Copy,
  FileText,
  Headset,
  PackageSearch,
  ReceiptText,
  ThumbsDown,
  ThumbsUp,
  TicketPlus,
  Wrench,
} from "lucide-react";
import { Fragment, useState, type ReactNode } from "react";
import type { Citation, Message, ToolCallLog } from "../lib/api";
import { ChatImage, languageLabel } from "../lib/media";
import { Avatar, humanize, timeAgo } from "../lib/ui";

const TOOL_META: Record<string, { label: string; done: string; icon: typeof Wrench }> = {
  get_order_status: { label: "Looking up your order", done: "Checked order status", icon: PackageSearch },
  check_refund_eligibility: { label: "Checking refund eligibility", done: "Checked refund eligibility", icon: ReceiptText },
  create_ticket: { label: "Preparing a support ticket", done: "Prepared a support ticket", icon: TicketPlus },
  file_damage_claim: { label: "Filing a damage claim", done: "Prepared a damage claim", icon: Camera },
  save_memory: { label: "Saving to memory", done: "Saved to memory", icon: Brain },
};

export function ToolStep({ name, running, error }: { name: string; running?: boolean; error?: boolean }) {
  const meta = TOOL_META[name] ?? { label: humanize(name), done: humanize(name), icon: Wrench };
  const Icon = meta.icon;
  return (
    <div
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs",
        error
          ? "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-300"
          : "border-slate-200 bg-slate-50 text-slate-600 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-300",
      )}
    >
      <Icon className={clsx("h-3.5 w-3.5", running && "animate-pulse text-brand-500")} />
      {running ? `${meta.label}…` : error ? `${meta.done} (failed)` : meta.done}
      {!running && !error && <Check className="h-3 w-3 text-emerald-500" />}
    </div>
  );
}

function CitationChip({ c }: { c: Citation }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-block" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="mx-0.5 inline-flex h-[18px] min-w-[18px] translate-y-[-1px] items-center justify-center rounded-md bg-brand-100 px-1 text-[11px] font-semibold text-brand-700 transition hover:bg-brand-600 hover:text-white dark:bg-brand-900 dark:text-brand-200"
        aria-label={`Source ${c.index}: ${c.filename}`}
      >
        {c.index}
      </button>
      {open && (
        <span className="absolute bottom-full left-1/2 z-30 mb-2 block w-72 -translate-x-1/2 animate-fade-in rounded-lg border border-slate-200 bg-white p-3 text-left text-xs shadow-xl dark:border-slate-700 dark:bg-slate-900">
          <span className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-800 dark:text-slate-100">
            <FileText className="h-3.5 w-3.5 text-brand-500" />
            {c.filename}
            {c.page ? <span className="font-normal text-slate-500">· page {c.page}</span> : null}
          </span>
          <span className="line-clamp-6 block leading-relaxed text-slate-600 dark:text-slate-300">{c.snippet}</span>
        </span>
      )}
    </span>
  );
}

function tryJson(s: string): Record<string, unknown> | null {
  try {
    const v = JSON.parse(s);
    return v && typeof v === "object" && !Array.isArray(v) ? v : null;
  } catch {
    return null;
  }
}

function DataCard({ data }: { data: Record<string, unknown> }) {
  return (
    <div className="my-2 overflow-hidden rounded-lg border border-slate-200 dark:border-slate-700">
      <dl className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
        {Object.entries(data).map(([k, v]) => (
          <div key={k} className="grid grid-cols-[130px_1fr] gap-2 px-3 py-1.5">
            <dt className="text-slate-500 dark:text-slate-400">{humanize(k)}</dt>
            <dd className="font-medium">
              {typeof v === "boolean" ? (
                <span className={v ? "text-emerald-600" : "text-rose-600"}>{v ? "Yes" : "No"}</span>
              ) : Array.isArray(v) ? (
                v.join(", ")
              ) : v === null ? (
                "—"
              ) : (
                String(v)
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function inline(text: string, citations: Citation[]): ReactNode[] {
  const byIndex = new Map(citations.map((c) => [c.index, c]));
  return text.split(/(\[\d{1,2}\]|\*\*[^*]+\*\*)/g).map((part, i) => {
    const m = part.match(/^\[(\d{1,2})\]$/);
    if (m) {
      const c = byIndex.get(Number(m[1]));
      return c ? <CitationChip key={i} c={c} /> : <Fragment key={i}>{part}</Fragment>;
    }
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** Lightweight renderer: paragraphs, bullet lists, **bold**, [n] citations, inline JSON tool data. */
export function RichText({ text, citations = [] }: { text: string; citations?: Citation[] }) {
  const blocks: ReactNode[] = [];
  const segments = text.split(/(\{[^{}]*\})/g);
  segments.forEach((seg, si) => {
    const json = seg.startsWith("{") ? tryJson(seg) : null;
    if (json) {
      blocks.push(<DataCard key={`j${si}`} data={json} />);
      return;
    }
    const lines = seg.split("\n");
    let list: string[] = [];
    const flush = (key: string) => {
      if (list.length) {
        blocks.push(
          <ul key={key} className="my-1.5 list-disc space-y-1 pl-5">
            {list.map((l, i) => (
              <li key={i}>{inline(l, citations)}</li>
            ))}
          </ul>,
        );
        list = [];
      }
    };
    lines.forEach((line, li) => {
      const bullet = line.match(/^\s*[-*•]\s+(.*)/);
      if (bullet) list.push(bullet[1]);
      else {
        flush(`l${si}-${li}`);
        if (line.trim()) blocks.push(<p key={`p${si}-${li}`} className="[&:not(:first-child)]:mt-2">{inline(line.replace(/;\s*$/, ""), citations)}</p>);
      }
    });
    flush(`end${si}`);
  });
  return <div className="leading-relaxed">{blocks}</div>;
}

export function TypingDots() {
  return (
    <span className="inline-flex gap-1 py-1">
      {[0, 1, 2].map((i) => (
        <span key={i} className="h-1.5 w-1.5 animate-blink rounded-full bg-slate-400" style={{ animationDelay: `${i * 0.2}s` }} />
      ))}
    </span>
  );
}

export type ViewMessage = Pick<Message, "role" | "content" | "created_at"> & Partial<Message> & { localImageUrl?: string };

interface Props {
  message: ViewMessage;
  liveTools?: { name: string; running: boolean }[];
  streaming?: boolean;
  userLabel?: string;
  onFeedback?: (rating: 1 | -1) => void;
  showDiagnostics?: boolean;
  brandColor?: string;
  compact?: boolean;
}

export function MessageView({ message, liveTools, streaming, userLabel = "You", onFeedback, showDiagnostics, brandColor, compact }: Props) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === "user";
  const isAgent = message.role === "agent";
  const tools: { name: string; running: boolean; error?: boolean }[] =
    liveTools ?? (message.tool_calls ?? []).map((t: ToolCallLog) => ({ name: t.name, running: false, error: t.is_error }));
  const rating = message.feedback_rating;

  const hasImage = !!(message.localImageUrl || message.attachment_id);

  if (isUser) {
    return (
      <div className="flex animate-fade-in justify-end gap-3">
        <div
          className="max-w-[80%] rounded-2xl rounded-br-md bg-brand-600 px-4 py-2.5 text-sm text-white shadow-sm"
          style={brandColor ? { background: brandColor } : undefined}
        >
          {hasImage && <ChatImage src={message.localImageUrl} attachmentId={message.attachment_id} className="mb-2" />}
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
        <Avatar name={userLabel} tone="slate" />
      </div>
    );
  }

  return (
    <div className="group flex animate-fade-in gap-3">
      <div
        className={clsx(
          "grid h-8 w-8 shrink-0 place-items-center rounded-full",
          isAgent ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900 dark:text-emerald-200" : "bg-gradient-to-br from-brand-500 to-violet-500 text-white",
        )}
      >
        {isAgent ? <Headset className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
      </div>
      <div className={clsx("min-w-0 flex-1", compact ? "max-w-[90%]" : "max-w-[85%]")}>
        <div className="mb-1 flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <span className="font-medium text-slate-700 dark:text-slate-200">{isAgent ? "Support agent" : "SupportDesk AI"}</span>
          {message.created_at && <span>{timeAgo(message.created_at)}</span>}
          {message.answered === false && !streaming && (
            <span className="inline-flex items-center gap-1 text-amber-600">
              <AlertTriangle className="h-3 w-3" /> not found in docs
            </span>
          )}
          {message.language && message.language !== "en" && (
            <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-1.5 py-0.5 text-[10px] font-medium text-sky-700 ring-1 ring-inset ring-sky-200 dark:bg-sky-950 dark:text-sky-300 dark:ring-sky-900">
              <Languages className="h-3 w-3" />
              {message.language.toUpperCase()} · {languageLabel(message.language)}
            </span>
          )}
        </div>
        {hasImage && <ChatImage src={message.localImageUrl} attachmentId={message.attachment_id} className="mb-2" />}
        {tools.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {tools.map((t, i) => (
              <ToolStep key={i} name={t.name} running={t.running} error={t.error} />
            ))}
          </div>
        )}
        <div
          className={clsx(
            "rounded-2xl rounded-tl-md px-4 py-2.5 text-sm shadow-sm",
            isAgent
              ? "border border-emerald-200 bg-emerald-50 dark:border-emerald-900 dark:bg-emerald-950/50"
              : "border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900",
          )}
        >
          {message.content ? <RichText text={message.content} citations={message.citations ?? []} /> : <TypingDots />}
          {streaming && message.content && <span className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulse bg-brand-500" />}
        </div>

        {!!message.citations?.length && !streaming && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {message.citations.map((c) => (
              <span
                key={c.index}
                className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                title={c.snippet}
              >
                <span className="font-semibold text-brand-600 dark:text-brand-300">{c.index}</span>
                <FileText className="h-3 w-3" />
                {c.filename}
                {c.page ? ` · p.${c.page}` : ""}
              </span>
            ))}
          </div>
        )}

        {!streaming && message.role === "assistant" && (
          <div className="mt-1.5 flex items-center gap-1 text-slate-400 opacity-100 transition sm:opacity-0 sm:group-hover:opacity-100">
            <button
              className="rounded p-1 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              title="Copy"
              onClick={() => {
                navigator.clipboard?.writeText(message.content);
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
            </button>
            {onFeedback && message.id && (
              <>
                <button
                  className={clsx("rounded p-1 hover:bg-slate-100 dark:hover:bg-slate-800", rating === 1 ? "text-emerald-600 !opacity-100" : "hover:text-slate-700")}
                  title="Helpful"
                  onClick={() => onFeedback(1)}
                >
                  <ThumbsUp className="h-3.5 w-3.5" />
                </button>
                <button
                  className={clsx("rounded p-1 hover:bg-slate-100 dark:hover:bg-slate-800", rating === -1 ? "text-rose-600" : "hover:text-slate-700")}
                  title="Not helpful"
                  onClick={() => onFeedback(-1)}
                >
                  <ThumbsDown className="h-3.5 w-3.5" />
                </button>
              </>
            )}
            {showDiagnostics && message.retrieval_score != null && (
              <span className="ml-2 text-[11px]">
                retrieval {message.retrieval_score.toFixed(2)}
                {message.latency_ms ? ` · ${message.latency_ms} ms` : ""}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
