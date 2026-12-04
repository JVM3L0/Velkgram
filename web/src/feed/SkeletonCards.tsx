import { motion } from "motion/react";

import { useMotion } from "../motion/useMotion";

/** Placeholder cards while the first page loads: the card's own shape, pulsing softly. */
export function SkeletonCards({ count = 4 }: { count?: number }) {
  const { reduced } = useMotion();
  return (
    <>
      {Array.from({ length: count }, (_, i) => (
        <motion.article
          key={i}
          className="offer offer-product offer-skeleton"
          aria-hidden="true"
          // A loading pulse is a plain keyframe loop, not a movement.
          animate={{ opacity: reduced ? 1 : [1, 0.55, 1] }}
          transition={{ repeat: Infinity, duration: 1.6, ease: "easeInOut", delay: i * 0.12 }}
        >
          <div className="offer-media" />
          <div className="offer-body">
            <span className="sk sk-chip" />
            <span className="sk sk-title" />
            <span className="sk sk-price" />
          </div>
        </motion.article>
      ))}
    </>
  );
}
