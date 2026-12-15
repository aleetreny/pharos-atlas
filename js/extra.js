// Supplements to a light's sheet, each shown only where the data exist: days of fog
// at a nearby weather station, waves in the open sea, the water's edge in yearly maps,
// the rhythm among neighbours, dated records, and the sea that land would hide.
// Distances are in nautical miles or metres. Nothing here is a forecast or a cause.
import { h, fold, link } from "./leaf.js?ed=zenodo1";
import { apart } from "./geo.js";
import { PERSON } from "./elevation.js?ed=paint";

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, props = {}, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};
const n = (v) => v.toLocaleString("en-GB");
const fixed = (v, digits = 1) => Number(v.toFixed(digits)).toLocaleString("en-GB");
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const GSOD = "https://www.ncei.noaa.gov/data/global-summary-of-the-day/archive/";
const GFS = "https://registry.opendata.aws/noaa-gfs-bdp-pds/";
const LAND_COVER = "https://livingatlas.arcgis.com/landcover/";
let serial = 0;

// The sheet keeps its own order; supplements take their place among its entries.
const ORDER = ["site", "tower", "signal", "fogdays", "lit", "history", "protection", "sea", "edge", "relief", "photo", "told"];
function place(entries, key, el) {
  el.dataset.k = key;
  const rank = ORDER.indexOf(key);
  const next = [...entries.children].find((c) => ORDER.indexOf(c.dataset.k) > rank);
  entries.insertBefore(el, next ?? null);
}

export function supplement(entries, card, l, act) {
  const parts = [
    ["fogdays", card.fog && fogDays(card.fog)],
    ["history", card.dates?.length && history(card.dates, act.credits ?? {})],
    ["sea", card.sea && waves(card.sea, act.counts)],
    ["edge", card.edge && edge(card.edge)],
    ["relief", card.relief && relief(card.relief, act)],
    ["told", card.tell && told(card.tell, l, act)],
  ];
  for (const [key, el] of parts) if (el) place(entries, key, el);
}

function hatch(id, gap = 2.6, width = 0.7) {
  return svg("pattern", { id, width: 6, height: gap, patternUnits: "userSpaceOnUse" },
    svg("path", { d: `M0 ${gap / 2}H6`, stroke: "var(--ink)", "stroke-width": width }));
}

// ---- days of fog ------------------------------------------------------------------

function fogDays(f) {
  if (!f.d || !f.f || f.m?.length !== 12) return null;
  const share = f.f / f.d, every = Math.round(f.d / f.f);
  const gist = share >= 0.25 ? `${Math.round(share * 100)}% of days` : every >= 100 ? "under 1 day in 100" : `1 day in ${every}`;
  const peak = Math.max(...f.m), top = Math.max(100, Math.ceil(peak / 100) * 100), id = `fogbars${++serial}`;
  const W = 300, base = 96, tall = 78, left = 34, bw = 17, gap = (W - left - 12 * bw) / 11;
  const art = svg("svg", { class: "plot", viewBox: `0 0 ${W} 116`, role: "img",
    "aria-label": `Share of days with fog in each month. ${f.m.map((v, i) => `${MONTHS[i]} ${Math.round(v / 10)}%`).join(", ")}.` },
  svg("defs", {}, hatch(id)));
  const every10 = top <= 200 ? 50 : 100;
  for (let g = 0; g <= top; g += every10) {
    const y = base - (g / top) * tall;
    art.append(svg("path", { d: `M${left - 4} ${y}H${W}`, class: g ? "grid" : "axis" }),
      svg("text", { x: left - 7, y: y + 4, "text-anchor": "end" }, `${g / 10}%`));
  }
  f.m.forEach((v, i) => {
    const x = left + i * (bw + gap), hgt = (v / top) * tall;
    if (hgt > 0) art.append(svg("rect", { x, y: base - hgt, width: bw, height: hgt, fill: `url(#${id})`, stroke: "var(--ink)", "stroke-width": 0.9 }));
    art.append(svg("text", { x: x + bw / 2, y: base + 15, "text-anchor": "middle" }, MONTHS[i][0]));
  });
  const where = f.s ? `the weather station of ${f.s}` : `weather station ${f.w}`;
  const span = f.y[1] - f.y[0] + 1, years = f.n < span ? ` Reports cover ${f.n} of these ${span} years.` : "";
  return fold("Days of fog", gist,
    h("p", {}, `Fog was reported on ${n(f.f)} of ${n(f.d)} days from ${f.y[0]} to ${f.y[1]} at ${where}, ${f.nm < 0.1 ? "less than 0.1" : fixed(f.nm)} NM away.${years}`),
    art,
    h("p", { class: "note" }, "A day counts if fog was reported at any hour. The station stands ashore and fog is patchy, so the sea by the light may have more or less of it. Stations that never report fog are left out."),
    h("p", { class: "credit" }, link(GSOD, "Global Surface Summary of the Day"), ", NOAA National Centers for Environmental Information. Some data from outside the United States may not be used commercially (WMO Resolution 40)."));
}

