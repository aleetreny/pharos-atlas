// Detail sheets and the catalogue use the same stable station identifiers.
import { makeIndex, plain } from "./search.js";
import { elevation, profile } from "./elevation.js";
import { dms } from "./geo.js";
import { phrase, seconds, timingNote, plays, word } from "./rhythm.js";

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return el;
}
const NS = "http://www.w3.org/2000/svg";
const svg = (tag, props = {}, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};
const link = (href, text) => (/^https?:\/\//.test(href ?? "") ? h("a", { href, target: "_blank", rel: "noopener" }, text) : text);
const HUE = { W: "var(--gamboge)", Y: "var(--gamboge)", R: "var(--carmine)", G: "var(--verdigris)", B: "#3b6f9c", O: "#e8862a", S: "var(--soft)" };
const metres = (v) => `${Number(v.toFixed(1))} metres`;
// The name of a country or territory in English, from its two letters.
let regions = null;
try { regions = new Intl.DisplayNames(["en"], { type: "region" }); } catch { regions = null; }
export function land(code) {
  if (!code) return null;
  try { return regions?.of(code) ?? code; } catch { return code; }
}
// Who gave the entry and its rhythm, in the words their terms ask for.
const GIVERS = {
  nga: "List of Lights, NGA, 2022",
  uscg: "Light List, U.S. Coast Guard, 2026",
  wd_P1030: "Wikidata, CC0",
  fi_vayla: "Väylävirasto, CC BY 4.0",
  ca_ccg_notmar: "Canadian Coast Guard, Open Government Licence – Canada",
  no_kystverket: "Kystverket, NLOD 2.0",
  fr_shom_balisage: "SHOM, Licence Ouverte 2.0",
  de_bsh: "© BSH, GeoNutzV",
};
const ENTRY = { "CC0-1.0": "Wikidata, CC0", "NGA Marlin historical": "List of Lights, NGA, 2022", "USCG NAVCEN": "Light List, U.S. Coast Guard, 2026" };
function given(text) {
  if (!text) return null;
  if (ENTRY[text]) return ENTRY[text];
  const m = text.match(/^(.*?) \((.*)\)$/);
  return m ? `${m[2].replace(/;.*$/, "")}, ${m[1]}` : text;
}
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
let uid = 0;

// Hatched where dark, washed where lit. `at` moves the hairline.
export function strip(steps, colours, { steady = false, base = false, alternating = null } = {}) {
  const total = steady ? 1 : steps.reduce((a, b) => a + Math.abs(b), 0), id = `hatch${++uid}`;
  const art = svg("svg", { viewBox: "0 0 1000 46", preserveAspectRatio: "none", "aria-hidden": "true" },
    svg("defs", {}, svg("pattern", { id, width: 8, height: 3.1, patternUnits: "userSpaceOnUse" },
      svg("path", { d: "M0 1.5H8", stroke: "var(--ink)", "stroke-width": 0.85 }))),
    svg("rect", { x: 0, y: 0, width: 1000, height: 46, fill: `url(#${id})` }));
  const light = (x, w, full = true, row = colours) => row.forEach((c, i) => {
    const t = 46 / row.length;
    art.append(svg("rect", { x, y: i * t, width: w, height: t, fill: "var(--slip)" }));
    art.append(svg("rect", { x, y: i * t, width: w, height: t, fill: HUE[c] ?? HUE.W, "fill-opacity": full ? 0.86 : 0.28 }));
  });
  const edge = (x, w) => art.append(svg("rect", { x, y: 0, width: w, height: 46, fill: "none", stroke: "var(--ink)", "stroke-width": 1, "vector-effect": "non-scaling-stroke" }));
  if (steady || base) light(0, 1000, steady);
  let t = 0, step = 0;
  if (!steady) for (const ms of steps) {
    const x = (t / total) * 1000, w = (Math.abs(ms) / total) * 1000;
    if (ms > 0) { light(x, Math.max(3.4, w), true, alternating ? [alternating[step++]] : colours); edge(x, Math.max(3.4, w)); }
    t += Math.abs(ms);
  }
  edge(0, 1000);
  const cursor = h("span", { class: "cursor" }), s = total / 1000;
  const gap = [0.5, 1, 2, 5, 10, 15, 30].find((g) => s / g <= 7) ?? 60, marks = [];
  for (let v = 0; v < s - gap * 0.7; v += gap) marks.push(v);
  marks.push(s);
  const ticks = steady ? null : h("ol", { "aria-hidden": "true" }, marks.map((v, i) => {
    const li = h("li", {}, i === marks.length - 1 ? `${Number(v.toFixed(1))} s` : String(v));
    li.style.left = `${(v / s) * 100}%`;
    return li;
  }));
  const el = h("div", { class: "strip" }, art, steady ? null : cursor, ticks);
  const at = CSS.supports("width", "1cqw")
    ? f => { cursor.style.transform = `translateX(${f * 100}cqw)`; }
    : f => { cursor.style.left = `${f * 100}%`; };
  return { el, at, total };
}

const FROM = {
  national_height: "Height from a national station register.",
  NGA_structure_ft: "Height as printed in the list, converted from feet.",
  P2048: "Height from Wikidata.",
};
const readable = { conical: "conical", pyramidal: "pyramidal", "round or cylindrical": "round", "square or rectangular": "square", polygonal: "many-sided", skeletal: "open framework", house: "house" };

function fold(term, gist, ...body) {
  return h("details", { name: "entry" },
    h("summary", {}, h("span", { class: "term" }, term), h("span", { class: "dots" }), h("span", { class: "gist" }, gist)),
    h("div", { class: "fold" }, body));
}

function photo(p, act) {
  const img = h("img", { alt: `Photograph: ${p.title}`, referrerpolicy: "no-referrer", decoding: "async" });
  const wait = h("span", { class: "wait" }, "Fetching the photograph from Wikimedia Commons…");
  const print = h("button", { class: "print", "aria-label": "See the photograph larger and in colour", onclick: () => act.plate(p) }, wait);
  img.onload = () => wait.replaceWith(img);
  img.onerror = () => { wait.textContent = "The photograph could not be fetched. It can be seen on Commons, below."; };
  const el = fold("Photograph", p.by ? `by ${p.by.length > 24 ? `${p.by.slice(0, 22)}…` : p.by}` : "Wikimedia Commons",
    h("figure", {}, print, h("figcaption", {}, credit(p), p.alt ? h("span", {}, " Alternative picture. Nobody has yet confirmed that it shows this tower.") : null)));
  el.addEventListener("toggle", () => { if (el.open && !img.src) img.src = p.thumb; });
  return el;
}

const credit = (p) => h("span", {}, p.by ? `${p.by}, ` : "", link(p.page, "Wikimedia Commons"), ", ", link(p.license_url, p.license ?? "licence on the file page"), ".");

function towerPlate(d, m) {
  const kind = profile(d), label = kind === "Height only" ? "scale" : kind.toLowerCase();
  const caption = `${Number(m.toFixed(1))} m · ${label}`;
  const enlarge = () => {
    const box = document.getElementById("plate");
    const o = d.outline;
    box.replaceChildren(h("h2", {}, d.name),
      h("div", { class: "enlargement" }, elevation(d)),
      h("form", { method: "dialog" }, h("button", {}, "Close")),
      h("p", { class: "credit" }, `Tower ${metres(m)}. Figure 1.75 m. `,
        o ? ["Outline traced from a photograph by ", credit(o), " Width as seen in the photograph. "]
          : kind === "Sketch" ? "Illustrative sketch. Only the height is to scale. " : "Only the height is known. ",
        FROM[d.tower?.basis] ?? "",
        o && Math.abs(o.m - m) > 1 ? ` Original tracing scaled from ${metres(o.m)}.` : null));
    box.showModal();
  };
  return h("button", { class: "tower-print", "aria-label": `Enlarge the comparison of ${metres(m)} with a person 1.75 m tall`, onclick: enlarge },
    elevation(d), h("span", {}, caption));
}

function voice(listen) {
  const icon = svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", stroke: "currentColor", "stroke-width": 1.5, fill: "none" },
    svg("path", { d: "M3 9H7L12 5V19L7 15H3Z", fill: "currentColor" }),
    svg("path", { class: "waves", d: "M15 8Q19 12 15 16M18 5Q25 12 18 19" }),
    svg("path", { class: "silent", d: "M15 9L21 15M15 15L21 9" }));
  return h("button", { class: "voice", onclick: listen }, icon, h("span"));
}

