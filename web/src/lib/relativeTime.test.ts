import { relativeTime } from "./relativeTime";

const now = new Date(2026, 11, 4, 15, 0, 0);
const at = (...a: [number, number, number, number, number]) => new Date(a[0], a[1], a[2], a[3], a[4]);

test("under a minute is now", () => expect(relativeTime(new Date(now.getTime() - 30_000), now)).toBe("agora"));
test("minutes, then hours, the same day", () => {
  expect(relativeTime(at(2026, 11, 4, 14, 50), now)).toBe("há 10 min");
  expect(relativeTime(at(2026, 11, 4, 12, 0), now)).toBe("há 3 h");
});
test("yesterday and older carry the clock", () => {
  expect(relativeTime(at(2026, 11, 3, 23, 5), now)).toBe("ontem 23:05");
  expect(relativeTime(at(2026, 10, 20, 9, 7), now)).toBe("20/11 09:07");
});
