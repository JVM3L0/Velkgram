import { INSTANT, TOKENS, damping, spring } from "./springs";

test("the six tokens are the official Material 3 values", () => {
  expect(TOKENS.spatial).toEqual({
    fast: { ratio: 0.9, stiffness: 1400 },
    default: { ratio: 0.9, stiffness: 700 },
    slow: { ratio: 0.9, stiffness: 300 },
  });
  expect(TOKENS.effects).toEqual({
    fast: { ratio: 1, stiffness: 3800 },
    default: { ratio: 1, stiffness: 1600 },
    slow: { ratio: 1, stiffness: 800 },
  });
});

test("an effects spring is critically damped, a spatial one is not", () => {
  const critical = (t: { ratio: number; stiffness: number }) => damping(t) / (2 * Math.sqrt(t.stiffness));
  expect(critical(TOKENS.effects.default)).toBeCloseTo(1);
  expect(critical(TOKENS.spatial.default)).toBeCloseTo(0.9);
});

test("a slower speed is softer", () => {
  expect(TOKENS.spatial.slow.stiffness).toBeLessThan(TOKENS.spatial.default.stiffness);
  expect(TOKENS.spatial.default.stiffness).toBeLessThan(TOKENS.spatial.fast.stiffness);
});

test("a transition is a spring with the token's stiffness", () => {
  expect(spring("spatial", "fast")).toMatchObject({ type: "spring", stiffness: 1400, mass: 1 });
});

test("the reduced-motion transition has no duration", () => {
  expect(INSTANT).toEqual({ duration: 0 });
});
