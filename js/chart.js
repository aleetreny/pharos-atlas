import { Engraving } from "./underway.js";
import { my, lat, wrap, near, stretch } from "./geo.js";
import { INK, WATER, ROMAN, FAT, grain, toning, dab, letters, wide, fleur } from "./ink.js";
import { OCEANS, CONTINENTS, COUNTRIES, SEAS, LAKES, ISLANDS, CIRCLES, CIRCLE_NAMES, TOWNS, ROSES } from "./places.js";
import { clockwork, level } from "./rhythm.js";

// The sheet stops short of the poles, where Mercator runs away.
const NORTH = my(85), SOUTH = my(-85);
// What the first glance should hold: from the Arctic lights to Cape Horn.
const TOP = my(81), FOOT = my(-57.5);
const DEEP = 2600;
// The regional coast is simplified to .006 degrees. Switch at .78 CSS
// pixels of projected tolerance. Start fetching ahead of that transition.
const SHARP = 16, PREFETCH = 68, FINE = 130;
// Fine coast tiles kept at once, and fetched at once.
const KEEP = 24, BUSY = 4;
const RAYS = Array.from({ length: 8 }, (_, i) => {
  const a = i * Math.PI / 4 + Math.PI / 8;
  return [Math.cos(a), Math.sin(a), i % 2 ? 15 : 18.5];
});
// Scale from which a port of each rank is named.
const RANK = [0, 24, 60, 110, 240];
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const font = (px, style = "", face = ROMAN) => `${style} ${px}px ${face}`.trim();
const hits = (b, o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1];
// Height of the cartouche for its width: the full one carries the scale and the key.
const TALL = { full: 0.74, narrow: 0.56 };

export class Chart {
  constructor(root, lights, press, coast) {
    this.root = root;
    [this.base, this.washes, this.lamps] = [...root.querySelectorAll("canvas")];
    this.paper = document.createElement("canvas");
    this.paper.setAttribute("aria-hidden", "true");
    this.base.before(this.paper);
    this.p = this.paper.getContext("2d", { alpha: false });
    this.b = this.base.getContext("2d");
    // Composite the clipped water in the lamps' existing multiply pass.
    // The geometry is cached independently of the changing light level.
    this.washes.hidden = true;
    this.w = this.washes.getContext("2d");
    this.l = this.lamps.getContext("2d");
    this.view = { x: 15, y: my(20), k: 4 };
    this.cover = null; // the part of the chart hidden under a sheet
    this.selected = this.hovered = null;
    this.ear = null;
    this.still = false;
    this.restless = -1e6;
    this.ports = [];
    this.cut = [];
    this.fleurs = [];
    this.wash = { now: null, was: null, mix: 1 };
    this.coast = [coast, null];
    this.tiles = new Map();
    this.tileSet = null;
    this.retryList = this.retryRegion = 0;
    this.wanted = new Set();
    this.loading = 0;
    this.tick = 0;
    this.version = 0;
    this.serial = 0;
    this.press = press;
    this.saveData = navigator.connection?.saveData;
    // Fetch the 3 KB directory without blocking the opening view.
    if (!this.saveData) this.listTiles();
    this.tone = toning();
    this.lights = lights.map((d) => {
      const clock = clockwork(d);
      const rank = (d.r ?? 0) + (clock ? 5 : 0) + (d.a ? 2 : 0) + (d.v ? 2 : 0);
      const key = d.a?.k;
      const first = key ? (key.includes("W") || !WATER[key[0]] ? "W" : key[0]) : null;
      let other;
      if (key?.length > 1) {
        for (const code of key) if (code !== first && WATER[code]) { other = code; break; }
      }
      return {
        i: d.i, n: d.n, x: d.x, y: d.y, a: d.a, c: d.c, j: d.j, r: d.r, h: d.h, v: d.v, o: d.o, z: d.z,
        first, other, wy: my(clamp(d.y, -84.9, 84.9)), clock, rank,
        size: d.r >= 18 ? 1 : d.r >= 9 ? 0.78 : 0.6, sx: 0, sy: 0,
      };
    }).sort((a, b) => b.rank - a.rank);
    // Contiguous coordinates keep map-wide pans independent of record shape.
    this.xy = new Float64Array(2 * this.lights.length);
    for (let i = 0; i < this.lights.length; i++) {
      this.xy[2*i] = this.lights[i].x;
      this.xy[2*i+1] = this.lights[i].wy;
    }
    this.byId = new Map(this.lights.map((l) => [l.i, l]));
    this.seen = [];
    this.lively = [];
    this.resize();
  }

  get detail() {
    const k = this.coastScale();
    return k >= FINE && this.tileSet ? 2 : k >= SHARP && this.coast[1] ? 1 : 0;
  }

  // Mercator stretches northern coastlines. Bound the extra detail so a
  // pole-to-pole view never downloads the entire Arctic at local resolution.
  coastScale(view = this.view) {
    return view.k * Math.min(3, stretch(lat(view.y)));
  }
  listTiles() {
    if (this.listing || performance.now() < this.retryList) return;
    this.listing = fetch("data/tiles.json").then(r => r.ok ? r.json() : null).then(list => {
      if (!Array.isArray(list)) throw Error("Missing tile index");
      this.tileSet = new Set(list);
      if (this.coastScale(this.flight?.destination ?? this.view) >= FINE) this.dirty = true;
    }).catch(() => {
      this.listing = null;
      this.retryList = performance.now() + 5000;
    });
  }

  deepen(k, zooming = false) {
    if (k < SHARP && (!zooming || this.saveData)) return;
    this.listTiles();
    if (!this.fetching && performance.now() >= this.retryRegion) {
      this.fetching = this.press.load("data/coast-1.bin").then(c => {
        this.coast[1] = c;
        if (this.coastScale() >= SHARP) { this.version++; this.dirty = true; }
      }).catch(() => {
        this.fetching = null;
        this.retryRegion = performance.now() + 5000;
      });
    }
  }

  async anticipate(light) {
    this.deepen(FINE);
    await this.listing;
    if (this.selected !== light || this.flight) return;
    this.queueTiles({ x: light.x, y: light.wy, k: DEEP }, true);
    this.fetchTiles();
  }

  // Give the destination a head start during a flight. On free zoom,
  // warm just the central cell before the local scale, then cover the
  // viewport. Avoid fetching every island a flight crosses en route.
  queueTiles(view, centreOnly = false) {
    this.wanted.clear();
    const k = this.coastScale(view);
    if (!this.tileSet?.size || k < (this.saveData ? FINE : PREFETCH)) return;
    const add = (i, j) => {
      const key = `${((i % 36) + 36) % 36}-${j}`;
      if (!this.tileSet.has(key)) return;
      const tile = this.tiles.get(key);
      if (tile && (!tile.failed || performance.now() < tile.retry)) tile.used = this.tick;
      else {
        if (tile) this.tiles.delete(key);
        this.wanted.add(key);
      }
    };
    const col = x => Math.floor((x + 180) / 10), row = y => Math.floor((lat(y) + 90) / 10);
    add(col(view.x), row(view.y));
    if (centreOnly || k < FINE) return;
    const x0 = col(view.x - this.cx/view.k), x1 = col(view.x + (this.W - this.cx)/view.k);
    const y0 = row(view.y + (this.H - this.cy)/view.k), y1 = row(view.y - this.cy/view.k);
    for (let i = x0; i <= x1; i++) for (let j = y0; j <= y1; j++) add(i, j);
  }

