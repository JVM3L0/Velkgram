import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const here = (...parts: string[]) => resolve(import.meta.dirname, "..", "..", ...parts);
const backend = (...parts: string[]) =>
  resolve(import.meta.dirname, "..", "..", "..", "velkgram", "apps", "web", "static", ...parts);

test.each(["favicon.svg", "apple-touch-icon.png"])("the app icon %s is the backend's, byte for byte", (name) => {
  expect(readFileSync(here("public", name)).equals(readFileSync(backend(name)))).toBe(true);
});

test.each(["google-sans-flex-latin.woff2", "google-sans-flex-latin-ext.woff2"])(
  "the font %s is the backend's",
  (name) => {
    expect(readFileSync(here("public", "fonts", name)).equals(readFileSync(backend("fonts", name)))).toBe(true);
  },
);

test("the colour tokens carry every pair of the Jinja stylesheet", () => {
  const css = readFileSync(backend("velkgram.css"), "utf8");
  const tokens = readFileSync(here("src", "styles", "tokens.css"), "utf8");
  const start = css.indexOf("body:not(.themed) {");
  const block = css.slice(start, css.indexOf("body.light {"));
  const lines = block.split("\n").map((l: string) => l.trim()).filter((l: string) => l.startsWith("--") && l.includes("light-dark"));
  expect(lines.length).toBeGreaterThan(40);
  for (const line of lines) expect(tokens).toContain(line);
});
