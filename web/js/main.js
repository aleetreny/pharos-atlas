import { Press } from "./press.js";
import { lat, near, stretch, reachPaths } from "./geo.js";
import { Chart } from "./chart.js";
import { plays } from "./rhythm.js";
import { h, lightSheet, indexSheet, aboutSheet, land, pictureCredit } from "./leaf.js?ed=zenodo1";
import * as sound from "./sound.js";

const $ = (id) => document.getElementById(id);
const root = $("chart"), leaf = $("leaf"), imprint = $("imprint"), name = document.title;
const calm = matchMedia("(prefers-reduced-motion: reduce)");

const type = Promise.allSettled(['20px "Old Standard"', '20px "Chonburi"', '18px "IM Fell English"'].map((f) => document.fonts.load(f)));
const sorry = (error) => {
  const retry = h("button", { class: "act", onclick: () => location.reload() }, "Reload the chart");
  leaf.hidden = false;
  leaf.classList.add("open");
  leaf.replaceChildren(h("div", { class: "leaf-scroll", role: "alert" },
    h("h2", {}, "Pharos Atlas"), h("p", {}, "The chart could not be loaded. Check your connection and try again."), retry));
  throw error;
};
const press = new Press();
const index = fetch("data/lights.json").then(async (response) => {
  if (!response.ok) throw new Error("Missing lights index");
  const data = await response.json();
  if (!data?.lights?.length) throw new Error("Empty lights index");
  return data;
});
const [{ lights }, coast] = await Promise.all([index, press.load("data/coast-0.bin", { initial: true }), type]).catch(sorry);
const chart = new Chart(root, lights, press, coast);
chart.calm = calm.matches;
chart.still = calm.matches;

let packs = new Map(), shards = new Map(), hearing = true, pointer = null, sheet = null, air = "20";
// Supplements to the sheets and the plate of towers load only when first wanted.
let supplements = null, notes = null, plates = null;
const cards = new Map(), reliefs = new Map();
const kit = () => (supplements ??= import("./extra.js?ed=zenodo1").catch((error) => { supplements = null; throw error; }));
const facts = () => (notes ??= fetch("data/extra/extra.json").then((r) => {
  if (!r.ok) throw new Error("Missing chart notes");
  return r.json();
}).catch(() => { notes = null; return null; }));
function cached(store, url, id) {
  if (!store.has(url)) {
    const ask = fetch(url).then((r) => { if (!r.ok) throw new Error(url); return r.json(); });
    ask.catch(() => store.delete(url));
    store.set(url, ask);
  }
  return store.get(url).then((all) => all[id] ?? null, () => null);
}
const card = (l) => cached(cards, `data/extra/cards/${l.j}.json?ed=folio`, l.i);
const veiled = () => !!document.getElementById("compare")?.open;