// ---- waves ---------------------------------------------------------------------------

function waves(sea, counts) {
  const [med, p95, p99, top] = sea.q ?? [];
  if (![med, p95, p99, top].every(Number.isFinite)) return null;
  const W = 300, base = 116, k = 88 / Math.max(top, 1.75), id = `sea${++serial}`;
  const art = svg("svg", { class: "plot", viewBox: `0 0 ${W} 146`, role: "img",
    "aria-label": `Wave heights beside a person 1.75 m tall: on a typical day ${fixed(med)} m, one day in twenty ${fixed(p95)} m, one day in a hundred ${fixed(p99)} m, highest ${fixed(top)} m.` },
  svg("defs", {}, hatch(id, 2.4, 0.6)),
  svg("path", { d: `M8 ${base}H${W - 4}`, class: "axis" }),
  svg("g", { transform: `translate(26 ${base}) scale(${(1.75 * k) / 100})`, fill: "var(--ink)" }, svg("circle", { cx: 0, cy: -93, r: 7 }), svg("path", { d: PERSON })));
  [[med, "typical"], [p95, "1 day in 20"], [p99, "1 day in 100"], [top, "highest"]].forEach(([v, label], i) => {
    const x = 58 + i * 60, w = 48, y = base - v * k;
    // One swell from trough to crest, its height to the same scale as the figure.
    const d = `M${x} ${base}C${x + w * 0.2} ${base} ${x + w * 0.3} ${y} ${x + w * 0.5} ${y}S${x + w * 0.8} ${base} ${x + w} ${base}Z`;
    art.append(svg("path", { d, fill: `url(#${id})`, stroke: "var(--ink)", "stroke-width": 1 }),
      svg("text", { x: x + w / 2, y: y - 5, "text-anchor": "middle" }, `${fixed(v)} m`),
      svg("text", { x: x + w / 2, y: base + 15, "text-anchor": "middle" }, label));
  });
  const rank = Number.isFinite(sea.r) && counts?.sea ? ` On a typical day the waves here are higher than at ${sea.r}% of the ${n(counts.sea)} lights on this chart with wave data.` : "";
  return fold("Waves", `typically ${fixed(med)} m`,
    h("p", {}, `In the open sea nearby the significant wave height was ${fixed(med)} m on a typical day. It passed ${fixed(p95)} m one day in twenty and ${fixed(p99)} m one day in a hundred, and reached ${fixed(top)} m at most.${rank}`),
    art,
    h("p", { class: "note" }, `Model analyses at a point ${fixed(sea.nm)} NM away, read once a day at midnight UTC on ${n(sea.n)} days of 2022–2025. Significant height is the mean of the highest third of the waves, so single waves are often higher. The model misses short peaks and the shelter of the coast, and can read the largest waves low. Not a forecast.`),
    h("p", { class: "credit" }, link(GFS, "NOAA GFS-Wave"), ", a work of the U.S. Government."));
}

// ---- the water's edge ------------------------------------------------------------------

const median = (values) => {
  const v = values.filter((x) => x !== null && x !== undefined).sort((a, b) => a - b);
  return v.length ? (v.length % 2 ? v[(v.length - 1) / 2] : (v[v.length / 2 - 1] + v[v.length / 2]) / 2) : null;
};

