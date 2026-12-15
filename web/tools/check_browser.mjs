// Exercise the same static files locally or at a public Pages URL.
// Requires playwright-core and its Chromium and WebKit browsers.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const browsers = createRequire(import.meta.url)("playwright-core");
const web = new URL("../", import.meta.url);
const counts = JSON.parse(readFileSync(new URL("data/counts.json", web)));
const extra = JSON.parse(readFileSync(new URL("data/extra/extra.json", web))).counts;
const site = process.argv[2] || "https://pharos.test/pharos-atlas/";
assert(site.endsWith("/"), "Pass the site address with a trailing slash");

async function folios(page, leaf, press, phone) {
  const icons = await page.locator('link[rel="icon"]').evaluateAll(nodes => nodes.map(n => n.href));
  assert.deepEqual(icons.map(url => new URL(url).pathname.split("/").pop()),
    ["favicon.ico", "beacon.png", "beacon.svg"]);
  for (const [id, key, bands] of [
    ["wd:Q2753005", "tower", 1], ["wd:Q5034949", "tower", 2],
    ["wd:Q5652375", "tower", 3], ["wd:Q3376557", "tower", 3],
    ["wd:Q141259667", "tower", 0], ["wd:Q38124814", "tower", 2],
    ["wd:Q28465920", "told"], ["flan_fr:FLAN_1863_138", "site"],
  ]) {
    await page.evaluate(id => location.hash = "light=" + encodeURIComponent(id), id);
    await page.waitForFunction(id => window.pharos.chart.selected?.i === id, id);
    await leaf.locator(".where").waitFor();
    if (phone && await leaf.locator(".unfold").isVisible()) await press(leaf.locator(".unfold"));
    const item = leaf.locator(`details[data-k="${key}"]`);
    await press(item.locator("summary"));
    await item.locator("svg,.pulse-track").first().waitFor();
    assert(await item.evaluate(node => node.scrollWidth <= node.clientWidth + 1));
    if (key === "told") {
      assert.equal(await item.locator(".pulse-track").count(), 4);
      const play = item.locator(".pulse-key button");
      await press(play);
      await item.locator(".playing").waitFor();
      await press(play);
      assert.equal(await item.locator(".playing").count(), 0);
      const more = item.locator(".pulse-index > .link");
      assert(await more.isHidden());
      await press(item.locator(".engraving-toggle"));
      assert.equal(await item.locator("li button").count(), 3);
      await press(more);
      assert.equal(await item.locator("li button").count(), 15);
    } else if (key === "tower") {
      assert.equal(await item.locator(".shaft-band").count(), bands);
      if (id === "wd:Q2753005") assert.match(await item.locator("svg").getAttribute("aria-label"), /41 m.*Red band.*1.75 m/);
      if (id === "wd:Q3376557") assert.match(await item.locator("figcaption").innerText(), /list differs/);
      if (!bands) assert.match(await item.locator("figcaption").innerText(), /count unrecorded/);
    } else {
      await press(leaf.locator(".contribute button"));
      const target = await leaf.locator(".contribute a").last().getAttribute("href");
      assert.match(target, /^https:\/\/commons\.wikimedia\.org\/wiki\/Special:UploadWizard\?/);
    }
    await press(leaf.locator(".back"));
  }
}

