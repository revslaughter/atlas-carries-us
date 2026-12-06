// acu serves the viewer with "Content-Security-Policy: default-src 'self'",
// which blocks every style="..." attribute in HTML. The viewer sets a
// dynamic colour through the DOM after it inserts the element instead
// (paintRegionColors in panel.ts). This test keeps style attributes out of
// the viewer source.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

test("the viewer source holds no style attribute", () => {
  const dir = new URL("../src/", import.meta.url);
  const hits: string[] = [];
  for (const f of readdirSync(dir)) {
    if (!/\.(ts|html)$/.test(f)) continue;
    readFileSync(new URL(f, dir), "utf8")
      .split("\n")
      .forEach((line, i) => {
        if (/\bstyle\s*=\s*["'\\]/i.test(line)) hits.push(`${f}:${i + 1}`);
      });
  }
  assert.deepEqual(hits, []);
});
