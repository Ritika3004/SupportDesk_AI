import { useEffect, useState } from "react";

// Reference data-viz palette: categorical slots in FIXED order, light & dark steps.
export const CATEGORICAL = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"],
};
export const CHART_CHROME = {
  light: { grid: "#e2e8f0", axis: "#64748b", surface: "#ffffff", cursor: "#f1f5f9" },
  dark: { grid: "#1e293b", axis: "#94a3b8", surface: "#0f172a", cursor: "#1e293b80" },
};

export function useIsDark() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    const obs = new MutationObserver(() => setDark(document.documentElement.classList.contains("dark")));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => obs.disconnect();
  }, []);
  return dark;
}