  // Limit concurrent network transfers and evict the least recently seen cells.
  fetchTiles() {
    for (const key of this.wanted) {
      if (this.loading >= BUSY) break;
      this.wanted.delete(key);
      if (this.tiles.has(key)) continue;
      const tile = { cells: null, used: this.tick };
      this.tiles.set(key, tile);
      this.loading++;
      this.press.load(`data/coast/${key}.bin`)
        .then(c => {
          tile.cells = c;
          if (this.detail === 2) {
            this.version++;
            this.dirty = true;
          }
        })
        .catch(() => { tile.cells = []; tile.failed = true; tile.retry = performance.now() + 5000; })
        .finally(() => { this.loading--; });
    }
    if (this.tiles.size <= KEEP) return;
    const old = [...this.tiles].filter(([, t]) => t.cells && t.used < this.tick - 2).sort((a, b) => a[1].used - b[1].used);
    for (const [key] of old.slice(0, this.tiles.size - KEEP)) {
      this.tiles.delete(key);
    }
  }

  resize() {
    const { width: W, height: H } = this.root.getBoundingClientRect();
    const whole = this.W && this.whole;
    this.W = W;
    this.H = H;
    // Limit how much transparent ink has to be blended every frame on a
    // large display. Keep small lettering sharp on dense mobile screens.
    const device = Math.min(window.devicePixelRatio || 1, 2);
    this.dpr = Math.min(device, Math.max(1, Math.sqrt(2_660_000 / (W * H))));
    this.base.width = Math.round(W * this.dpr);
    this.base.height = Math.round(H * this.dpr);
    this.lampRatio = Math.min(this.dpr, Math.max(0.8, Math.sqrt(1_250_000 / (W * H))));
    this.lamps.width = Math.round(W * this.lampRatio);
    this.lamps.height = Math.round(H * this.lampRatio);
    this.paperRatio = Math.min(this.dpr, Math.max(.75, Math.sqrt(1_080_000 / (W * H))));
    this.paper.width = Math.round(W * this.paperRatio);
    this.paper.height = Math.round(H * this.paperRatio);
    this.sketch = new Engraving(Math.round(W), Math.round(H), device);
    this.small = W < 700;
    const m = this.small ? { l: 13, t: 13, r: 13, b: 57 } : { l: 34, t: 32, r: 34, b: 56 };
    this.in = { x0: m.l, y0: m.t, x1: W - m.r, y1: H - m.b };
    this.cx = (this.in.x0 + this.in.x1) / 2;
    this.cy = (this.in.y0 + this.in.y1) / 2;
    const ratio = this.paperRatio > 1.25 ? 2 : 1;
    if (this.grainDpr !== ratio) {
      this.grainDpr = ratio;
      const stock = grain(ratio);
      this.paperTile = this.p.createPattern(stock, "repeat");
      this.dabs = Object.fromEntries(["W", "R", "G", "Y", "B", "O"].map((c) => [c, dab(WATER[c], ratio)]));
    }
    this.slip = this.slip ?? { x: 0, y: 0 };
    this.compose();
    if (whole || !this.placed) Object.assign(this.view, this.home);
    else this.moveTo(this.view.x, this.view.y, this.view.k);
    this.placed = true;
    this.dirty = true;
  }

  // Keep the paper on the sheet: the world goes round, but the poles are not crossed.
  fit(y, k) {
    const half = (this.in.y1 - this.in.y0) / k / 2;
    return SOUTH - NORTH < 2 * half ? (NORTH + SOUTH) / 2 : clamp(y, NORTH + half, SOUTH - half);
  }

  // Where the world sits on the sheet, and which open water receives the title.
  compose() {
    const w = this.in.x1 - this.in.x0, h = this.in.y1 - this.in.y0, span = FOOT - TOP;
    this.minK = w / 360;
    if (w / h >= 1.15) {
      // The whole round of the world across the sheet, cut a little more at the south than
      // at the north; the title goes to the South Pacific, west of the Andes.
      const k = this.minK, tall = h / k;
      const y = this.fit(tall >= span ? (TOP + FOOT) / 2 : TOP + tall / 2 + (span - tall) * 0.42, k);
      this.home = { k, x: 15, y };
      const west = this.home.x - 180 + 2.5, east = -80, bottom = y + tall / 2 - 14 / k;
      let room = bottom - my(-6), form = "full";
      let size = Math.min((east - west) * 0.92, room / TALL.full);
      if (size * k < 230) { form = "narrow"; size = Math.min((east - west) * 0.92, room / TALL.narrow); }
      if (size * k < 170) { room = bottom - Math.max(my(18), y - tall / 2 + 20 / k); size = Math.min((east - west) * 0.92, room / TALL.narrow); }
      const high = size * TALL[form];
      this.title = { x: (west + east) / 2, y: bottom - Math.min(room, high * 1.12) / 2 - (room - Math.min(room, high * 1.12)) * 0.35, w: size, full: form === "full" };
    } else {
      // An upright sheet: the oceans of the middle of the world, and the title below
      // them in the Southern Ocean.
      const card = Math.min(w * 0.92, 470), warn = this.W <= 860 ? 0.08 : 0, card_h = card * (TALL.narrow + warn) + 18;
      const k = Math.max(this.minK, Math.min(w / 150, (h - card_h - 10) / span));
      const tall = h / k, y = this.fit(TOP - 6 / k + tall / 2, k);
      this.home = { k, x: -12, y };
      const bottom = y + tall / 2 - 10 / k, size = Math.min(card / k, (bottom - FOOT - 8 / k) / (TALL.narrow + warn));
      this.title = { x: this.home.x, y: (FOOT + bottom) / 2 + 4 / k, w: size, full: false };
    }
  }

  px(x, y) { return [this.cx + wrap(x - this.view.x) * this.view.k, this.cy + (y - this.view.y) * this.view.k]; }
  at(px, py) { return [this.view.x + (px - this.cx) / this.view.k, this.view.y + (py - this.cy) / this.view.k]; }
  inside(px, py) { return px > this.in.x0 && px < this.in.x1 && py > this.in.y0 && py < this.in.y1; }
  get free() {
    const { x0, y0, x1, y1 } = this.in, c = this.cover;
    if (!c) return [this.cx, this.cy];
    return c.y > y0 + 120 ? [this.cx, (y0 + c.y) / 2] : [(Math.min(c.x + c.w, x1 - 80) + x1) / 2, this.cy];
  }
  // How many turns of the world lie between a longitude and the copy of it that is drawn.
  turn(x) { return Math.round((wrap(x - this.view.x) - (x - this.view.x)) / 360); }

