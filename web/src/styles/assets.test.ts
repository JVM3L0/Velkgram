import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const here = (...parts: string[]) => resolve(import.meta.dirname, "..", "..", ...parts);
const backend = (...parts: string[]) =>
  resolve(import.meta.dirname, "..", "..", "..", "velkgram", "apps", "web", "static", ...parts);
const same = (a: string, b: string) => readFileSync(a).equals(readFileSync(b));

test.each([
  "favicon.svg",
  "apple-touch-icon.png",
  "fonts/google-sans-flex-latin.woff2",
  "fonts/google-sans-flex-latin-ext.woff2",
  "fonts/material-symbols-subset.woff2",
])("%s is the backend's, byte for byte (run `pnpm sync:assets`)", (name) => {
  expect(same(here("public", name), backend(name))).toBe(true);
});

test("velkgram.css is the backend's, apart from the font URLs (run `pnpm sync:assets`)", () => {
  const css = readFileSync(backend("velkgram.css"), "utf8").replaceAll("/static/fonts/", "/fonts/");
  expect(readFileSync(here("src", "styles", "jinja", "velkgram.css"), "utf8")).toBe(css);
});

test("beer.min.css is the backend's, apart from the icon font URL (run `pnpm sync:assets`)", () => {
  const css = readFileSync(backend("beer.min.css"), "utf8").replaceAll(
    "url(fonts/material-symbols-subset.woff2)",
    "url(/fonts/material-symbols-subset.woff2)",
  );
  expect(readFileSync(here("src", "styles", "jinja", "beer.min.css"), "utf8")).toBe(css);
});
