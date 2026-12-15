// One window over the chart with two plates. Towers: every structure whose height
// is known, tallest first, side by side at one scale beside a person 1.75 m tall.
// The scale follows the tallest tower in view, so the shortest can still be read.
// The lens: how Fresnel's rings of glass gather a flame, and the orders of the
// reference table drawn to scale. Both lead back to the sheets of the chart.
import { h, link, ORDER_NAME } from "./leaf.js?ed=zenodo1";
import { plain } from "./search.js";
import { PERSON } from "./elevation.js?ed=paint";

const INK = "#37322a", SOFT = "#5d5443", SLIP = "#f3e9cf", STONE = "#e6d9b8", GAMBOGE = "#f7c325", WASH = "rgba(247, 195, 37, .2)";
const NS = "http://www.w3.org/2000/svg";
const svg = (tag, props = {}, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};
const n = (v) => v.toLocaleString("en-GB");
const figure = (m) => (m >= 10 ? String(Math.round(m)) : String(Number(m.toFixed(1))));
const metres = (m) => `${Number(m.toFixed(2)).toLocaleString("en-GB")} m`;
const get = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(url); return r.json(); });
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const listed = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
let person = null;

let box = null, act = null, current = null, towers = null, stair = null, lensData = null, lens = null;
const tabs = {}, panes = {};

export function open(which, options = {}, given) {
  act = given;
  build();
  if (!box.open) box.showModal();
  show(which, { ...options, focus: true });
}

