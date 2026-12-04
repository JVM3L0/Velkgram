import { motion } from "motion/react";

import { useMotion } from "../motion/useMotion";

// The brand palette (velk-brand): sky (Velkgram's colour) and the error pink. The four plain keys
// use `currentColor`: paper on the ink panel (wide screens), ink or paper on the page itself.
const SKY = "#a9d8f5";
const ERROR = "#f2a0a0";

// The five keys of the Velk symbol, in the symbol's own coordinates (viewBox "0 8 48 32"):
// four plain keys in a V and the bottom one in the app's colour.
const KEYS = [
  { x: 0.2, y: 10.0 },
  { x: 10.0, y: 19.8 },
  { x: 19.8, y: 29.6, accent: true },
  { x: 29.6, y: 19.8 },
  { x: 39.4, y: 10.0 },
] as const;

interface Props {
  /** The keys being held down (typing presses them in turn). */
  pressed: number[];
  /** A refused login turns the accent key to the error colour for a moment. */
  failed: boolean;
}

/**
 * The Velk keycaps, alive: each keystroke in the form presses a key (the cap sinks toward its
 * base on the fast spatial spring) and a wrong password flushes the accent key. Decorative.
 */
export function KeycapsHero({ pressed, failed }: Props) {
  const { transition, distance, reduced } = useMotion();
  return (
    <svg className="login-keys" viewBox="-1 7 50 34" aria-hidden="true" focusable="false">
      {KEYS.map((k, i) => {
        const accent = "accent" in k;
        const colour = failed ? ERROR : SKY;
        const sunk = pressed.includes(i);
        return (
          <motion.g
            key={i}
            className={accent ? "key-accent" : undefined}
            initial={{ opacity: 0, y: distance(-14) }}
            animate={{ opacity: 1, y: 0 }}
            transition={{
              y: { ...transition("spatial", "slow"), delay: reduced ? 0 : i * 0.07 },
              opacity: { ...transition("effects", "slow"), delay: reduced ? 0 : i * 0.07 },
            }}
          >
            <motion.rect
              x={k.x}
              y={k.y}
              width={8.4}
              height={8.4}
              rx={2.3}
              initial={false}
              fill={accent ? undefined : "currentColor"}
              animate={accent ? { fill: colour } : undefined}
              fillOpacity={accent ? 1 : 0.5}
              transition={transition("effects", "fast")}
            />
            <motion.rect
              x={k.x + 1.3}
              y={k.y + 0.8}
              width={5.8}
              height={5.4}
              rx={1.5}
              initial={false}
              // `y` here is Motion's translate (in the symbol's units), on top of the rect's own y.
              fill={accent ? undefined : "currentColor"}
              animate={accent ? { fill: colour, y: sunk ? distance(0.9) : 0 } : { y: sunk ? distance(0.9) : 0 }}
              transition={{ y: transition("spatial", "fast"), fill: transition("effects", "fast") }}
            />
          </motion.g>
        );
      })}
    </svg>
  );
}