// ---- the name under the hand -----------------------------------------------
// Only the name, only while the pointer rests on a lamp. Any movement of the sheet
// takes it away; the chosen lamp needs none, because its sheet already bears it.
// The narrow gap beside an open sheet can take a name along its margin.
let warmup;
const tip = document.body.appendChild(h("p", { class: "tip", "aria-hidden": "true", hidden: true }));
let tipAt = 0, previewed = null, pendingHover = null;
function hover(l) {
  pendingHover = null;
  root.classList.toggle("over", !!l);
  if (l && l === chart.selected) l = null;
  if (l === chart.hovered) return;
  clearTimeout(warmup);
  chart.hovered = l;
  previewed = null;
  if (!l) { tip.hidden = true; return; }
  // Only fetch local packs for a deliberate hover, never a passing sweep.
  if (!chart.saveData) {
    warmup = setTimeout(() => {
      if (chart.hovered !== l || chart.flight || !leaf.hidden) return;
      entry(l);
      card(l);
      kit().catch(() => {});
      if (l.v) reach(l);
    }, 220);
  }
  tip.textContent = l.n;
  tip.hidden = false;
  tipAt = performance.now();
  const [x, y] = chart.px(l.x, l.wy), w = tip.offsetWidth, t = tip.offsetHeight, g = 8 + l.size * 6 * Math.max(chart.grow, 0.6), sea = l.d === "w" ? -1 : 1;
  const { x0, y0, x1, y1 } = chart.in, c = chart.cover, m = c ? 1 : 6;
  const framed = ([a, b]) => a >= x0 + m && b >= y0 + m && a + w <= x1 - m && b + t <= y1 - m;
  const under = ([a, b]) => (c ? Math.max(0, Math.min(a + w, c.x + c.w) - Math.max(a, c.x)) * Math.max(0, Math.min(b + t, c.y + c.h) - Math.max(b, c.y)) : 0);
  const clear = ([a, b]) => a > x + 5 || a + w < x - 5 || b > y + 5 || b + t < y - 5;
  const keep = ([a, b]) => [Math.min(Math.max(a, x0 + m), x1 - m - w), Math.min(Math.max(b, y0 + m), y1 - m - t)];
  const side = (s) => [s > 0 ? x + g : x - g - w, y - t / 2];
  // landward first, as an engraver would, then seaward, then above or below
  const ways = [side(-sea), side(sea), [x - w / 2, y - g - t], [x - w / 2, y + g]];
  const fits = ways.filter((q) => framed(q) && !under(q));
  // Keep neighbouring lights visible when another side has more open water.
  const unoccupied = ([a, b]) => !chart.seen.some((other) => other !== l && other.sx >= a - 4 && other.sx <= a + w + 4 && other.sy >= b - 4 && other.sy <= b + t + 4);
  let at = fits.find(unoccupied) ?? fits[0];
  if (!at) at = ways.map(keep).find((q) => clear(q) && !under(q));
  if (!at && c) {
    // In the left margin, set the name like the latitude figures on the frame.
    if (x < c.x && c.x - x0 >= t + 2) {
      const end = y - g - w >= y0 + m ? y - g : y + g + w;
      if (end <= y1 - m) {
        const left = Math.round((x0 + c.x - t) / 2);
        tip.style.transform = `translate(${left}px, ${Math.round(end)}px) rotate(-90deg)`;
        return;
      }
    }
    // At a corner of the sheet, use the closest free edge.
    const edges = [[x - w / 2, c.y - t - m], [x - w / 2, c.y + c.h + m], [c.x + c.w + m, y - t / 2]];
    const distance = ([a, b]) => Math.hypot(a + w / 2 - x, b + t / 2 - y);
    at = edges.map(keep).filter((q) => clear(q) && !under(q)).sort((p, q) => distance(p) - distance(q))[0];
  }
  if (!at) at = keep(ways[2]);
  tip.style.transform = `translate(${Math.round(at[0])}px, ${Math.round(at[1])}px)`;
}

// ---- sheets ---------------------------------------------------------------

function lay(kind, { body, focus }, label) {
  leaf.className = kind === "light" ? "" : "open";
  const more = kind === "light" ? h("button", { class: "unfold", "aria-expanded": "false", onclick: () => unfold() }, "Unfold") : "";
  leaf.replaceChildren(h("div", { class: "head" }, more, h("button", { class: "back", onclick: close }, "Back to the chart")), h("div", { class: "leaf-scroll" }, body));
  leaf.setAttribute("aria-label", label);
  leaf.hidden = false;
  leaf.style.animation = "none";
  void leaf.offsetWidth;
  leaf.style.animation = "";
  $("find").setAttribute("aria-expanded", kind === "index");
  $("about").setAttribute("aria-expanded", kind === "about");
  (focus ?? leaf).focus({ preventScroll: true });
  cover();
}

function unfold(open = !leaf.classList.contains("open")) {
  leaf.classList.toggle("open", open);
  const b = leaf.querySelector(".unfold");
  if (b) {
    b.textContent = open ? "Fold" : "Unfold";
    b.setAttribute("aria-expanded", open);
  }
}

// The chart must know which part of it lies under the sheet, at its resting height.
function cover() {
  hover(null);
  if (leaf.hidden) chart.cover = null;
  else if (chart.small) chart.cover = { x: 0, y: innerHeight * 0.44, w: innerWidth, h: innerHeight };
  else {
    const r = leaf.getBoundingClientRect();
    chart.cover = { x: r.left, y: r.top, w: r.width, h: r.height };
  }
  chart.dirty = true;
}
new ResizeObserver(() => { if (!leaf.hidden) cover(); }).observe(leaf);

