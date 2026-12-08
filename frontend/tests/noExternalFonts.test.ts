import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

// A corporate proxy can leave a request to fonts.googleapis.com hanging, and a stylesheet link in
// <head> blocks the first paint until it answers. Fonts ship with the app instead.
const read = (rel: string): string => readFileSync(new URL(`../${rel}`, import.meta.url), "utf8");

test("index.html and board-diagram.html load nothing from an external origin", () => {
  for (const file of ["index.html", "board-diagram.html"]) {
    const html = read(file);
    assert.ok(!/<link[^>]+href="https?:/i.test(html), `${file} links an external stylesheet`);
    assert.ok(!/<link[^>]+rel="preconnect"/i.test(html), `${file} preconnects to an external host`);
  }
});

test("the app's fonts are declared in index.css from files that exist", () => {
  const css = read("src/index.css");
  for (const family of ["Geist", "Geist Mono", "Source Serif 4"]) {
    assert.ok(css.includes(`font-family: "${family}";`), `${family} has no @font-face`);
  }
  const files = [...css.matchAll(/url\("\.\/assets\/fonts\/([^"]+\.woff2)"\)/g)].map((m) => m[1]);
  assert.ok(files.length >= 5);
  for (const f of files) assert.ok(existsSync(new URL(`../src/assets/fonts/${f}`, import.meta.url)), `${f} is missing`);
});
