import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";

/** Keep in step with public/theme-init.js, which sets data-theme on <html> before first paint. */
const KEY = "arp.theme";

function currentTheme(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

/** The theme and a switch. The choice lives in `data-theme` on <html> (the CSS reads it) and in localStorage. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const toggle = useCallback(() => {
    const next: Theme = theme === "light" ? "dark" : "light";
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* storage blocked: the choice lasts until the tab closes */
    }
    setTheme(next);
  }, [theme]);
  return [theme, toggle];
}