function build() {
  if (box) return;
  person = new Path2D(PERSON);
  const list = h("div", { class: "tabs", role: "tablist", "aria-label": "Plates" });
  for (const [key, label] of [["towers", "Towers"], ["lens", "The lens"]]) {
    tabs[key] = h("button", { type: "button", role: "tab", id: `tab-${key}`, "aria-controls": `pane-${key}`, "aria-selected": "false", tabindex: "-1", onclick: () => show(key, { focus: false }) }, label);
    panes[key] = h("section", { class: `pane pane-${key}`, role: "tabpanel", id: `pane-${key}`, "aria-labelledby": `tab-${key}`, hidden: true });
    list.append(tabs[key]);
  }
  list.addEventListener("keydown", (e) => {
    const keys = ["towers", "lens"], at = keys.findIndex((k) => tabs[k] === document.activeElement);
    if (at < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const next = e.key === "Home" ? 0 : e.key === "End" ? 1 : 1 - at;
    show(keys[next], { focus: false });
    tabs[keys[next]].focus();
  });
  box = h("dialog", { id: "compare", "aria-label": "Towers and the lens" },
    h("div", { class: "compare-head" }, list, h("button", { type: "button", class: "back", onclick: () => box.close() }, "Back to the chart")),
    panes.towers, panes.lens);
  box.addEventListener("click", (e) => { if (e.target === box) box.close(); });
  document.body.append(box);
}

async function show(which, options = {}) {
  current = which;
  for (const key of ["towers", "lens"]) {
    const on = key === which;
    tabs[key].setAttribute("aria-selected", String(on));
    tabs[key].tabIndex = on ? 0 : -1;
    panes[key].hidden = !on;
  }
  if (which === "towers") await showTowers(options);
  else await showLens(options);
}

async function showTowers(options) {
  if (!stair) {
    panes.towers.replaceChildren(h("p", { class: "note", role: "status" }, "Setting out the towers…"));
    try { towers ??= await get("data/extra/towers.json?ed=paint"); }
    catch {
      panes.towers.replaceChildren(h("p", { class: "note", role: "alert" }, "The towers could not be loaded. ",
        h("button", { type: "button", class: "link", onclick: () => showTowers(options) }, "Try again")));
      return;
    }
    stair ??= new Stair(panes.towers, towers);
  }
  if (current === "towers") stair.wake(options.at, options.focus);
}

async function showLens(options) {
  if (!lens) {
    panes.lens.replaceChildren(h("p", { class: "note", role: "status" }, "Setting out the lenses…"));
    try { lensData ??= await get("data/extra/lenses.json"); }
    catch {
      panes.lens.replaceChildren(h("p", { class: "note", role: "alert" }, "The lenses could not be loaded. ",
        h("button", { type: "button", class: "link", onclick: () => showLens(options) }, "Try again")));
      return;
    }
    lens ??= new Lens(panes.lens, lensData);
  }
  if (current === "lens") {
    lens.pick(options.order);
    if (options.focus) lens.enter(options.order);
  }
}

function go(id) {
  const l = act.light(id);
  if (!l) return;
  box.close();
  act.go(l);
}

// ---- towers --------------------------------------------------------------------------

const WHAT = {
  b: () => "Light on a building or other structure.",
  r: () => "Replica.",
  e: (year) => `Historical estimate. Ended in ${year} per Wikidata.`,
  x: (year) => (year ? `Wikidata records an end in ${year}.` : "Wikidata records an end, without a year."),
};

class Stair {
  constructor(root, data) {
    this.rows = data.rows;
    this.N = this.rows.length;
    this.outlines = data.outlines ?? {};
    this.bands = data.bands ?? {};
    this.credits = data.credits ?? {};
    this.shapes = data.shapes ?? [];
    this.at = new Map(this.rows.map((r, i) => [r[0], i]));
    this.focus = 0;
    this.hover = -1;
    this.touch = false;
    this.armed = -1;
    this.queued = false;
    this.u = 0;
    this.names = new Map();
    const count = (c) => this.rows.filter((r) => r[5] === c).length;
    const built = count("b"), copies = count("r"), ended = count("x");
    const guessed = this.rows.filter((r) => r[5] === "e").map((r) => act.light(r[0])?.n).filter(Boolean);
    const caution = [
      "The figure stands 1.75 m tall. The scale follows the tallest structure in view. Only heights are to scale.",
      built ? `Plain blocks include ${n(built)} lights on buildings, chimneys, silos, churches or monuments.` : "",
      copies ? `There is also ${copies === 1 ? "one replica" : copies + " replicas"}.` : "",
      guessed.length ? `The dashed outline of ${listed(guessed)} marks an estimated height.` : "",
      ended ? `Pale outlines mark ${n(ended)} lights with an end date in Wikidata.` : "",
    ].filter(Boolean).join(" ");
    this.caption = h("div", { class: "caption" });
    this.canvas = h("canvas", { "aria-hidden": "true" });
    this.spacer = h("div", { class: "spacer" });
    this.scroller = h("div", { class: "scroller", tabindex: "0", role: "slider", "aria-orientation": "horizontal", "aria-valuemin": "1", "aria-valuemax": String(this.N),
      "aria-label": "Towers, tallest first. Arrow keys move from one to the next; Enter finds it on the chart." }, this.spacer);
    this.stage = h("div", { class: "stage" }, this.canvas, this.scroller);
    this.map = h("canvas", { class: "overview", "aria-hidden": "true" });
    root.replaceChildren(
      h("div", { class: "stair-head" },
        h("h2", {}, "Towers by height"),
        h("p", { class: "lede" }, `${n(this.N)} structures, tallest first. Scroll across and choose one to visit.`)),
      this.caption, this.stage, this.map,
      h("div", { class: "stair-foot" }, legend(),
        h("details", { class: "credit" },
          h("summary", { class: "link" }, "Scale and sources"),
          h("p", {}, caution),
          h("p", {}, "Heights from the NGA and U.S. Coast Guard lists, national registers and Wikidata. Select a traced outline to see its Wikimedia Commons credit and licence."))));

    this.scroller.addEventListener("scroll", () => this.scrolled());
    this.scroller.addEventListener("pointerdown", (e) => { this.touch = e.pointerType !== "mouse"; });
    this.scroller.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse") return;
      const i = this.index(e);
      if (i !== this.hover) { this.hover = i; this.tell(); this.queue(); }
    });
    this.scroller.addEventListener("pointerleave", () => { if (this.hover >= 0) { this.hover = -1; this.tell(); this.queue(); } });
    this.scroller.addEventListener("click", (e) => {
      const i = this.index(e);
      if (i < 0) return;
      // A finger first chooses, then goes with a second touch; a pointer goes at once.
      if (this.touch && this.armed !== i) { this.armed = i; this.choose(i, false); }
      else go(this.rows[i][0]);
    });
    this.scroller.addEventListener("wheel", (e) => {
      if (e.ctrlKey || Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
      e.preventDefault();
      this.scroller.scrollLeft += e.deltaY * (e.deltaMode === 1 ? 30 : e.deltaMode === 2 ? this.W : 1);
    }, { passive: false });
    this.scroller.addEventListener("keydown", (e) => this.key(e));
    const jump = (e) => {
      const r = this.map.getBoundingClientRect(), f = clamp((e.clientX - r.left) / r.width, 0, 1);
      const i = Math.round(f * (this.N - 1));
      this.scroller.scrollLeft = Math.max(0, (i - this.count / 2) * this.slot);
      this.focus = clamp(i, 0, this.N - 1);
      this.tell();
    };
    this.map.addEventListener("pointerdown", (e) => { this.map.setPointerCapture(e.pointerId); this.dragging = true; jump(e); });
    this.map.addEventListener("pointermove", (e) => { if (this.dragging) jump(e); });
    this.map.addEventListener("pointerup", () => { this.dragging = false; });
    this.map.addEventListener("pointercancel", () => { this.dragging = false; });
    new ResizeObserver(() => this.measure()).observe(this.stage);
  }

  wake(at, focus = true) {
    this.measure();
    if (at && this.at.has(at)) {
      this.focus = this.at.get(at);
      this.hover = -1;
      this.scroller.scrollLeft = Math.max(0, (this.focus - Math.floor(this.count / 3)) * this.slot);
    }
    this.tell();
    this.queue();
    if (focus) this.scroller.focus({ preventScroll: true });
  }

  measure() {
    const r = this.stage.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const u = this.u;
    this.W = r.width;
    this.H = r.height;
    this.small = this.W < 560;
    this.slot = this.small ? 26 : 30;
    this.gutter = 76;
    this.foot = this.H < 300 ? 74 : this.small ? 98 : 118;
    this.top = 24;
    this.base = this.H - this.foot;
    this.plot = this.base - this.top;
    this.count = Math.max(1, Math.ceil((this.W - this.gutter) / this.slot));
    // The figure grows with the scale; the field of towers starts after it.
    this.room = (ph) => Math.max(this.gutter, 46 + 0.36 * ph + 6);
    this.spacer.style.width = `${this.room((1.75 * this.plot) / 1.9) + this.N * this.slot + 18}px`;
    this.dpr = Math.min(2, devicePixelRatio || 1);
    this.canvas.width = Math.round(this.W * this.dpr);
    this.canvas.height = Math.round(this.H * this.dpr);
    const m = this.map.getBoundingClientRect();
    this.mapW = m.width;
    this.mapH = m.height;
    this.map.width = Math.round(m.width * this.dpr);
    this.map.height = Math.round(m.height * this.dpr);
    this.profile = null;
    this.names.clear();
    this.scroller.scrollLeft = u * this.slot;
    this.draw();
  }

  scrolled() {
    const u = this.scroller.scrollLeft / this.slot, last = u + (this.W - (this.g ?? this.gutter)) / this.slot - 1;
    // The chosen tower stays in view: scrolling carries the choice along.
    if (this.focus < Math.ceil(u) || this.focus > Math.floor(last)) {
      this.focus = clamp(this.focus < u ? Math.ceil(u) : Math.floor(last), 0, this.N - 1);
      this.tell();
    }
    this.queue();
  }

  index(e) {
    const r = this.stage.getBoundingClientRect(), x = e.clientX - r.left;
    const g = this.g ?? this.gutter;
    if (x < g) return -1;
    const i = Math.floor(this.scroller.scrollLeft / this.slot + (x - g) / this.slot);
    return i >= 0 && i < this.N ? i : -1;
  }

  key(e) {
    const page = Math.max(1, this.count - 2);
    const by = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, PageDown: page, PageUp: -page }[e.key];
    if (by) this.choose(this.focus + by, true);
    else if (e.key === "Home") this.choose(0, true);
    else if (e.key === "End") this.choose(this.N - 1, true);
    else if (e.key === "Enter" || e.key === " ") go(this.rows[this.focus][0]);
    else return;
    e.preventDefault();
  }

  choose(i, follow) {
    this.focus = clamp(i, 0, this.N - 1);
    this.hover = -1;
    if (follow) {
      const u = this.scroller.scrollLeft / this.slot, room = Math.floor((this.W - (this.g ?? this.gutter)) / this.slot);
      if (this.focus < u) this.scroller.scrollLeft = this.focus * this.slot;
      else if (this.focus > u + room - 1) this.scroller.scrollLeft = (this.focus - room + 1) * this.slot;
    }
    this.tell();
    this.queue();
  }

  shown() { return this.hover >= 0 ? this.hover : this.focus; }

  describe(i) {
    const [id, m, , , , cls, year] = this.rows[i], l = act.light(id);
    return { id, m, cls, l, name: l?.n ?? id, where: act.land(l?.c) ?? "", what: WHAT[cls]?.(year) ?? "" };
  }

  tell() {
    const t = this.describe(this.shown()), i = this.shown(), credit = this.credits[t.id];
    this.caption.replaceChildren(...[
      h("span", { class: "rank" }, `No. ${n(i + 1)}`),
      h("strong", { class: "name" }, t.name),
      t.where ? h("span", {}, t.where) : null,
      h("span", { class: "height" }, `${t.cls === "e" ? "about " : ""}${metres(t.m)}`),
      t.what ? h("span", { class: "what" }, t.what) : null,
      credit ? h("span", { class: "what" }, "Outline traced from a photograph", credit[0] ? ` by ${credit[0]}` : "", ", ", link(credit[2], "Commons"), credit[1] ? [", ", link(credit[3], credit[1])] : null, ".") : null,
      h("button", { type: "button", class: "link", "aria-label": `Find ${t.name} on the chart`, onclick: () => go(t.id) }, "Find it on the chart"),
    ].filter(Boolean));
    const f = this.describe(this.focus);
    this.scroller.setAttribute("aria-valuenow", String(this.focus + 1));
    this.scroller.setAttribute("aria-valuetext", `${f.name}${f.where ? `, ${f.where}` : ""}, ${f.cls === "e" ? "about " : ""}${metres(f.m).replace(" m", " metres")}. ${n(this.focus + 1)} of ${n(this.N)}.${f.what ? ` ${f.what}` : ""}`);
  }

  queue() {
    if (this.queued) return;
    this.queued = true;
    requestAnimationFrame(() => this.draw());
  }

  draw() {
    this.queued = false;
    if (!this.W || !box?.open) return;
    const c = this.canvas.getContext("2d"), { W, H, slot, base, top, plot, dpr } = this;
    const u = (this.u = this.scroller.scrollLeft / slot);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, W, H);
    const i0 = clamp(Math.floor(u), 0, this.N - 1), f = clamp(u - i0, 0, 1);
    const a = this.rows[i0][1], b = this.rows[Math.min(this.N - 1, i0 + 1)][1];
    const tallest = Math.max(a + (b - a) * f, 1.9), s = plot / tallest;
    const gutter = (this.g = this.room(1.75 * s));

    // Graduations in metres, and the figure, in the margin.
    const step = [0.25, 0.5, 1, 2, 5, 10, 20, 50].find((v) => v * s >= 34) ?? 100;
    c.font = '11px "Old Standard", serif';
    c.textAlign = "right";
    c.textBaseline = "middle";
    for (let v = step; v <= tallest + step; v += step) {
      const y = Math.round(base - v * s) + 0.5;
      if (y < top - 10) break;
      c.strokeStyle = "rgba(55, 50, 42, .2)";
      c.setLineDash([1, 3]);
      c.beginPath(); c.moveTo(gutter - 4, y); c.lineTo(W, y); c.stroke();
      c.setLineDash([]);
      c.strokeStyle = INK;
      c.beginPath(); c.moveTo(this.gutter - 46, y); c.lineTo(this.gutter - 40, y); c.stroke();
      c.fillStyle = SOFT;
      c.fillText(String(v), this.gutter - 49, y);
    }
    c.fillText("m", this.gutter - 49, top - 12);
    c.strokeStyle = INK;
    c.beginPath(); c.moveTo(this.gutter - 40.5, base); c.lineTo(this.gutter - 40.5, top - 4); c.stroke();
    const ph = 1.75 * s, px = Math.max(this.gutter - 20, 46 + 0.18 * ph);
    c.save();
    c.translate(px, base);
    c.scale(ph / 100, ph / 100);
    c.fillStyle = INK;
    c.fill(person);
    c.beginPath(); c.arc(0, -93, 7, 0, Math.PI * 2); c.fill();
    c.restore();
    if (ph < 22) {
      c.textAlign = "center";
      c.fillStyle = INK;
      c.font = '10px "Old Standard", serif';
      c.fillText("1.75", px, base - ph - 14);
      c.beginPath(); c.moveTo(px, base - ph - 8); c.lineTo(px, base - ph - 2); c.stroke();
    }

    // The towers, clipped to their own field.
    const shown = this.shown();
    c.save();
    c.beginPath(); c.rect(gutter, 0, W - gutter, H); c.clip();
    const end = Math.min(this.N, i0 + this.count + 2);
    for (let i = i0; i < end; i++) {
      const x = gutter + (i - u) * slot + slot / 2;
      if (x < gutter - slot) continue;
      if (i === shown) {
        c.fillStyle = WASH;
        c.fillRect(x - slot / 2, 0, slot, H);
      }
      this.tower(c, this.rows[i], x, s, i === shown);
    }
    c.restore();
    c.strokeStyle = INK;
    c.lineWidth = 1.2;
    c.beginPath(); c.moveTo(this.gutter - 40, base + 0.5); c.lineTo(W, base + 0.5); c.stroke();
    c.lineWidth = 1;
    this.overview(u);
  }

  tower(c, row, x, s, on) {
    const [id, m, kind, shape, flags, cls] = row, hp = m * s, max = this.slot - 6, base = this.base;
    c.save();
    c.strokeStyle = INK;
    c.lineJoin = "round";
    if (cls === "x") c.globalAlpha = 0.4;
    if (cls === "b" || cls === "r") this.block(c, x, hp, max, cls === "b");
    else if (cls === "e") this.ghost(c, x, hp, max);
    else if (kind === "o" && this.outlines[id]) this.outline(c, this.outlines[id], x, hp, max);
    else if (kind === "s") this.sketch(c, x, hp, m, this.shapes[shape - 1], flags, max, this.bands[id]);
    else this.bar(c, x, hp, max);
    c.restore();
    c.fillStyle = on ? INK : SOFT;
    c.textAlign = "center";
    c.textBaseline = "alphabetic";
    c.font = `${on ? 12 : 10.5}px "Old Standard", serif`;
    c.fillText(`${cls === "e" ? "≈" : ""}${figure(m)}`, x, Math.max(12, base - hp - 6));
    const l = act.light(id), size = on ? 12 : 11, room = this.foot - 14;
    c.save();
    c.translate(x, base + 9);
    c.rotate(-Math.PI / 2);
    c.textAlign = "right";
    c.textBaseline = "middle";
    c.font = `${size}px Chonburi, "Old Standard", serif`;
    c.fillStyle = on ? INK : SOFT;
    c.fillText(this.fit(c, l?.n ?? id, room, size), 0, 0);
    c.restore();
  }

  fit(c, text, room, size) {
    const key = `${size}|${text}`;
    let out = this.names.get(key);
    if (out === undefined) {
      out = text;
      if (c.measureText(out).width > room) {
        while (out.length > 1 && c.measureText(`${out}…`).width > room) out = out.slice(0, -1);
        out = `${out.trimEnd()}…`;
      }
      this.names.set(key, out);
    }
    return out;
  }

  // A light on a building or another structure: a plain block, never a tower.
  block(c, x, hp, max, lit) {
    const w = Math.min(max, Math.max(6, hp * 0.42)), y0 = this.base - hp;
    c.fillStyle = STONE;
    c.fillRect(x - w / 2, y0, w, hp);
    c.beginPath();
    for (let y = y0 + 3.5; y < this.base - 1; y += 3.5) { c.moveTo(x - w / 2, y); c.lineTo(x + w / 2, y); }
    c.strokeStyle = "rgba(55, 50, 42, .32)";
    c.lineWidth = 0.6;
    c.stroke();
    c.strokeStyle = INK;
    c.lineWidth = 1;
    c.strokeRect(x - w / 2 + 0.5, y0 + 0.5, w - 1, Math.max(0, hp - 0.5));
    if (lit) {
      c.beginPath(); c.arc(x, y0 - 3, 2.4, 0, Math.PI * 2);
      c.fillStyle = GAMBOGE; c.fill(); c.lineWidth = 0.8; c.stroke();
    }
  }

  // A height known only from history: a dashed outline.
  ghost(c, x, hp, max) {
    const y0 = this.base - hp, lower = Math.min(max / 2, hp * 0.11), upper = lower * 0.55;
    c.setLineDash([3, 3]);
    c.lineWidth = 1;
    c.beginPath();
    c.moveTo(x - lower, this.base); c.lineTo(x - upper, y0 + hp * 0.08); c.lineTo(x - upper * 0.6, y0);
    c.lineTo(x + upper * 0.6, y0); c.lineTo(x + upper, y0 + hp * 0.08); c.lineTo(x + lower, this.base);
    c.stroke();
    c.setLineDash([]);
  }

  bar(c, x, hp, max) {
    const w = Math.min(max, Math.max(3, hp * 0.09)), y0 = this.base - hp;
    c.fillStyle = SLIP;
    c.fillRect(x - w / 2, y0, w, hp);
    c.beginPath();
    for (let y = y0 + 2.5; y < this.base; y += 3) { c.moveTo(x - w / 2, y + Math.min(w, 2)); c.lineTo(x + w / 2, y); }
    c.lineWidth = 0.6;
    c.stroke();
    c.lineWidth = 1;
    c.strokeRect(x - w / 2 + 0.5, y0 + 0.5, w - 1, Math.max(0, hp - 0.5));
  }

  outline(c, xy, x, hp, max) {
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < xy.length; i += 2) { lo = Math.min(lo, xy[i]); hi = Math.max(hi, xy[i]); }
    const mid = (lo + hi) / 2, ky = hp / 1000, kx = Math.min(ky, max / Math.max(1, hi - lo)), half = ((hi - lo) / 2) * kx;
    const p = new Path2D();
    for (let i = 0; i < xy.length; i += 2) p[i ? "lineTo" : "moveTo"](x + (xy[i] - mid) * kx, this.base - xy[i + 1] * ky);
    p.closePath();
    c.fillStyle = SLIP;
    c.fill(p);
    if (hp > 8) {
      c.save();
      c.clip(p);
      c.beginPath();
      for (let y = this.base - hp + 1; y < this.base; y += 2) { c.moveTo(x + half * 0.12, y); c.lineTo(x + half + 1, y - 0.4); }
      c.lineWidth = 0.55;
      c.stroke();
      c.restore();
    }
    c.lineWidth = 1;
    c.stroke(p);
  }

  // The type drawing of the sheets, at the width a slot allows. Only height is to scale.
  sketch(c, x, hp, m, shape, flags, max, bands) {
    const y0 = this.base - hp;
    if (hp < 4) { c.fillStyle = INK; c.fillRect(x - 1, y0, 2, hp); return; }
    const post = flags & 2, house = shape === "house", open = shape === "skeletal";
    const angular = shape === "square or rectangular" || shape === "polygonal" || house;
    const half = Math.min(max / 2, (Math.min(house ? 37 : 24, Math.max(12, 290 / m + 6)) / 145) * hp);
    const gallery = Math.min(half * 0.88, hp * 0.16), neck = gallery * 0.5, top = gallery * 1.9, lo = hp, bottom = half * (post ? 0.24 : 0.89);
    const upper = post || house ? bottom : open || shape === "pyramidal" ? bottom * 0.32 : angular ? bottom * 0.87 : bottom * 0.66;
    const Y = (t) => y0 + top + (lo - top) * t, X = (t) => upper + (bottom - upper) * t;
    const body = new Path2D();
    body.moveTo(x - upper, y0 + top); body.lineTo(x + upper, y0 + top); body.lineTo(x + bottom, y0 + lo); body.lineTo(x - bottom, y0 + lo); body.closePath();
    if (open) {
      c.beginPath();
      for (let i = 0; i < 5; i++) {
        const a = i / 5, b = a + 0.2;
        c.moveTo(x - X(a), Y(a)); c.lineTo(x + X(b), Y(b)); c.moveTo(x + X(a), Y(a)); c.lineTo(x - X(b), Y(b));
      }
      c.moveTo(x, y0 + top); c.lineTo(x, y0 + lo);
      c.lineWidth = 0.8;
      c.stroke();
      c.lineWidth = 1.2;
      c.stroke(body);
    } else {
      c.fillStyle = SLIP;
      c.fill(body);
      c.beginPath();
      const span = lo - top;
      for (let j = 1.2; j < span; j += 2.1) {
        const w = X(j / span);
        c.moveTo(x + w * (angular ? 0.33 : 0.18), y0 + top + j); c.lineTo(x + w - 0.4, y0 + top + j - 0.5);
      }
      c.lineWidth = 0.55;
      c.stroke();
      if (bands && span >= 4 * bands.length) {
        c.beginPath();
        for (const [start, end] of bands) {
          const a = start / 100, b = end / 100;
          c.moveTo(x - X(a), Y(a)); c.lineTo(x + X(a), Y(a));
          c.lineTo(x + X(b), Y(b)); c.lineTo(x - X(b), Y(b)); c.closePath();
        }
        c.fillStyle = INK;
        c.fill();
      }
      c.lineWidth = 1;
      c.stroke(body);
    }
    // Lantern, roof and gallery.
    c.fillStyle = SLIP;
    c.beginPath(); c.rect(x - neck, y0 + gallery * 0.78, neck * 2, top - gallery * 0.78); c.fill();
    c.lineWidth = 0.8;
    c.stroke();
    c.beginPath();
    c.moveTo(x - neck - 0.8, y0 + gallery * 0.78); c.quadraticCurveTo(x, y0 - gallery * 0.2, x + neck + 0.8, y0 + gallery * 0.78); c.closePath();
    c.fillStyle = INK;
    c.fill();
    c.beginPath(); c.moveTo(x - gallery - 0.8, y0 + top); c.lineTo(x + gallery + 0.8, y0 + top);
    c.lineWidth = 1.4;
    c.stroke();
  }

  // The whole staircase in one line: heights on a logarithmic scale, the view as a window.
  overview(u) {
    const c = this.map.getContext("2d"), W = this.mapW, H = this.mapH, dpr = this.dpr;
    if (!W || !H) return;
    if (!this.profile) {
      const page = sheet(W * dpr, H * dpr), g = page.getContext("2d");
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      const ms = this.rows.map((r) => r[1]), hi = Math.log(ms[0]), lo = Math.log(Math.max(0.3, ms.at(-1)));
      const y = (m) => H - 15 - ((Math.log(Math.max(0.3, m)) - lo) / (hi - lo || 1)) * (H - 22);
      const p = new Path2D();
      p.moveTo(0, H - 15);
      const stride = Math.max(1, Math.floor(this.N / (W * 2)));
      for (let i = 0; i < this.N; i += stride) p.lineTo((i / (this.N - 1)) * W, y(ms[i]));
      p.lineTo(W, y(ms.at(-1)));
      p.lineTo(W, H - 15);
      p.closePath();
      g.fillStyle = "rgba(55, 50, 42, .14)";
      g.fill(p);
      g.strokeStyle = INK;
      g.lineWidth = 1;
      g.stroke(p);
      g.font = '10.5px "Old Standard", serif';
      g.fillStyle = SOFT;
      g.textBaseline = "alphabetic";
      let lastX = -99;
      for (const mark of [100, 50, 20, 10, 5, 2]) {
        const i = ms.findIndex((v) => v < mark);
        if (i <= 0) continue;
        const x = (i / (this.N - 1)) * W;
        g.beginPath(); g.moveTo(x + 0.5, H - 15); g.lineTo(x + 0.5, H - 10); g.stroke();
        if (x - lastX < 34) continue;
        g.textAlign = "center";
        const label = String(mark) + " m", half = g.measureText(label).width / 2 + 1;
        g.fillText(label, clamp(x, half, W - half), H - 1);
        lastX = x;
      }
      this.profile = page;
    }
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, this.map.width, this.map.height);
    c.drawImage(this.profile, 0, 0);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const x0 = (u / this.N) * W, x1 = ((u + (this.W - this.gutter) / this.slot) / this.N) * W;
    c.fillStyle = WASH;
    c.fillRect(x0, 1, Math.max(3, x1 - x0), H - 16);
    c.strokeStyle = INK;
    c.lineWidth = 1.5;
    c.strokeRect(x0, 1, Math.max(3, x1 - x0), H - 16);
    const fx = ((this.focus + 0.5) / this.N) * W;
    c.lineWidth = 1;
    c.beginPath(); c.moveTo(fx, 1); c.lineTo(fx, H - 15); c.stroke();
  }
}