function close() {
  latest++;
  const was = chart.selected;
  leaf.hidden = true;
  leaf.replaceChildren();
  sheet = null;
  endSignal();
  pendingStrike = null;
  $("find").setAttribute("aria-expanded", "false");
  $("about").setAttribute("aria-expanded", "false");
  chart.selected = null;
  chart.arcs = null;
  document.title = name;
  chart.pour(null, false);
  cover();
  if (location.hash) history.pushState(null, "", location.pathname + location.search);
  if (was) root.focus({ preventScroll: true });
  tools();
}

// Each light's entry lives in one of the shards of details, fetched the first time it is needed.
function entry(l) {
  const url = `data/details/${l.j}.json?ed=oll`;
  if (!shards.has(url)) {
    const ask = fetch(url).then((r) => { if (!r.ok) throw new Error(url); return r.json(); });
    ask.catch(() => shards.delete(url));
    shards.set(url, ask);
  }
  return shards.get(url).then((all) => all[l.i], () => null);
}

// A late response must never replace a newer selection or reopen a closed sheet.
let latest = 0;
async function choose(l, { push = true, fly = true } = {}) {
  if (!l) return;
  const request = ++latest;
  endSignal();
  pointer = sheet = null;
  hover(null);
  chart.selected = l;
  chart.arcs = null;
  chart.pour(null, true);
  if (hearing) pendingStrike = l;
  air = "20";
  document.title = `${l.n}. Pharos Atlas`;
  if (push && location.hash !== `#light=${l.i}`) history.pushState(null, "", `#light=${encodeURIComponent(l.i).replaceAll("%3A", ":")}`);
  if (fly) chart.anticipate(l);
  const map = l.v ? reach(l) : null;
  const more = Promise.all([kit(), card(l), facts()]).catch(() => null);
  const busy = setTimeout(() => {
    if (request === latest) lay("light", { body: [h("h2", {}, l.n), h("p", { role: "status" }, "Opening the record…")] }, l.n);
  }, 280);
  const record = await entry(l);
  clearTimeout(busy);
  if (request !== latest) return;
  const d = record ?? {};
  chart.arcs = d.arcs;
  sheet = lightSheet(l, d, { lights: chart.lights, listen: () => hear(!hearing), go: (k) => choose(k), air: (nm) => { air = nm; if (chart.small) unfold(false); pour(l); }, fog: blow, plate,
    stair: (k) => compare("towers", { at: k.i }), lens: (order) => compare("lens", { order }) });
  const notice = h("p", { class: "note", role: "status", hidden: true });
  const retry = (label) => {
    notice.hidden = false;
    notice.replaceChildren(label + " ", h("button", { class: "act", onclick: () => choose(l, { push: false }) }, "Try again"));
  };
  sheet.body.splice(1, 0, notice);
  if (!record) retry("The full record is unavailable.");
  lay("light", sheet, l.n);
  tools();
  more.then((got) => {
    const [kit, extra, meta] = got ?? [];
    if (!extra || request !== latest || !sheet?.entries) return;
    kit.supplement(sheet.entries, extra, l, { go: (k) => choose(k), find: (id) => chart.byId.get(id), credits: meta?.dates?.credits, counts: meta?.counts, groups: meta?.tell?.groups,
      relief: () => cached(reliefs, `data/extra/relief/${l.j}.json`, l.i) });
  });
  const paths = await map;
  if (request !== latest) return;
  if (fly) approach(l, paths);
  if (paths) chart.pour(paths[air], false);
  else if (record && l.v) retry("The visibility map is unavailable.");
}

async function reach(l) {
  const n = l.v - 1;
  if (!packs.has(n)) {
    const ask = fetch(`data/reach/${n}.json`).then((r) => { if (!r.ok) throw new Error(n); return r.json(); });
    ask.catch(() => packs.delete(n));
    packs.set(n, ask);
  }
  const lit = await packs.get(n).then((all) => all[l.i], () => null);
  return lit ? (l.paths ??= reachPaths(lit)) : null;
}
async function pour(l) {
  const paths = await reach(l);
  if (paths && chart.selected === l) chart.pour(paths[air], false);
}

