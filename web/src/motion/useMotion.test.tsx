import { renderHook } from "@testing-library/react";

import { INSTANT } from "./springs";
import { useMotion } from "./useMotion";

function prefersReducedMotion(value: boolean) {
  vi.stubGlobal(
    "matchMedia",
    (query: string) => ({
      matches: value && query.includes("prefers-reduced-motion"),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

test("with motion allowed it gives springs and real distances", () => {
  prefersReducedMotion(false);
  const { result } = renderHook(() => useMotion());
  expect(result.current.reduced).toBe(false);
  expect(result.current.transition("spatial", "default")).toMatchObject({ type: "spring" });
  expect(result.current.distance(24)).toBe(24);
});

test("with reduced motion every transition is instant and nothing travels", () => {
  prefersReducedMotion(true);
  const { result } = renderHook(() => useMotion());
  expect(result.current.reduced).toBe(true);
  expect(result.current.transition("spatial", "slow")).toEqual(INSTANT);
  expect(result.current.transition("effects", "fast")).toEqual(INSTANT);
  expect(result.current.distance(24)).toBe(0);
});