export function lightSheet(l, d, kin, total, act) {
  const a = l.a, held = d.held, says = a ? `${phrase(a, true)}.` : null, body = [], entries = h("div", { class: "entries" });
  let turn = null, horn = null;

  const m = d.tower?.m ?? d.outline?.m, stuff = d.material?.join(", ");
  const hear = plays(a) ? voice(act.listen) : null;
  const note = a ? timingNote(a) : held ? "The identity of this light is under review." : null;
  body.push(h("h2", {}, l.n),
    h("p", { class: "where" }, [land(l.c), dms(l.y, "N", "S"), dms(l.x, "E", "W")].filter(Boolean).join("   ·   ")),
    h("div", { class: m ? "front" : "front solo" }, m ? towerPlate(d, m) : null,
      h("div", {}, h("p", { class: "says" }, says ?? "Rhythm unrecorded."),
        l.h ? h("p", { class: "focal" }, `Lamp ${Math.round(l.h)} m above the sea`) : null, hear)));
  if (plays(a)) {
    const hues = [...new Set([...a.k])].filter((c) => HUE[c]);
    turn = strip(a.s ?? [], hues.length ? hues : ["W"], { steady: l.clock.steady, base: !!a.b, alternating: l.clock.alternating });
    body.push(turn.el);
  }
  if (note) body.push(h("p", { class: "note" }, note));

  // The map uses meteorological visibility as its key. The numbers on the
  // sheet are the calculated luminous ranges in those conditions.
  if (d.reach) {
    const airs = [["20", "Clear"], ["5", "Haze"], ["1", "Fog"]], group = `air${++uid}`;
    const set = h("div", { class: "air", role: "radiogroup", "aria-label": "Luminous range in nautical miles" },
      airs.map(([nm, name], i) => h("label", {},
        h("input", { type: "radio", name: group, checked: i === 0, onchange: () => act.air(nm) }),
        name, h("small", {}, `${d.reach.nm[i]} NM`))));
    body.push(h("div", { class: "range" }, set));
  } else if (l.r) body.push(h("p", { class: "listed" }, `Listed range · ${l.r} NM`));

  if (m || stuff || d.mark || d.lens) {
    const shape = readable[d.mark?.shape], look = [d.mark?.base, shape, d.mark?.pattern && d.mark.pattern !== "plain" && d.mark.pattern !== "unknown" ? `with ${d.mark.pattern}` : null].filter(Boolean).join(" ");
    entries.append(fold("The tower", [m ? metres(m) : null, stuff ?? null].filter(Boolean).join(", ") || look || "its optic",
      d.list?.structure ? h("p", { class: "quote" }, `“${d.list.structure.replace(/\s+/g, " ").replace(/\.$/, "")}.”`, d.source === "nga" && /;\s*\d/.test(d.list.structure) ? " Height in feet." : null) : look ? h("p", {}, `${cap(look)}.`) : null,
      stuff ? h("p", {}, `Built of ${stuff}.`) : null,
      d.lens ? h("p", {}, `${cap(d.lens.join(", "))}.`) : null,
      h("p", { class: "credit" }, d.outline ? ["Outline traced from a photograph by ", d.outline.by ?? "its author", ", ", link(d.outline.page, "Commons"), ", ", link(d.outline.license_url, d.outline.license), ". Height is to scale, width is as the camera saw it. "] : "", FROM[d.tower?.basis] ?? "")));
  }

  if (d.fog) {
    const f = d.fog, name = cap(f.emitter);
    if (f.p) {
      const s = strip(f.s.map((v, i) => (i % 2 ? -v : v)), ["S"]), b = h("button", { class: "act", onclick: () => act.fog(f, b, s) }, "Sound one turn of it");
      horn = { s, b };
      entries.append(fold("In fog", `${name}, every ${seconds(f.p)}`, h("p", {}, `${cap(word(f.n))} ${f.n === 1 ? "blast" : "blasts"} every ${seconds(f.p)}.`), s.el, b,
        h("p", { class: "note" }, "The list gives this station a real fog signal, a sound made for ships. The timing is the printed one. The voice is synthesised, not recorded.")));
    } else entries.append(fold("In fog", name, h("p", {}, `A ${f.emitter} is listed, without timings that can be trusted. It is left silent.`)));
  }

  if (d.lit) entries.append(fold("First lit", String(d.lit.y), h("p", {}, `A lamp was first shown from this place in ${d.lit.y}${d.lit.date ? `, on ${new Date(`${d.lit.date}T12:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" })}` : ""}. The present tower may be later.`),
    h("p", { class: "credit" }, link(d.lit.url, "See the record"), d.lit.license ? ` (${d.lit.license}).` : ".")));
  if (d.heritage) {
    const t = d.heritage, what = t.protection_status;
    entries.append(fold("Protection", what?.replace("Listed Building C", "c") ?? "listed", h("p", {}, [what ? cap(what) : "Listed", t.designation_date ? `since ${t.designation_date.slice(0, 4)}` : null].filter(Boolean).join(", "), "."),
      t.architect_or_engineer ? h("p", {}, `Architect or engineer: ${t.architect_or_engineer.replaceAll(";", "; ")}.`) : null,
      h("p", { class: "credit" }, link(t.url, "See the register"), t.attribution ? `. ${t.attribution}` : "")));
  }
  if (d.photo) entries.append(photo(d.photo, act));
  if (kin.length) entries.append(fold("Keep the same time", `${total.toLocaleString("en-GB")} ${total === 1 ? "other lamp" : "other lamps"}`,
    h("ul", { class: "kin" }, kin.slice(0, 16).map((k) => h("li", {}, h("button", { onclick: () => act.go(k) }, k.n)))),
    total > 16 ? h("p", { class: "credit" }, `The sixteen nearest of ${total.toLocaleString("en-GB")}.`) : null));

  body.push(entries);
  const from = given(d.license), tune = a && GIVERS[d.source];
  if (from || tune) body.push(h("p", { class: "credit source" }, tune && tune !== from ? `Rhythm: ${tune}. ` : "", from ? `Entry: ${from}.` : ""));
  return { body, hear, turn, horn };
}

// The index: by name, or by country. With nothing written it lists the lamps in view.
let index;
export function indexSheet(lights, seen, act) {
  index ??= makeIndex(lights, land);
  const roll = h("ul", { class: "roll" }), count = h("p", { class: "note", role: "status" });
  const ask = h("input", { class: "ask", type: "search", name: "light", placeholder: "Name of a light or a country", "aria-label": "Name of a light or a country", autocomplete: "off", spellcheck: "false" });
  const more = h("button", { class: "act", type: "button" }, "Show more");
  let found, q, shown;
  const append = () => {
    const next = found.slice(shown, shown + 80);
    const head = roll.children.length;
    for (const l of next) {
      const alias = q && !plain(l.n).includes(q) && l.z?.find(v => plain(v).includes(q));
      const text = [alias || null, l.land, phrase(l.a) ?? "Rhythm not recorded"].filter(Boolean).join(" · ");
      roll.append(h("li", {}, h("button", { onclick: () => act.go(l) }, h("span", { class: "n", dir: "auto" }, l.n),
        h("span", { class: "p" }, text))));
    }
    shown += next.length;
    more.hidden = shown >= found.length;
    const total = found.length.toLocaleString("en-GB");
    count.textContent = !q
      ? (seen.length ? `${total} ${seen.length === 1 ? "light" : "lights"} in view. ` : "") + `Search all ${lights.length.toLocaleString("en-GB")} by name or country.`
      : !found.length ? "No matching light. Try a shorter name or a country."
      : `${total} ${found.length === 1 ? "light" : "lights"}${more.hidden ? "" : " · " + shown + " shown"}`;
    if (head) roll.children[head]?.firstChild.focus();
  };
  more.onclick = append;
  const fill = () => {
    q = plain(ask.value);
    found = q ? index.search(q) : seen.length ? seen : index.order;
    shown = 0;
    roll.replaceChildren();
    append();
  };
  ask.addEventListener("input", fill);
  ask.addEventListener("keydown", (e) => { if (!e.isComposing && e.key === "Enter") roll.querySelector("button")?.click(); });
  fill();
  return { body: [h("h2", {}, "Find a light"), ask, count, roll, more], focus: ask };
}

export function aboutSheet(stats) {
  const n = (v) => v.toLocaleString("en-GB");
  return { body: [h("h2", {}, "About this chart"), h("div", { class: "prose" },
    h("p", {}, `Sailors tell one lighthouse from another by its rhythm. This chart places ${n(stats.all)} lights in ${n(stats.lands)} countries and territories, and lets ${n(stats.play)} of them keep it. Rest the pointer on a lamp to read its name. Choose it, or find it by name or by country, to open its sheet. Drag, scroll or pinch to cross the world and come close to a coast.`),
    h("p", {}, "Yellow stands for a white lamp; red, green and the rarer colours for their own. An open ring is a light whose rhythm has not been found. Lists do not record the instant at which a cycle begins, so the lamps start at arbitrary moments: never read two of them against each other. Where lamps crowd together, only some are drawn burning until you come nearer."),
    h("h3", {}, "Listening"),
    h("p", {}, "After your first touch or click, nearby lamps sound one note per flash. Rest the pointer on a lamp or choose it to hear the rhythm from the beginning. A higher lamp gives a higher note. A single dry tap marks a selection with no playable rhythm. Mute silences the lamps. The notes are a musical reading of the lights. Where a list gives the timing of a fog signal, it can be sounded separately; the voice is synthesised, not recorded."),
    h("h3", {}, "Distance and height"),
    h("p", {}, "Clear, haze and fog give the luminous range in nautical miles (NM) at visibilities of 20, 5 and 1 NM. The shaded water also accounts for headlands, curvature and an eye five metres above the sea. A listed range is the nominal value from the source."),
    h("p", {}, "Each figure stands 1.75 metres tall. Choose the drawing to enlarge it. Outlines follow photographs. Sketches show the type of structure, with only the height to scale. A graduated bar gives height alone."),
    h("h3", {}, "Not for navigation"),
    h("p", {}, "The rhythms come from lists of 2022 and 2026 and from other sources of different dates. Lamps are changed and put out every year: a light on this chart may no longer burn, and some towers are unlit, demolished or of uncertain identity. Positions, timings and ranges may be approximate. Nobody has checked the chart by hand. Never use it to navigate."),
    h("h3", {}, "Sources"),
    h("p", {}, "PharosGlobal 0.5.6 and its supplements, joined by station. Rhythms, sectors and towers: List of Lights, publications 110–116, National Geospatial-Intelligence Agency, 2022, and Light List, U.S. Coast Guard, 2026, both works of the U.S. Government. Names, positions and some rhythms: Wikidata, CC0. National lists and registers, among them the Commissioners of Irish Lights, Väylävirasto, Kystverket, the Canadian Coast Guard and SHOM, are credited on each sheet that uses them, under their own terms."),
    h("p", {}, "First lightings, protection and other records: the sources linked on each sheet. Photographs and tower outlines: Wikimedia Commons, each under the licence shown beside it."),
    h("p", {}, "Lit water: computed over Copernicus DEM GLO-30, © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA, all rights reserved."),
    h("p", {}, "Coast and great lakes: ", link("https://www.soest.hawaii.edu/pwessel/gshhg/", "GSHHG 2.3.7"), " by Wessel and Smith, LGPL 3, simplified for this chart. Type by Igino Marini (IM Fell English), Alexey Kryukov (Old Standard) and Cadson Demak (Chonburi), all under the SIL Open Font License."),
    h("p", {}, "Every source, its licence and the limits of each layer are listed in ", h("a", { href: "data/credits.txt", target: "_blank", rel: "noopener" }, "the credits"), ". The lettering and layout take their cue from J. & A. Walker’s chart of the lighthouses of the British Isles, ", link("https://raremaps.com/gallery/detail/69221/chart-shewing-the-position-of-all-the-lighthouses-c-in-the-british-isles-and-describing-their-respective-appearances", "seen at Barry Lawrence Ruderman"), ". Nothing of that print is reproduced here."))] };
}