// Come near enough to read the coast, yet keep the whole lit water in view.
function approach(l, paths) {
  const [fx, fy] = chart.free, { x0, x1, y0 } = chart.in, c = chart.cover;
  const w = chart.small ? x1 - x0 : x1 - Math.max(x0, c ? c.x + c.w : x0), tall = chart.small && c ? c.y - y0 : chart.in.y1 - y0;
  let x = l.x, y = l.wy, k = Math.max(chart.view.k, 420);
  const b = paths?.["20"]?.map((p) => p.box) ?? [];
  if (b.length) {
    const box = [Math.min(...b.map((q) => q[0]), l.x), Math.min(...b.map((q) => q[1]), l.wy), Math.max(...b.map((q) => q[2]), l.x), Math.max(...b.map((q) => q[3]), l.wy)];
    // water that runs across the antimeridian is framed round the lamp alone
    if (box[2] - box[0] < 90) {
      k = Math.min(900, Math.min(w / (box[2] - box[0]), tall / (box[3] - box[1])) * 0.82);
      x = (box[0] + box[2]) / 2;
      y = (box[1] + box[3]) / 2;
    }
  }
  x = near(x, chart.view.x);
  chart.fly({ x: x - (fx - chart.cx) / k, y: y - (fy - chart.cy) / k, k });
}

let signal = null;
function endSignal() {
  if (!signal) return;
  sound.stopFog();
  const { button, s } = signal;
  signal = null;
  button.classList.remove("on");
  button.textContent = "Sound one turn of it";
  s.at(0);
  if (hearing) sound.fade(true);
}

async function blow(f, button, s) {
  if (signal) return endSignal();
  const current = signal = { button, s };
  sound.fade(false);
  let blasts;
  try { blasts = await sound.fogSignal(f); }
  catch {
    if (signal === current) {
      endSignal();
      button.textContent = "Sound unavailable. Try again";
    }
    return;
  }
  if (signal !== current) { if (!signal) sound.stopFog(); return; }
  const t0 = performance.now(), end = blasts.at(-1)[1] + 700;
  button.classList.add("on");
  button.textContent = "Stop";
  const run = () => {
    if (signal !== current) return;
    const t = performance.now() - t0;
    if (t > end) return endSignal();
    s.at(Math.min(1, Math.max(0, t - 100) / s.total));
    requestAnimationFrame(run);
  };
  run();
}

function plate(p) {
  // the small print stands in until the large one arrives, and stays if it never does
  const box = $("plate"), img = h("img", { src: p.thumb, alt: p.title, referrerpolicy: p.code ? "origin" : "no-referrer" });
  const wide = p.code ? Math.min(p.w, 960) : p.w >= 1280 ? 960 : Math.min(p.w, 500);
  if (!p.code && wide === 960) {
    const large = new Image();
    large.referrerPolicy = "no-referrer";
    large.onload = () => { img.src = large.src; };
    large.src = p.thumb.replace("/500px-", "/960px-");
  }
  img.style.aspectRatio = `${p.w} / ${p.h}`;
  img.style.width = `min(${wide}px, 100%, calc((94dvh - 120px) * ${p.w / p.h}))`;
  img.onerror = () => img.replaceWith(h("p", {}, "Image unavailable. See the source below."));
  box.replaceChildren(img,
    h("form", { method: "dialog" }, h("button", {}, "Close")),
    h("p", { class: "credit" }, `${p.title}. `, pictureCredit(p)));
  box.showModal();
}
$("plate").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });

// The towers side by side and the lens: one window over the chart, opened on demand.
async function compare(panel, options = {}) {
  let mod;
  try { mod = await (plates ??= import("./compare.js?ed=zenodo1").catch((error) => { plates = null; throw error; })); }
  catch {
    const said = imprint.textContent;
    imprint.textContent = "The towers could not be opened. Check your connection and try again.";
    imprint.classList.add("now");
    setTimeout(() => { imprint.classList.remove("now"); imprint.textContent = said; }, 6000);
    return;
  }
  mod.open(panel, options, { light: (id) => chart.byId.get(id), land, go: (l) => { if (l) choose(l); } });
}

// ---- listening ------------------------------------------------------------

