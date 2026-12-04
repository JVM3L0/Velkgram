import { useEffect, useRef } from "react";

const NS = "http://www.w3.org/2000/svg";
type Point = [number, number, string, string]; // x, y (viewBox units), date text, price text

interface Parts {
  points: Point[];
  guide: SVGLineElement;
  dot: SVGCircleElement;
}

/**
 * The price chart the API builds (`chart_svg`: three sizes of one SVG, the stylesheet shows one),
 * with the hover/touch readout of the old server-rendered pages: a guide line, a dot and a tip with the date and
 * the price of the nearest point. The SVG is server-made with every text escaped, so it is inlined.
 */
export function PriceChart({ svg }: { svg: string }) {
  const frame = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const box = frame.current;
    if (!box) return;
    // The tip lives inside the frame next to the SVGs (the stylesheet positions it there); the
    // SVG markup is the frame's own innerHTML, so the tip is added here, not by React.
    const label = document.createElement("div");
    label.className = "chart-tip";
    label.hidden = true;
    label.setAttribute("aria-hidden", "true");
    box.append(label);
    const parts = new WeakMap<SVGSVGElement, Parts>();

    const partsOf = (chart: SVGSVGElement): Parts => {
      let found = parts.get(chart);
      if (found) return found;
      let points: Point[];
      try {
        points = JSON.parse(chart.dataset.points ?? "[]") as Point[];
      } catch {
        points = [];
      }
      const guide = document.createElementNS(NS, "line");
      guide.setAttribute("class", "chart-guide");
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("class", "chart-hover-dot");
      dot.setAttribute("r", "6");
      found = { points, guide, dot };
      parts.set(chart, found);
      return found;
    };

    const hide = (chart: SVGSVGElement | null) => {
      if (chart) {
        const found = parts.get(chart);
        found?.guide.remove();
        found?.dot.remove();
      }
      label.hidden = true;
    };

    const show = (chart: SVGSVGElement, event: PointerEvent) => {
      const found = partsOf(chart);
      if (found.points.length === 0) return;
      const matrix = chart.getScreenCTM();
      if (!matrix) return;
      const at = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
      let best = found.points[0] as Point;
      for (const p of found.points) if (Math.abs(p[0] - at.x) < Math.abs(best[0] - at.x)) best = p;
      const [x, y, date, price] = best;
      found.guide.setAttribute("x1", String(x));
      found.guide.setAttribute("x2", String(x));
      found.guide.setAttribute("y1", "0");
      found.guide.setAttribute("y2", String(chart.viewBox.baseVal.height));
      found.dot.setAttribute("cx", String(x));
      found.dot.setAttribute("cy", String(y));
      chart.append(found.guide, found.dot);
      label.textContent = "";
      const strong = document.createElement("strong");
      strong.textContent = price;
      label.append(strong, document.createTextNode(` ${date}`));
      label.hidden = false;
      // Above the point in frame pixels; flipped below near the top, clamped to the frame.
      const rect = chart.getBoundingClientRect();
      const outer = box.getBoundingClientRect();
      const scale = rect.width / chart.viewBox.baseVal.width;
      const px = rect.left - outer.left + x * scale;
      const py = rect.top - outer.top + y * scale;
      const w = label.offsetWidth;
      const h = label.offsetHeight;
      label.style.left = `${Math.min(Math.max(px - w / 2, 4), outer.width - w - 4)}px`;
      label.style.top = `${py - h - 12 < 4 ? py + 14 : py - h - 12}px`;
    };

    let current: SVGSVGElement | null = null;
    const onMove = (event: PointerEvent) => {
      const chart = (event.target as Element | null)?.closest<SVGSVGElement>("svg.chart-svg") ?? null;
      if (!chart || !chart.dataset.points) return hide(current);
      if (current && current !== chart) hide(current);
      current = chart;
      show(chart, event);
    };
    const onLeave = () => {
      hide(current);
      current = null;
    };
    box.addEventListener("pointermove", onMove);
    box.addEventListener("pointerdown", onMove);
    box.addEventListener("pointerleave", onLeave);
    box.addEventListener("pointercancel", onLeave);
    return () => {
      box.removeEventListener("pointermove", onMove);
      box.removeEventListener("pointerdown", onMove);
      box.removeEventListener("pointerleave", onLeave);
      box.removeEventListener("pointercancel", onLeave);
      label.remove();
    };
  }, [svg]);

  return <div className="chart-frame" ref={frame} dangerouslySetInnerHTML={{ __html: svg }} />;
}
