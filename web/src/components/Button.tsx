import { motion } from "motion/react";
import type { ComponentProps } from "react";

import { useMotion } from "../motion/useMotion";

// Numbers, not CSS variables: Motion interpolates numeric radii (--shape-lg and --shape-xs).
const RADIUS_REST = 16;
const RADIUS_PRESSED = 4;

type Variant = "filled" | "tonal" | "text";

const STYLES: Record<Variant, string> = {
  filled: "bg-primary-container text-on-primary-container",
  tonal: "bg-surface-container-high text-on-surface",
  text: "bg-transparent text-primary",
};

type Props = ComponentProps<typeof motion.button> & { variant?: Variant };

/**
 * An expressive button: its corner follows the state, from the large radius at rest to the small
 * one while pressed, on the fast spatial spring. The press also squeezes the button a little.
 */
export function Button({ variant = "filled", className = "", children, ...rest }: Props) {
  const { transition, reduced } = useMotion();
  return (
    <motion.button
      type="button"
      {...rest}
      className={`min-h-10 cursor-pointer px-6 text-[length:var(--type-label-lg)] font-medium disabled:opacity-60 ${STYLES[variant]} ${className}`}
      initial={false}
      style={{ borderRadius: RADIUS_REST }}
      whileTap={{ borderRadius: RADIUS_PRESSED, scale: reduced ? 1 : 0.97 }}
      transition={transition("spatial", "fast")}
    >
      {children}
    </motion.button>
  );
}
