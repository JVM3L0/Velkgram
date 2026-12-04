import { motion } from "motion/react";
import type { ComponentProps } from "react";

import { useMotion } from "../motion/useMotion";

/**
 * A link that looks like the stylesheet's button and answers a touch with its shape: the corners
 * tighten and the whole button squeezes a little, on the fast spatial spring.
 */
export function PressLink({ children, ...rest }: ComponentProps<typeof motion.a>) {
  const { transition, reduced } = useMotion();
  return (
    <motion.a
      {...rest}
      whileTap={{ borderRadius: "0.375rem", scale: reduced ? 1 : 0.95 }}
      transition={transition("spatial", "fast")}
    >
      {children}
    </motion.a>
  );
}