let pendingStrike = null;
function soundLabels() {
  const label = hearing ? "Mute" : "Listen";
  $("listen").textContent = label;
  $("listen").classList.toggle("on", hearing);
  if (sheet?.hear) {
    sheet.hear.classList.toggle("on", hearing);
    sheet.hear.querySelector("span").textContent = label;
  }
}

// Create the context directly in the gesture, before waiting for sheet data.
// A link opened in a fresh tab can defer its first flash until this point.
function unlock(e) {
  if (!hearing || signal || document.hidden || e?.target?.closest?.("#listen, .voice")) return;
  if (sound.state().context === "running") return;
  if (!window.AudioContext && !window.webkitAudioContext) return;
  sound.wake().then(() => { if (hearing && !signal) sound.fade(true); }).catch(() => hear(false));
}
for (const event of ["pointerup", "keydown", "click"]) document.addEventListener(event, unlock, true);

function hear(on) {
  hearing = on;
  endSignal();
  soundLabels();
  pendingStrike = on ? chart.selected : null;
  if (!on) {
    sound.fade(false);
    chart.ear = null;
    chart.audible = [];
    return;
  }
  if (chart.still && !chart.calm) { chart.still = false; tools(); }
  unlock();
  sound.fade(true);
}

function ear(running) {
  if (!running || !leaf.hidden || veiled()) return null;
  return pointer && chart.inside(...pointer) ? pointer : null;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { endSignal(); sound.asleep(); }
  else if (sound.state().context !== "none") unlock();
});

// ---- hands on the sheet ---------------------------------------------------

const touches = new Map();
let drag = null, glide = null, pinch = null;
const spot = (e) => [e.clientX, e.clientY];
function span() {
  const [a, b] = touches.values();
  return {
    x: (a[0] + b[0]) / 2,
    y: (a[1] + b[1]) / 2,
    d: Math.max(20, Math.hypot(a[0] - b[0], a[1] - b[1])),
  };
}

root.addEventListener("pointerdown", (e) => {
  if (e.button) return;
  pendingHover = null;
  root.setPointerCapture(e.pointerId);
  touches.set(e.pointerId, spot(e));
  chart.flight = glide = null;
  if (touches.size === 1) drag = { at: spot(e), last: spot(e), moved: 0, v: [0, 0], t: performance.now(), touch: e.pointerType !== "mouse" };
  else { drag = null; pinch = span(); }
});
root.addEventListener("pointermove", (e) => {
  const p = spot(e);
  if (e.pointerType === "mouse") pointer = p;
  if (!touches.has(e.pointerId)) {
    if (e.pointerType !== "touch") pendingHover = p;
    return;
  }
  touches.set(e.pointerId, p);
  if (touches.size > 1) {
    // Zoom and translate around the same world coordinate, including the
    // first movement after a second finger lands.
    const now = span();
    if (pinch) chart.zoomAt(now.x, now.y, now.d / pinch.d, pinch.x, pinch.y);
    pinch = now;
    return;
  }
  if (!drag) return;
  const dx = p[0] - drag.last[0], dy = p[1] - drag.last[1], t = performance.now(), dt = Math.max(1, t - drag.t);
  drag.moved = Math.max(drag.moved, Math.hypot(p[0] - drag.at[0], p[1] - drag.at[1]));
  if (drag.moved < (drag.touch ? 8 : 4)) return;
  if (!root.classList.contains("held")) { root.classList.add("held"); hover(null); }
  chart.pan(dx, dy);
  // Time-based smoothing gives the same release on a trackpad and phone.
  const a = 1 - Math.exp(-dt / 32);
  drag.v[0] += (dx / dt - drag.v[0]) * a;
  drag.v[1] += (dy / dt - drag.v[1]) * a;
  drag.last = p;
  drag.t = t;
});
let tapped = { t: 0, at: [0, 0] };
const lift = (e) => {
  if (!touches.delete(e.pointerId)) return;
  if (touches.size > 1) { pinch = span(); return; }
  if (pinch && touches.size === 1) {
    // Continue a pinch as a pan. Lifting the last finger must not open a light.
    const p = touches.values().next().value;
    drag = { at: p, last: p, moved: 8, v: [0, 0], t: performance.now(), touch: true };
    pinch = null;
    return;
  }
  pinch = null;
  root.classList.remove("held");
  const d = drag;
  drag = null;
  if (!d || e.type === "pointercancel") return;
  if (d.moved < (d.touch ? 8 : 4)) {
    const p = spot(e), now = performance.now(), l = chart.nearest(...p, d.touch ? 24 : 15);
    if (l) return void choose(l);
    if (now - tapped.t < 340 && Math.hypot(p[0] - tapped.at[0], p[1] - tapped.at[1]) < 30) {
      const [x, y] = chart.at(...p), k = chart.view.k * 2.2;
      chart.fly({ x: x - (p[0] - chart.cx) / k, y: y - (p[1] - chart.cy) / k, k }, 700);
    }
    tapped = { t: now, at: p };
    return;
  }
  if (performance.now() - d.t < 60 && !chart.calm && Math.hypot(...d.v) > .02) glide = { v: d.v, t: performance.now() };
};
root.addEventListener("pointerup", lift);
root.addEventListener("pointercancel", lift);
root.addEventListener("pointerleave", () => {
  pointer = null;
  hover(null);
});
root.addEventListener("wheel", (e) => {
  e.preventDefault();
  hover(null);
  chart.flight = glide = null;
  const step = e.deltaMode === 1 ? 30 : 1;
  chart.zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * step * (e.ctrlKey ? 0.011 : 0.0021)));
}, { passive: false });
for (const g of ["gesturestart", "gesturechange"]) root.addEventListener(g, (e) => e.preventDefault());

