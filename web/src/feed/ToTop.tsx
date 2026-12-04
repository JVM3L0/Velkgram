import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";

import { Icon } from "../components/Icon";
import { useMotion } from "../motion/useMotion";

const SCREENS = 2; // shown after about two screens of scrolling, as on the old server-rendered pages

/** "Voltar ao topo": pops in on the fast spatial spring once the user is far down the list. */
export function ToTop() {
  const { transition, distance, reduced } = useMotion();
  const [far, setFar] = useState(false);

  useEffect(() => {
    const sync = () => setFar(window.scrollY > window.innerHeight * SCREENS);
    sync();
    window.addEventListener("scroll", sync, { passive: true });
    return () => window.removeEventListener("scroll", sync);
  }, []);

  return (
    <AnimatePresence>
      {far ? (
        <motion.button
          key="top"
          type="button"
          className="top-fab"
          aria-label="Voltar ao topo"
          title="Voltar ao topo"
          onClick={() => {
            window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
            // The button leaves at the top: hand focus to the page start so it is not lost.
            const main = document.querySelector("main");
            if (main instanceof HTMLElement) {
              main.setAttribute("tabindex", "-1");
              main.focus({ preventScroll: true });
            }
          }}
          initial={{ opacity: 0, scale: distance(0.4) || 1, y: distance(24) }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: distance(0.4) || 1, y: distance(24) }}
          transition={{ scale: transition("spatial", "fast"), y: transition("spatial", "fast"), opacity: transition("effects", "fast") }}
        >
          <Icon name="arrow_upward" />
        </motion.button>
      ) : null}
    </AnimatePresence>
  );
}
