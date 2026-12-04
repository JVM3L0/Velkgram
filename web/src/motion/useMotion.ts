import { useMemo, useSyncExternalStore } from "react";

import { INSTANT, type Kind, type Speed, spring } from "./springs";

const QUERY = "(prefers-reduced-motion: reduce)";

function subscribe(onChange: () => void): () => void {
  const media = window.matchMedia(QUERY);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

const snapshot = () => window.matchMedia(QUERY).matches;

/** Whether the user asked the system for less motion; follows changes while the app is open. */
export function usePrefersReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}

/**
 * The transitions a component animates with. With `prefers-reduced-motion` every transition is
 * instant and `distance` is 0, so nothing translates or scales; colour and opacity still change.
 */
export function useMotion() {
  const reduced = usePrefersReducedMotion();
  return useMemo(
    () => ({
      reduced,
      transition: (kind: Kind, speed: Speed) => (reduced ? INSTANT : spring(kind, speed)),
      /** A travel distance in px, zero when motion is reduced. */
      distance: (px: number) => (reduced ? 0 : px),
    }),
    [reduced],
  );
}
