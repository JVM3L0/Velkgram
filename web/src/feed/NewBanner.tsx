import { AnimatePresence, motion } from "motion/react";

import { useMotion } from "../motion/useMotion";

interface Props {
  count: number;
  capped: boolean;
  onShow: () => void;
}

export function bannerText(count: number, capped: boolean): string {
  const shown = capped ? `${count}+` : String(count);
  return count === 1 && !capped ? "1 oferta nova" : `${shown} ofertas novas`;
}

/** Appears when offers arrived after the list was loaded; the tap shows them. */
export function NewBanner({ count, capped, onShow }: Props) {
  const { transition, distance } = useMotion();
  return (
    <div role="status" aria-live="polite">
    <AnimatePresence>
      {count > 0 ? (
        <motion.button
          key="banner"
          type="button"
          onClick={onShow}
          className="fixed left-1/2 top-16 z-20 min-h-10 -translate-x-1/2 cursor-pointer rounded-[var(--shape-full)] bg-primary-container px-6 text-on-primary-container shadow-lg"
          initial={{ opacity: 0, y: distance(-24) }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: distance(-24) }}
          transition={{
            y: transition("spatial", "default"),
            opacity: transition("effects", "fast"),
          }}
        >
          <motion.span key={`${count}-${capped}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={transition("effects", "fast")}>
            {bannerText(count, capped)}
          </motion.span>
        </motion.button>
      ) : null}
    </AnimatePresence>
    </div>
  );
}