// The overview's profile is drawn once per size on a canvas of its own.
function sheet(w, h) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(w));
  canvas.height = Math.max(1, Math.round(h));
  return canvas;
}

function legend() {
  const glyph = (...parts) => svg("svg", { viewBox: "0 0 14 24", width: 14, height: 24, "aria-hidden": "true" }, ...parts);
  const stroke = { stroke: INK, "stroke-width": 1, fill: SLIP };
  return h("ul", { class: "key-list" },
    h("li", {}, glyph(svg("path", { d: "M5 7H9L10.5 23H3.5Z", ...stroke }), svg("path", { d: "M5.5 3.5H8.5V7H5.5Z", ...stroke }), svg("path", { d: "M5 3.5Q7 0.5 9 3.5Z", fill: INK })), "Tower, drawn by type"),
    h("li", {}, glyph(svg("path", { d: "M4 23L5 12Q5.5 8 7 6Q8.5 8 9 12L10 23Z", ...stroke })), "Outline from a photograph"),
    h("li", {}, glyph(svg("rect", { x: 2.5, y: 8.5, width: 9, height: 14.5, fill: STONE, stroke: INK }), svg("circle", { cx: 7, cy: 5.5, r: 2, fill: GAMBOGE, stroke: INK, "stroke-width": 0.8 })), "Light on a building or other structure"),
    h("li", {}, glyph(svg("path", { d: "M3.5 23L5.5 4H8.5L10.5 23", fill: "none", stroke: INK, "stroke-dasharray": "2.5 2" })), "Historical estimate"),
    h("li", {}, glyph(svg("path", { d: "M5 7H9L10.5 23H3.5Z", ...stroke, opacity: 0.4 })), "Ended, per Wikidata"));
}

