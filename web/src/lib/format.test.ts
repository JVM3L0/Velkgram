import { formatPrice, parseReais, reaisText } from "./format";

test("a price is shown in reais with a non-breaking space after the symbol", () => {
  expect(formatPrice(129900)).toBe("R$\u00a01.299,00");
  expect(formatPrice(5)).toBe("R$\u00a00,05");
});

test("typed reais become cents", () => {
  expect(parseReais("1299,5")).toBe(129950);
  expect(parseReais("1.299")).toBe(129900);
  expect(parseReais(" 10 ")).toBe(1000);
  expect(parseReais("abc")).toBeNull();
  expect(parseReais("1,234")).toBeNull();
  expect(parseReais("1.5")).toBe(150);
  expect(parseReais("1.299,90")).toBe(129990);
  expect(parseReais("12.345.678")).toBe(1234567800);
  expect(parseReais("")).toBeNull();
});

test("cents back to the field text", () => {
  expect(reaisText(129950)).toBe("1299,50");
  expect(reaisText(null)).toBe("");
});
