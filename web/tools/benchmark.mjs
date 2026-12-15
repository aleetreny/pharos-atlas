// Replay the same camera path once per animation frame, with sound on.
// Defaults to the local static site. WEB_DIR can point to a previous export.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { resolve, sep } from "node:path";

const { ENGINE = "chromium", TARGET, WEB_DIR, PHONE, WIDTH, HEIGHT, DPR, FRAMES } = process.env;
const mobile = PHONE === "1", n = Number(FRAMES ?? 120);
const viewport = { width: Number(WIDTH ?? (mobile ? 390 : 1440)), height: Number(HEIGHT ?? (mobile ? 844 : 900)) };
const dpr = Number(DPR ?? (mobile ? 3 : 2));
const url = TARGET || "https://pharos.test/pharos-atlas/";
const root = resolve(WEB_DIR || fileURLToPath(new URL("../", import.meta.url)));
assert(n >= 30 && n % 2 === 0);
const browser = await createRequire(import.meta.url)("playwright-core")[ENGINE].launch();
const results = [];
try {
  const page = await browser.newPage({ viewport, deviceScaleFactor: dpr, hasTouch: mobile, isMobile: mobile, reducedMotion: "no-preference" });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  if (!TARGET) await page.route(url + "**", route => {
    const name = new URL(route.request().url()).pathname.slice(new URL(url).pathname.length);
    const file = resolve(root, name || "index.html");
    assert(file.startsWith(root + sep));
    return route.fulfill({ path: file });
  });

  await page.goto(url);
  await page.waitForFunction(() => window.pharos?.chart?.seen.length);
  await page.keyboard.press("Shift");
  await page.waitForFunction(() => pharos.sound.state().context === "running");
  await page.mouse.move(viewport.width / 2, viewport.height * .38);
  for (const scenario of ["world", "zoom", "norway", "detail", "flight", "water"]) {
    if (scenario === "water") {
      await page.evaluate(() => { location.hash = "light=wd:Q17567439"; });
      await page.waitForFunction(() => pharos.chart.wash.now && !pharos.chart.flight);
    }
    const sample = await page.evaluate(async ({ scenario, n }) => {
      const c = pharos.chart, { root } = c;
      const rad = Math.PI / 180, my = y => -Math.log(Math.tan(Math.PI / 4 + y * rad / 2)) / rad;
      if (scenario === "norway") c.moveTo(7, my(60), 30);
      else if (scenario === "detail") c.moveTo(-3, my(57.5), 300);
      else if (scenario !== "water") c.moveTo(c.home.x, c.home.y, c.home.k);
      const raf = () => new Promise(requestAnimationFrame);
      await new Promise(r => setTimeout(r, 600));
      const drag = scenario !== "zoom" && scenario !== "flight";
      const a = innerWidth / 2, b = innerHeight / 2;
      const pointer = (type, x, y) => root.dispatchEvent(new PointerEvent(type, {
        pointerId: 1, pointerType: "mouse", buttons: 1, clientX: x, clientY: y, bubbles: true,
      }));
      const intervals = [], tail = [];
      let last = await raf(), ox = c.view.x, ok = c.view.k, updates = 0, maxVoices = 0;
      if (drag) pointer("pointerdown", a, b);
      if (scenario === "flight") c.fly({ x: 7, y: my(60), k: 450 }, n * 1000 / (60 * 1.6));
      for (let i = 1; i <= n; i++) {
        const t = 2 * Math.PI * i / n;
        if (drag) pointer("pointermove", a + innerWidth * .29 * Math.sin(t), b + innerHeight * .16 * Math.sin(2*t));
        if (scenario === "zoom") {
          const [clientX, clientY] = c.px(7, my(58));
          const deltaY = -Math.log(110) * 2 / n / .0021 * (i <= n/2 ? 1 : -1);
          root.dispatchEvent(new WheelEvent("wheel", { clientX, clientY, deltaY, bubbles: true, cancelable: true }));
        }
        const now = await raf();
        intervals.push(now - last);
        last = now;
        if (c.view.x !== ox || c.view.k !== ok) updates++;
        ox = c.view.x; ok = c.view.k;
        maxVoices = Math.max(maxVoices, pharos.sound.state().voices);
        if (scenario === "flight" && !c.flight) break;
      }
      if (drag) pointer("pointercancel", a, b);
      for (let i = 0; i < 24; i++) {
        const now = await raf();
        tail.push(now - last);
        last = now;
      }
      return { intervals, updates, maxVoices, tail };
    }, { scenario, n });
    const { intervals, tail, updates, maxVoices } = sample;
    assert(updates >= intervals.length * .9, "Camera did not follow the replay");
    assert(maxVoices <= 6);
    const count = intervals.length;
    const sorted = intervals.toSorted((a, b) => a - b);
    const q = p => +sorted[Math.ceil(count * p) - 1].toFixed(2);
    const late = intervals.filter(t => t > 20).length;
    const pass = (count - late) / count;
    const report = {
      scenario, count, updates, maxVoices, p50: q(.5), p95: q(.95), max: q(1), late,
      fps: +(1000 * count / intervals.reduce((s, v) => s + v)).toFixed(1),
      onTimePct: +(100 * pass).toFixed(2),
      excessMs: +intervals.reduce((s, v) => s + Math.max(0, v - 1000/60), 0).toFixed(1),
      settleMax: +Math.max(...tail).toFixed(2),
    };
    results.push(report);
    console.error(scenario, report.onTimePct + "%", report.fps, "fps", report.p95, "ms p95");
  }
  await page.waitForFunction(() => !pharos.chart.moving && !pharos.chart.dirty);
  const worker = await page.evaluate(() => !!pharos.chart.press?.worker);
  console.log(JSON.stringify({ engine: ENGINE, version: browser.version(), viewport, dpr, worker, results }, null, 2));
  assert.deepEqual(errors, []);
  if (process.env.STRICT === "1") assert(results.every(r => r.onTimePct >= 95));
} finally {
  await browser.close();
}
