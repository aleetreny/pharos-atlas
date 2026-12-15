// Time initial draw, redraw and any subsequent wait for visible geography.
// WEB_DIR may point at the two-pass renderer from d2c6ca3 for comparison.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { resolve, sep } from "node:path";

const { ENGINE = "chromium", PHONE, TARGET, WEB_DIR, N = "3" } = process.env;
const url = TARGET || "https://pharos.test/pharos-atlas/";
const root = resolve(WEB_DIR || fileURLToPath(new URL("../", import.meta.url)));
const mobile = PHONE === "1";
const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 };
assert(url.endsWith("/") && Number.isInteger(+N) && +N > 0);
const browser = await createRequire(import.meta.url)("playwright-core")[ENGINE].launch();
try {
  for (let run = 0; run < +N; run++) {
    const page = await browser.newPage({ viewport, deviceScaleFactor: mobile ? 3 : 2, hasTouch: mobile, isMobile: mobile });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    if (!TARGET) await page.route(url + "**", route => {
      const name = new URL(route.request().url()).pathname.slice(new URL(url).pathname.length);
      const path = resolve(root, name || "index.html");
      assert(path.startsWith(root + sep));
      return route.fulfill({ path });
    });
    await page.addInitScript(() => {
      const drawn = c => {
        if (c.flight || c.dirty || c.moving || c.motion?.hidden === false) return false;
        const a = c.sketch.anchor;
        return c.motion || (a && a.detail === c.detail && a.version === c.version);
      };
      window.drawn = drawn;
      requestAnimationFrame(function probe() {
        const c = window.pharos?.chart;
        if (c?.seen.length) {
          const t = performance.now();
          window.firstChart ??= t;
          if (drawn(c)) { window.fullChart = t; return; }
        }
        requestAnimationFrame(probe);
      });
    });
    await page.goto(url);
    await page.waitForFunction(() => window.fullChart);
    const result = await page.evaluate(async () => {
      const c = pharos.chart, actions = [];
      const raf = () => new Promise(resolve => requestAnimationFrame(() => resolve(performance.now())));
      const my = lat => -Math.log(Math.tan(Math.PI/4 + lat*Math.PI/360)) * 180/Math.PI;
      const ms = value => +value.toFixed(1);
      async function action(name, move, needed = "cached") {
        const serial = c.serial, start = await raf();
        move();
        let frames = 0, first, end;
        do {
          end = await raf();
          if (c.serial !== serial) first ??= end;
          if (++frames > 600) throw Error("Incomplete draw: " + name);
          if (!first || !window.drawn(c)) continue;
          if (needed === "region" && !c.coast[1]) continue;
          // Ignore speculative transfers below local scale. At local scale
          // wait for the Scottish tile itself and the full visible queue.
          if (needed === "tile" && !c.tiles.get("17-14")?.cells?.length) continue;
          if ((c.detail === 2 || (c.motion && c.coastScale() >= 90)) && (c.loading || c.wanted.size)) continue;
          break;
        } while (true);
        actions.push({ name, needed, firstMs: ms(first - start), tailMs: ms(end - first), fullMs: ms(end - start), frames });
      }
      await action("world", () => c.pan(74, 20));
      await action("region", () => c.moveTo(7, my(60), 30), "region");
      await action("fjords", () => c.pan(50, 13));
      await action("zoom", () => c.zoomAt(c.cx, c.cy, 1.3));
      await action("tile", () => c.moveTo(-3.1, my(57.5), 300), "tile");
      await action("close", () => c.pan(77, -9));
      await action("zoomClose", () => c.zoomAt(c.cx, c.cy, 1.5));
      await action("home", () => c.moveTo(c.home.x, c.home.y, c.home.k));
      return { firstMs: ms(firstChart), fullMs: ms(fullChart), tailMs: ms(fullChart - firstChart), actions };
    });
    console.log(JSON.stringify({ engine: ENGINE, viewport, run, ...result }));
    assert.deepEqual(errors, []);
    if (process.env.STRICT === "1") {
      assert.equal(result.tailMs, 0, "Second pass on initial chart");
      for (const a of result.actions) if (a.needed === "cached") assert.equal(a.frames, 1, a.name);
    }
    await page.close();
  }
} finally {
  await browser.close();
}