  moveTo(x, y, k) {
    const v = this.view;
    const { x: ox, y: oy, k: ok } = v;
    v.k = clamp(k, this.minK, DEEP);
    v.y = this.fit(y, v.k);
    const dx = wrap(x - ox);
    if (Math.abs(dx) < 1e-12 && v.y === oy && ok === v.k) return;
    v.x = wrap(x);
    this.slip.x -= dx * v.k;
    this.slip.y -= (v.y - oy) * v.k;
    this.dirty = true;
    this.restless = performance.now();
    const scale = this.coastScale();
    this.deepen(scale, v.k > ok);
    // Direct jumps can start the transfer a frame before drawing. During
    // continuous gestures the queue is coalesced in frame() instead.
    if (!this.flight && scale >= FINE && v.k > ok * 1.5) {
      this.queueTiles(v);
      this.fetchTiles();
    }
  }

  pan(dx, dy) { this.moveTo(this.view.x - dx / this.view.k, this.view.y - dy / this.view.k, this.view.k); }

  zoomAt(px, py, factor, fromX = px, fromY = py) {
    const [x, y] = this.at(fromX, fromY), k = clamp(this.view.k * factor, this.minK, DEEP);
    this.moveTo(x - (px - this.cx) / k, y - (py - this.cy) / k, k);
  }

  // Glide there as a hand would: lift away a little, cross, come down (van Wijk and Nuij).
  // The way round the world is always the shorter one.
  fly(to, ms = 1500) {
    const a = { ...this.view }, b = { ...a, ...to };
    b.k = clamp(b.k, this.minK, DEEP);
    b.x = near(b.x, a.x);
    b.y = this.fit(b.y, b.k);
    this.deepen(this.coastScale(b), b.k > a.k);
    const span = Math.hypot(this.W, this.H), w0 = span / a.k, w1 = span / b.k, d = Math.hypot(b.x - a.x, b.y - a.y), rho = 1.25;
    let S, path;
    if (d < 1e-6) {
      S = Math.log(w1 / w0) / rho;
      path = (s) => [0, w0 * Math.exp(rho * s)];
    } else {
      const q = (w, sign) => (w1 * w1 - w0 * w0 + sign * rho ** 4 * d * d) / (2 * w * rho ** 2 * d);
      const r = (v) => Math.log(Math.sqrt(v * v + 1) - v), r0 = r(q(w0, 1)), r1 = r(q(w1, -1));
      S = (r1 - r0) / rho;
      path = (s) => [
        (w0 * (Math.cosh(r0) * Math.tanh(rho * s + r0) - Math.sinh(r0))) / (rho ** 2 * d),
        (w0 * Math.cosh(r0)) / Math.cosh(rho * s + r0),
      ];
    }
    if (this.calm || ms === 0) return this.moveTo(b.x, b.y, b.k);
    const t0 = performance.now(), long = ms * clamp(Math.abs(S) / 2.2, 0.45, 1.6);
    this.flight = (now) => {
      const t = clamp((now - t0) / long, 0, 1), e = t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
      const [u, w] = path(e * S);
      this.moveTo(a.x + u * (b.x - a.x), a.y + u * (b.y - a.y), span / w);
      if (t === 1) {
        this.moveTo(b.x, b.y, b.k);
        this.flight = null;
        this.dirty = true;
      }
    };
    this.flight.destination = b;
  }

  home_() { this.fly(this.home, 1300); }
  get whole() { return Math.abs(this.view.k / this.home.k - 1) < 0.03 && Math.hypot(wrap(this.view.x - this.home.x), this.view.y - this.home.y) < 2; }

  nearest(px, py, within) {
    let best = null, d0 = within;
    const c = this.cover;
    for (const l of this.seen) {
      const x = l.sx, y = l.sy;
      if (Math.abs(x - px) > d0 + 5 || Math.abs(y - py) > d0 + 5 || !this.inside(x, y)) continue;
      if (c && x >= c.x && x <= c.x + c.w && y >= c.y && y <= c.y + c.h) continue;
      const d = Math.hypot(x - px, y - py) - (l.clock ? 3 : 0) - l.size * 2;
      if (d < d0) [best, d0] = [l, d];
    }
    return best;
  }

  // ---- the sheet -----------------------------------------------------------

  world(c, turn, r) {
    const { x, y, k } = this.view;
    c.setTransform(k * r, 0, 0, k * r, (this.cx + (turn * 360 - x) * k) * r, (this.cy - y * k) * r);
  }
  flat(c, r = this.dpr) { c.setTransform(r, 0, 0, r, 0, 0); }

  // Land in view, cell by cell, at the finest cut that the scale deserves and that has
  // arrived. Yields [cell, turn]: the number of times round the world to draw it.
  *land(pad = 0) {
    const k = this.coastScale(), base = this.coast[1] && k >= SHARP ? this.coast[1] : this.coast[0];
    if (!base) return;
    const [x0, y0] = this.at(-pad, -pad), [x1, y1] = this.at(this.W + pad, this.H + pad);
    const fine = k >= FINE && this.tileSet?.size ? this.tileSet : null;
    for (let n = Math.floor((x0 + 180) / 360); n * 360 - 180 < x1; n++) {
      const a = x0 - n * 360, b = x1 - n * 360;
      let covered = null;
      if (fine) {
        covered = new Set();
        const south = lat(y1), north = lat(y0);
        for (let i = Math.max(0, Math.floor((a + 180) / 10)); i <= Math.min(35, Math.floor((b + 180) / 10)); i++)
          for (let j = Math.max(0, Math.floor((south + 90) / 10)); j <= Math.min(17, Math.floor((north + 90) / 10)); j++) {
            const key = `${i}-${j}`;
            if (!fine.has(key)) continue;
            const t = this.tiles.get(key);
            if (t?.cells && !t.failed) {
              t.used = this.tick;
              covered.add(key);
              for (const c of t.cells) if (c.x1 > a && c.x0 < b && c.y1 > y0 && c.y0 < y1) yield [c, n];
            }
          }
      }
      for (const c of base) if (c.x1 > a && c.x0 < b && c.y1 > y0 && c.y0 < y1 && !covered?.has(c.key)) yield [c, n];
    }
  }