// Use the published station ids, including a file with a non-ASCII Commons title.
// The web layer is tested independently of the availability of the upstream host.
async function illustrations(page, leaf, press, phone) {
  const cases = new Map();
  for (let j = 0; j < 128 && cases.size < 6; j++) {
    const batch = JSON.parse(readFileSync(new URL(`data/details/${j}.json`, web)));
    for (const [id, d] of Object.entries(batch)) {
      if (d.oll) continue; // Dual-source and OLL-only entries have separate tests below.
      const type = d.gallery?.by ?? d.photo?.kind;
      if (type && !cases.has(type)) cases.set(type, {id, ...d});
    }
  }
  assert.equal(cases.size, 6);
  const fetched = [];
  await page.route(/^https:\/\/(upload|thumb)\.wikimedia\.org\//, async route => {
    const url = route.request().url();
    fetched.push(url);
    if (url === cases.get("context").photo.thumb) return route.abort();
    return route.fulfill({ contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>' });
  });
  for (const [kind, item] of cases) {
    const previous = fetched.length;
    await page.evaluate(id => location.hash = "light=" + encodeURIComponent(id), item.id);
    await page.waitForFunction(id => window.pharos?.chart.selected?.i === id, item.id);
    await leaf.locator(".where").waitFor();
    if (phone && await leaf.locator(".unfold").isVisible()) await press(leaf.locator(".unfold"));
    if (item.gallery) {
      const a = leaf.locator(`a[href="${item.gallery.url}"]`).first();
      await a.waitFor({state:"attached"});
      assert.equal(await a.getAttribute("target"), "_blank");
      assert((await a.getAttribute("rel")).split(" ").includes("noopener"));
      assert.equal(fetched.length, previous);
    } else {
      const fold = leaf.locator("details").filter({has:page.locator("button.print")});
      await fold.locator("summary").waitFor();
      assert.equal(fetched.length, previous);
      await press(fold.locator("summary"));
      const link = fold.locator("a").first();
      assert.equal(await link.getAttribute("href"), item.photo.page);
      assert((await fold.innerText()).includes(item.photo.license));
      if (kind === "archive") {
        await fold.locator("img").waitFor();
        await press(fold.locator("button.print"));
        await page.locator("dialog[open] img").waitFor();
        await press(page.locator("dialog[open] button").first());
      } else {
        await fold.locator(".wait").filter({ hasText:/Commons/i }).waitFor();
        await page.waitForFunction(() => /could not|failed|unavailable|did not|cannot|unable/i.test(document.querySelector("button.print")?.innerText));
      }
      assert(fetched.includes(item.photo.thumb));
    }
    await press(leaf.locator(".back"));
    await page.waitForFunction(() => !window.pharos.chart.selected);
  }
}

async function directory(page, leaf, press, phone) {
  const cases = new Map();
  for (let j = 0; j < 128 && cases.size < 5; j++) {
    const batch = JSON.parse(readFileSync(new URL(`data/details/${j}.json`, web)));
    for (const [id, d] of Object.entries(batch)) {
      if (!d.oll) continue;
      const type = d.photo ? (d.photo.kind === "archive" ? "archive" : "pair")
        : d.gallery ? "gallery" : d.oll.named ? "name" : "only";
      if (!cases.has(type)) cases.set(type, { id, ...d });
    }
  }
  assert.equal(cases.size, 5);
  const requests = [];
  let fail = true;
  await page.route("https://listoflights.org/**", route => {
    requests.push(route.request().url());
    if (fail) { fail = false; return route.abort(); }
    return route.fulfill({ contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="920"/>' });
  });
  for (const [kind, item] of cases) {
    const { code, id, file } = item.oll;
    const source = "https://listoflights.org/leuchtfeuer/detail?id=" + id;
    const url = `https://listoflights.org/images/leuchtfeuer/${code}/${file}`;
    const previous = requests.length;
    await page.evaluate(id => location.hash = "light=" + encodeURIComponent(id), item.id);
    await page.waitForFunction(id => window.pharos.chart.selected?.i === id, item.id);
    await leaf.locator(".where").waitFor();
    if (phone && await leaf.locator(".unfold").isVisible()) await press(leaf.locator(".unfold"));
    const fold = leaf.locator('details[data-k="photo"]');
    const photo = fold.locator(".directory");
    assert.equal(await fold.locator("figure").count(), item.photo ? 2 : 1);
    assert.equal(requests.length, previous);
    await press(fold.locator("summary"));
    if (!previous) {
      await photo.getByText(/unavailable/).waitFor();
      assert(await photo.isDisabled());
      assert(await fold.locator(`a[href="${source}"]`).isVisible());
      await press(fold.locator("summary"));
      await press(fold.locator("summary"));
    }
    await photo.locator("img").waitFor();
    assert.equal(requests.at(-1), url);
    assert.equal(await photo.locator("img").getAttribute("src"), url);
    assert.equal(await photo.locator("img").evaluate(i => getComputedStyle(i).objectFit), "contain");
    assert(await fold.evaluate(node => node.scrollWidth <= node.clientWidth + 1));
    if (item.gallery) assert(await fold.locator(`a[href="${item.gallery.url}"]`).isVisible());
    if (item.photo) assert(await fold.locator(`a[href="${item.photo.page}"]`).first().isVisible());
    if (kind === "archive") assert(await fold.locator("figure").first().locator(".directory").count());
    if (item.oll.named) assert.match(await fold.innerText(), /name and position/);
    await press(photo);
    const dialog = page.locator("#plate[open]");
    await dialog.locator("img").waitFor();
    assert.equal(await dialog.locator("img").getAttribute("src"), url);
    assert(await dialog.locator(`a[href="${source}"]`).isVisible());
    assert.match(await dialog.innerText(), /Alexander Trabas/);
    assert(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth + 1));
    await press(dialog.locator("button"));
    await press(leaf.locator(".back"));
    await page.waitForFunction(() => !window.pharos.chart.selected);
  }
}

async function check(engine, phone) {
  const browser = await browsers[engine].launch();
  try {
    const page = await browser.newPage({
      viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 },
      hasTouch: phone, isMobile: phone, reducedMotion: "reduce",
    });
    const failed = [];
    const additions = [];
    page.on("request", r => {
      if (/\/(data\/extra\/|js\/(extra|compare)\.js)/.test(r.url())) additions.push(r.url());
    });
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
      return !c.flight && !c.dirty && !c.loading && !c.wanted.size && !c.press.pending.size &&
        c.sketch.anchor?.detail === c.detail && c.sketch.anchor.version === c.version;
    });
    await settled();
    assert.deepEqual(additions, [], "The initial chart must not preload the sheets or plates");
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
    await press(page.locator("#about"));
    await leaf.getByText("Data and citation", { exact: true }).waitFor();
    const doi = "10.5281/zenodo.25259968";
    const citation = leaf.locator(`a[href="https://doi.org/${doi}"]`);
    assert.equal(await citation.count(), 2);
    assert.equal(await citation.last().textContent(), "doi:" + doi);
    assert.equal(await leaf.locator('a[href^="https://github.com/aleetreny/pharos-atlas#"]').count(), 1);
    assert(await leaf.evaluate(node => node.scrollWidth <= node.clientWidth + 1));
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
    await page.waitForFunction(() => pharos.chart.wash.now && pharos.chart.sketch.sea && !pharos.chart.sketch.changed);
    await settled();
    assert(await page.evaluate(() => pharos.chart.washes.width === pharos.chart.lamps.width));
    // Cross-check the compact sea stencil against the browser's own polygon
    // filler. Ignore partially covered coastline pixels at the cut.
    const sample = await page.evaluate(() => {
      const c = pharos.chart, width = Math.floor(c.W), height = Math.floor(c.H);
      const ctx = Object.assign(document.createElement("canvas"), { width, height }).getContext("2d");
      for (const [cell, turn] of c.land()) {
        const path = new Path2D(), points = cell.rings.data;
        let move = true;
        for (let i = 0; i < points.length; i += 2) {
          if (Number.isNaN(points[i])) { path.closePath(); move = true; continue; }
          if (move) path.moveTo(points[i], points[i+1]);
          else path.lineTo(points[i], points[i+1]);
          move = false;
        }
        c.world(ctx, turn, 1);
        ctx.fill(path, "evenodd");
      }
      const pixels = ctx.getImageData(0, 0, width, height).data;
      let land = 0, sea = 0, mismatch = 0;
      for (let y = 2; y < height - 2; y += 4) for (let x = 2; x < width - 2; x += 4) {
        const alpha = pixels[(y * width + x) * 4 + 3];
        if (alpha > 8 && alpha < 247) continue;
        const water = alpha < 128;
        if (water) sea++; else land++;
        if (water !== !!c.sketch.water(x + .5, y + .5)) mismatch++;
      }
      return { land, sea, mismatch };
    });
    assert(sample.land && sample.sea && sample.mismatch < .005 * (sample.land + sample.sea), JSON.stringify(sample));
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
      // A decoder outage must preserve geography and allow new downloads.
      await page.evaluate(() => pharos.chart.press.worker.dispatchEvent(new ErrorEvent("error")));
      await settled();
      assert(await page.evaluate(async () => {
        const c = pharos.chart, copy = await c.press.load("data/coast-0.bin");
        return !c.press.worker && copy.length === c.coast[0].length && copy.every((cell, i) =>
          cell.lines.data instanceof Float64Array && cell.lines.data.length === c.coast[0][i].lines.data.length);
      }));
      await back();
      await page.evaluate(() => {
        const c = pharos.chart;
        c.moveTo(179.98, 16, 205);
        c.pan(-30, 0);
      });
      await settled();
      assert(await page.evaluate(() => pharos.chart.view.x < -179));
    }
    if (await leaf.locator(".back").isVisible()) await back();
    await press(page.locator("#towers"));
    const stair = page.locator("#compare .scroller");
    await stair.waitFor();
    await stair.press("End");
    await page.waitForFunction(size => document.querySelector("#compare .scroller")?.getAttribute("aria-valuenow") === String(size), extra.towers);
    await press(page.locator("#tab-lens"));
    const plate = page.locator("#pane-lens"), orders = plate.locator(".order");
    await orders.first().waitFor();
    assert.equal(await orders.count(), 9);
    const yOrders = () => plate.locator(".orders").evaluate(el => el.offsetTop);
    const startY = await yOrders();
    for (const m of [0, 1, 2]) {
      await press(plate.locator(".modes label").nth(m));
      assert.equal(await plate.locator(".slice").getAttribute("data-mode"), String(m));
      assert.equal(await plate.locator(".slice .ray" + m + ":visible").count(), 2);
      assert.equal(await plate.locator(".slice .ray:visible").count(), 2);
      assert.equal(await plate.locator(".slice .belt:visible").count(), m ? 2 : 0);
      assert.equal(await plate.locator(".slice .outer:visible").count(), m === 2 ? 2 : 0);
      assert.equal(await yOrders(), startY);
    }
    assert(await orders.evaluateAll(buttons => buttons.every(b => {
      const r = b.getBoundingClientRect(), s = b.querySelector("svg").getBoundingClientRect();
      return r.left >= 0 && r.right <= innerWidth && s.left >= r.left - 1 && s.right <= r.right + 1;
    })));
    await press(orders.last());
    assert.equal(await orders.last().getAttribute("aria-pressed"), "true");
    await press(plate.locator(".show-lights"));
    const entries = plate.locator(".lens-lights button span"), nav = plate.locator(".register-tools");
    assert.equal(await entries.count(), 12);
    const first = await entries.first().textContent();
    await press(nav.locator("button").last());
    assert.match(await nav.locator('[role="status"]').textContent(), /^13–24 /);
    await press(nav.locator("button").first());
    assert.equal(await entries.first().textContent(), first);
    await nav.locator("input").fill("definitelynoresults");
    assert.equal(await entries.count(), 0);
    await nav.locator("input").fill(first);
    assert.equal(await entries.first().textContent(), first);
    await press(plate.locator(".show-lights"));
    await press(plate.locator(".ledger summary").first());
    const fitted = page.locator("#pane-lens .fitted li button");
    assert.equal(await fitted.count(), extra.conversions);
    assert(!/\[object |undefined|NaN/.test(await page.locator("#pane-lens").innerText()));
    await press(fitted.first());
    await leaf.locator(".where").waitFor();
    assert.equal(await page.locator("#compare[open]").count(), 0);
    await back();
    await illustrations(page, leaf, press, phone);
    await directory(page, leaf, press, phone);
    await folios(page, leaf, press, phone);
    // The longest labels must still leave room for the return and zoom buttons.
    if (await page.locator("#whole").isHidden()) await press(page.locator("#in"));
    await page.locator("#whole").waitFor();
    if (await page.locator("#listen").innerText().then(s => /mute/i.test(s))) await press(page.locator("#listen"));
    for (const width of phone ? [320, 354, 390, 411, 440, 520, 700, 768] : [861, 940, 1040, 1081, 1200, 1350, 1440]) {
      await page.setViewportSize({width, height: phone ? 768 : 900});
      const bad = await page.evaluate(async () => {
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        let right = 0;
        return [...document.querySelectorAll(".margin button")].filter(button => {
          const rect = button.getBoundingClientRect();
          const clipped = rect.width < 24 || rect.left < right - .5 || rect.right > innerWidth + .5
            || rect.bottom > innerHeight + .5 || button.scrollWidth > button.clientWidth + 1;
          right = rect.right;
          return clipped;
        }).map(button => button.id);
      });
      assert.deepEqual(bad, [], "Chart controls at " + width + "px");
    }
    await press(page.locator("#whole"));
    await page.locator("#whole").waitFor({state:"hidden"});
    assert.deepEqual(failed, []);
    console.log(engine, phone ? "touch" : "desktop", site, "OK");
  } finally {
    await browser.close();
  }
}

await check("chromium", false);
await check("webkit", true);