// ---- the lens ------------------------------------------------------------------------

const TITLE = { hyper: "Hyperradiant", meso: "Meso-radial", 1: "First order", 2: "Second order", 3: "Third order", 3.5: "Third and a half order", 4: "Fourth order", 5: "Fifth order", 6: "Sixth order" };
const SHORT = { hyper: "Hyper", meso: "Meso", 1: "1st", 2: "2nd", 3: "3rd", 3.5: "3½", 4: "4th", 5: "5th", 6: "6th" };
const MODES = [
  ["Bare flame", "Light spreads in every direction. Only a narrow part of it travels towards the horizon."],
  ["Middle rings", "The rings of glass bend rays from the flame into a level beam. Light still escapes above and below."],
  ["Whole lens", "Prisms above and below the rings turn more light towards the horizon. As a panel turns past you, the beam appears as a flash."],
];

class Lens {
  constructor(root, data) {
    this.root = root;
    this.orders = data.orders;
    this.buttons = new Map();
    this.mode = 2;
    this.diagram = diagram();
    // All captions occupy one grid cell so that switching modes never moves the plate.
    this.say = h("p", { class: "optical-note", "aria-live": "polite" },
      MODES.map(([, note]) => h("span", {}, note)));
    this.modes = h("div", { class: "air modes", role: "radiogroup", "aria-label": "What the light passes through" },
      MODES.map(([label], i) => h("label", {}, h("input", { type: "radio", name: "lensmode", checked: i === this.mode, onchange: () => this.show(i) }), label)));
    const opening = h("div", { class: "optics" },
      h("h2", {}, "Fresnel’s lens"), this.diagram, this.modes, this.say);
    const row = h("div", { class: "orders", role: "group", "aria-label": "Select a lens order" });
    const person = svg("svg", { viewBox: "-18 -101 36 102", "aria-hidden": "true" },
      svg("circle", { cx: 0, cy: -93, r: 7, fill: INK }), svg("path", { d: PERSON, fill: INK }));
    row.append(h("div", { class: "who" }, h("div", { class: "specimen" }, person),
      h("span", { class: "label" }, "1.75 m")));
    const max = Math.max(...this.orders.map(o => o.h));
    for (const o of this.orders) {
      const b = h("button", { type: "button", class: "order", "aria-pressed": "false",
        "aria-label": `${TITLE[o.o]} lens, focal length ${n(o.f)} mm, height ${metres(o.h / 1000)}, ${n(o.ids.length)} lights`,
        onclick: () => this.pick(o.o) },
        h("span", { class: "specimen" }, beehive(o)),
        h("span", { class: "label" }, SHORT[o.o]));
      b.style.setProperty("--relative-height", o.h / max);
      this.buttons.set(o.o, b);
      row.append(b);
    }
    row.firstChild.style.setProperty("--relative-height", 1750 / max);
    row.addEventListener("keydown", e => {
      const buttons = [...this.buttons.values()], index = buttons.indexOf(e.target);
      const to = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: buttons.length - 1 }[e.key];
      if (index < 0 || !Number.isInteger(to)) return;
      e.preventDefault();
      const next = buttons[(to + buttons.length) % buttons.length];
      next.focus({ preventScroll: true });
      next.click();
    });

