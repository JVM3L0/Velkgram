import { motion } from "motion/react";
import { type MouseEvent, useEffect, useRef, useState } from "react";
import { useHref, useNavigate } from "react-router-dom";

import { useMotion } from "../motion/useMotion";

export const NAVIGATE_AFTER_MS = 260;

const HEART =
  "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z";

/**
 * "Acompanhar": a tonal circle with a heart. The tap fills the heart and squeezes the circle into
 * a rounded square (it springs back with a little overshoot), then the wish form opens (in the app, no page load). A plain
 * click is held for a moment so the fill is seen; a modified one (new tab) goes straight away.
 * Whether an offer is already followed is not in the API yet, so the heart always starts empty.
 */
export function FollowButton({ href }: { href: string }) {
  const { transition, reduced } = useMotion();
  const [followed, setFollowed] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []); // leaving the page cancels the pending open
  const navigate = useNavigate();
  const target = useHref(href);

  function go(e: MouseEvent<HTMLAnchorElement>) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    setFollowed(true);
    timer.current = setTimeout(() => navigate(href), reduced ? 0 : NAVIGATE_AFTER_MS);
  }

  return (
    <motion.a
      className="button circle tonal"
      href={target}
      aria-label="Acompanhar"
      title="Acompanhar"
      onClick={go}
      whileTap={{ borderRadius: "30%", scale: reduced ? 1 : 0.88 }}
      transition={transition("spatial", "fast")}
    >
      <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" data-followed={followed ? "" : undefined}>
        <motion.path
          d={HEART}
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinejoin="round"
          initial={false}
          animate={{ fill: followed ? "currentColor" : "rgba(0,0,0,0)" }}
          transition={transition("effects", "fast")}
        />
      </svg>
    </motion.a>
  );
}
