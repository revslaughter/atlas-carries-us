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
  // A style attribute in HTML text (quoted, escaped or from a template
  // expression), or one that setAttribute writes.
  const attr = /\bstyle\s*=\s*["'\\$]|setAttribute\(\s*["'`]style/i;
  for (const f of readdirSync(dir, { recursive: true }) as string[]) {
    if (!/\.(ts|html)$/.test(f)) continue;
    readFileSync(new URL(f, dir), "utf8")
      .split("\n")
      .forEach((line, i) => {
        if (attr.test(line)) hits.push(`${f}:${i + 1}`);
      });
  }
  assert.deepEqual(hits, []);
});
