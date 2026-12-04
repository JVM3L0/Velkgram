import { motion } from "motion/react";
import type { ReactNode } from "react";

import { useMotion } from "../motion/useMotion";

const STAGGER_S = 0.03;
const STAGGER_MAX = 8;

/** A list item that enters on the default spatial and effects springs, one after another. */
export function RevealItem({ index, className, children }: { index: number; className?: string; children: ReactNode }) {
  const { transition, distance } = useMotion();
  const delay = Math.min(index, STAGGER_MAX) * STAGGER_S;
  return (
    <motion.li
      className={className}
      initial={{ opacity: 0, y: distance(16) }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        y: { ...transition("spatial", "default"), delay },
        opacity: { ...transition("effects", "default"), delay },
      }}
    >
      {children}
    </motion.li>
  );
}
