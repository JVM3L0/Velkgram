import { useEffect } from "react";

import type { Theme } from "../api/types";

const DATA_THEME: Record<Theme, string | null> = { system: null, light: "claro", dark: "escuro" };

/** Applies the theme to the document: no attribute follows the system. */
export function applyTheme(theme: Theme): void {
  const value = DATA_THEME[theme];
  if (value === null) delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = value;
}

export function useApplyTheme(theme: Theme | undefined): void {
  useEffect(() => {
    if (theme) applyTheme(theme);
  }, [theme]);
}
