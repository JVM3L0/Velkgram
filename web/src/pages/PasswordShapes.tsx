import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { useMotion } from "../motion/useMotion";

// Pastel fills from the brand palette (velk-brand): sky, lilac, mint, pink, peach, butter.
const FILLS = ["#a9d8f5", "#cbbaf2", "#a8e0b7", "#f4b3cf", "#f8bfa0", "#f7d78a"];

const star = (points: number, outer: number, inner: number) =>
  Array.from({ length: points * 2 }, (_, i) => {
    const r = i % 2 === 0 ? outer : inner;
    const a = (Math.PI * i) / points - Math.PI / 2;
    return `${(12 + r * Math.cos(a)).toFixed(2)},${(12 + r * Math.sin(a)).toFixed(2)}`;
  }).join(" ");

const ngon = (sides: number, r: number) => star(sides, r, r).split(" ").filter((_, i) => i % 2 === 0).join(" ");

// Shapes in a 24x24 box, drawn with a round-joined stroke of the same colour so the corners soften
// (the Material 3 Expressive shape family: cookie, sunny, burst, diamond, pentagon, arch ...).
const SHAPES: ((fill: string) => ReactNode)[] = [
  (c) => <circle cx="12" cy="12" r="8.5" fill={c} />,
  (c) => <rect x="6" y="6" width="12" height="12" rx="3" transform="rotate(45 12 12)" fill={c} />,
  (c) => <polygon points="12,4 20,12 12,20 4,12" fill={c} />,
  (c) => <polygon points="12,5 20,18.5 4,18.5" fill={c} />,
  (c) => <polygon points={ngon(5, 8.5)} fill={c} />,
  (c) => <polygon points={star(8, 9, 6.6)} fill={c} />,
  (c) => <polygon points={star(12, 9.2, 7.4)} fill={c} />,
  (c) => <path d="M3.5 17 A8.5 8.5 0 0 1 20.5 17 Z" fill={c} />,
  (c) => <path d="M5.5 20 V11.5 A6.5 6.5 0 0 1 18.5 11.5 V20 Z" fill={c} />,
  (c) => <polygon points="8,5 20,5 16,19 4,19" fill={c} />,
  (c) => (
    <g fill={c}>
      {[0, 60, 120, 180, 240, 300].map((deg) => (
        <circle key={deg} cx="12" cy="6.5" r="4" transform={`rotate(${deg} 12 12)`} />
      ))}
      <circle cx="12" cy="12" r="5" />
    </g>
  ),
  (c) => (
    <g fill={c}>
      <circle cx="8.5" cy="8.5" r="4.6" />
      <circle cx="15.5" cy="8.5" r="4.6" />
      <circle cx="8.5" cy="15.5" r="4.6" />
      <circle cx="15.5" cy="15.5" r="4.6" />
      <rect x="7" y="7" width="10" height="10" />
    </g>
  ),
];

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