function edge(e) {
  const d = e.d ?? [], seen = d.filter((v) => v !== null);
  if (d.length !== 9 || seen.length < 2 || !Number.isFinite(e.s) || !Number.isFinite(e.f)) return null;
  const s = e.s, f = e.f, within = Math.abs(s) <= f, early = median(d.slice(0, 3));
  const lo0 = Math.min(...seen, early - f), hi0 = Math.max(...seen, early + f), pad = (hi0 - lo0) * 0.12 + 2;
  const lo = Math.max(0, lo0 - pad), hi = hi0 + pad;
  const W = 300, left = 42, right = W - 10, top = 10, base = 98;
  const X = (i) => left + (i / 8) * (right - left), Y = (v) => base - ((v - lo) / (hi - lo)) * (base - top);
  const id = `edge${++serial}`;
  const art = svg("svg", { class: "plot", viewBox: `0 0 ${W} 122`, role: "img",
    "aria-label": `Distance to the nearest mapped water each year: ${d.map((v, i) => `${2017 + i} ${v === null ? "no reading" : `${n(v)} m`}`).join(", ")}.` },
  svg("defs", {}, hatch(id, 3.2, 0.55)));
  // The margin around the first three years, inside which a change is not told from noise.
  // Kept inside the plot: a margin wider than the distance itself would reach below 0 m.
  const bandTop = Y(Math.min(hi, early + f)), bandFoot = Y(Math.max(lo, early - f));
  art.append(svg("rect", { x: left, y: bandTop, width: right - left, height: Math.max(1, bandFoot - bandTop), fill: `url(#${id})`, opacity: 0.45 }),
    svg("text", { x: right - 2, y: Y(early + f) - 4, "text-anchor": "end", class: "small" }, `margin ±${f} m`));
  for (const v of [lo, hi]) art.append(svg("text", { x: left - 6, y: Y(v) + 4, "text-anchor": "end" }, `${n(Math.round(v))} m`));
  art.append(svg("path", { d: `M${left} ${base}H${right}`, class: "axis" }));
  for (const i of [0, 4, 8]) art.append(svg("text", { x: X(i), y: base + 17, "text-anchor": i ? (i === 8 ? "end" : "middle") : "start" }, String(2017 + i)));
  let path = "";
  d.forEach((v, i) => { if (v !== null) path += `${path && d[i - 1] !== null ? "L" : "M"}${X(i)} ${Y(v)}`; });
  art.append(svg("path", { d: path, fill: "none", stroke: "var(--ink)", "stroke-width": 1.3 }));
  d.forEach((v, i) => { if (v !== null) art.append(svg("circle", { cx: X(i), cy: Y(v), r: 3, fill: "var(--slip)", stroke: "var(--ink)", "stroke-width": 1.2 })); });
  const gist = within ? "no clear change" : s < 0 ? `water ${n(-s)} m nearer` : `water ${n(s)} m farther`;
  const compared = s === 0 ? "the same as" : `${n(Math.abs(s))} m ${s < 0 ? "less" : "more"} than`;
  const why = `the margin of ${f} m that allows for differences between maps${f > 30 ? " and for the tide on a gently sloping shore" : ""}`;
  const rate = Number.isFinite(e.v) ? (Math.abs(e.v) < 0.5 ? " Between pairs of years the median change is under half a metre a year." : ` Between pairs of years the median change is ${fixed(Math.abs(e.v))} m a year, ${e.v < 0 ? "towards" : "away from"} the light.`) : "";
  return fold("On the edge", gist,
    h("p", {}, `In yearly maps of land and water made from Sentinel-2 satellite images, in squares of 10 m, the median distance from the light to the nearest water in 2023–2025 was ${compared} in 2017–2019.`),
    art,
    h("p", {}, within ? `That lies within ${why}, so the maps show no clear change.${rate}` : `That is beyond ${why}.${rate}`),
    e.c ? h("p", { class: "note" }, "The recorded position of this light still needs checking, so these distances may not start from the tower itself.") : null,
    h("p", { class: "note" }, "The nearest water may lie at a different point of the shore from one year to the next, and the state of the tide in the images is unknown. This describes the maps: it says nothing of the cause and is not a forecast."),
    h("p", { class: "credit" }, "Land and water: ", link(LAND_COVER, "10 m annual land cover"), ", Esri, Impact Observatory and Microsoft, CC BY 4.0, made from modified Copernicus Sentinel-2 data."));
}

// ---- the rhythm among neighbours ---------------------------------------------------------

