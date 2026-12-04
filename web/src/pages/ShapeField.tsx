import { type MotionValue, motion, useMotionValue, useSpring, useTransform } from "motion/react";
import { useEffect } from "react";

import { TOKENS, damping } from "../motion/springs";
import { useMotion } from "../motion/useMotion";
import { FILLS, SHAPES } from "./shapes";

export interface ShapeSpec {
  /** Index into SHAPES. */
  shape: number;
  /** Position of the centre, in % of the field. */
  x: number;
  y: number;
  /** Size in rem. */
  size: number;
  rotate: number;
  /** Index into FILLS, or a literal colour. */
  fill: number | string;
  /** How far (px) the shape drifts toward the pointer: bigger shapes drift less (they are "far"). */
  depth: number;
}

/** The pointer, from -1 to 1 across the window, smoothed by the slow spatial spring. */
export function usePointerParallax(enabled: boolean): { x: MotionValue<number>; y: MotionValue<number> } {
  const rawX = useMotionValue(0);
  const rawY = useMotionValue(0);
  const slow = TOKENS.spatial.slow;
  const config = { stiffness: slow.stiffness, damping: damping(slow), mass: 1 };
  const x = useSpring(rawX, config);
  const y = useSpring(rawY, config);
  useEffect(() => {
    if (!enabled) return;
    const move = (e: PointerEvent) => {
      rawX.set((e.clientX / window.innerWidth) * 2 - 1);
      rawY.set((e.clientY / window.innerHeight) * 2 - 1);
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, [enabled, rawX, rawY]);
  return { x, y };
}

function FieldShape({
  spec,
  index,
  opacity,
  pointer,
}: {
  spec: ShapeSpec;
  index: number;
  opacity: number;
  pointer: { x: MotionValue<number>; y: MotionValue<number> };
}) {
  const { transition, distance, reduced } = useMotion();
  const dx = useTransform(pointer.x, (v) => (reduced ? 0 : v * spec.depth));
  const dy = useTransform(pointer.y, (v) => (reduced ? 0 : v * spec.depth));
  const fill = typeof spec.fill === "number" ? (FILLS[spec.fill % FILLS.length] as string) : spec.fill;
  const draw = SHAPES[spec.shape % SHAPES.length] as (c: string) => React.ReactNode;
  const delay = reduced ? 0 : 0.1 + index * 0.06;
  return (
    <motion.div
      className="field-shape"
      style={{
        insetInlineStart: `${spec.x}%`,
        insetBlockStart: `${spec.y}%`,
        inlineSize: `${spec.size}rem`,
        blockSize: `${spec.size}rem`,
        x: dx,
        y: dy,
      }}
    >
      <motion.svg
        viewBox="0 0 24 24"
        stroke={fill}
        strokeWidth="2.4"
        strokeLinejoin="round"
        initial={{ opacity: 0, scale: distance(0.4) || 1, rotate: spec.rotate - distance(40) }}
        animate={{ opacity, scale: 1, rotate: spec.rotate }}
        transition={{
          scale: { ...transition("spatial", "slow"), delay },
          rotate: { ...transition("spatial", "slow"), delay },
          opacity: { ...transition("effects", "slow"), delay },
        }}
      >
        {draw(fill)}
      </motion.svg>
    </motion.div>
  );
}

/**
 * Big, soft shapes of the Material 3 Expressive family scattered behind a surface, at low
 * opacity, in the brand's pastels. They spring in one after another and drift a little toward
 * the pointer (nothing moves with reduced motion). Decorative.
 */
export function ShapeField({ shapes, opacity }: { shapes: ShapeSpec[]; opacity: number }) {
  const { reduced } = useMotion();
  const pointer = usePointerParallax(!reduced);
  return (
    <div className="shape-field" aria-hidden="true">
      {shapes.map((spec, i) => (
        <FieldShape key={i} spec={spec} index={i} opacity={opacity} pointer={pointer} />
      ))}
    </div>
  );
}

// Around the form: the corners and edges stay busy, the middle (the card) stays quiet.
export const FORM_SHAPES: ShapeSpec[] = [
  { shape: 5, x: 4, y: 6, size: 9, rotate: -10, fill: 0, depth: 10 },
  { shape: 10, x: 74, y: 2, size: 8, rotate: 12, fill: 1, depth: 14 },
  { shape: 2, x: 88, y: 46, size: 6, rotate: 8, fill: 3, depth: 18 },
  { shape: 8, x: 2, y: 64, size: 8, rotate: -14, fill: 2, depth: 12 },
  { shape: 6, x: 64, y: 78, size: 10, rotate: 6, fill: 4, depth: 8 },
  { shape: 3, x: 36, y: 2, size: 4.5, rotate: -8, fill: 5, depth: 22 },
  { shape: 4, x: 22, y: 84, size: 5.5, rotate: 16, fill: 1, depth: 20 },
  { shape: 0, x: 90, y: 86, size: 4, rotate: 0, fill: 0, depth: 24 },
  { shape: 11, x: 10, y: 38, size: 4, rotate: 20, fill: 3, depth: 26 },
];

// On the ink panel: paper-coloured, much fainter, kept away from the keycaps.
export const HERO_SHAPES: ShapeSpec[] = [
  { shape: 10, x: -4, y: -4, size: 10, rotate: 8, fill: "#f6f4f1", depth: 8 },
  { shape: 6, x: 76, y: -6, size: 9, rotate: -6, fill: "#f6f4f1", depth: 10 },
  { shape: 8, x: 80, y: 66, size: 11, rotate: 10, fill: "#f6f4f1", depth: 8 },
  { shape: 2, x: -3, y: 70, size: 8, rotate: -12, fill: "#f6f4f1", depth: 12 },
  { shape: 4, x: 44, y: 88, size: 5, rotate: 14, fill: "#f6f4f1", depth: 18 },
];

// Compact screens: no panel and no shapes behind the text. A few pastel ones frame the keycaps in
// the header and the empty space under the button; the form itself stays clear.
export const HERO_SHAPES_COMPACT: ShapeSpec[] = [
  { shape: 10, x: -8, y: 4, size: 6, rotate: 8, fill: 1, depth: 8 },
  { shape: 5, x: 84, y: -2, size: 5.5, rotate: -10, fill: 0, depth: 10 },
  { shape: 8, x: 88, y: 56, size: 4, rotate: 12, fill: 2, depth: 14 },
  { shape: 2, x: -4, y: 60, size: 4, rotate: -14, fill: 3, depth: 14 },
];
export const FORM_SHAPES_COMPACT: ShapeSpec[] = [
  { shape: 6, x: -6, y: 84, size: 6, rotate: 6, fill: 4, depth: 8 },
  { shape: 4, x: 82, y: 86, size: 5, rotate: -12, fill: 1, depth: 10 },
  { shape: 3, x: 40, y: 93, size: 3.5, rotate: 8, fill: 5, depth: 14 },
];
