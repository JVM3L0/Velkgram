import { formatPrice } from "../lib/format";

const WIDTH = 96;
const HEIGHT = 28;
const PAD = 5;

/** The small price trend of a wish or a store row: a polyline and a dot on the latest price. */
export function Sparkline({ values }: { values: readonly number[] }) {
  const desc = values.length
    ? `${values.length} preços recentes, de ${formatPrice(values[0] as number)} a ${formatPrice(values[values.length - 1] as number)}.`
    : "Sem preços ainda.";
  if (values.length === 0) {
    return (
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} width="100%" role="img" className="sparkline">
        <title>Tendência de preço</title>
        <desc>{desc}</desc>
      </svg>
    );
  }
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const step = values.length > 1 ? (WIDTH - 2 * PAD) / (values.length - 1) : 0;
  const coords = values.map((v, i): [number, number] => [
    values.length > 1 ? PAD + i * step : WIDTH / 2,
    hi === lo ? HEIGHT / 2 : PAD + ((hi - v) / span) * (HEIGHT - 2 * PAD),
  ]);
  const last = coords[coords.length - 1] as [number, number];
  return (
    <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} width="100%" role="img" className="sparkline">
      <title>Tendência de preço</title>
      <desc>{desc}</desc>
      {coords.length > 1 ? (
        <polyline
          points={coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ")}
          fill="none"
          style={{ stroke: "var(--primary)" }}
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      ) : null}
      <circle cx={last[0].toFixed(1)} cy={last[1].toFixed(1)} r="2.5" style={{ fill: "var(--primary)" }} />
    </svg>
  );
}