// All four rows share a clock and start at the first recorded flash. The
// alignment is illustrative, never an assertion about absolute phase at sea.
function pulsePlate(item, light, t, act) {
  const rows = [[light, null], ...(t.v ?? []).map(([id, miles]) => [act.find(id), miles])]
    .filter(([l]) => l?.a?.s?.length);
  const panel = h("div", { class: "pulse-plate" });
  const periods = rows.map(([l]) => l.a.s.reduce((s, ms) => s + Math.abs(ms), 0));
  const seconds = Math.max(15, Math.ceil(Math.max(...periods) / 1000));
  const duration = seconds * 1000;
  const tracks = rows.map(([l, miles], index) => {
    const cycle = l.a.s;
    const bar = h("div", { class: "pulse-track", "aria-hidden": "true" });
    const stops = [], ends = [];
    let elapsed = 0;
    for (const step of cycle) {
      const begin = elapsed;
      elapsed += Math.abs(step);
      stops.push(`${step > 0 ? "var(--gamboge)" : "#534a3a"} ${100 * begin / periods[index]}% ${100 * elapsed / periods[index]}%`);
      ends.push(elapsed);
    }
    bar.style.backgroundImage = `linear-gradient(to right, ${stops.join(",")})`;
    bar.style.backgroundSize = `${periods[index] / duration * 100}% 100%`;
    const name = index ? h("button", { type: "button", onclick: () => act.go(l) }, l.n) : h("span", {}, l.n);
    const row = h("div", { class: "pulse-row" },
      h("div", { class: "pulse-name" }, name,
        h("small", {}, index ? miles ? `${fixed(miles)} NM` : "under 0.1 NM" : "Here")),
      h("span", { class: "unseen" }, cycle.map(ms => `${Math.abs(ms) / 1000} s ${ms > 0 ? "light" : "dark"}`).join(", ")),
      bar);
    panel.append(row);
    return time => {
      const pos = time % periods[index];
      row.classList.toggle("lit", cycle[ends.findIndex(end => pos < end)] > 0);
    };
  });
  const label = `Play ${seconds} s`;
  const play = h("button", { class: "link", type: "button", "aria-label": `Play ${seconds} seconds of visual comparison` }, label);
  let frame = null;
  function stop() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    panel.classList.remove("playing");
    play.textContent = label;
    play.setAttribute("aria-label", `Play ${seconds} seconds of visual comparison`);
  }
  play.onclick = () => {
    if (frame !== null) return stop();
    const start = performance.now();
    play.textContent = "Stop";
    play.setAttribute("aria-label", "Stop comparison");
    panel.classList.add("playing");
    function tick(now) {
      const elapsed = Math.max(0, now - start);
      if (elapsed >= duration || !item.open || !item.isConnected || document.hidden) return stop();
      panel.style.setProperty("--sweep", `${100 * elapsed / duration}%`);
      tracks.forEach(update => update(elapsed));
      frame = requestAnimationFrame(tick);
    }
    tick(start);
  };
  item.addEventListener("toggle", () => { if (!item.open) stop(); });
  panel.append(h("div", { class: "pulse-key" }, play,
    h("span", {}, rows.length > 1 ? "From each light’s first flash." : "Gold marks the light.")));
  return panel;
}

function told(t, light, act) {
  if (![t.p, t.n, t.w].every(Number.isFinite)) return null;
  const gist = !t.w ? "unique in the index" : t.n ? `shared by ${n(t.n)} nearby`
    : t.p ? "distinct nearby" : "no local comparison";
  const local = !t.p ? "No other light within 13.5 NM has a comparable record."
    : !t.n ? `Distinct from ${t.p === 1 ? "the other light" : "all " + n(t.p) + " other lights"} timed within 13.5 NM.`
    : `${n(t.n)} of ${n(t.p)} other timed lights within 13.5 NM ${t.n === 1 ? "shares" : "share"} this rhythm.`;
  const comparison = h("div", {}), matches = h("div", { class: "pulse-index" });
  const note = h("p", { class: "credit" },
    `${act.counts?.tell ? n(act.counts.tell) + " lights" : "Lights"} compared by timing alone. Colour, sectors and estimated timings are excluded.`);
  const item = fold("Told apart", gist,
    h("p", { class: "says-small" }, local), comparison, matches, note);
  item.addEventListener("toggle", () => {
    if (!item.open || comparison.childElementCount) return;
    if (t.p > 3) comparison.append(h("p", { class: "credit" }, "The three nearest timed lights"));
    comparison.append(pulsePlate(item, light, t, act));
    if (!t.w) {
      matches.append(h("p", {}, "No other match worldwide."));
      return;
    }
    const list = h("ol", { hidden: true });
    const button = h("button", { type: "button", class: "engraving-toggle", "aria-expanded": "false" },
      `${n(t.w)} ${t.w === 1 ? "match" : "matches"} worldwide`);
    const more = h("button", { type: "button", class: "link", hidden: true });
    let nearest;
    const render = () => {
      const start = list.childElementCount;
      const limit = start + (start ? 12 : 3);
      for (const [k, nm] of nearest.slice(start, limit)) {
        const miles = nm < 0.1 ? "under 0.1" : nm < 100 ? fixed(nm) : "≈" + n(Math.round(nm));
        list.append(h("li", {}, h("button", { type: "button", onclick: () => act.go(k) },
          h("span", {}, k.n), h("small", {}, `${miles} NM`))));
      }
      const left = nearest.length - list.childElementCount;
      more.hidden = !left;
      if (left) more.textContent = left > 12 ? `Show 12 more of ${n(left)}` : `Show ${left} more`;
    };
    button.onclick = () => {
      list.hidden = !list.hidden;
      button.setAttribute("aria-expanded", String(!list.hidden));
      if (!nearest) {
        const group = (act.groups ?? []).find(ids => ids.includes(light.i));
        const close = new Map(t.s);
        nearest = (group ?? [...close.keys()]).filter(id => id !== light.i).map(id => act.find(id)).filter(Boolean)
          .map(k => [k, close.get(k.i) ?? apart(k, light) * 60]).sort((a, b) => a[1] - b[1]);
        render();
      }
      more.hidden = list.hidden || list.childElementCount === nearest.length;
    };
    more.onclick = render;
    matches.append(button, list, more);
  });
  return item;
}

