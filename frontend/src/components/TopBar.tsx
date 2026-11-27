import clsx from "clsx";
import { ChevronDown, LayoutDashboard, LogOut, MessagesSquare } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../lib/auth";
import { Avatar, Badge, ThemeToggle, useHashRoute } from "../lib/ui";

export function Logo({ compact }: { compact?: boolean }) {
  return (
    <a href="#/" className="flex items-center gap-2">
      <div className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-brand-500 to-violet-600 shadow-sm shadow-brand-600/30">
        <MessagesSquare className="h-4 w-4 text-white" />
      </div>
      {!compact && (
        <span className="text-[15px] font-semibold tracking-tight">
          SupportDesk <span className="text-brand-600 dark:text-brand-400">AI</span>
        </span>
      )}
    </a>
  );
}

export function UserMenu() {
  const { session, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  if (!session) return null;
  return (
    <div className="relative" ref={ref}>
      <button className="flex items-center gap-2 rounded-lg p-1 pr-2 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setOpen((o) => !o)}>
        <Avatar name={session.email} />
        <span className="hidden text-sm font-medium sm:block">{session.email.split("@")[0]}</span>
        <ChevronDown className="h-4 w-4 text-slate-400" />
      </button>
      {open && (
        <div className="card absolute right-0 top-full z-40 mt-1.5 w-60 animate-fade-in p-1.5 shadow-lg">
          <div className="px-2.5 py-2">
            <p className="truncate text-sm font-medium">{session.email}</p>
            <div className="mt-1 flex items-center gap-1.5">
              <Badge tone="violet">{session.role}</Badge>
              <span className="text-xs text-slate-500">{session.companySlug}</span>
            </div>
          </div>
          <div className="my-1 h-px bg-slate-100 dark:bg-slate-800" />
          <button className="btn-ghost w-full !justify-start text-rose-600 dark:text-rose-400" onClick={logout}>
            <LogOut className="h-4 w-4" /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export function TopBar() {
  const { isStaff } = useAuth();
  const route = useHashRoute();
  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center gap-6">
        <Logo />
        {isStaff && (
          <nav className="hidden items-center gap-1 sm:flex">
            {[
              { href: "#/chat", label: "Customer view", icon: MessagesSquare, active: route.startsWith("/chat") },
              { href: "#/admin", label: "Console", icon: LayoutDashboard, active: route.startsWith("/admin") },
            ].map((n) => (
              <a
                key={n.href}
                href={n.href}
                className={clsx(
                  "flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition",
                  n.active ? "bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-white" : "text-slate-500 hover:text-slate-900 dark:hover:text-white",
                )}
              >
                <n.icon className="h-4 w-4" /> {n.label}
              </a>
            ))}
          </nav>
        )}
      </div>
      <div className="flex items-center gap-1">
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