  titleBox() {
    const [x, y] = this.px(this.title.x, this.title.y), w = this.title.w * this.view.k, h = w * (this.title.full ? TALL.full : TALL.narrow);
    return [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
  }

  // The cartouche covers what lies under it on the open sheet. Come nearer and it
  // withdraws, so that the islands beneath can be seen.
  get titled() { return 1 - smooth(1.5, 2.1, this.view.k / this.home.k); }

  drawRhumbs() {
    const c = this.b, k = this.view.k;
    c.save();
    c.strokeStyle = c.fillStyle = INK;
    this.fleurs = [];
    const regional = smooth(1.8, 2.8, k / this.home.k);
    for (const rose of ROSES) {
      const shown = rose.regional ? regional : rose.from ? smooth(rose.from * 0.6, rose.from, k) : 1;
      if (shown < 0.02) continue;
      const [x, y] = this.px(rose.x, my(rose.la)), far = rose.reach * k, gap = clamp(k * 0.3, 8, 60);
      if (x + far < 0 || x - far > this.W || y + far < 0 || y - far > this.H) continue;
      // Out on the sheet of the world the lines grow faint before they end, as the burin lifts.
      const lifts = far < Math.hypot(this.W, this.H) * 1.1;
      for (let i = 0; i < 32; i++) {
        const t = (i * Math.PI) / 16, main = i % 8 === 0, half = i % 2 === 0;
        if ((!half && k < 120) || (i % 4 && k < 9)) continue;
        const [dx, dy] = [Math.sin(t), -Math.cos(t)];
        const alpha = (main ? 0.29 : half ? 0.22 : 0.16) * shown;
        c.lineWidth = main ? 0.6 : half ? 0.45 : 0.3;
        if (lifts) {
          const g = c.createLinearGradient(x, y, x + dx * far, y + dy * far);
          g.addColorStop(0, `rgba(55,50,42,${alpha})`);
          g.addColorStop(0.35, `rgba(55,50,42,${alpha})`);
          g.addColorStop(1, "rgba(55,50,42,0)");
          c.strokeStyle = g;
          c.globalAlpha = 1;
        } else {
          c.strokeStyle = INK;
          c.globalAlpha = alpha;
        }
        const from = main ? 0 : half ? gap : gap * 3;
        c.beginPath();
        this.sketch.ray(c, x, y, dx, dy, from, far);
        c.stroke();
      }
      c.strokeStyle = c.fillStyle = INK;
      c.globalAlpha = 0.65 * shown;
      const size = clamp(k * 0.95, 22, 170), up = Math.max(k * 3.35, size * 1.9);
      if (!this.sketch.water(x, y - up)) continue;
      fleur(c, x - 1, y - up, size);
      this.fleurs.push([x - size * 0.4, y - up - size, x + size * 0.4, y - up]);
    }
    c.restore();
  }

  // The Equator, the tropics and the polar circles, fine rules across land and sea.
  drawCircles(c) {
    const { x0, x1 } = this.in;
    c.strokeStyle = INK;
    for (const la of CIRCLES) {
      const [, y] = this.px(0, my(la));
      if (y < this.in.y0 || y > this.in.y1) continue;
      c.globalAlpha = la ? 0.28 : 0.42;
      c.lineWidth = la ? 0.55 : 0.6;
      c.setLineDash(la ? [5, 4] : []);
      c.beginPath();
      c.moveTo(x0, y);
      c.lineTo(x1, y);
      c.stroke();
    }
    c.setLineDash([]);
    c.globalAlpha = 1;
  }

  // Every lamp within the sheet, where it falls now, and which of them are drawn burning:
  // one in each small square of the world, the strongest first, so that the crowded coasts
  // do not run into a single blot.
  look() {
    const { x0, y0, x1, y1 } = this.in, { x: vx, y: vy, k } = this.view, m = 24, cx = this.cx, cy = this.cy;
    const box = this.titled > 0.5 ? this.titleBox() : null, seen = [];
    const xy = this.xy;
    for (let i = 0; i < xy.length; i += 2) {
      const y = cy + (xy[i+1] - vy) * k;
      if (y < y0 - m || y > y1 + m) continue;
      const dx = xy[i] - vx, x = cx + (dx < -180 ? dx + 360 : dx >= 180 ? dx - 360 : dx) * k;
      if (x < x0 - m || x > x1 + m) continue;
      if (box && x > box[0] && x < box[2] && y > box[1] && y < box[3]) continue;
      const l = this.lights[i >> 1];
      l.sx = x;
      l.sy = y;
      seen.push(l);
    }
    this.seen = seen;
    const g = this.small ? 11 : 9, used = new Set(), lively = [];
    for (const l of seen) {
      if (!l.first) continue;
      const key = Math.floor((l.x * k) / g) * 1e6 + Math.floor((l.wy * k) / g);
      if (used.has(key)) continue;
      used.add(key);
      lively.push(l);
      if (lively.length >= 2200) break;
    }
    this.lively = lively;
    // lamps shrink with the scale, so that the whole world is not one bright coast
    this.grow = (this.small ? 0.86 : 1) * (0.86 + 0.55 * smooth(30, 500, k)) * (0.58 + 0.42 * smooth(3, 30, k));
  }

  // Paper and ink move together. Only the paper uses the lower fill budget.
  ground(c) {
    const { k } = this.view, { x0, y0, x1, y1 } = this.in;
    const r = this.paperRatio;
    this.paperTile.setTransform(new DOMMatrix().translate(Math.round(this.slip.x*r), Math.round(this.slip.y*r)));
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.fillStyle = this.paperTile;
    c.fillRect(0, 0, c.canvas.width, c.canvas.height);
    this.flat(c, r);
    c.save();
    c.beginPath();
    c.rect(x0, y0, x1 - x0, y1 - y0);
    c.clip();
    for (const n of [-1, 0, 1]) {
      const tx = this.cx + (n * 360 - 180 - this.view.x) * k, ty = this.cy + (NORTH - this.view.y) * k;
      if (tx > this.W || tx + 360 * k < 0) continue;
      c.drawImage(this.tone, tx, ty, 360 * k, (SOUTH - NORTH) * k);
    }
    this.creases(c);
    c.restore();
  }

  drawBase() {
    const c = this.b, { x0, y0, x1, y1 } = this.in;
    this.sketch.prepare(this);
    this.ground(this.p);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, c.canvas.width, c.canvas.height);
    this.flat(c);
    c.save();
    c.beginPath();
    c.rect(x0, y0, x1 - x0, y1 - y0);
    c.clip();
    this.drawRhumbs();
    this.drawCircles(c);
    const labels = this.placeNames(c);
    this.layout();
    // Only guide lines are on this transparent layer so far. Knock out the
    // type margins before tracing the coast, leaving paper and land intact.
    const clear = ([a, b, d, e], pad) => c.clearRect(a - pad, b - pad, d - a + 2 * pad, e - b + 2 * pad);
    if (this.titled >= 0.02) clear(this.titleBox(), 12);
    for (const label of labels) clear(label.box, 3);
    for (const port of this.ports) clear(port.box, 3);
    this.sketch.trace(this, c);
    this.drawTitle(c);
    this.drawNames(c, labels);
    this.drawPorts(c);
    c.restore();
    this.drawFrame(c);
  }

