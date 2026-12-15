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
    const { lightSheet } = await import("./js/leaf.js?ed=zenodo1");
    const { supplement, cells } = await import("./js/extra.js?ed=zenodo1");
    const { clockwork } = await import("./js/rhythm.js");
    const data = name => fetch("data/" + name + ".json").then(r => r.json());
    const [{lights}, meta, lenses] = await Promise.all([data("lights"), data("extra/extra"), data("extra/lenses")]);
    const keys = new Map(lights.map(l => [l.i, l]));
    const orders = new Set(lenses.orders.flatMap(o => o.ids));
    const counts = { sheets: 0, supplements: 0, grids: 0, lenses: 0, towers: 0 };
    const actions = { lights, credits: meta.dates.credits, counts: meta.counts, groups: meta.tell.groups, find: id => keys.get(id),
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
        const upload = sheet.body.find(node => node.classList?.contains("contribute"));
        require(Boolean(upload) === (!d.oll && (!d.photo || d.photo.kind === "archive")), "unexpected contribution link");
        const images = sheet.entries.querySelectorAll('details[data-k="photo"] button.print');
        require(images.length === Number(!!d.oll) + Number(!!d.photo), "missing or repeated photograph");
        if (d.oll) {
          const frame = sheet.entries.querySelector("button.directory")?.closest("figure");
          require(frame?.querySelector('a[href="https://listoflights.org/site/copyright#OLL"]'), "missing OLL credit");
          require(frame.querySelector(`a[href="https://listoflights.org/leuchtfeuer/detail?id=${d.oll.id}"]`)?.innerText.includes(d.oll.code), "wrong OLL source");
          if (d.gallery) require([...sheet.entries.querySelectorAll("a")].some(a => a.getAttribute("href") === d.gallery.url), "lost gallery link");
        }
        if (upload) {
          const links = upload.querySelectorAll("a");
          require(links.length === 1 + Number(Boolean(d.photo_search)), "wrong number of photo resources");
          if (d.photo_search) require(links[0].href === "https://listoflights.org/site/search?q=" + d.photo_search, "invalid lookup");
          const url = new URL(links[links.length - 1].href);
          require(url.origin === "https://commons.wikimedia.org" && url.searchParams.get("description").includes(l.y.toFixed(5))
            && !url.searchParams.has("lat") && !url.searchParams.has("lon"), "wrong camera position");
        }
        const plate = sheet.entries.querySelector('[data-k="site"]') ?? sheet.entries.querySelector('[data-k="tower"]');
        require(plate, "missing plate");
        plate.open = true;
        plate.dispatchEvent(new Event("toggle"));
        require(plate.querySelectorAll(".tower-study, .site-study svg").length === 1, "missing drawing");
        if (d.list?.structure) require(sheet.entries.querySelector(".quote"), "missing original description");
        if (d.mark?.pattern === "horizontal bands") {
          const b = d.mark.bands, count = b?.spans?.length ?? 0;
          const tower = sheet.entries.querySelector('[data-k="tower"]');
          if (tower && tower !== plate) {
            tower.open = true;
            tower.dispatchEvent(new Event("toggle"));
          }
          require(sheet.entries.querySelectorAll(".shaft-band").length === count, "wrong number of bands");
          if (b && !b.held && !count) require(tower.querySelector(".paint-detail"), "unspecified band count");
          if (b?.disputed) require(tower.querySelector("figcaption").textContent.includes("differs"), "hidden discrepancy");
          const front = sheet.body.find(node => node.classList?.contains("front"));
          const sketch = front.querySelector('.elevation[aria-label^="Sketch"]');
          const expected = sketch && d.mark.shape !== "skeletal" ? count : 0;
          require(front.querySelectorAll(".shaft-band").length === expected, "incorrect preview");
        }
        plate.open = false;
        if (card) {
          const old = sheet.entries.childElementCount;
          supplement(sheet.entries, card, l, actions);
          require(sheet.entries.childElementCount - old === Object.keys(card).length, "missing entry");
          if (card.tell) {
            const fold = sheet.entries.querySelector('[data-k="told"]');
            fold.open = true;
            fold.dispatchEvent(new Event("toggle"));
            require(fold.querySelectorAll(".pulse-row").length === 1 + Math.min(3, card.tell.p), "missing rhythm strip");
            require(!fold.querySelector("li button"), "eager matches");
            if (card.tell.w) {
              fold.querySelector(".engraving-toggle").click();
              require(fold.querySelectorAll("li button").length === Math.min(3, card.tell.w), "nearest matches");
              const more = fold.querySelector(".pulse-index > .link");
              for (let i = 3; i < card.tell.w; i += 12) more.click();
              require(more.hidden && fold.querySelectorAll("li button").length === card.tell.w, "rhythm links");
            }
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
