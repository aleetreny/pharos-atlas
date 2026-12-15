// Reproduce the tab and bookmark bitmaps from the same hand-drawn mark.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright-core");
const icon = name => new URL("../icons/" + name, import.meta.url);
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  const sizes = [16, 32, 48], head = Buffer.alloc(6 + 16 * sizes.length);
  head.writeUInt16LE(1, 2);
  head.writeUInt16LE(sizes.length, 4);
  const parts = [head];
  let offset = head.length;
  for (const size of [...sizes, 180]) {
    await page.setViewportSize({width: size, height: size});
    await page.setContent('<style>*{margin:0}body{background:#302c26}svg{display:block}</style>' + readFileSync(icon('beacon.svg'), 'utf8'));
    const buf = await page.screenshot({omitBackground: size !== 180});
    if (size === 32 || size === 180) writeFileSync(icon(size === 32 ? 'beacon.png' : 'apple-touch-icon.png'), buf);
    if (size === 180) break;
    const pos = 6 + sizes.indexOf(size) * 16;
    head[pos] = head[pos + 1] = size;
    head.writeUInt16LE(1, pos + 4);
    head.writeUInt16LE(32, pos + 6);
    head.writeUInt32LE(buf.length, pos + 8);
    head.writeUInt32LE(offset, pos + 12);
    offset += buf.length;
    parts.push(buf);
  }
  writeFileSync(new URL("../favicon.ico", import.meta.url), Buffer.concat(parts));
} finally { await browser.close(); }