const step = (f) => { const [x, y] = chart.free, [wx, wy] = chart.at(x, y), k = Math.min(2600, Math.max(chart.minK, chart.view.k * f)); chart.fly({ x: wx - (x - chart.cx) / k, y: wy - (y - chart.cy) / k, k }, 600); };
root.addEventListener("keydown", (e) => {
  const far = 90, move = { ArrowLeft: [far, 0], ArrowRight: [-far, 0], ArrowUp: [0, far], ArrowDown: [0, -far] }[e.key];
  if (move) chart.pan(...move);
  else if (e.key === "+" || e.key === "=") step(1.8);
  else if (e.key === "-") step(1 / 1.8);
  else if (e.key === "0") chart.home_();
  else return;
  e.preventDefault();
});
addEventListener("keydown", (e) => { if (e.key === "Escape" && !leaf.hidden && !document.querySelector("dialog[open]")) close(); });

$("in").onclick = () => step(1.8);
$("out").onclick = () => step(1 / 1.8);
$("whole").onclick = () => chart.home_();
$("listen").onclick = () => hear(!hearing);
$("hold").onclick = () => { chart.still = !chart.still; tools(); };
$("towers").onclick = () => compare("towers");
$("find").onclick = () => { if ($("find").ariaExpanded === "true") return close(); drop(); lay("index", indexSheet(chart.lights, chart.seen, { go: (l) => choose(l) }), "Find a light"); };
$("about").onclick = () => {
  if ($("about").ariaExpanded === "true") return close();
  drop();
  const lands = new Set(chart.lights.map((l) => l.c).filter(Boolean)).size;
  lay("about", aboutSheet({ all: chart.lights.length, play: chart.lights.filter((l) => plays(l.a)).length, lands }, { towers: () => compare("towers") }), "About this chart");
};
function drop() {
  latest++;
  endSignal();
  pendingStrike = null;
  sheet = null;
  chart.selected = null;
  chart.arcs = null;
  document.title = name;
  chart.pour(null, false);
  if (location.hash) history.pushState(null, "", location.pathname + location.search);
}

function tools() {
  soundLabels();
  const compact = innerWidth < 1040, action = chart.still ? "Resume" : "Pause";
  const hold = $("hold");
  hold.classList.toggle("paused", chart.still);
  hold.title = action + " the lamps";
  hold.setAttribute("aria-label", hold.title);
  hold.querySelector("span").textContent = compact ? action : hold.title;
  $("find").textContent = compact ? "Find" : "Find a light";
  $("whole").querySelector("span").textContent = compact ? "World" : "Whole world";
}

