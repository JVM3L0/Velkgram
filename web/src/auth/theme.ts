import { useEffect } from "react";

import type { Theme } from "../api/types";

/** The old pages stylesheet themes through a class on `<body>`: none follows the system. */
export function applyTheme(theme: Theme): void {
  document.body.classList.remove("light", "dark");
  if (theme !== "system") document.body.classList.add(theme);
}

export function useApplyTheme(theme: Theme | undefined): void {
  useEffect(() => {
    if (theme) applyTheme(theme);
  }, [theme]);
}