    this.detail = h("div", { class: "order-detail" });
    const collection = h("section", { class: "calibres" },
      h("h3", { class: "ruled-title" }, "The nine orders"),
      h("p", { class: "calibre-note" }, "Choose a lens to see its dimensions and lights. All nine are drawn to the same scale."),
      row, this.detail);
    const dated = data.conversions.map(([id, year, order]) => [act.light(id), year, order]).filter(([l]) => l);
    const source = this.orders.find(o => o.u)?.u;
    root.replaceChildren(opening, collection,
      dated.length ? h("details", { class: "ledger" },
        h("summary", {}, "Dated installations", h("span", {}, `${dated[0][1]}–${dated.at(-1)[1]}`)),
        h("ol", { class: "fitted" }, dated.map(([l, year, order]) => h("li", {},
          h("span", { class: "year" }, String(year)),
          h("button", { type: "button", class: "link", onclick: () => go(l.i) }, l.n),
          h("span", { class: "fit-order" }, order ? ORDER_NAME[order] : "Fresnel"))))) : "",
      h("details", { class: "ledger reference" },
        h("summary", {}, "Scale and sources"),
        h("p", {}, "Focal length is measured from the flame to the glass. It determines the order of the lens. The upper drawing shows the path of the rays in section and is schematic."),
        h("p", {}, "The elevations compare reference heights. The rings and fittings are illustrative. A light may have used several orders during its lifetime."),
        h("p", {}, "Dimensions from the ", link(source, "U.S. Lighthouse Society"), ". Each light’s sheet gives the sources for its recorded lenses and dates.")));
    this.show(this.mode);
  }

  show(mode) {
    this.mode = mode;
    this.diagram.dataset.mode = String(mode);
    this.diagram.setAttribute("aria-label", MODES[mode].join(". "));
    [...this.say.children].forEach((el, i) => el.setAttribute("aria-hidden", String(i !== mode)));
  }

  enter(order) {
    const b = this.buttons.get(order);
    (b ?? this.modes.querySelector("input:checked")).focus({ preventScroll: true });
    if (b) this.detail.parentElement.scrollIntoView({ block: "nearest", behavior: "instant" });
  }

  pick(order) {
    const key = this.buttons.has(order) ? order : this.chosen ?? "1";
    if (this.chosen === key && !order) return;
    const o = this.orders.find(x => x.o === key);
    if (!o) return;
    this.chosen = key;
    for (const [id, b] of this.buttons) b.setAttribute("aria-pressed", String(id === key));
    const label = h("h4", {}, TITLE[key]);
    const measures = h("dl", { class: "dimensions" },
      h("div", {}, h("dt", {}, "Focal length"), h("dd", {}, `${n(o.f)} mm`)),
      h("div", {}, h("dt", {}, "Height"), h("dd", {}, metres(o.h / 1000))));
    const results = h("div", { class: "light-register", hidden: true });
    const toggle = h("button", { type: "button", class: "link show-lights", "aria-expanded": "false",
      onclick: () => {
        if (!results.hasChildNodes()) this.index(o.ids, results);
        results.hidden = !results.hidden;
        toggle.setAttribute("aria-expanded", String(!results.hidden));
        toggle.textContent = results.hidden ? view : "Hide lights";
        if (!results.hidden) {
          const top = this.detail.getBoundingClientRect().top - this.root.getBoundingClientRect().top;
          if (top > this.root.clientHeight / 2) this.root.scrollTop += top - 12;
        }
      } });
    const view = `View ${n(o.ids.length)} lights`;
    toggle.textContent = view;
    this.detail.replaceChildren(h("div", { class: "reading" },
      h("div", { class: "measure", "aria-live": "polite", "aria-atomic": "true" }, label, measures), toggle), results);
  }

  index(ids, root) {
    const all = ids.map(id => act.light(id)).filter(Boolean).sort((a, b) => a.n.localeCompare(b.n, "en"));
    const list = h("ul", { class: "lens-lights" });
    const search = h("input", { type: "search", placeholder: "Find a light or country", "aria-label": "Filter lights of this order", autocomplete: "off" });
    const total = h("span", { role: "status" });
    const perPage = 12;
    let at = 0, found = all;
    const prev = h("button", { type: "button", class: "link", onclick: () => { at -= perPage; draw(); } }, "Previous");
    const next = h("button", { type: "button", class: "link", onclick: () => { at += perPage; draw(); } }, "Next");
    const paging = h("div", { class: "register-tools" }, search, total, prev, next);
    function draw() {
      list.replaceChildren(...found.slice(at, at + perPage).map(l => h("li", {}, h("button", { type: "button", onclick: () => go(l.i) },
        h("span", {}, l.n), h("small", {}, act.land(l.c) ?? "")))));
      prev.disabled = at === 0;
      next.disabled = at + perPage >= found.length;
      total.textContent = found.length ? `${n(at + 1)}–${n(Math.min(at + perPage, found.length))} of ${n(found.length)}` : "No matches";
    }
    if (all.length > perPage) root.append(paging);
    search.addEventListener("input", () => {
      const words = plain(search.value).split(" ");
      found = all.filter(l => {
        const name = plain(l.n + " " + (act.land(l.c) ?? ""));
        return words.every(w => name.includes(w));
      });
      at = 0;
      draw();
    });
    root.append(list);
    draw();
  }
}