  // The sheet was folded in four.
  creases(c) {
    const fold = (a, b, d, e, g) => {
      for (const [o, col] of [[0, "rgba(96,70,30,.085)"], [1, "rgba(255,250,232,.28)"]]) {
        c.strokeStyle = col;
        c.lineWidth = 1;
        c.beginPath();
        c.moveTo(a + o * g[0], b + o * g[1]);
        c.lineTo(d + o * g[0], e + o * g[1]);
        c.stroke();
      }
    };
    for (const lon of [this.home.x - 90, this.home.x + 90]) {
      const [x] = this.px(lon, 0);
      fold(x, 0, x + 1.5, this.H, [1, 0]);
    }
    const [, y] = this.px(0, this.home.y);
    fold(0, y, this.W, y - 1.5, [0, 1]);
  }

  drawTitle(c) {
    const { k } = this.view, t = this.title, W = t.w * k;
    if (W > 5200 || this.titled < 0.02) return;
    const [x, cy] = this.px(t.x, t.y), u = W / 100, warn = this.W <= 860;
    if (x + W < 0 || x - W > this.W) return;
    // the block is set from its first line so that, whole, it sits on its centre
    let y = cy - (t.full ? (warn ? 35.5 : 32) : warn ? 23.5 : 19.8) * u;
    const put = (text, size, { face = FAT, space = 0, alpha = 0.95 } = {}) => {
      c.font = font(size * u, "", face);
      c.fillStyle = INK;
      c.globalAlpha = alpha * this.titled;
      return letters(c, text, x, y, { space: space * u });
    };
    c.save();
    c.textBaseline = "alphabetic";
    put("PHAROS ATLAS", 4.3, { space: 2.3 });
    y += 15.5 * u;
    // Set the title in the same solid ink as the names of the countries.
    const big = 9.7, gap = 2, sp = 0.76;
    c.font = font(4.6 * u, "", FAT);
    const the = wide(c, "T") + wide(c, "H") + wide(c, "E") + 2 * 0.5 * u;
    c.globalAlpha = 0.95 * this.titled;
    c.font = font(big * u, "", FAT);
    const word = [..."LIGHTHOUSES"].reduce((a, ch) => a + wide(c, ch), 0) + 10 * sp * u;
    const left = x - (the + gap * u + word) / 2;
    c.fillStyle = INK;
    letters(c, "LIGHTHOUSES", left + the + gap * u + word / 2, y, { space: sp * u });
    c.font = font(4.6 * u, "", FAT);
    c.fillStyle = INK;
    letters(c, "THE", left + the / 2, y, { space: 0.5 * u });
    y += 9 * u;
    put("OF THE", 3.3, { space: 1.1 });
    y += 12 * u;
    put("WORLD", 9.2, { space: 2.6 });
    y += 5.6 * u;
    this.swell(c, x, y, 15 * u, 0.42 * u);
    // where the lower margin has no room for the imprint, the warning is engraved here
    if (warn) {
      y += 7.4 * u;
      put("From lists of 2022 and 2026. Not for navigation.", 3.8, { face: ROMAN, space: 0.05 });
    }
    if (t.full) {
      y += 12.5 * u;
      this.scaleBar(c, x, y, k, u);
      y += 11.5 * u;
      c.font = font(3.7 * u);
      c.textAlign = "left";
      const a = "Rhythm known", b = "Not recorded", r = 1.15 * u, pad = 3 * u, mid = 6 * u;
      const all = wide(c, a) + wide(c, b) + 2 * pad + mid;
      let X = x - all / 2;
      c.save();
      c.globalCompositeOperation = "multiply";
      c.drawImage(this.dabs.W, X - 2.6 * u + r, y - 1.2 * u - 2.6 * u, 5.2 * u, 5.2 * u);
      c.restore();
      this.mark(c, X + r, y - 1.2 * u, r, true);
      c.fillText(a, X + pad + 0.6 * u, y);
      X += wide(c, a) + pad + mid;
      this.mark(c, X + r, y - 1.2 * u, r, false);
      c.fillText(b, X + pad + 0.6 * u, y);
    }
    c.restore();
  }

  swell(c, x, y, half, thick) {
    c.fillStyle = INK;
    c.beginPath();
    c.moveTo(x - half, y);
    c.quadraticCurveTo(x, y - thick * 1.6, x + half, y);
    c.quadraticCurveTo(x, y + thick * 1.6, x - half, y);
    c.fill();
  }

  // On a chart of the whole world a scale holds along one parallel only: the Equator,
  // where a minute of longitude is a nautic mile.
  scaleBar(c, x, y, k, u) {
    const mile = k / 60, total = [600, 1200, 1800, 2400, 3000, 3600, 4800, 6000].find((t) => t * mile >= 40 * u) ?? 6000;
    const part = total / 4, sub = part / 6, X = x - (total * mile) / 2, h = 1.05 * u;
    c.globalAlpha = 0.95 * this.titled;
    c.strokeStyle = c.fillStyle = INK;
    c.lineWidth = Math.max(0.5, 0.12 * u);
    c.strokeRect(X, y - h, total * mile, h);
    for (let i = 0; i < 6; i += 2) c.fillRect(X + i * sub * mile, y - h / 2, sub * mile, h / 2);
    c.fillRect(X + part * mile, y - h / 2, part * mile, h / 2);
    c.fillRect(X + 3 * part * mile, y - h / 2, part * mile, h / 2);
    c.font = font(3.1 * u);
    c.textAlign = "center";
    const ticks = [sub, 2 * sub, 3 * sub, 4 * sub, 5 * sub, part, 2 * part, 3 * part, total];
    for (const n of ticks) {
      c.beginPath();
      c.moveTo(X + n * mile, y - h);
      c.lineTo(X + n * mile, y - h - 0.9 * u);
      c.stroke();
      if (n >= part) c.fillText(n.toLocaleString("en-GB"), X + n * mile, y - h - 1.7 * u);
    }
    c.font = font(3.9 * u);
    letters(c, "Nautic Miles at the Equator", x, y + 4.6 * u, { space: 0.2 * u });
  }

  mark(c, x, y, r, known) {
    c.fillStyle = c.strokeStyle = INK;
    c.lineWidth = Math.max(0.6, r * 0.28);
    c.beginPath();
    c.arc(x, y, known ? r : r * 0.86, 0, 7);
    if (known) c.fill();
    else c.stroke();
  }

