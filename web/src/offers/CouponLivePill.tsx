import { AnimatePresence, motion } from "motion/react";

import { Icon } from "../components/Icon";
import { useMotion } from "../motion/useMotion";

export function couponLiveLabel(count: number, capped: boolean): string {
  const shown = capped ? `${count}+` : String(count);
  return count === 1 && !capped ? "1 novo cupom" : `${shown} novos cupons`;
}

/** The coupons page's pill: coupons that arrived after the list was loaded; the tap shows them. */
export function CouponLivePill({ count, capped, onShow }: { count: number; capped: boolean; onShow: () => void }) {
  const { transition, distance } = useMotion();
  return (
    <div className="live" role="status" aria-live="polite">
      <AnimatePresence>
        {count > 0 ? (
          <motion.button
            key="pill"
            type="button"
            className="live-pill"
            onClick={onShow}
            initial={{ opacity: 0, y: distance(-16) }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: distance(-16) }}
            transition={{ y: transition("spatial", "default"), opacity: transition("effects", "fast") }}
          >
            <Icon name="arrow_upward" />
            <motion.span
              key={`${count}-${capped}`}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={transition("effects", "fast")}
            >
              {couponLiveLabel(count, capped)}
            </motion.span>
          </motion.button>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