// Elevations have one common height scale. The framing, glass facets and
// bull's-eye are illustrative, not reconstructions of individual lanterns.
function beehive(o) {
  const w = 100 * o.f / o.h, tint = "#fbf4df";
  const art = svg("svg", { viewBox: `${-w - 1} -1 ${2 * w + 2} 102`, "aria-hidden": "true",
    fill: "none", stroke: INK, "stroke-linejoin": "round", "stroke-width": 0.85 });
  const r = w * 0.68;
  const arc = (a, y, dip = 2) => `M${-a} ${y}Q0 ${y + dip} ${a} ${y}`;
  const band = (y) => w * (0.55 + 0.45 * Math.sin(Math.min(1, y / 32) * Math.PI / 2));
  const steps = o.h > 1500 ? 8 : o.h > 800 ? 5 : 3;
  for (const scale of [1, -1]) {
    const cap = svg("g", { transform: scale === 1 ? "translate(0 0)" : "translate(0 100) scale(1 -1)" });
    for (let j = 0; j < steps; j++) {
      const y = 2 + j * 30 / steps, end = y + 30 / steps, a = band(y), b = band(end);
      cap.append(svg("path", { d: `${arc(a, y)}L${b} ${end}Q0 ${end + 2} ${-b} ${end}Z`, fill: j % 2 ? SLIP : tint, "stroke-width": 0.65 }),
        svg("path", { d: `M${-a} ${y}h${a / 3}L${-b * 0.7} ${end}H${-b}Z`, fill: SOFT, opacity: 0.2, stroke: "none" }));
    }
    cap.append(svg("path", { d: arc(band(2), 1, 0) + arc(w, 32, 0), "stroke-width": 2 }));
    art.append(cap);
  }
  art.append(svg("rect", { x: -w, y: 32, width: w * 2, height: 36, fill: tint }));
  const panel = Math.min(w * 0.74, 18);
  for (const side of [-1, 1]) {
    const rails = svg("g", { transform: `scale(${side} 1)` });
    rails.append(svg("path", { d: `M${panel} 32V68M${w - 2} 32V68M${r * 0.72} 2L${r} 32M${r} 68L${r * 0.72} 98`, "stroke-width": 1.3 }));
    for (let y = 35; y < 68; y += 3.2) rails.append(svg("path", { d: `M${panel} ${y}H${w}`, "stroke-width": 0.55 }));
    art.append(rails);
  }
  for (let radius = panel - 0.2; radius > 3; radius -= o.h < 800 ? 5 : 3.3) {
    art.append(svg("circle", { cx: 0, cy: 50, r: radius, "stroke-width": 0.85 }));
  }
  art.append(svg("circle", { cx: 0, cy: 50, r: 3.2, class: "lens-eye" }),
    svg("path", { d: `M${-w} 32H${w}M${-w} 68H${w}M${-band(2)} 99H${band(2)}`, "stroke-width": 1.5 }));
  return art;
}

