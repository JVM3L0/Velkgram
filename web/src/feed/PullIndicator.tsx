import { motion, useTransform } from "motion/react";

import { Icon } from "../components/Icon";
import { HOLD, THRESHOLD, type PullState } from "./usePullToRefresh";

/** The circle that follows the finger: an arrow that turns over at the threshold, then a spinner. */
export function PullIndicator({ pull, refreshing }: PullState) {
  const y = useTransform(pull, (v) => v - HOLD); // hidden above the app bar at rest
  const opacity = useTransform(pull, [0, 16, THRESHOLD], [0, 0.6, 1]);
  const turn = useTransform(pull, [0, THRESHOLD], [0, 180]);
  const scale = useTransform(pull, [0, THRESHOLD], [0.6, 1]);
  return (
    <motion.div className="pull-indicator" style={{ y, opacity, scale }} aria-hidden={!refreshing} role="status">
      {refreshing ? (
        <progress className="circle small" aria-label="Atualizando" />
      ) : (
        <motion.span style={{ rotate: turn, display: "inline-flex" }}>
          <Icon name="arrow_downward" />
        </motion.span>
      )}
    </motion.div>
  );
}
