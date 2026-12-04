import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { FILLS, SHAPES } from "./shapes";

import { useMotion } from "../motion/useMotion";

function shuffled(n: number): number[] {
  const order = Array.from({ length: n }, (_, i) => i);
  for (let i = n - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [order[i], order[j]] = [order[j] as number, order[i] as number];
  }
  return order;
}

/**
 * The password as a row of Material shapes, one per character (the lock screen of Caelestia does
 * the same). Purely visual: the real <input> stays underneath for typing, autofill and screen
 * readers, with its text made transparent while the shapes show.
 */
export function PasswordShapes({ length, hidden, focused }: { length: number; hidden: boolean; focused: boolean }) {
  const { transition, distance, reduced } = useMotion();
  const [order] = useState(() => shuffled(SHAPES.length));
  const row = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (row.current) row.current.scrollLeft = row.current.scrollWidth; // keep the newest in view
  }, [length, focused]);

  return (
    <motion.div
      className="pw-shapes"
      ref={row}
      aria-hidden="true"
      data-count={length}
      initial={false}
      animate={{ opacity: hidden ? 0 : 1 }}
      transition={transition("effects", "default")}
    >
      <AnimatePresence initial={false}>
        {Array.from({ length }, (_, i) => {
          const draw = SHAPES[order[i % order.length] as number] as (c: string) => ReactNode;
          const fill = FILLS[i % FILLS.length] as string;
          return (
            <motion.svg
              key={i}
              className="pw-shape"
              viewBox="0 0 24 24"
              stroke={fill}
              strokeWidth="2.4"
              strokeLinejoin="round"
              initial={{ opacity: 0, scale: distance(0) || 1 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: distance(0.5) || 1 }}
              transition={{ scale: transition("spatial", "fast"), opacity: transition("effects", "default") }}
            >
              {draw(fill)}
            </motion.svg>
          );
        })}
      </AnimatePresence>
      {focused ? (
        // The input's own caret would sit where its (transparent) dots end, not after the shapes,
        // so the caret is drawn here. The blink is a plain keyframe loop: it is not a movement.
        <motion.span
          className="pw-caret"
          animate={{ opacity: reduced ? 1 : [1, 1, 0, 0] }}
          transition={{ repeat: Infinity, duration: 1, times: [0, 0.5, 0.5, 1], ease: "linear" }}
        />
      ) : null}
    </motion.div>
  );
}
