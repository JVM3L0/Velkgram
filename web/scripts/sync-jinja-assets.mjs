// The Jinja pages and this front share one look while both exist: the stylesheet, Beer CSS (a
// stylesheet only, no script), the icon font and the fonts are copied from the backend's static
// directory. Run `pnpm sync:assets` after changing them there; a test fails when the copies drift.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

const root = resolve(import.meta.dirname, "..");
const backend = resolve(root, "..", "velkgram", "apps", "web", "static");

const copies = [
  ["fonts/google-sans-flex-latin.woff2", "public/fonts/google-sans-flex-latin.woff2"],
  ["fonts/google-sans-flex-latin-ext.woff2", "public/fonts/google-sans-flex-latin-ext.woff2"],
  ["fonts/material-symbols-subset.woff2", "public/fonts/material-symbols-subset.woff2"],
  ["favicon.svg", "public/favicon.svg"],
  ["apple-touch-icon.png", "public/apple-touch-icon.png"],
];
for (const [from, to] of copies) {
  mkdirSync(dirname(resolve(root, to)), { recursive: true });
  copyFileSync(resolve(backend, from), resolve(root, to));
}

// Beer CSS names its icon font relative to itself; here it is served from /fonts/.
const beer = readFileSync(resolve(backend, "beer.min.css"), "utf8").replaceAll(
  "url(fonts/material-symbols-subset.woff2)",
  "url(/fonts/material-symbols-subset.woff2)",
);
writeFileSync(resolve(root, "src/styles/jinja/beer.min.css"), beer);

// Only the font URLs change: /static/fonts/... is /fonts/... here (Vite serves public/ at the base).
const css = readFileSync(resolve(backend, "velkgram.css"), "utf8").replaceAll("/static/fonts/", "/fonts/");
writeFileSync(resolve(root, "src/styles/jinja/velkgram.css"), css);