// A Mercator scale holds along one parallel. Over a wide view the rule says which.
let shown = "";
function margin() {
  const away = !chart.whole;
  if ($("whole").hidden === away) $("whole").hidden = !away;
  const { y0, y1 } = chart.in, north = lat(chart.at(0, y0)[1]), south = lat(chart.at(0, y1)[1]);
  const wide = north - south > 9, middle = Math.max(-80, Math.min(80, lat(chart.view.y)));
  const along = wide ? Math.round(middle / 10) * 10 : middle;
  const mile = (chart.view.k * stretch(along)) / 60;
  const n = [5000, 2000, 1000, 500, 200, 100, 50, 20, 10, 5, 2, 1, 0.5].find((v) => v * mile <= 96) ?? 0.5;
  const where = !wide ? "" : along ? ` at ${Math.abs(along)}° ${along > 0 ? "N" : "S"}` : " at the Equator";
  const t = `${n}:${Math.round(n * mile)}${where}`;
  if (t !== shown) {
    shown = t;
    $("rule").firstChild.style.width = `${n * mile}px`;
    $("rule").lastChild.textContent = `${n === 1 ? "1 mile" : `${n.toLocaleString("en-GB")} miles`}${where}`;
  }
}

// ---- the watch ------------------------------------------------------------

let spoke = 0, marginSerial = -1, lastEar, lastSerial, lastLight;
function tick(now) {
  if (glide) {
    const dt = Math.min(40, Math.max(0, now - glide.t));
    glide.t = Math.max(glide.t, now);
    const f = Math.exp(-dt / 210);
    const run = 210 * (1 - f);
    chart.pan(glide.v[0] * run, glide.v[1] * run);
    glide.v = [glide.v[0] * f, glide.v[1] * f];
    if (Math.hypot(...glide.v) < 0.02) glide = null;
  }
  // the sheet moved under the name: take it away until the hand moves again
  if (chart.hovered && chart.restless > tipAt) hover(null);
  if (pendingHover && !chart.flight && !glide) hover(chart.nearest(...pendingHover, 15));
  const running = hearing && !signal && sound.state().context === "running";
  chart.ear = ear(running);
  if (!running) lastSerial = -1;
  if (running && (pendingStrike || now - spoke > 45)) {
    spoke = now;
    const l = chart.selected;
    // The audio clock still advances while the cursor is parked. Only the
    // geometry of the nearest six can be reused, never the note schedule.
    if (chart.ear !== lastEar || chart.serial !== lastSerial || l !== lastLight) {
      chart.audible = l ? (l.clock ? [{ light: l, clock: l.clock, loud: .82, side: 0 }] : []) : chart.heard();
      lastEar = chart.ear;
      lastSerial = chart.serial;
      lastLight = l;
    }
    const paused = chart.still && !chart.calm;
    if (pendingStrike && !paused) sound.strike(pendingStrike);
    // Wait for the hand to settle so passing through a cluster stays quiet.
    const hoverLight = chart.hovered;
    if (!paused && chart.ear && !touches.size && hoverLight?.clock && hoverLight !== previewed && now - tipAt > 140) {
      sound.strike(hoverLight);
      previewed = hoverLight;
    }
    if (!paused) pendingStrike = null;
    sound.listen(paused ? [] : chart.audible, performance.now());
  }
  if (!veiled()) chart.frame(now);
  if (sheet?.turn && chart.selected?.clock && !chart.selected.clock.steady && !chart.still) {
    const c = chart.selected.clock;
    sheet.turn.at(((now + c.shift) % c.period) / c.period);
  }
  if (marginSerial !== chart.serial) { marginSerial = chart.serial; margin(); }
  requestAnimationFrame(tick);
}

function follow() {
  let id;
  try { id = decodeURIComponent(location.hash.match(/^#light=(.+)/)?.[1] ?? ""); }
  catch { id = null; }
  const l = chart.byId.get(id);
  if (l) { if (l !== chart.selected) choose(l, { push: false }); }
  else if (chart.selected) close();
}
addEventListener("popstate", follow);
addEventListener("hashchange", follow);
addEventListener("resize", () => { hover(null); chart.resize(); cover(); tools(); });
calm.addEventListener("change", () => { chart.calm = chart.still = calm.matches; tools(); });
tools();
follow();
requestAnimationFrame(tick);
window.pharos = { chart, sound };
