import { ArrowRight, BookOpenCheck, Headset, LayoutDashboard, Lock, ShieldCheck, User, Workflow } from "lucide-react";
import { useState } from "react";
import { Logo } from "../components/TopBar";
import { useAuth } from "../lib/auth";
import { Spinner, ThemeToggle, navigate } from "../lib/ui";

const DEMO = [
  { label: "Customer", email: "alice@acme-demo.com", icon: User, hint: "Chat, orders, tickets" },
  { label: "Support agent", email: "agent@acme-demo.com", icon: Headset, hint: "Inbox & handoffs" },
  { label: "Admin", email: "admin@acme-demo.com", icon: LayoutDashboard, hint: "Dashboard & knowledge base" },
];

const FEATURES = [
  { icon: BookOpenCheck, title: "Grounded answers", text: "Every reply cites the policy document and page it came from." },
  { icon: Workflow, title: "Real actions", text: "Looks up orders and refund eligibility; asks before acting." },
  { icon: Headset, title: "Human handoff", text: "Escalates angry or unsure conversations to your team." },
  { icon: ShieldCheck, title: "Tenant isolation", text: "Each company's data is scoped on every query." },
];

export default function LoginPage() {
  const { login } = useAuth();
  const [company, setCompany] = useState("acme");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e?: React.FormEvent, override?: { email: string }) => {
    e?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const s = await login(company.trim(), (override?.email ?? email).trim(), override ? "password123" : password);
      navigate(s.role === "customer" ? "/chat" : "/admin");
    } catch (err) {
      setError((err as Error).message === "Invalid credentials" ? "Incorrect company, email or password." : (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-full lg:grid-cols-2">
      {/* Brand panel */}
      <div className="relative hidden overflow-hidden bg-slate-950 p-12 text-white lg:flex lg:flex-col">
        <div className="absolute -left-32 -top-32 h-96 w-96 rounded-full bg-brand-600/40 blur-3xl" />
        <div className="absolute -bottom-40 right-0 h-[28rem] w-[28rem] rounded-full bg-violet-600/30 blur-3xl" />
        <div className="relative">
          <Logo />
        </div>
        <div className="relative my-auto max-w-md py-10">
          <h2 className="text-4xl font-semibold leading-tight tracking-tight">
            Resolve 2,000 tickets a day — <span className="bg-gradient-to-r from-brand-300 to-violet-300 bg-clip-text text-transparent">without the queue.</span>
          </h2>
          <p className="mt-4 text-slate-300">An AI support agent that answers from your policies, checks real order data, and knows when to hand off to a human.</p>
          <div className="mt-10 grid grid-cols-2 gap-4">
            {FEATURES.map((f) => (
              <div key={f.title} className="rounded-xl border border-white/10 bg-white/5 p-4 backdrop-blur">
                <f.icon className="h-5 w-5 text-brand-300" />
                <p className="mt-2 text-sm font-medium">{f.title}</p>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{f.text}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Form */}
      <div className="flex flex-col">
        <div className="flex items-center justify-between p-5">
          <div className="lg:invisible">
            <Logo />
          </div>
          <ThemeToggle />
        </div>
        <div className="flex flex-1 items-center justify-center px-6 pb-12">
          <div className="w-full max-w-sm">
            <h1 className="text-2xl font-semibold tracking-tight">Welcome back</h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Sign in to your workspace</p>

            <form className="mt-8 space-y-4" onSubmit={submit}>
              <div>
                <label className="label" htmlFor="company">Workspace</label>
                <input id="company" className="input" value={company} onChange={(e) => setCompany(e.target.value)} required />
              </div>
              <div>
                <label className="label" htmlFor="email">Email</label>
                <input id="email" type="email" className="input" placeholder="you@company.com" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
              </div>
              <div>
                <label className="label" htmlFor="password">Password</label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input id="password" type="password" className="input pl-9" value={password} onChange={(e) => setPassword(e.target.value)} required />
                </div>
              </div>
              {error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-950 dark:text-rose-300">{error}</p>}
              <button className="btn-primary w-full !py-2.5" disabled={busy}>
                {busy ? <Spinner /> : <>Sign in <ArrowRight className="h-4 w-4" /></>}
              </button>
            </form>

            <div className="mt-8">
              <div className="flex items-center gap-3 text-xs text-slate-400">
                <div className="h-px flex-1 bg-slate-200 dark:bg-slate-800" />
                Try a demo account
                <div className="h-px flex-1 bg-slate-200 dark:bg-slate-800" />
              </div>
              <div className="mt-4 grid gap-2">
                {DEMO.map((d) => (
                  <button
                    key={d.email}
                    disabled={busy}
                    onClick={() => {
                      setCompany("acme");
                      submit(undefined, { email: d.email });
                    }}
                    className="group flex items-center gap-3 rounded-xl border border-slate-200 p-3 text-left transition hover:border-brand-300 hover:bg-brand-50/50 dark:border-slate-800 dark:hover:border-brand-700 dark:hover:bg-brand-950/30"
                  >
                    <div className="rounded-lg bg-slate-100 p-2 text-slate-600 group-hover:bg-brand-600 group-hover:text-white dark:bg-slate-800 dark:text-slate-300">
                      <d.icon className="h-4 w-4" />
                    </div>
                    <div className="flex-1">
                      <p className="text-sm font-medium">{d.label}</p>
                      <p className="text-xs text-slate-500">{d.hint}</p>
                    </div>
                    <ArrowRight className="h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-500" />
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