  // Names on the sheet, in order of precedence. A name that would touch one already cut,
  // the title, the sheet laid over the chart or a north point is left out at this scale.
  placeNames(c) {
    const labels = [];
    const k = this.view.k, avoid = this.titled >= 0.02 ? this.titleBox() : null;
    const placed = this.fleurs.map((b) => ({ box: b, glyphs: [b] }));
    if (this.cover) { const o = this.cover, b = [o.x, o.y, o.x + o.w, o.y + o.h]; placed.push({ box: b, glyphs: [b] }); }
    this.cut = [];
    c.textBaseline = "middle";
    c.textAlign = "center";
    const write = (list, face, low, high, tone, force) => {
      for (const [raw, x, la, size, o = {}] of list) {
        if (k < (o.from ?? 0)) continue;
        const px = size * k, min = o.caps || force ? low : low + 2.6, alpha = smooth(min - 1.2, min, px) * (1 - smooth(high * 0.62, high, px));
        if (alpha < 0.25) continue;
        const [sx, sy] = this.px(x, my(la));
        if (sx < -900 || sy < -500 || sx > this.W + 900 || sy > this.H + 500) continue;
        c.font = font(px, "", face);
        const text = o.caps || force ? raw.toUpperCase() : raw, space = (o.space ?? (o.caps ? size * 0.22 : 0.004)) * k;
        // a long name may be cut on two lines, one under the other
        const rows = text.split("\n"), lead = px * 1.45, spots = [];
        for (let r = 0; r < rows.length; r++) {
          const line = letters(c, rows[r], sx, sy + (r - (rows.length - 1) / 2) * lead, {
            space, tilt: o.tilt ?? 0, bend: (o.bend ?? 0) * 3, frame: this.in, avoid, pad: px * 0.75 + 2, draw: false,
          });
          if (!line.length) { spots.length = 0; break; }
          spots.push(...line);
        }
        if (!spots.length) continue;
        const hh = px * 0.6 + 1, glyphs = spots.map(([gx, gy, , , w]) => [gx - w / 2 - space / 2 - 1, gy - hh, gx + w / 2 + space / 2 + 1, gy + hh]);
        const box = glyphs.reduce((a, g) => [Math.min(a[0], g[0]), Math.min(a[1], g[1]), Math.max(a[2], g[2]), Math.max(a[3], g[3])], [1e9, 1e9, -1e9, -1e9]);
        if (placed.some((p) => hits(box, p.box) && glyphs.some((g) => p.glyphs.some((q) => hits(g, q))))) continue;
        labels.push({ box, spots, font: c.font, alpha: alpha * tone });
        placed.push({ box, glyphs });
        this.cut.push(...glyphs);
      }
    };
    write(OCEANS, ROMAN, 7, 40, 0.8, true);
    write(CONTINENTS, FAT, 7.5, 40, 0.9, true);
    write(COUNTRIES, FAT, 7.5, 74, 0.9, true);
    write(SEAS, ROMAN, 7, 46, 0.8, true);
    write(ISLANDS, ROMAN, 7.2, 32, 0.9, false);
    write(LAKES, ROMAN, 7.2, 32, 0.8, false);
    write(CIRCLE_NAMES, ROMAN, 6.5, 24, 0.7, true);
    return labels;
  }

  drawNames(c, labels) {
    c.textBaseline = "middle";
    c.textAlign = "center";
    c.fillStyle = INK;
    for (const { spots, font, alpha } of labels) {
      c.globalAlpha = alpha;
      c.font = font;
      for (const [gx, gy, angle, ch] of spots) {
        if (!angle) { c.fillText(ch, gx, gy); continue; }
        c.save();
        c.translate(gx, gy);
        c.rotate(angle);
        c.fillText(ch, 0, 0);
        c.restore();
      }
    }
    c.globalAlpha = 1;
  }

  // ---- the ports ---------------------------------------------------------

  hasTowns() {
    return this.view.k >= RANK[1] && TOWNS.some(([, x, la, rank]) =>
      this.view.k >= RANK[rank] && this.inside(...this.px(x, my(la))));
  }

  // Ports, where the coast and the lamps leave room. Nothing is written beside a lamp:
  // its name appears only under the hand, and everything else is on its sheet.
  hasTowns() {
    return this.view.k >= RANK[1] && TOWNS.some(([, x, la, rank]) =>
      this.view.k >= RANK[rank] && this.inside(...this.px(x, my(la))));
  }

  layout() {
    this.ports = [];
    if (!this.hasTowns()) return;
    const k = this.view.k;
    const c = this.b, taken = [...this.fleurs], soft = this.cut;
    if (this.titled >= 0.02) { const [a, b, d, e] = this.titleBox(); taken.push([a - 12, b, d + 12, e + 9]); }
    if (this.cover) taken.push([this.cover.x, this.cover.y, this.cover.x + this.cover.w, this.cover.y + this.cover.h]);
    // the lamps, sorted into squares of 16 pixels so that each name asks only its neighbours
    const dots = new Map(), q = 16;
    for (const l of this.seen) {
      const key = Math.floor(l.sx / q) * 65536 + Math.floor(l.sy / q);
      if (!dots.has(key)) dots.set(key, []);
      dots.get(key).push([l.sx - 7, l.sy - 7, l.sx + 7, l.sy + 7]);
    }
    const near_ = (b) => {
      for (let i = Math.floor((b[0] - 7) / q); i <= Math.floor((b[2] + 7) / q); i++)
        for (let j = Math.floor((b[1] - 7) / q); j <= Math.floor((b[3] + 7) / q); j++)
          if (dots.get(i * 65536 + j)?.some((o) => hits(b, o))) return true;
      return false;
    };
    const px = this.small ? 11 : 11.8;
    c.font = font(px);
    for (const [name, x, la, rank, side] of TOWNS) {
      if (k < RANK[rank]) continue;
      const [sx, sy] = this.px(x, my(la)), w = wide(c, name);
      if (!this.inside(sx, sy)) continue;
      for (const s of side === "e" ? [1, -1] : [-1, 1]) {
        const b = [s > 0 ? sx + 5 : sx - 5 - w, sy - px * 0.55, s > 0 ? sx + 5 + w : sx - 5, sy + px * 0.55];
        if (b[0] < this.in.x0 + 3 || b[2] > this.in.x1 - 3 || b[1] < this.in.y0 + 2 || b[3] > this.in.y1 - 2) continue;
        if (taken.some((o) => hits(b, o)) || soft.some((o) => hits(b, o)) || near_(b) || this.sketch.crossing(b) > 14) continue;
        taken.push(b);
        this.ports.push({ name, x, y: my(la), s, box: b });
        break;
      }
    }
  }

  drawPorts(c) {
    c.textBaseline = "middle";
    c.font = font(this.small ? 11 : 11.8);
    c.fillStyle = c.strokeStyle = INK;
    c.lineWidth = 0.7;
    c.globalAlpha = 0.8;
    for (const p of this.ports) {
      const [x, y] = this.px(p.x, p.y);
      c.strokeRect(x - 1.5, y - 1.5, 3, 3);
      c.textAlign = p.s > 0 ? "left" : "right";
      c.fillText(p.name, x + p.s * 5, y + 0.5);
    }
    c.globalAlpha = 1;
  }

