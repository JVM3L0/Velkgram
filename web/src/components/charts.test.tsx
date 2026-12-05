import { render } from "@testing-library/react";

import { destinationOf } from "./AppShell";
import { PriceChart } from "./PriceChart";
import { Sparkline } from "./Sparkline";

test("the chart SVG from the API is inlined in the frame, with a tip element beside it", () => {
  const svg = '<svg class="chart-svg chart-svg-wide" viewBox="0 0 800 220" data-points="[]"><title>t</title></svg>';
  const { container } = render(<PriceChart svg={svg} />);
  const frame = container.querySelector(".chart-frame") as HTMLElement;
  expect(frame.querySelector("svg.chart-svg-wide")).not.toBeNull();
  expect(frame.querySelector(".chart-tip")).toHaveAttribute("hidden");
});

test("a sparkline draws a line and a dot on the last price", () => {
  const { container } = render(<Sparkline values={[100, 90, 120]} />);
  expect(container.querySelectorAll("polyline")).toHaveLength(1);
  expect(container.querySelectorAll("circle")).toHaveLength(1);
});

test("a single price is a dot only, and no prices an empty sparkline", () => {
  const one = render(<Sparkline values={[100]} />);
  expect(one.container.querySelectorAll("polyline")).toHaveLength(0);
  expect(one.container.querySelectorAll("circle")).toHaveLength(1);
  const none = render(<Sparkline values={[]} />);
  expect(none.container.querySelectorAll("circle")).toHaveLength(0);
});

test("coupons and product pages belong to the feed destination", () => {
  expect(destinationOf("/")).toBe("/");
  expect(destinationOf("/cupons")).toBe("/");
  expect(destinationOf("/produto/1/2")).toBe("/");
  expect(destinationOf("/wishes/3/edit")).toBe("/wishes");
  expect(destinationOf("/perfil")).toBe("");
});

test("an address that is no screen shows a way back instead of the router's error page", async () => {
  const { NotFound } = await import("../pages/NotFound");
  const { MemoryRouter } = await import("react-router-dom");
  const { getByRole } = render(
    <MemoryRouter>
      <NotFound />
    </MemoryRouter>,
  );
  expect(getByRole("link", { name: "Voltar às ofertas" })).toHaveAttribute("href", "/");
});
