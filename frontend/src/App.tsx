import { useEffect } from "react";
import { isWidgetMode } from "./lib/api";
import { useAuth } from "./lib/auth";
import { navigate, useHashRoute } from "./lib/ui";
import AdminLayout from "./pages/admin/AdminLayout";
import ChatPage from "./pages/ChatPage";
import LoginPage from "./pages/LoginPage";
import WidgetPage from "./pages/WidgetPage";

export default function App() {
  const { session, isStaff } = useAuth();
  const route = useHashRoute();
  const widget = isWidgetMode();

  useEffect(() => {
    if (widget) return;
    if (!session && route !== "/login") navigate("/login");
    else if (session && (route === "/" || route === "/login")) navigate(isStaff ? "/admin" : "/chat");
    else if (session && !isStaff && route.startsWith("/admin")) navigate("/chat");
  }, [session, isStaff, route, widget]);

  if (widget) return <WidgetPage route={route} />;
  if (!session) return <LoginPage />;
  if (route.startsWith("/admin") && isStaff) return <AdminLayout route={route} />;
  return <ChatPage />;
}