  // ---- the neatline: double rule, live graduation ------------------------

  drawFrame(c) {
    const { x0, y0, x1, y1 } = this.in, { W, H } = this, k = this.view.k;
    c.save();
    c.beginPath();
    c.rect(0, 0, W, H);
    c.rect(x0, y0, x1 - x0, y1 - y0);
    c.clip("evenodd");
    // handling: the margins of the sheet are a shade browner
    const edge = (a, b, d, e) => {
      const g = c.createLinearGradient(a, b, d, e);
      g.addColorStop(0, "rgba(140,98,44,.20)");
      g.addColorStop(1, "rgba(140,98,44,0)");
      c.fillStyle = g;
      if (a === d) c.fillRect(0, Math.min(b,g), W, Math.abs(g-b));
      else c.fillRect(Math.min(a,d), 0, Math.abs(d-a), H);
    };
    const e = this.small ? 16 : 34;
    edge(0, 0, e, 0); edge(W, 0, W - e, 0); edge(0, 0, 0, e); edge(0, H, 0, H - e);
    const band = this.small ? 3 : 4.5, thick = this.small ? 2 : 2.8, out = band + 2.2;
    c.strokeStyle = c.fillStyle = INK;
    c.lineWidth = 0.8;
    c.strokeRect(x0 - 0.4, y0 - 0.4, x1 - x0 + 0.8, y1 - y0 + 0.8);
    c.strokeRect(x0 - band, y0 - band, x1 - x0 + 2 * band, y1 - y0 + 2 * band);
    c.lineWidth = thick;
    const o = out + thick / 2;
    c.strokeRect(x0 - o, y0 - o, x1 - x0 + 2 * o, y1 - y0 + 2 * o);
    c.lineWidth = 0.7;
    const oo = out + thick + (this.small ? 1.8 : 2.4);
    c.strokeRect(x0 - oo, y0 - oo, x1 - x0 + 2 * oo, y1 - y0 + 2 * oo);

    const steps = [30, 10, 5, 2, 1, 0.5, 1 / 6, 1 / 12, 1 / 60, 1 / 120];
    const unit = steps.findLast((s) => s * k >= 26) ?? 30, name = steps.findLast((s) => s * k >= 92) ?? 30;
    const say = (v, a, b) => {
      const t = Math.round(Math.abs(v) * 600) / 600, d = Math.floor(t + 1e-6), m = Math.round((t - d) * 600) / 10;
      if (t === 180 && a === " E") return "180°";
      return `${d}°${m ? ` ${m}′` : ""}${d || m ? (v < 0 ? b : a) : ""}`;
    };
    c.font = font(10.5);
    c.globalAlpha = 0.92;
    const [w0, n0] = this.at(x0, y0), [w1, n1] = this.at(x1, y1);
    const run = (from, to, pos, lo, hi, fill, text) => {
      for (let i = Math.floor(from / unit); i * unit < to; i++) {
        const a = pos(i * unit), b = pos((i + 1) * unit), s = clamp(Math.min(a, b), lo, hi), f = clamp(Math.max(a, b), lo, hi);
        if (i & 1 && f > s) fill(s, f);
      }
      if (!this.small) for (let i = Math.ceil(from / name); i * name < to; i++) {
        const p = pos(i * name);
        if (p > lo + 22 && p < hi - 22) text(p, i * name);
      }
    };
    c.textAlign = "center";
    c.textBaseline = "middle";
    const g = band * 0.5, vx = this.view.x;
    run(w0, w1, (v) => this.cx + (v - vx) * k, x0, x1, (a, b) => {
      c.fillRect(a, y0 - band, b - a, g);
      c.fillRect(a, y1 + band - g, b - a, g);
    }, (p, v) => {
      c.fillText(say(wrap(v + 1e-9), " E", " W"), p, y0 - oo - 8);
    });
    run(lat(n1), lat(n0), (v) => this.px(0, my(v))[1], y0, y1, (a, b) => {
      c.fillRect(x0 - band, a, g, b - a);
      c.fillRect(x1 + band - g, a, g, b - a);
    }, (p, v) => {
      for (const [x, t] of [[x0 - oo - 8, -Math.PI / 2], [x1 + oo + 8, Math.PI / 2]]) {
        c.save();
        c.translate(x, p);
        c.rotate(t);
        c.fillText(say(v, " N", " S"), 0, 0);
        c.restore();
      }
    });
    c.restore();
  }

  // ---- the lit water -------------------------------------------------------

  pour(paths, fit = true) {
    if (this.wash.now === paths) return;
    this.wash = { was: fit ? null : this.wash.now, now: paths, mix: 0, from: performance.now() };
    this.washDirty = true;
  }

  paintWater(c, now, ratio) {
    const { x0, y0, x1, y1 } = this.in, w = this.wash;
    if (!w.now && !w.was) return;
    this.flat(c, ratio);
    w.mix = this.calm ? 1 : smooth(0, 520, now - w.from);
    c.save();
    c.beginPath();
    c.rect(x0, y0, x1 - x0, y1 - y0);
    c.clip();
    const k = this.view.k, n = this.selected ? this.turn(this.selected.x) : 0;
    for (const [set, a] of [[w.was, 1 - w.mix], [w.now, w.mix]]) {
      if (!set || a <= 0) continue;
      for (const { colour, path } of set) {
        this.world(c, n, ratio);
        c.fillStyle = c.strokeStyle = WATER[colour] ?? WATER.W;
        c.globalAlpha = a * (colour === "W" ? 0.42 : 0.36);
        c.fill(path, "evenodd");
        // pigment gathers where the brush stopped
        c.globalAlpha = a * 0.4;
        c.lineWidth = 2.4 / k;
        c.stroke(path);
      }
    }
    c.restore();
    if (w.mix < 1) this.washDirty = true;
    else w.was = null;
  }

