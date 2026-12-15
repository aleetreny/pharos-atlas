// Render every sheet with its own data. No map, external image or network access.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(import.meta.url)("playwright-core");
const web = new URL("../", import.meta.url);
const site = "https://pharos.test/pharos-atlas/";
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const url = route.request().url();
    if (url === site) return route.fulfill({ contentType: "text/html", body: "<!doctype html><title>Sheets</title>" });
    if (!url.startsWith(site)) {
      errors.push(url);
      return route.abort();
    }
    const file = new URL(url.slice(site.length), web);
    assert(file.href.startsWith(web.href));
    return route.fulfill({ path: fileURLToPath(file) });
  });
  await page.goto(site);
  const stats = await page.evaluate(async () => {
    const { lightSheet } = await import("./js/leaf.js?ed=plates");
    const { supplement, cells } = await import("./js/extra.js");
    const { clockwork } = await import("./js/rhythm.js");
    const data = name => fetch("data/" + name + ".json").then(r => r.json());
    const [{lights}, meta, lenses] = await Promise.all([data("lights"), data("extra/extra"), data("extra/lenses")]);
    const keys = new Map(lights.map(l => [l.i, l]));
    const orders = new Set(lenses.orders.flatMap(o => o.ids));
    const counts = { sheets: 0, supplements: 0, grids: 0, lenses: 0, towers: 0 };
    const actions = { credits: meta.dates.credits, counts: meta.counts, groups: meta.tell.groups, find: id => keys.get(id),
      go() {}, stair() {}, lens() {}, plate() {}, listen() {}, air() {}, fog() {} };
    for (let j = 0; j < 128; j++) {
      const [details, cards, relief] = await Promise.all([
        data("details/" + j), data("extra/cards/" + j), data("extra/relief/" + j)
      ]);
      for (const [sid, d] of Object.entries(details)) {
        const l = keys.get(sid), card = cards[sid];
        l.clock = clockwork(l);
        const sheet = lightSheet(l, d, actions);
        const require = (result, why) => { if (!result) throw Error(sid + " " + why); };
        if (card) {
          const old = sheet.entries.childElementCount;
          supplement(sheet.entries, card, l, actions);
          require(sheet.entries.childElementCount - old === Object.keys(card).length, "missing entry");
          if (card.tell) {
            const fold = sheet.entries.querySelector('[data-k="told"]');
            fold.open = true;
            fold.dispatchEvent(new Event("toggle"));
            require(fold.querySelectorAll("li button").length === Math.min(16, card.tell.w), "rhythm links");
          }
          for (const item of card.dates ?? []) {
            for (const url of [item.u, ...(item.x?.more ?? [])]) {
              if (url) require([...sheet.entries.querySelectorAll(".dates a")].some(
                a => a.getAttribute("href") === url), "history citation " + url);
            }
          }
          counts.supplements++;
        }
        if (card?.relief) {
          require(cells(relief[sid]).length === 240 * 92, "relief grid");
          counts.grids++;
        }
        const root = document.createElement("div");
        root.append(...sheet.body);
        const err = root.outerHTML.match(/.{0,40}(?:\[object \w+\]|\b(?:NaN|undefined|Infinity)\b|Invalid Date).{0,48}/);
        require(!err, err?.[0]);
        require(!root.querySelector("img[src]"), "eager image");
        const links = root.querySelectorAll(".onward button");
        require(links.length === Number(Boolean(d.tower)) + Number(orders.has(sid)), "plate link count");
        counts.towers += Number(Boolean(d.tower));
        counts.lenses += Number(orders.has(sid));
        counts.sheets++;
      }
    }
    return { counts, expected: { sheets: lights.length, supplements: meta.counts.cards,
      grids: meta.counts.relief, lenses: meta.counts.lens_stations, towers: meta.counts.towers } };
  });
  assert.deepEqual(errors, []);
  assert.deepEqual(stats.counts, stats.expected);
  console.log(stats.counts);
} finally {
  await browser.close();
}
