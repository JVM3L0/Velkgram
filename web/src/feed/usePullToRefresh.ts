import { animate, type MotionValue, useMotionValue } from "motion/react";
import { useEffect, useRef, useState } from "react";

import { spring } from "../motion/springs";
import { useMotion } from "../motion/useMotion";

export const THRESHOLD = 64; // px of pull (after resistance) that triggers a refresh
export const MAX_PULL = 110;
export const HOLD = 56; // where the indicator rests while refreshing
const RESISTANCE = 0.5;

export interface PullState {
  /** The indicator's travel in px: 0 at rest, up to MAX_PULL. */
  pull: MotionValue<number>;
  refreshing: boolean;
}

/**
 * Pull down at the top of the page to refresh, as on a phone. The finger drags the indicator with
 * resistance; past the threshold a release refreshes and the indicator rests until it is done,
 * then springs back. The page scrolls normally otherwise (and nothing happens on a mouse).
 */
export function usePullToRefresh(onRefresh: () => Promise<unknown>, enabled = true): PullState {
  const pull = useMotionValue(0);
  const [refreshing, setRefreshing] = useState(false);
  const { reduced } = useMotion();
  const refresh = useRef(onRefresh);
  useEffect(() => {
    refresh.current = onRefresh;
  });
  const busy = useRef(false);

  useEffect(() => {
    if (!enabled) return;
    let startY: number | null = null;
    const settle = (to: number) => animate(pull, to, reduced ? { duration: 0 } : spring("spatial", "default"));

    const onStart = (e: TouchEvent) => {
      const touch = e.touches[0];
      const blocked = busy.current || document.querySelector("dialog[open]");
      startY = window.scrollY <= 0 && touch && !blocked ? touch.clientY : null;
    };
    const onMove = (e: TouchEvent) => {
      const touch = e.touches[0];
      if (startY === null || !touch) return;
      const dy = touch.clientY - startY;
      if (dy <= 0 || window.scrollY > 0) {
        if (pull.get() !== 0) pull.set(0);
        return;
      }
      if (e.cancelable) e.preventDefault(); // the page does not scroll (or reload) under the pull
      pull.set(Math.min(dy * RESISTANCE, MAX_PULL));
    };
    const onEnd = async () => {
      if (startY === null) return;
      startY = null;
      if (pull.get() < THRESHOLD) {
        void settle(0);
        return;
      }
      busy.current = true;
      setRefreshing(true);
      void settle(HOLD);
      try {
        await refresh.current();
      } finally {
        busy.current = false;
        setRefreshing(false);
        void settle(0);
      }
    };

    window.addEventListener("touchstart", onStart, { passive: true });
    window.addEventListener("touchmove", onMove, { passive: false });
    window.addEventListener("touchend", onEnd);
    window.addEventListener("touchcancel", onEnd);
    return () => {
      window.removeEventListener("touchstart", onStart);
      window.removeEventListener("touchmove", onMove);
      window.removeEventListener("touchend", onEnd);
      window.removeEventListener("touchcancel", onEnd);
    };
  }, [enabled, pull, reduced]);

  return { pull, refreshing };
}