  drawWash(now) {
    const c = this.w;
    if (!this.wash.now && !this.wash.was) {
      this.washes.width = this.washes.height = 1;
      return;
    }
    if (this.lamps.width !== c.canvas.width || this.lamps.height !== c.canvas.height) {
      c.canvas.width = this.lamps.width;
      c.canvas.height = this.lamps.height;
    }
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, c.canvas.width, c.canvas.height);
    this.paintWater(c, now, this.lampRatio);
    this.flat(c, this.lampRatio);
    this.sketch.clipSea(c);
  }

  // ---- every frame ---------------------------------------------------------

  heard() {
    if (!this.ear) return [];
    const [ex, ey] = this.ear, R = this.earshot, out = [];
    for (const l of this.seen) {
      if (!l.clock) continue;
      const x = l.sx, y = l.sy, dx = x - ex, dy = y - ey;
      const dd = dx * dx + dy * dy;
      if (dd >= R * R || (out.length === 6 && dd >= out[5].dd) || !this.inside(x, y)) continue;
      let i = out.length;
      while (i && dd < out[i-1].dd) i--;
      out.splice(i, 0, { light: l, clock: l.clock, dd, side: dx / R });
      if (out.length > 6) out.pop();
    }
    for (const h of out) {
      h.d = Math.sqrt(h.dd);
      h.loud = (1 - h.d / R) ** 1.4;
    }
    return out;
  }
  get earshot() { return this.small ? 96 : 124; }

  drawLamps(now) {
    const c = this.l, { x0, y0, x1, y1 } = this.in, k = this.view.k;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, c.canvas.width, c.canvas.height);
    if (this.wash.now || this.wash.was) {
      c.globalAlpha = .26 + .74 * this.glow(now);
      c.drawImage(this.washes, 0, 0);
      c.globalAlpha = 1;
    }
    this.flat(c, this.lampRatio);
    c.save();
    c.beginPath();
    c.rect(x0, y0, x1 - x0, y1 - y0);
    c.clip();
    const grow = this.grow, rays = k > 14 && !this.still;
    for (let i = this.lively.length - 1; i >= 0; i--) {
      const l = this.lively[i], x = l.sx, y = l.sy;
      if (x < x0 - 20 || x > x1 + 20 || y < y0 - 20 || y > y1 + 20) continue;
      const s = l.size * grow;
      const lit = !l.clock ? 0 : this.still ? 0.5 : level(l.clock, now);
      const clock = l.clock;
      let { first, other } = l;
      if (clock?.alternating && !this.still) {
        const time = (now + clock.shift) % clock.period;
        const phase = clock.on.findIndex(([start, end]) => time >= start && time < end);
        first = clock.alternating[phase] ?? first;
        other = null;
      }
      const size = (20 + 15 * lit) * s;
      c.globalAlpha = l.clock ? 0.4 + 0.6 * lit : 0.22;
      c.drawImage(this.dabs[first], x - size / 2 - 0.6 * s, y - size / 2 + 0.5 * s, size, size);
      if (other) {
        const t = size * 0.52;
        c.drawImage(this.dabs[other], x + 1.6 * s - t * 0.2, y - 5 * s - t * 0.5, t, t);
      }
      if (rays && lit > 0.25 && l.size > 0.7) {
        c.globalAlpha = lit * 0.75;
        c.strokeStyle = first === "W" ? "#c98a06" : WATER[first];
        c.lineWidth = 0.8;
        c.beginPath();
        for (const [dx, dy, length] of RAYS) {
          c.moveTo(x + dx * 10.5 * s, y + dy * 10.5 * s);
          c.lineTo(x + dx * length * s, y + dy * length * s);
        }
        c.stroke();
      }
    }
    c.globalAlpha = 1;
    const chosen = this.selected, hand = this.hovered;
    if (chosen) {
      const [x, y] = this.px(chosen.x, chosen.wy), s = chosen.size * Math.max(grow, 0.6);
      this.mark(c, x, y, chosen.a ? 2.1 * s + 0.35 : 1.5 * s + 0.4, !!chosen.a);
      this.halo(c, x, y, s);
    }
    if (hand && hand !== chosen) {
      // a fine ring under the hand, wide of the dot so that nothing of it is hidden
      const [x, y] = this.px(hand.x, hand.wy), s = hand.size * Math.max(grow, 0.6);
      c.strokeStyle = INK;
      c.globalAlpha = 0.8;
      c.lineWidth = 0.8;
      c.beginPath();
      c.arc(x, y, 6.5 * s + 4, 0, 7);
      c.stroke();
      c.globalAlpha = 1;
    }
    if (this.ear) this.drawEar(c, now);
    c.restore();
  }

  // The chosen lamp: a compass-drawn ring, and its printed bearings if they are known.
  halo(c, x, y, s) {
    c.strokeStyle = INK;
    c.lineWidth = 0.9;
    const r = 13 * s + 3;
    c.beginPath();
    c.arc(x, y, r, 0, 7);
    c.stroke();
    if (!this.arcs?.length) return;
    const R = this.small ? 54 : 74, full = this.arcs.some((a) => a[1] >= 359);
    c.save();
    for (const [from, span, colour] of this.arcs) {
      const a = ((from - 90) * Math.PI) / 180, b = a + (span * Math.PI) / 180;
      const tint = "RGYBO".includes(colour) ? WATER[colour] : null;
      c.strokeStyle = tint ?? INK;
      c.lineWidth = tint ? 2.4 : 0.8;
      c.beginPath();
      c.arc(x, y, R, a, span >= 359 ? a + Math.PI * 2 : b);
      c.stroke();
      if (full || span < 4) continue;
      c.strokeStyle = INK;
      c.lineWidth = 0.7;
      c.setLineDash([5, 3]);
      for (const t of [a, b]) {
        c.beginPath();
        c.moveTo(x + Math.cos(t) * r, y + Math.sin(t) * r);
        c.lineTo(x + Math.cos(t) * (R + 12), y + Math.sin(t) * (R + 12));
        c.stroke();
      }
      c.setLineDash([]);
    }
    c.restore();
  }

  drawEar(c, now) {
    // Keep the unselected chart clear. Only a sounding lamp gets a ripple.
    c.strokeStyle = INK;
    for (const h of this.audible ?? []) {
      const [lx, ly] = this.px(h.light.x, h.light.wy), v = this.still ? 0.6 : level(h.clock, now);
      c.globalAlpha = 0.7 * h.loud ** 0.6 * v;
      c.lineWidth = 1;
      c.beginPath();
      c.arc(lx, ly, 13 + 11 * (1 - v), 0, 7);
      c.stroke();
    }
  }

  // How brightly the chosen lamp burns now, for the water and the sheet to follow.
  glow(now) {
    const l = this.selected;
    if (!l?.clock) return 0.4;
    return this.still ? 0.6 : level(l.clock, now);
  }

  frame(now) {
    if (this.flight) this.flight(now);
    const refresh = this.dirty;
    if (refresh) {
      this.dirty = false;
      this.serial++;
      this.tick++;
      this.queueTiles(this.flight?.destination ?? this.view);
    }
    if (this.wanted.size || this.tiles.size > KEEP) this.fetchTiles();
    if (refresh) {
      this.look();
      this.drawBase();
      this.washDirty = this.washDirty || !!(this.wash.now || this.wash.was);
    }
    const refreshWater = this.washDirty;
    if (refreshWater) {
      this.washDirty = false;
      this.drawWash(now);
    }
    if (refresh || refreshWater || !this.still || !this.pausedFrame || this.lastHover !== this.hovered ||
        this.lastSelection !== this.selected || this.lastArcs !== this.arcs || this.lastHeard !== this.audible) {
      this.drawLamps(now);
      this.pausedFrame = this.still;
      this.lastHover = this.hovered;
      this.lastSelection = this.selected;
      this.lastArcs = this.arcs;
      this.lastHeard = this.audible;
    }
  }
}
