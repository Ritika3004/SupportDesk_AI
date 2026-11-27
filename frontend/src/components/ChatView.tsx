import clsx from "clsx";
import {
  ArrowUp,
  Brain,
  Camera,
  CircleCheckBig,
  Headset,
  Mic,
  MessageSquarePlus,
  PackageCheck,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  Square,
  TicketCheck,
  Truck,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  ApiError,
  streamChat,
  type ChatEvent,
  type Conversation,
  type Order,
  type PendingAction,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  languageLabel,
  prepareImage,
  speak,
  speechOutputSupported,
  stopSpeaking,
  useSpeechInput,
  type PreparedImage,
} from "../lib/media";
import { Badge, EmptyState, Modal, Skeleton, Stars, StatusBadge, formatDate, timeAgo, usePolling, useToast } from "../lib/ui";
import { CsatModal } from "./CsatModal";
import { MemoryPanel } from "./MemoryPanel";
import { MessageView, type ViewMessage } from "./MessageView";

interface Draft {
  content: string;
  tools: { name: string; running: boolean }[];
}

const SUGGESTIONS = [
  { icon: RotateCcw, title: "Returns", prompt: "How many days do I have to return an item?" },
  { icon: Truck, title: "Shipping", prompt: "How long does standard shipping take and when is it free?" },
  { icon: PackageCheck, title: "Track an order", prompt: "Where is my order ORD-10002?" },
  { icon: Camera, title: "Damaged item", prompt: "My item arrived damaged — I'll attach a photo." },
];
const PHOTO_ONLY_MESSAGE = "Here is a photo of the problem.";
const SPEAK_KEY = "sd-speak";

export interface ChatViewProps {
  variant: "full" | "widget";
  brandColor?: string;
  companyName?: string;
  title?: string;
  onClose?: () => void;
}