// ---- dated records -------------------------------------------------------------------------

const day = (iso) => {
  const t = new Date(`${iso}T12:00Z`);
  return Number.isNaN(t.getTime()) ? null : t.toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });
};

function history(items, credits) {
  const years = items.map((i) => i.y).filter(Number.isFinite);
  const first = Math.min(...years), last = Math.max(...years);
  const gist = years.length ? (first === last ? String(first) : `${first} to ${last}`) : `${items.length} ${items.length === 1 ? "note" : "notes"}`;
  const list = h("ol", { class: "dates" }, items.map((i) => {
    const on = i.d ? day(i.d) : null, more = Array.isArray(i.x?.more) ? i.x.more : [];
    return h("li", {}, h("span", { class: "year" }, Number.isFinite(i.y) ? String(i.y) : ""),
      h("span", { class: "what" }, i.t, on ? `, ${on}` : "", i.x?.v ? h("span", { class: "quote" }, `: “${i.x.v}”`) : null, ". ",
        h("span", { class: "credit" }, link(i.u, credits[i.c] ?? "Source"), more.flatMap((u) => [", ", link(u, "another source")]), ".")));
  }));
  return fold("History", gist, list,
    h("p", { class: "note" }, "None of these is a first lighting. A station, its tower and its lens each have dates of their own, and a tower can be younger than the light it carries."));
}

// ---- the sea hidden by the land -------------------------------------------------------------

const RAYS = 240, BINS = 92, B64 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_";
export function cells(text) {
  const out = new Uint8Array(RAYS * BINS);
  let at = 0;
  for (let i = 0; i + 1 < text.length; i += 2) {
    const v = B64.indexOf(text[i]), run = B64.indexOf(text[i + 1]);
    if (v < 0 || run < 1 || at + run > out.length) throw new Error("Bad relief run");
    out.fill(v, at, at + run);
    at += run;
  }
  if (at !== out.length) throw new Error("Short relief grid");
  return out;
}

