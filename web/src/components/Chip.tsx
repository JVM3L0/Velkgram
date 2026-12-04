import { motion } from "motion/react";
import type { ComponentProps } from "react";

import { useMotion } from "../motion/useMotion";

// Numbers, not CSS variables: Motion interpolates numeric radii (the values of --shape-sm and -full).
const RADIUS_SM = 8;
const RADIUS_FULL = 999;

type Props = Omit<ComponentProps<typeof motion.button>, "ref" | "onToggle"> & { selected: boolean };

/** A filter chip: selecting it morphs the corner from rounded to full on the fast spatial spring. */
export function Chip({ selected, children, className = "", ...rest }: Props) {
  const { transition } = useMotion();
  return (
    <motion.button
      type="button"
      role="checkbox"
      aria-checked={selected}
      {...rest}
      className={`min-h-10 cursor-pointer px-4 text-[length:var(--type-label-lg)] ${
        selected ? "bg-primary-container text-on-primary-container" : "border border-outline text-on-surface"
      } ${className}`}
      initial={false}
      animate={{ borderRadius: selected ? RADIUS_FULL : RADIUS_SM }}
      transition={transition("spatial", "fast")}
    >
      {children}
    </motion.button>
  );
}