export default function ChatView({ variant, brandColor, companyName, title, onClose }: ChatViewProps) {
  const full = variant === "full";
  const { session } = useAuth();
  const toast = useToast();
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [status, setStatus] = useState<Conversation["status"]>("open");
  const [messages, setMessages] = useState<ViewMessage[]>([]);
  const [pending, setPending] = useState<PendingAction[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [input, setInput] = useState("");
  const [image, setImage] = useState<PreparedImage | null>(null);
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [panel, setPanel] = useState<"orders" | "memory">("orders");
  const [memoryKey, setMemoryKey] = useState(0);
  const [showPanel, setShowPanel] = useState(true);
  const [filter, setFilter] = useState("");
  const [loadingConv, setLoadingConv] = useState(false);
  const [feedbackFor, setFeedbackFor] = useState<string | null>(null);
  const [feedbackText, setFeedbackText] = useState("");
  const [csatOpen, setCsatOpen] = useState(false);
  const [language, setLanguage] = useState<string | null>(null);
  const [speakOn, setSpeakOn] = useState(() => {
    try {
      return localStorage.getItem(SPEAK_KEY) === "1";
    } catch {
      return false;
    }
  });
  const abortRef = useRef<AbortController | null>(null);
  const skipLoadRef = useRef(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const speakRef = useRef(speakOn);
  speakRef.current = speakOn;
  const baseInputRef = useRef("");
  const streaming = draft !== null;

  const mic = useSpeechInput((text, final) => {
    const base = baseInputRef.current;
    setInput(`${base}${base && !base.endsWith(" ") ? " " : ""}${text}`);
    if (final) inputRef.current?.focus();
  }, language ?? undefined);

  useEffect(() => {
    try {
      localStorage.setItem(SPEAK_KEY, speakOn ? "1" : "0");
    } catch {
      /* ignore */
    }
    if (!speakOn) stopSpeaking();
  }, [speakOn]);
  useEffect(() => () => stopSpeaking(), []);

  const refreshList = useCallback(() => {
    if (!full) return;
    api.conversations().then(setConversations).catch(() => setConversations([]));
  }, [full]);

  useEffect(() => {
    refreshList();
    if (full) api.orders().then(setOrders).catch(() => setOrders([]));
  }, [refreshList, full]);

  const loadConversation = useCallback(
    async (id: string, quiet = false) => {
      if (!quiet) setLoadingConv(true);
      try {
        const c = await api.conversation(id);
        setMessages(c.messages);
        setPending(c.pending_actions);
        setStatus(c.status);
        if (c.language) setLanguage(c.language);
      } catch (e) {
        if (!quiet) toast((e as Error).message, "error");
      } finally {
        setLoadingConv(false);
      }
    },
    [toast],
  );

  useEffect(() => {
    if (skipLoadRef.current) {
      skipLoadRef.current = false;
      return;
    }
    if (activeId) loadConversation(activeId);
    else {
      setMessages([]);
      setPending([]);
      setStatus("open");
    }
  }, [activeId, loadConversation]);

  // While a human agent owns the conversation, poll for their replies.
  const poll = useCallback(() => {
    if (activeId && !streaming) loadConversation(activeId, true);
  }, [activeId, streaming, loadConversation]);
  usePolling(poll, 4000, status === "escalated");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, draft, pending]);

  useEffect(() => {
    const el = inputRef.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
    }
  }, [input]);

  const pickFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      setImage(await prepareImage(file));
      inputRef.current?.focus();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const send = async (text: string) => {
    const typed = text.trim();
    if ((!typed && !image) || streaming) return;
    if (mic.listening) mic.stop();
    const message = typed || PHOTO_ONLY_MESSAGE;
    const attached = image;
    setInput("");
    setImage(null);
    const now = new Date().toISOString();
    setMessages((m) => [...m, { role: "user", content: message, created_at: now, localImageUrl: attached?.previewUrl }]);
    setDraft({ content: "", tools: [] });
    const controller = new AbortController();
    abortRef.current = controller;
    let convId = activeId;
    let streamed = "";
    let lang = language;
    const toolNames: string[] = [];

    const onEvent = (ev: ChatEvent) => {
      switch (ev.type) {
        case "meta":
          if (ev.language) {
            lang = ev.language;
            setLanguage(ev.language);
          }
          if (!convId) {
            convId = ev.conversation_id;
            skipLoadRef.current = true;
            setActiveId(ev.conversation_id);
          }
          break;
        case "token":
          streamed += ev.text;
          setDraft((d) => d && { content: d.content + ev.text, tools: d.tools.map((t) => ({ ...t, running: false })) });
          break;
        case "tool":
          toolNames.push(ev.name);
          setDraft((d) => d && { ...d, tools: [...d.tools.map((t) => ({ ...t, running: false })), { name: ev.name, running: true }] });
          break;
        case "memory_saved":
          toast(`Remembered: ${ev.fact}`, "info");
          setMemoryKey((k) => k + 1);
          break;
        case "pending_action":
          setPending((p) => [...p, { id: ev.id, tool_name: ev.tool, summary: ev.summary }]);
          break;
        case "escalated":
          setStatus("escalated");
          break;
        case "done": {
          streamed = "";
          const doneLang = ev.language ?? lang;
          if (ev.attachment_id) {
            setMessages((m) => {
              const copy = [...m];
              for (let i = copy.length - 1; i >= 0; i--) {
                if (copy[i].role === "user") {
                  copy[i] = { ...copy[i], attachment_id: ev.attachment_id };
                  break;
                }
              }
              return copy;
            });
          }
          setMessages((m) => [
            ...m,
            {
              id: ev.message_id,
              role: "assistant",
              content: ev.answer,
              citations: ev.citations,
              answered: ev.answered,
              escalated: ev.escalated,
              feedback_rating: null,
              language: doneLang,
              topic: ev.topic ?? null,
              tool_calls: toolNames.map((name) => ({ name, arguments: {}, is_error: false })),
              created_at: new Date().toISOString(),
            },
          ]);
          setDraft(null);
          if (ev.escalated) setStatus("escalated");
          if (speakRef.current) speak(ev.answer, doneLang);
          break;
        }
        case "error":
          toast(ev.message, "error");
          break;
      }
    };

    try {
      await streamChat(message, convId, onEvent, controller.signal, {
        image: attached?.payload,
        channel: full ? "web" : "widget",
      });
    } catch (e) {
      if ((e as Error).name !== "AbortError") {
        const msg =
          e instanceof ApiError && e.status === 429 ? "You're sending messages too fast — try again in a minute." : (e as Error).message;
        toast(msg, "error");
      }
      if (streamed) {
        const partial = streamed;
        setMessages((m) => [...m, { role: "assistant", content: `${partial} …`, created_at: new Date().toISOString() }]);
      }
    } finally {
      setDraft(null);
      abortRef.current = null;
      refreshList();
      inputRef.current?.focus();
    }
  };

  const newChat = () => {
    abortRef.current?.abort();
    stopSpeaking();
    setActiveId(null);
    setInput("");
    setImage(null);
    inputRef.current?.focus();
  };

  const endChat = async (score: number | undefined, comment: string) => {
    if (!activeId) return;
    try {
      await api.closeConversation(activeId, score, comment);
      toast(score ? "Thanks for rating us! Your conversation is closed." : "Conversation closed.");
      setCsatOpen(false);
      newChat();
      refreshList();
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const decide = async (a: PendingAction, ok: boolean) => {
    try {
      if (ok) {
        const r = await api.confirmAction(a.id);
        toast(`Ticket #${r.ticket_id.slice(0, 8)} created — our team will be in touch.`);
      } else {
        await api.cancelAction(a.id);
        toast("Request cancelled", "info");
      }
      setPending((p) => p.filter((x) => x.id !== a.id));
      if (activeId) loadConversation(activeId, true);
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const rate = async (id: string, rating: 1 | -1, comment?: string) => {
    try {
      await api.feedback(id, rating, comment);
      setMessages((m) => m.map((x) => (x.id === id ? { ...x, feedback_rating: rating } : x)));
      toast(rating === 1 ? "Thanks for the feedback!" : "Thanks — we'll use this to improve.");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const visibleConvs = useMemo(
    () => (conversations ?? []).filter((c) => (c.title || "").toLowerCase().includes(filter.toLowerCase())),
    [conversations, filter],
  );
  const displayName = session?.email.includes("@") ? session.email.split("@")[0] : session?.email;
  const firstName = (displayName && displayName !== "Guest" ? displayName : "there").replace(/^\w/, (c) => c.toUpperCase());
  const brandStyle = brandColor ? { background: brandColor } : undefined;
  const canEnd = !!activeId && messages.length > 0 && !streaming;

  const speakerToggle = speechOutputSupported && (
    <button
      className={clsx("rounded-lg p-2 transition", full ? "text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800" : "text-white/90 hover:bg-white/15")}
      onClick={() => setSpeakOn((s) => !s)}
      title={speakOn ? "Stop reading replies aloud" : "Read replies aloud"}
      aria-pressed={speakOn}
    >
      {speakOn ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
    </button>
  );

  return (
    <div className="flex min-h-0 flex-1">
      {/* Conversations */}
      {full && (
        <aside className="hidden w-72 shrink-0 flex-col border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 md:flex">
          <div className="space-y-2 p-3">
            <button className="btn-primary w-full" onClick={newChat}>
              <MessageSquarePlus className="h-4 w-4" /> New conversation
            </button>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <input className="input pl-8" placeholder="Search conversations" value={filter} onChange={(e) => setFilter(e.target.value)} />
            </div>
          </div>
          <div className="scrollbar-thin flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
            {conversations === null && Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="mx-1 my-2 h-12" />)}
            {conversations?.length === 0 && <p className="px-3 py-6 text-center text-xs text-slate-500">No conversations yet</p>}
            {visibleConvs.map((c) => (
              <button
                key={c.id}
                onClick={() => setActiveId(c.id)}
                className={clsx(
                  "w-full rounded-lg px-3 py-2.5 text-left transition",
                  c.id === activeId ? "bg-brand-50 dark:bg-brand-950/60" : "hover:bg-slate-50 dark:hover:bg-slate-800/60",
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className={clsx("truncate text-sm font-medium", c.status === "closed" && "text-slate-500")}>{c.title || "New conversation"}</span>
                  <span className="shrink-0 text-[11px] text-slate-400">{timeAgo(c.updated_at ?? c.created_at)}</span>
                </div>
                <div className="mt-0.5 flex items-center gap-2">
                  <span className="truncate text-xs text-slate-500 dark:text-slate-400">{c.last_message}</span>
                  {c.status === "escalated" && <Headset className="h-3.5 w-3.5 shrink-0 text-emerald-500" />}
                  {c.status === "closed" && (c.csat_score ? <Stars value={c.csat_score} /> : <CircleCheckBig className="h-3.5 w-3.5 shrink-0 text-slate-400" />)}
                </div>
              </button>
            ))}
          </div>
        </aside>
      )}

      {/* Chat */}
      <main className="flex min-w-0 flex-1 flex-col">
        {full ? (
          <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-white/70 px-5 py-2.5 backdrop-blur dark:border-slate-800 dark:bg-slate-900/70">
            <div className="flex min-w-0 items-center gap-2 text-sm">
              <span className="relative flex h-2 w-2">
                <span className={clsx("absolute inline-flex h-full w-full animate-ping rounded-full opacity-60", status === "escalated" ? "bg-emerald-400" : "bg-brand-400")} />
                <span className={clsx("relative inline-flex h-2 w-2 rounded-full", status === "escalated" ? "bg-emerald-500" : "bg-brand-500")} />
              </span>
              <span className="font-medium">{status === "escalated" ? "Connected to a support agent" : "AI assistant"}</span>
              {language && language !== "en" ? (
                <Badge tone="blue">{languageLabel(language)}</Badge>
              ) : (
                <span className="hidden truncate text-slate-500 sm:inline">· answers in your language, with sources</span>
              )}
            </div>
            <div className="flex items-center gap-1">
              {speakerToggle}
              {canEnd && (
                <button className="btn-secondary !py-1.5 text-xs" onClick={() => setCsatOpen(true)}>
                  <CircleCheckBig className="h-4 w-4" /> End chat
                </button>
              )}
              <button className="btn-ghost hidden !p-2 lg:inline-flex" onClick={() => setShowPanel((s) => !s)} title="Toggle side panel">
                {showPanel ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
              </button>
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-3 bg-brand-600 px-4 py-3 text-white" style={brandStyle}>
            <div className="grid h-9 w-9 place-items-center rounded-full bg-white/20">
              <Sparkles className="h-4 w-4" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">{title || companyName || "Support"}</p>
              <p className="flex items-center gap-1.5 text-xs text-white/80">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" />
                {status === "escalated" ? "Support agent connected" : `${companyName ?? "We"} · typically replies instantly`}
              </p>
            </div>
            {speakerToggle}
            {canEnd && (
              <button className="rounded-lg p-2 text-white/90 hover:bg-white/15" title="End chat" onClick={() => setCsatOpen(true)}>
                <CircleCheckBig className="h-4 w-4" />
              </button>
            )}
            {onClose && (
              <button className="rounded-lg p-2 text-white/90 hover:bg-white/15" onClick={onClose} title="Close" aria-label="Close chat">
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
        )}

        {status === "escalated" && (
          <div className="flex items-start gap-3 border-b border-emerald-200 bg-emerald-50 px-5 py-3 text-sm text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200">
            <Headset className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-medium">A member of our support team is handling this conversation.</p>
              {full && <p className="text-emerald-700/80 dark:text-emerald-300/80">Replies appear here automatically. Typical response time: under 1 hour.</p>}
            </div>
          </div>
        )}

        <div className="scrollbar-thin flex-1 overflow-y-auto">
          <div className={clsx("mx-auto flex max-w-3xl flex-col", full ? "gap-6 px-4 py-6 sm:px-6" : "gap-4 px-3 py-4")}>
            {loadingConv && (
              <div className="space-y-4">
                <Skeleton className="ml-auto h-10 w-1/2" />
                <Skeleton className="h-24 w-3/4" />
              </div>
            )}
            {!loadingConv && messages.length === 0 && !draft && (
              <div className={clsx("flex flex-col items-center text-center", full ? "pt-8 sm:pt-16" : "pt-4")}>
                <div
                  className={clsx(
                    "mb-4 grid place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-500 text-white shadow-lg shadow-brand-500/30",
                    full ? "h-14 w-14" : "h-11 w-11",
                  )}
                  style={brandStyle}
                >
                  <Sparkles className={full ? "h-7 w-7" : "h-5 w-5"} />
                </div>
                <h1 className={clsx("font-semibold tracking-tight", full ? "text-2xl" : "text-lg")}>Hi {firstName}, how can we help?</h1>
                <p className="mt-1.5 max-w-md text-sm text-slate-500 dark:text-slate-400">
                  Ask in any language about returns, shipping, payments or warranty, send a photo of a damaged item, or give an order number.
                </p>
                <div className={clsx("mt-6 grid w-full gap-2.5", full ? "max-w-2xl grid-cols-1 sm:grid-cols-2 sm:gap-3" : "grid-cols-1")}>
                  {SUGGESTIONS.map((s) => (
                    <button
                      key={s.title}
                      onClick={() => (s.title === "Damaged item" ? (setInput(s.prompt), fileRef.current?.click()) : send(s.prompt))}
                      className={clsx(
                        "card group flex items-start gap-3 text-left transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-md dark:hover:border-brand-700",
                        full ? "p-4" : "p-3",
                      )}
                    >
                      <div className="rounded-lg bg-brand-50 p-2 text-brand-600 transition group-hover:bg-brand-600 group-hover:text-white dark:bg-brand-950 dark:text-brand-300">
                        <s.icon className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-sm font-medium">{s.title}</p>
                        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{s.prompt}</p>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m, i) => (
              <MessageView
                key={m.id ?? `t${i}`}
                message={m}
                compact={!full}
                brandColor={brandColor}
                userLabel={session?.email ?? "You"}
                onFeedback={m.id ? (r) => (r === -1 ? (setFeedbackFor(m.id!), setFeedbackText("")) : rate(m.id!, 1)) : undefined}
              />
            ))}
            {draft && (
              <MessageView
                message={{ role: "assistant", content: draft.content, created_at: new Date().toISOString() }}
                liveTools={draft.tools}
                streaming
                compact={!full}
              />
            )}

            {pending.map((a) => (
              <div key={a.id} className={clsx("animate-fade-in rounded-xl border border-amber-200 bg-amber-50 p-4 dark:border-amber-900 dark:bg-amber-950/40", full && "ml-11")}>
                <div className="flex items-start gap-3">
                  <TicketCheck className="mt-0.5 h-5 w-5 text-amber-600" />
                  <div className="flex-1">
                    <p className="text-sm font-medium text-amber-900 dark:text-amber-100">
                      {a.tool_name === "file_damage_claim" ? "Confirm damage claim" : "Confirm this action"}
                    </p>
                    <p className="mt-0.5 text-sm text-amber-800 dark:text-amber-200">{a.summary}</p>
                    <p className="mt-1 text-xs text-amber-700/80 dark:text-amber-300/70">Nothing happens until you confirm.</p>
                    <div className="mt-3 flex gap-2">
                      <button className="btn-primary !py-1.5" style={brandStyle} onClick={() => decide(a, true)}>
                        Confirm
                      </button>
                      <button className="btn-secondary !py-1.5" onClick={() => decide(a, false)}>
                        Cancel
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Composer */}
        <div className={clsx("border-t border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900", full ? "px-4 py-3 sm:px-6" : "px-3 py-2.5")}>
          <form
            className="mx-auto max-w-3xl"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            {image && (
              <div className="mb-2 flex items-center gap-2">
                <div className="relative">
                  <img src={image.previewUrl} alt="Attachment preview" className="h-16 w-16 rounded-lg border border-slate-200 object-cover dark:border-slate-700" />
                  <button
                    type="button"
                    onClick={() => setImage(null)}
                    className="absolute -right-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full bg-slate-900 text-white shadow hover:bg-rose-600"
                    aria-label="Remove image"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
                <p className="text-xs text-slate-500">Photo attached — add a note or just send it.</p>
              </div>
            )}
            <div className="flex items-end gap-1.5 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm transition focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-500/10 dark:border-slate-700 dark:bg-slate-950">
              <input
                ref={fileRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/gif"
                className="hidden"
                onChange={(e) => pickFile(e.target.files?.[0])}
              />
              <button
                type="button"
                className="rounded-xl p-2 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                onClick={() => fileRef.current?.click()}
                disabled={streaming}
                title="Attach a photo"
                aria-label="Attach a photo"
              >
                <Paperclip className="h-4 w-4" />
              </button>
              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onPaste={(e) => {
                  const f = Array.from(e.clipboardData.files).find((x) => x.type.startsWith("image/"));
                  if (f) {
                    e.preventDefault();
                    pickFile(f);
                  }
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    send(input);
                  }
                }}
                placeholder={mic.listening ? "Listening…" : status === "escalated" ? "Message the support team…" : "Ask anything, in any language…"}
                className="max-h-44 flex-1 resize-none bg-transparent px-1.5 py-1.5 text-sm outline-none placeholder:text-slate-400"
                maxLength={4000}
                autoFocus
              />
              {mic.supported && !streaming && (
                <button
                  type="button"
                  onClick={() => {
                    if (mic.listening) mic.stop();
                    else {
                      baseInputRef.current = input;
                      mic.start();
                    }
                  }}
                  className={clsx(
                    "relative rounded-xl p-2 transition",
                    mic.listening ? "bg-rose-500 text-white" : "text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:hover:bg-slate-800 dark:hover:text-slate-200",
                  )}
                  title={mic.listening ? "Stop listening" : "Speak your message"}
                  aria-pressed={mic.listening}
                >
                  {mic.listening && <span className="absolute inset-0 animate-ping rounded-xl bg-rose-400 opacity-40" />}
                  <Mic className="relative h-4 w-4" />
                </button>
              )}
              {streaming ? (
                <button type="button" className="btn-secondary !p-2" onClick={() => abortRef.current?.abort()} title="Stop">
                  <Square className="h-4 w-4" />
                </button>
              ) : (
                <button type="submit" className="btn-primary !rounded-xl !p-2" style={brandStyle} disabled={!input.trim() && !image} title="Send (Enter)">
                  <ArrowUp className="h-4 w-4" />
                </button>
              )}
            </div>
            <p className="mt-1.5 text-center text-[11px] text-slate-400">
              {full ? "Enter to send · Shift+Enter for a new line · AI answers can be wrong — check the sources" : "Powered by SupportDesk AI"}
            </p>
          </form>
        </div>
      </main>

      {/* Side panel: orders & memory */}
      {full && showPanel && (
        <aside className="hidden w-80 shrink-0 flex-col border-l border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:flex">
          <div className="p-3">
            <div className="flex rounded-lg bg-slate-100 p-0.5 dark:bg-slate-800">
              {(
                [
                  { key: "orders", label: "Orders", icon: PackageCheck },
                  { key: "memory", label: "Memory", icon: Brain },
                ] as const
              ).map((t) => (
                <button
                  key={t.key}
                  onClick={() => setPanel(t.key)}
                  className={clsx(
                    "flex flex-1 items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium transition",
                    panel === t.key ? "bg-white text-slate-900 shadow-sm dark:bg-slate-950 dark:text-white" : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200",
                  )}
                >
                  <t.icon className="h-3.5 w-3.5" /> {t.label}
                  {t.key === "orders" && orders && <span className="opacity-60">{orders.length}</span>}
                </button>
              ))}
            </div>
          </div>

          {panel === "memory" ? (
            <MemoryPanel refreshKey={memoryKey} />
          ) : (
            <>
              <div className="scrollbar-thin flex-1 space-y-2.5 overflow-y-auto px-3 pb-4">
                {orders === null && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-28" />)}
                {orders?.length === 0 && <EmptyState icon={<PackageCheck className="h-5 w-5" />} title="No orders yet" />}
                {orders?.map((o) => (
                  <div key={o.id} className="rounded-xl border border-slate-200 p-3 transition hover:border-brand-300 dark:border-slate-800 dark:hover:border-brand-700">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-xs font-semibold">{o.order_number}</span>
                      <StatusBadge status={o.status} />
                    </div>
                    <p className="mt-1.5 truncate text-sm">{o.items.map((i) => i.name).join(", ")}</p>
                    <div className="mt-1 flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                      <span>{formatDate(o.placed_at)}</span>
                      <span className="font-medium text-slate-700 dark:text-slate-200">
                        {o.currency} {Number(o.total_amount).toFixed(2)}
                      </span>
                    </div>
                    {o.final_sale && <p className="mt-1 text-[11px] font-medium text-amber-600">Final sale</p>}
                    <div className="mt-2.5 flex gap-1.5">
                      <button className="btn-secondary flex-1 !px-2 !py-1 text-xs" disabled={streaming} onClick={() => send(`Where is my order ${o.order_number}?`)}>
                        <Truck className="h-3.5 w-3.5" /> Track
                      </button>
                      <button className="btn-secondary flex-1 !px-2 !py-1 text-xs" disabled={streaming} onClick={() => send(`Can I return ${o.order_number} for a refund?`)}>
                        <RotateCcw className="h-3.5 w-3.5" /> Return?
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              <div className="border-t border-slate-200 p-3 dark:border-slate-800">
                <button className="btn-ghost w-full text-xs" disabled={streaming} onClick={() => send("I'd like to talk to a human agent please")}>
                  <Headset className="h-4 w-4" /> Talk to a human
                </button>
              </div>
            </>
          )}
          <div className="flex items-center gap-1.5 border-t border-slate-200 px-4 py-2 text-[11px] text-slate-400 dark:border-slate-800">
            <ShieldCheck className="h-3.5 w-3.5" /> Order tools only ever see your own orders
          </div>
        </aside>
      )}

      <CsatModal open={csatOpen} onClose={() => setCsatOpen(false)} onSubmit={endChat} />

      <Modal open={feedbackFor !== null} onClose={() => setFeedbackFor(null)} title="What went wrong?">
        <div className="mb-3 flex flex-wrap gap-2">
          {["Incorrect", "Not helpful", "Missing sources", "Too vague"].map((t) => (
            <button key={t} className="btn-secondary !py-1 text-xs" onClick={() => setFeedbackText(t)}>
              {t}
            </button>
          ))}
        </div>
        <textarea className="input h-24 resize-none" placeholder="Tell us more (optional)" value={feedbackText} onChange={(e) => setFeedbackText(e.target.value)} />
        <div className="mt-4 flex justify-end gap-2">
          <button className="btn-secondary" onClick={() => setFeedbackFor(null)}>
            <X className="h-4 w-4" /> Cancel
          </button>
          <button
            className="btn-primary"
            onClick={() => {
              if (feedbackFor) rate(feedbackFor, -1, feedbackText || undefined);
              setFeedbackFor(null);
            }}
          >
            Send feedback
          </button>
        </div>
      </Modal>
    </div>
  );
}
