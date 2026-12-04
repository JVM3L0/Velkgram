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
export interface Selection {
  start: number;
  end: number;
}

// One cell is a shape (1.125rem) and the gap after it (0.0625rem), as in the stylesheet.
const PITCH_REM = 1.1875;

export function PasswordShapes({
  length,
  hidden,
  focused,
  selection,
}: {
  length: number;
  hidden: boolean;
  focused: boolean;
  /** The input's selection, in characters: a range highlights its shapes, an empty one is the caret. */
  selection: Selection;
}) {
  const { transition, distance, reduced } = useMotion();
  const [order] = useState(() => shuffled(SHAPES.length));
  const row = useRef<HTMLDivElement>(null);
  const caret = useRef<HTMLSpanElement>(null);
  const start = Math.min(selection.start, length);
  const end = Math.min(selection.end, length);
  const collapsed = start === end;

  // Keep the caret (or the end of a range) in view when the row scrolls.
  useEffect(() => {
    const box = row.current;
    if (!box) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const at = end * PITCH_REM * rem;
    if (at < box.scrollLeft) box.scrollLeft = at;
    else if (at > box.scrollLeft + box.clientWidth - 8) box.scrollLeft = at - box.clientWidth + 8;
  }, [end, length, focused]);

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
      <div className="pw-inner">
        <AnimatePresence initial={false}>
          {Array.from({ length }, (_, i) => {
            const draw = SHAPES[order[i % order.length] as number] as (c: string) => ReactNode;
            const fill = FILLS[i % FILLS.length] as string;
            return (
              <motion.svg
                key={i}
                className="pw-shape"
                data-selected={i >= start && i < end ? "" : undefined}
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
        {focused && collapsed ? (
          // The input's own caret would sit where its (transparent) dots end, not at the shapes,
          // so the caret is drawn here, between the shapes. The blink is a plain keyframe loop:
          // it is not a movement.
          <motion.span
            ref={caret}
            className="pw-caret"
            style={{ insetInlineStart: `${start * PITCH_REM}rem` }}
            animate={{ opacity: reduced ? 1 : [1, 1, 0, 0] }}
            transition={{ repeat: Infinity, duration: 1, times: [0, 0.5, 0.5, 1], ease: "linear" }}
          />
        ) : null}
      </div>
    </motion.div>
  );
}
