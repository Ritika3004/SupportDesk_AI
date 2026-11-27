import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";
import { enableWidgetSession } from "./lib/api";
import { AuthProvider } from "./lib/auth";
import { ToastProvider } from "./lib/ui";

// The embeddable widget runs in an iframe with its own guest session.
if (window.location.hash.startsWith("#/widget")) enableWidgetSession();

createRoot(document.getElementById("root")!).render(
  <AuthProvider>
    <ToastProvider>
      <App />
    </ToastProvider>
  </AuthProvider>,
);
