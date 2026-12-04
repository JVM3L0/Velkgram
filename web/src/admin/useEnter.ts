import { useMotion } from "../motion/useMotion";

/** Props for a row or card that enters with the default spatial and effects springs. */
export function useEnter() {
  const { transition, distance } = useMotion();
  return {
    initial: { opacity: 0, y: distance(12) },
    animate: { opacity: 1, y: 0 },
    transition: {
      y: transition("spatial", "default"),
      opacity: transition("effects", "default"),
    },
  };
}
