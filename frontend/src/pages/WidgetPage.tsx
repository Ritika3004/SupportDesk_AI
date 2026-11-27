import { ArrowRight, MessagesSquare, X } from "lucide-react";
import { useEffect, useState } from "react";
import ChatView from "../components/ChatView";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Spinner } from "../lib/ui";

const close = () => window.parent?.postMessage({ type: "supportdesk:close" }, "*");

/** Compact chat for embedding in an iframe: #/widget?company=acme&color=%234f46e5&title=Help */
export default function WidgetPage({ route }: { route: string }) {
  const params = new URLSearchParams(route.split("?")[1] ?? "");
  const company = params.get("company") || "acme";
  const color = /^#[0-9a-f]{3,8}$/i.test(params.get("color") ?? "") ? params.get("color")! : "#4f46e5";
  const title = params.get("title") || undefined;
  const { session, guestLogin } = useAuth();
  const [companyName, setCompanyName] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const embedded = window.parent !== window;

  useEffect(() => {
    api
      .publicCompany(company)
      .then((c) => setCompanyName(c.name))
      .catch(() => setMissing(true));
  }, [company]);

  // A widget session for another company is not reusable.
  const validSession = session && session.companySlug === company ? session : null;

  const start = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await guestLogin(company, name);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (validSession)
    return (
      <div className="flex h-full flex-col bg-white dark:bg-slate-950">
        <ChatView variant="widget" brandColor={color} companyName={companyName ?? undefined} title={title} onClose={embedded ? close : undefined} />
      </div>
    );

  return (
    <div className="flex h-full flex-col bg-white dark:bg-slate-950">
      <div className="relative px-5 pb-10 pt-6 text-white" style={{ background: color }}>
        {embedded && (
          <button className="absolute right-3 top-3 rounded-lg p-2 text-white/90 hover:bg-white/15" onClick={close} aria-label="Close chat">
            <X className="h-4 w-4" />
          </button>
        )}
        <div className="grid h-11 w-11 place-items-center rounded-xl bg-white/20">
          <MessagesSquare className="h-5 w-5" />
        </div>
        <h1 className="mt-4 text-xl font-semibold">{title || "Hi there 👋"}</h1>
        <p className="mt-1 text-sm text-white/85">
          {missing ? "This chat isn't available right now." : `Questions about your ${companyName ?? ""} order? We're here 24/7.`}
        </p>
      </div>
      <div className="-mt-6 px-4">
        <form onSubmit={start} className="card p-4 shadow-lg">
          <p className="text-sm font-medium">Start a conversation</p>
          <p className="mt-0.5 text-xs text-slate-500">Our AI assistant usually replies instantly, and a human can join anytime.</p>
          <label className="label mt-4" htmlFor="sd-name">
            Your name (optional)
          </label>
          <input id="sd-name" className="input" placeholder="e.g. Sam" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} />
          {error && <p className="mt-2 text-xs text-rose-600">{error}</p>}
          <button className="btn-primary mt-4 w-full" style={{ background: color }} disabled={busy || missing}>
            {busy ? <Spinner /> : <>Start chat <ArrowRight className="h-4 w-4" /></>}
          </button>
        </form>
      </div>
      <p className="mt-auto pb-3 text-center text-[11px] text-slate-400">Powered by SupportDesk AI</p>
    </div>
  );
}
