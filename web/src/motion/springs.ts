import type { Transition } from "motion/react";

/**
 * The Material 3 spring tokens (Material Components for Android, Motion.md): a damping ratio and a
 * stiffness per token. Spatial springs move or resize (a little overshoot, ratio 0.9); effects
 * springs change colour or opacity and never overshoot (ratio 1). The speed follows the size or
 * the distance: fast for switches and buttons, default for sheets and cards, slow for full screens.
 *
 * Every animation in the app takes its transition from here: no ad-hoc durations or easing.
 */
export type Speed = "fast" | "default" | "slow";
export type Kind = "spatial" | "effects";

interface Token {
  readonly ratio: number;
  readonly stiffness: number;
}

export const TOKENS: Record<Kind, Record<Speed, Token>> = {
  spatial: {
    fast: { ratio: 0.9, stiffness: 1400 },
    default: { ratio: 0.9, stiffness: 700 },
    slow: { ratio: 0.9, stiffness: 300 },
  },
  effects: {
    fast: { ratio: 1, stiffness: 3800 },
    default: { ratio: 1, stiffness: 1600 },
    slow: { ratio: 1, stiffness: 800 },
  },
};

/** Motion takes an absolute damping; Android's ratio assumes a mass of 1: c = 2 * ratio * sqrt(k). */
export function damping({ ratio, stiffness }: Token): number {
  return 2 * ratio * Math.sqrt(stiffness);
}

export function spring(kind: Kind, speed: Speed): Transition {
  const token = TOKENS[kind][speed];
  return { type: "spring", stiffness: token.stiffness, damping: damping(token), mass: 1 };
}

/** What a reduced-motion user gets instead of any spring: the end state at once. */
export const INSTANT: Transition = { duration: 0 };