// Optical section. Rays meet the glass at the centre of each facet. A change
// of mode removes the corresponding glass as well as changing the ray paths.
function diagram() {
  const art = svg("svg", { class: "slice", viewBox: "-306 -152 612 310", role: "img" });
  const defs = svg("defs", {});
  const beam = svg("linearGradient", { id: "glass-ink", gradientUnits: "userSpaceOnUse", x1: 0, x2: 300 });
  const light = svg("radialGradient", { id: "glass-light" });
  for (const [offset, opacity] of [[0, 1], [0.72, 0.92], [1, 0.12]])
    beam.append(svg("stop", { offset, "stop-color": "#b77d16", "stop-opacity": opacity }));
  for (const [offset, opacity] of [[0, 0.75], [0.3, 0.32], [1, 0]])
    light.append(svg("stop", { offset, "stop-color": GAMBOGE, "stop-opacity": opacity }));
  defs.append(beam, light);
  art.append(defs, svg("circle", { cx: 0, cy: 0, r: 64, fill: "url(#glass-light)" }));
  const side = svg("g", { "stroke-linejoin": "round" });
  const glass = { fill: "#fbf4df", stroke: INK, "stroke-width": 1.1 };
  const rings = svg("g", { class: "belt" }), prisms = svg("g", { class: "outer" });
  const straight = [], bent = [], collected = [];
  const ray = (x, y) => {
    const k = Math.min(300 / x, 146 / Math.abs(y));
    return `M0 0L${x * k} ${y * k}`;
  };
  rings.append(svg("path", { d: "M105 -10Q131 0 105 10Z", ...glass }));
  for (const d of [straight, bent, collected]) d.push("M0 0H300");
  for (const sign of [1, -1]) {
    const belt = svg("g", { transform: `scale(1 ${sign})` });
    const crown = svg("g", { transform: `scale(1 ${sign})` });
    for (let j = 0; j < 4; j++) {
      const top = 10 + j * 15, bottom = top + 15, y = sign * (top + 7);
      belt.append(svg("path", { d: `M105 ${top}L119 ${top}Q${117 - j * 1.6} ${top + 8} 109 ${bottom}H105Z`, ...glass }),
        svg("path", { d: `M107 ${top + 2}v11M109 ${top + 2}v7`, stroke: SOFT, "stroke-width": 0.5 }));
      straight.push(ray(105, y));
      for (const d of [bent, collected]) d.push(`M0 0L105 ${y}H300`);
    }
    for (let j = 0; j < 5; j++) {
      const a = (39 + j * 8) * Math.PI / 180;
      const x = 122 * Math.cos(a), y = 122 * Math.sin(a);
      // One turning prism per ray, in an arc above or below the belt.
      crown.append(svg("path", { d: `M${x - 6} ${y + 4}l12 -8 9 11Z`, ...glass }),
        svg("path", { d: `M${x + 5} ${y - 1}l4 6m-7 -4 2 3`, stroke: SOFT, "stroke-width": 0.65 }));
      straight.push(ray(x, sign * y));
      bent.push(ray(x, sign * y));
      collected.push(`M0 0L${x} ${sign * y}l12 ${sign * 4}H300`);
    }
    rings.append(belt);
    prisms.append(crown);
  }
  side.append(rings, prisms);
  [straight, bent, collected].forEach((d, i) => side.append(svg("path", {
    class: `ray ray${i}`, d: d.join(""), stroke: "url(#glass-ink)", "stroke-width": 1.25, fill: "none" })));
  // Keep both sides in the same style scope. SVG use can lose ancestor mode selectors.
  const mirror = side.cloneNode(true);
  mirror.setAttribute("transform", "scale(-1 1)");
  art.append(side, mirror);
  // The lamp and its fluted pedestal sit on the focal axis.
  const lamp = svg("g", { fill: STONE, stroke: INK, "stroke-width": 1.35, "stroke-linejoin": "round" });
  lamp.append(svg("path", { d: "M0 14C-20 9 -6 -4 0 -23C0 -13 9 -8 9 2C10 10 5 14 0 14Z", fill: GAMBOGE }),
    svg("path", { d: "M-2 12Q-7 9 1 -4Q9 12 -2 12Z", fill: "#fff7d2", stroke: "none" }),
    svg("path", { d: "M-13 15H13L11 22H-11ZM-9 22H9V38H-9ZM-14 38H14V43H-14ZM-12 43Q-13 52 -5 55V112L-9 117H9L5 112V55Q13 52 12 43Z" }),
    svg("path", { d: "M-17 118H17V122H-17ZM-14 122Q-15 130 -24 134V139H24V134Q15 130 14 122ZM-30 139H30V144H-30Z" }),
    svg("path", { d: "M-12 19H11M-6 23V38M-3 23V38M5 23V38M-14 41H14M-10 46H8M-7 50H6M-5 56H5M-5 59H5M-3 59V111M-1 59V111M-5 109H5M-5 112H5M-16 120H16M-13 126H13M-17 131H17M-24 136H24M-29 142H29",
      "stroke-width": 0.8, fill: "none" }));
  art.append(lamp);
  return art;
}
