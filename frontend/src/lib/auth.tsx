import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, isWidgetMode, loadSession, saveSession, setUnauthorizedHandler, type Session } from "./api";

interface AuthValue {
  session: Session | null;
  login: (companySlug: string, email: string, password: string) => Promise<Session>;
  guestLogin: (companySlug: string, name?: string) => Promise<Session>;
  logout: () => void;
  isStaff: boolean;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(loadSession);

  const logout = useCallback(() => {
    saveSession(null);
    setSession(null);
    if (!isWidgetMode()) window.location.hash = "#/login";
  }, []);

  useEffect(() => setUnauthorizedHandler(logout), [logout]);

  const adopt = useCallback((s: Session) => {
    saveSession(s);
    setSession(s);
    return s;
  }, []);

  const login = useCallback(
    async (companySlug: string, email: string, password: string) => {
      const res = await api.login(companySlug, email, password);
      return adopt({ token: res.access_token, role: res.role, email, companySlug });
    },
    [adopt],
  );

  const guestLogin = useCallback(
    async (companySlug: string, name?: string) => {
      const res = await api.guest(companySlug, name);
      return adopt({ token: res.access_token, role: res.role, email: name?.trim() || "Guest", companySlug });
    },
    [adopt],
  );

  const value = useMemo(
    () => ({
      session,
      login,
      guestLogin,
      logout,
      isStaff: session?.role === "admin" || session?.role === "agent",
    }),
    [session, login, guestLogin, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
