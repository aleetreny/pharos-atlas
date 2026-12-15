// Exercise the same static files locally or at a public Pages URL.
// Requires playwright-core and its Chromium and WebKit browsers.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const browsers = createRequire(import.meta.url)("playwright-core");
const web = new URL("../", import.meta.url);
const counts = JSON.parse(readFileSync(new URL("data/counts.json", web)));
const site = process.argv[2] || "https://pharos.test/pharos-atlas/";
assert(site.endsWith("/"), "Pass the site address with a trailing slash");

async function check(engine, phone) {
  const browser = await browsers[engine].launch();
  try {
    const page = await browser.newPage({
      viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 },
      hasTouch: phone, isMobile: phone, reducedMotion: "reduce",
    });
    const failed = [];
    page.on("pageerror", e => failed.push(e.message));
    page.on("response", r => { if (r.status() >= 400) failed.push([r.status(), r.url()]); });
    if (!process.argv[2]) {
      await page.route(site + "**", route => {
        const path = new URL(route.request().url()).pathname.slice(new URL(site).pathname.length);
        const url = new URL(path || "index.html", web);
        assert(url.href.startsWith(web.href));
        return route.fulfill({ path: fileURLToPath(url) });
      });
    }
    const press = loc => phone ? loc.tap() : loc.click();
    const leaf = page.locator("#leaf");
    const search = page.getByRole("searchbox");
    const back = () => press(leaf.locator(".back"));
    const open = async (query, id) => {
      await press(page.locator("#find"));
      await search.fill(query);
      if (phone) await press(leaf.locator(".roll button").first());
      else await search.press("Enter");
      await page.waitForFunction(id => window.pharos?.chart.selected?.i === id, id);
      await leaf.locator(".where").waitFor();
      assert.equal(decodeURIComponent(new URL(page.url()).hash), "#light=" + id);
      assert(!/undefined|NaN|Invalid Date/.test(await leaf.innerText()));
    };

    await page.goto(site);
    await page.waitForFunction(() => window.pharos?.chart.seen.length);
    assert.equal(await page.evaluate(() => pharos.chart.lights.length), counts.stations);
    const settled = async () => page.waitForFunction(() => {
      const c = pharos.chart;
      return !c.flight && !c.moving && !c.dirty && !c.loading && !c.wanted.size && c.motion.hidden;
    });
    await settled();
    assert(await page.evaluate(() => !!pharos.chart.press.worker), "Expected the worker in modern browsers");
    const point = await page.evaluate(() => {
      const c = pharos.chart;
      const l = c.seen.find(l => l.clock && l.sx > 60 && l.sy > 60 && l.sx < innerWidth - 60
        && l.sy < innerHeight - 120 && c.nearest(l.sx, l.sy, 24) === l);
      return [l.sx, l.sy];
    });
    if (phone) await page.touchscreen.tap(...point);
    else {
      await page.mouse.move(...point);
      await page.locator(".tip").waitFor();
      assert.equal(await page.locator(".tip").evaluate(el => getComputedStyle(el).textTransform), "none");
      await page.mouse.click(...point);
    }
    await leaf.waitFor();
    await back();
    await open("Torre de Hercules", "wd:Q245151");
    await back();
    await open("Norway Lindesnes", "wd:Q773320");
    await back();
    await press(page.locator("#find"));
    await search.fill("España");
    assert(await leaf.locator(".roll .p").evaluateAll(rows => rows.length && rows.every(row => row.textContent.includes("Spain"))));
    await press(leaf.getByRole("button", { name: "Show more" }));
    assert(await leaf.locator(".roll li").count() > 80);
    await back();
    await open("Noss Head", "wd:Q17567439");
    await page.waitForFunction(() => pharos.sound.state().context === "running");
    assert.equal(await leaf.locator(".air label").count(), 3);
    await page.waitForFunction(() => pharos.chart.wash.now && pharos.chart.mask);
    await settled();
    assert(await page.evaluate(() => pharos.chart.washes.width === pharos.chart.base.width));
    if (phone) await press(leaf.locator(".unfold"));
    await press(leaf.locator(".tower-print"));
    await page.locator("dialog[open] svg").first().waitFor();
    await press(page.locator("dialog[open] button").first());
    await press(leaf.locator(".air label").last());
    assert(await leaf.locator(".air input").last().isChecked());
    await back();
    await press(page.locator("#listen"));
    await page.waitForFunction(() => pharos.sound.state().master < 0.001);
    await page.waitForFunction(() => pharos.sound.state().context === "suspended");
    await press(page.locator("#listen"));
    await page.waitForFunction(() => pharos.sound.state().context === "running" && pharos.sound.state().master > .1);
    await page.reload();
    await page.waitForFunction(() => window.pharos?.chart.seen.length);
    await page.evaluate(() => { location.hash = "light=%ZZ"; });
    await open("Cape Byron", "wd:Q1034294");
    await page.reload();
    await page.waitForFunction(() => window.pharos?.chart.selected?.i === "wd:Q1034294");
    await leaf.locator(".tower-print").waitFor();
    await settled();
    if (!process.argv[2]) {
      // A renderer outage must preserve both the camera and the decoded geography.
      await page.evaluate(() => pharos.chart.press.worker.dispatchEvent(new ErrorEvent("error")));
      await settled();
      assert(await page.evaluate(() => !pharos.chart.press.worker && pharos.chart.coast[0][0].line instanceof Path2D));
      await back();
      await page.evaluate(() => {
        const c = pharos.chart;
        c.moveTo(179.98, 16, 205);
        c.pan(-30, 0);
      });
      await settled();
      assert(await page.evaluate(() => pharos.chart.view.x < -179));
    }
    assert.deepEqual(failed, []);
    console.log(engine, phone ? "touch" : "desktop", site, "OK");
  } finally {
    await browser.close();
  }
}

await check("chromium", false);
await check("webkit", true);