const COLOUR = { land: [216, 198, 154], landLine: [185, 166, 120], seen: [245, 210, 105], hidden: [243, 233, 207], hiddenLine: [158, 151, 133] };
function paint(canvas, grid, level) {
  const S = canvas.width, c = S / 2, R = c - 2, ctx = canvas.getContext("2d"), img = ctx.createImageData(S, S), px = img.data;
  const line = Math.max(3, Math.round(S / 100));
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    const dx = x + 0.5 - c, dy = y + 0.5 - c, r = Math.hypot(dx, dy) / R;
    if (r >= 1) continue;
    let az = (Math.atan2(dx, -dy) * 180) / Math.PI;
    if (az < 0) az += 360;
    const v = grid[Math.min(RAYS - 1, Math.floor(az / 1.5)) * BINS + Math.min(BINS - 1, Math.floor(r * BINS))];
    const rgb = v === 0 ? ((x - y) % (line + 2) === 0 ? COLOUR.landLine : COLOUR.land)
      : v <= level ? COLOUR.seen : (y % line === 0 ? COLOUR.hiddenLine : COLOUR.hidden);
    const o = (y * S + x) * 4;
    px[o] = rgb[0]; px[o + 1] = rgb[1]; px[o + 2] = rgb[2]; px[o + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  // Rings at 5 and 10 NM; the disc reaches 27.6 km, about 15 NM.
  const k = S / 300;
  ctx.strokeStyle = "#37322a";
  ctx.fillStyle = "#37322a";
  ctx.lineWidth = 1 * k;
  ctx.font = `${11 * k}px "Old Standard", serif`;
  ctx.textAlign = "center";
  for (const nmiles of [5, 10]) {
    const rr = ((nmiles * 1852) / 27600) * R;
    ctx.setLineDash([3 * k, 3 * k]);
    ctx.beginPath(); ctx.arc(c, c, rr, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillText(`${nmiles} NM`, c, c - rr - 3 * k);
  }
  ctx.lineWidth = 1.4 * k;
  ctx.beginPath(); ctx.arc(c, c, R - 0.5, 0, Math.PI * 2); ctx.stroke();
  ctx.fillStyle = "#f7c325";
  ctx.beginPath(); ctx.arc(c, c, 4.5 * k, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
}

function relief(r, act) {
  const levels = r.l ?? [], shares = r.s ?? [];
  if (!levels.length || levels.length !== shares.length) return null;
  const listed = Number.isInteger(r.f) ? r.f - 1 : -1;
  let pick = listed >= 0 ? listed : levels.findIndex((v) => v >= 20);
  if (pick < 0) pick = levels.length - 1;
  const metres = (i) => `${fixed(levels[i])} m`, pct = (i) => `${Math.round(shares[i] / 10)}%`;
  const label = (i) => `${metres(i)}${i === listed ? ", as listed" : ""}`;
  const canvas = h("canvas", { class: "disc", width: 300, height: 300, role: "img" });
  const say = h("p", { class: "says-small", "aria-live": "polite" });
  const wait = h("p", { class: "note" }, "Drawing the water…");
  const range = h("input", { type: "range", min: 0, max: levels.length - 1, step: 1, value: pick, "aria-label": "Height of the lamp above the sea" });
  const value = h("output", {}, label(pick));
  let grid = null;
  const update = () => {
    const i = Number(range.value);
    value.textContent = label(i);
    range.setAttribute("aria-valuetext", label(i));
    say.textContent = `From ${metres(i)}, ${pct(i)} of the sea within about 15 NM would be in sight.`;
    canvas.setAttribute("aria-label", `Disc of the sea within about 15 NM, north at the top. From ${metres(i)}, ${pct(i)} of it is in sight; the rest is hidden by land or by the curve of the Earth.`);
    if (grid) paint(canvas, grid, i + 1);
  };
  range.addEventListener("input", update);
  const el = fold("Headlands", `${pct(pick)} of the sea seen from ${metres(pick)}`,
    h("p", {}, "If a lamp stood here, how much of the sea within about 15 NM could see it over the land, for an eye 5 m above the water? Choose a height."),
    h("label", { class: "height" }, h("span", {}, "Height of the lamp"), range, value),
    say,
    h("figure", { class: "relief" }, canvas, wait,
      h("figcaption", { class: "legend" },
        h("span", { class: "key seen" }, "in sight"), h("span", { class: "key hidden" }, "hidden"), h("span", { class: "key land" }, "land"), " North is at the top."),
      listed >= 0 ? null : h("p", { class: "note" }, "No height is listed for this lamp, so none of these is its own.")),
    h("p", { class: "note" }, "Geometry only, over a surface model of the land with ordinary refraction: it ignores the brightness of the lamp, the weather and any sectors. Not for navigation."),
    h("p", { class: "credit" }, "Copernicus DEM GLO-30, © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA, all rights reserved."));
  update();
  el.addEventListener("toggle", async () => {
    if (!el.open || grid) return;
    const dpr = Math.min(2, Math.max(1, Math.round(devicePixelRatio || 1)));
    canvas.width = canvas.height = 300 * dpr;
    try {
      const text = await act.relief();
      if (!text) throw new Error("No relief grid");
      grid = cells(text);
      wait.remove();
      update();
    } catch {
      wait.textContent = "The drawing could not be loaded.";
    }
  });
  return el;
}
