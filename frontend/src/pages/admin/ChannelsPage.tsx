import { Check, Copy, Inbox, Mail, MessageSquareText, Send } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { RichText } from "../../components/MessageView";
import { api, type ChannelsInfo, type OutboxItem } from "../../lib/api";
import { Badge, ChannelIcon, EmptyState, Skeleton, Spinner, StatusBadge, timeAgo, usePolling, useToast } from "../../lib/ui";
import { PageHeader } from "./AdminLayout";

function CopyField({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 dark:border-slate-700 dark:bg-slate-950">
      <code className="flex-1 truncate font-mono text-xs">{value}</code>
      <button
        className="rounded p-1 text-slate-500 hover:bg-slate-200 hover:text-slate-800 dark:hover:bg-slate-800 dark:hover:text-slate-200"
        onClick={() => {
          navigator.clipboard?.writeText(value);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        }}
        title="Copy"
      >
        {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
      </button>
    </div>
  );
}

export default function ChannelsPage() {
  const toast = useToast();
  const [info, setInfo] = useState<ChannelsInfo | null>(null);
  const [outbox, setOutbox] = useState<OutboxItem[] | null>(null);
  const [channel, setChannel] = useState<"email" | "whatsapp">("email");
  const [sender, setSender] = useState("jamie@example.com");
  const [subject, setSubject] = useState("Question about returns");
  const [text, setText] = useState("Hi, how long do I have to return a jacket I bought last week?");
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState<{ conversation_id: string; reply: string } | null>(null);

  const loadOutbox = useCallback(() => {
    api.outbox().then(setOutbox).catch(() => setOutbox([]));
  }, []);
  useEffect(() => {
    api.channels().then(setInfo).catch(() => {});
    loadOutbox();
  }, [loadOutbox]);
  usePolling(loadOutbox, 5000);

  const switchChannel = (c: "email" | "whatsapp") => {
    setChannel(c);
    setSender(c === "email" ? "jamie@example.com" : "+15555550123");
    setText(c === "email" ? "Hi, how long do I have to return a jacket I bought last week?" : "Hola! ¿Cuánto tarda el envío estándar?");
  };

  const simulate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setReply(null);
    try {
      const r = await api.simulate({ channel, sender: sender.trim(), subject: channel === "email" ? subject : undefined, text: text.trim() });
      setReply(r);
      loadOutbox();
      toast("Inbound message processed — reply added to the outbox");
    } catch (err) {
      toast((err as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="p-6">
      <PageHeader title="Channels" subtitle="Answer customers on email and WhatsApp with the same AI, knowledge base and handoff rules" />

      <div className="grid gap-6 lg:grid-cols-2">
        {[
          {
            key: "email",
            name: "Email",
            icon: Mail,
            tone: "bg-amber-50 text-amber-600 dark:bg-amber-950 dark:text-amber-300",
            url: info?.email_webhook,
            ok: info?.smtp_configured,
            okLabel: "SMTP",
            steps: [
              "Point your inbound-parse provider (SendGrid, Mailgun, Postmark…) at the webhook below.",
              "Send JSON: { from, subject, text }.",
              "Replies go out over SMTP. Without SMTP settings they're kept in the outbox for review.",
            ],
          },
          {
            key: "whatsapp",
            name: "WhatsApp",
            icon: MessageSquareText,
            tone: "bg-emerald-50 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-300",
            url: info?.whatsapp_webhook,
            ok: info?.twilio_configured,
            okLabel: "Twilio",
            steps: [
              "In the Twilio console, open your WhatsApp sandbox (or sender) settings.",
              "Set “When a message comes in” to the webhook below (HTTP POST).",
              "Replies are sent through the Twilio API. Without credentials they're kept in the outbox.",
            ],
          },
        ].map((c) => (
          <div key={c.key} className="card p-5">
            <div className="flex items-center gap-3">
              <div className={`rounded-xl p-2.5 ${c.tone}`}>
                <c.icon className="h-5 w-5" />
              </div>
              <div className="flex-1">
                <h2 className="text-sm font-semibold">{c.name}</h2>
                <p className="text-xs text-slate-500">Inbound webhook</p>
              </div>
              {info ? (
                <Badge tone={c.ok ? "green" : "amber"} dot>
                  {c.okLabel} {c.ok ? "configured" : "not configured"}
                </Badge>
              ) : (
                <Skeleton className="h-5 w-28" />
              )}
            </div>
            <div className="mt-4">{c.url ? <CopyField value={c.url} /> : <Skeleton className="h-9" />}</div>
            <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-sm text-slate-600 dark:text-slate-300">
              {c.steps.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ol>
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-5">
        <form onSubmit={simulate} className="card p-5 xl:col-span-2">
          <h2 className="text-sm font-semibold">Simulator</h2>
          <p className="text-xs text-slate-500">Send a pretend inbound message and see exactly what the customer would get back.</p>
          <div className="mt-4 flex rounded-lg bg-slate-100 p-0.5 dark:bg-slate-800">
            {(["email", "whatsapp"] as const).map((c) => (
              <button
                type="button"
                key={c}
                onClick={() => switchChannel(c)}
                className={`flex flex-1 items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium transition ${
                  channel === c ? "bg-white text-slate-900 shadow-sm dark:bg-slate-950 dark:text-white" : "text-slate-500"
                }`}
              >
                <ChannelIcon channel={c} withLabel />
              </button>
            ))}
          </div>
          <label className="label mt-4" htmlFor="sim-sender">
            {channel === "email" ? "From (email)" : "From (phone)"}
          </label>
          <input id="sim-sender" className="input" value={sender} onChange={(e) => setSender(e.target.value)} required />
          {channel === "email" && (
            <>
              <label className="label mt-3" htmlFor="sim-subject">
                Subject
              </label>
              <input id="sim-subject" className="input" value={subject} onChange={(e) => setSubject(e.target.value)} />
            </>
          )}
          <label className="label mt-3" htmlFor="sim-text">
            Message
          </label>
          <textarea id="sim-text" className="input h-24 resize-none" value={text} onChange={(e) => setText(e.target.value)} required />
          <button className="btn-primary mt-4 w-full" disabled={busy || !text.trim() || !sender.trim()}>
            {busy ? <Spinner /> : <Send className="h-4 w-4" />} Send test message
          </button>
          {reply && (
            <div className="mt-4 animate-fade-in rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm dark:border-emerald-900 dark:bg-emerald-950/40">
              <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-emerald-700 dark:text-emerald-300">Bot reply</p>
              <RichText text={reply.reply} />
              <a href={`#/admin/inbox?c=${reply.conversation_id}`} className="mt-2 inline-block text-xs font-medium text-brand-600 hover:underline dark:text-brand-400">
                Open in inbox →
              </a>
            </div>
          )}
        </form>

        <div className="card overflow-hidden xl:col-span-3">
          <div className="flex items-center justify-between px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold">Outbox</h2>
              <p className="text-xs text-slate-500">Replies sent (or queued) on email and WhatsApp · refreshes every 5s</p>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="border-y border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/60">
                <tr>
                  <th className="th">Channel</th>
                  <th className="th">To</th>
                  <th className="th">Message</th>
                  <th className="th">Status</th>
                  <th className="th">Sent</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {outbox === null &&
                  Array.from({ length: 3 }).map((_, i) => (
                    <tr key={i}>
                      <td colSpan={5} className="td">
                        <Skeleton className="h-6" />
                      </td>
                    </tr>
                  ))}
                {outbox?.length === 0 && (
                  <tr>
                    <td colSpan={5}>
                      <EmptyState icon={<Inbox className="h-5 w-5" />} title="Nothing sent yet" hint="Use the simulator to try a channel end to end." />
                    </td>
                  </tr>
                )}
                {outbox?.map((o) => (
                  <tr key={o.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="td">
                      <ChannelIcon channel={o.channel} withLabel />
                    </td>
                    <td className="td max-w-[160px] truncate font-mono text-xs">{o.to}</td>
                    <td className="td max-w-xs">
                      {o.subject && <p className="truncate text-xs font-medium">{o.subject}</p>}
                      <p className="line-clamp-2 text-xs text-slate-500">{o.body}</p>
                    </td>
                    <td className="td">
                      <StatusBadge status={o.status} />
                    </td>
                    <td className="td whitespace-nowrap text-xs text-slate-500">{timeAgo(o.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
