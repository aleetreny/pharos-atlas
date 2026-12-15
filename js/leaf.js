// Detail sheets and the catalogue use the same stable station identifiers.
import { makeIndex, plain } from "./search.js";
import { elevation, profile, towerStudy } from "./elevation.js?ed=paint";
import { apart, dms } from "./geo.js";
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
export const link = (href, text) => (/^https?:\/\//.test(href ?? "") ? h("a", { href, target: "_blank", rel: "noopener" }, text) : text);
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

export function fold(term, gist, ...body) {
  return h("details", { name: "entry" },
    h("summary", {}, h("span", { class: "term" }, term), h("span", { class: "dots" }), h("span", { class: "gist" }, gist)),
    h("div", { class: "fold" }, body));
}

// A picture in its setting or from an archive keeps the same credit and caution,
// under a heading that says what kind of picture it is.
const PICTURE = {
  context: ["In the landscape", "Photograph", "The tower is seen in its setting."],
  archive: ["Archive view", "Archive picture", "A historic view or illustration. It may show an earlier tower."],
};
// Only the credits and links travel with the sheet. The photograph is requested
// from its publisher when the visitor opens the entry, never during map travel.
const OLL = "https://listoflights.org";
function directoryPicture(d) {
  const { code, id, file, named } = d.oll;
  return {
    code, named, title: d.name, by: "Alexander Trabas",
    thumb: `${OLL}/images/leuchtfeuer/${code}/${file}`,
    page: `${OLL}/leuchtfeuer/detail?id=${id}`,
  };
}

export function pictureCredit(p) {
  return p.code
    ? h("span", {}, "© ", link(OLL + "/site/copyright#OLL", "OLL · Alexander Trabas"), " · ",
        h("a", { href: p.page, target: "_blank", rel: "noopener", "aria-label": "Online List of Lights " + p.code },
          p.code + " ↗"), p.named ? ". Matched by name and position." : "")
    : credit(p);
}

function pictures(d, act) {
  const p = d.photo;
  const pair = p && d.oll;
  const term = pair ? (p.kind === "archive" ? "Two views" : "Photographs")
    : PICTURE[p?.kind]?.[0] ?? "Photograph";
  const gist = pair ? (p.kind === "archive" ? "Including archive" : "Two views")
    : d.oll ? "Online List of Lights"
    : p.by ? `by ${p.by.length > 24 ? `${p.by.slice(0, 22)}…` : p.by}` : "Wikimedia Commons";
  const el = fold(term, gist);
  const content = el.querySelector(".fold");
  const views = p ? [p] : [];
  if (d.oll) {
    const other = directoryPicture(d);
    if (p?.kind === "archive") views.unshift(other);
    else views.push(other);
  }
  for (const view of views) {
    const [, noun, about] = PICTURE[view.kind] ?? [null, "Photograph", null];
    const source = view.code ? "Online List of Lights" : "Wikimedia Commons";
    let img;
    const wait = h("span", { class: "wait", role: "status" }, `Fetching the ${noun.toLowerCase()} from ${source}…`);
    const print = h("button", { type: "button", class: view.code ? "print directory" : "print", disabled: true,
      "aria-label": `Enlarge ${noun.toLowerCase()} from ${source}`,
      onclick: () => act.plate(view.code ? { ...view, w: img.naturalWidth, h: img.naturalHeight } : view) }, wait);
    el.addEventListener("toggle", () => {
      if (!el.open || img) return;
      img = h("img", { alt: `${noun}: ${view.title}`, referrerpolicy: view.code ? "origin" : "no-referrer", decoding: "async" });
      wait.textContent = `Fetching the ${noun.toLowerCase()} from ${source}…`;
      img.onload = () => { wait.replaceWith(img); print.disabled = false; };
      img.onerror = () => {
        wait.textContent = `Image unavailable. Open the entry on ${source} below.`;
        img = null;
      };
      img.src = view.thumb;
    });
    content.append(h("figure", {}, print, h("figcaption", {}, pictureCredit(view),
      about ? h("span", {}, ` ${about}`) : null,
      view.alt ? h("span", {}, " Alternative picture. Nobody has yet confirmed that it shows this tower.") : null)));
  }
  if (d.gallery) content.append(h("p", { class: "credit more-views" },
    link(d.gallery.url, `More photographs at ${d.gallery.by} ↗`)));
  return el;
}

const credit = (p) => h("span", {}, p.by ? `${p.by}, ` : "", link(p.page, "Wikimedia Commons"), ", ", link(p.license_url, p.license ?? "licence on the file page"), ".");

// Without a picture of its own, a sheet may point to the station's album elsewhere.
// Nothing is fetched from there: it is a plain link that opens in a new tab.
function gallery(g) {
  const by = typeof g?.by === "string" ? g.by.trim() : "";
  if (!by || typeof g.url !== "string" || !g.url.startsWith("https://")) return null;
  try { new URL(g.url); } catch { return null; }
  return h("div", { class: "entry-link" }, h("a", { href: g.url, target: "_blank", rel: "noopener noreferrer", "aria-label": `Photographs at ${by} (opens in a new tab)` },
    h("span", { class: "term" }, "Photographs"), h("span", { class: "dots", "aria-hidden": "true" }), h("span", { class: "gist" }, `at ${by} `, h("span", { "aria-hidden": "true" }, "↗"))));
}

// Lens orders as the reference table names them, for the plate on the lens.
const ORDERS = [["hyper", /hyper.?radi/i], ["meso", /meso.?radi/i], ["3.5", /third and one.half|third-and-a-half|3\.5|three and a half/i],
  ["1", /\bfirst order\b|\border 1\b/i], ["2", /\bsecond order\b|\border 2\b/i], ["3", /\bthird order\b|\border 3\b/i],
  ["4", /\bfourth order\b|\border 4\b/i], ["5", /\bfifth order\b|\border 5\b/i], ["6", /\bsixth order\b|\border 6\b/i]];
export const ORDER_NAME = { hyper: "hyperradiant", meso: "meso-radial", 1: "first-order", 2: "second-order", 3: "third-order", 3.5: "third-and-a-half-order", 4: "fourth-order", 5: "fifth-order", 6: "sixth-order" };
const orderOf = (lens) => {
  for (const label of lens ?? []) for (const [key, pattern] of ORDERS) if (pattern.test(label)) return key;
  return null;
};
const keyed = (k, el) => { if (el) el.dataset.k = k; return el; };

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

// A bearing to a second point in the atlas can be drawn even for a site
// without a single recorded dimension. Do not supply a fictitious tower.
function siteStudy(l, act) {
  const study = h("div", { class: "site-study" });
  const panel = fold("The site", "Nearest light", study);
  panel.addEventListener("toggle", () => {
    if (!panel.open || study.childElementCount) return;
    let near = null, distance = Infinity;
    for (const other of act.lights ?? []) {
      const d = apart(l, other) * 60;
      if (d > 0.05 && d < distance && other !== l) { near = other; distance = d; }
    }
    if (!near) return;
    const rad = Math.PI / 180, dx = (near.x - l.x) * rad, a = l.y * rad, b = near.y * rad;
    const angle = Math.atan2(Math.sin(dx) * Math.cos(b), Math.cos(a) * Math.sin(b) - Math.sin(a) * Math.cos(b) * Math.cos(dx)) / rad;
    const dial = svg("svg", { viewBox: "-70 -74 140 148", "aria-hidden": "true", stroke: "var(--ink)" },
      ...[47, 51].map(r => svg("circle", { cx: 0, cy: 0, r, fill: "none", "stroke-width": .8 })));
    for (let j = 0; j < 32; j++) {
      const az = j * Math.PI / 16;
      dial.append(svg("path", { transform: `rotate(${j * 11.25})`, d: j % 4 ? "M0 -47V-51" : "M0 -44V-51 M-4 -5L0 -39 4 -5Z",
        fill: "none", "stroke-width": .75 }));
      if (j % 8 === 0) dial.append(svg("text", { x: 62 * Math.sin(az), y: 5 - 62 * Math.cos(az),
        "text-anchor": "middle", stroke: "none", fill: "var(--ink)" }, "NESW"[j / 8]));
    }
    dial.append(svg("path", { transform: `rotate(${angle})`, d: "M0 -46L7 0 0 -4 -7 0Z", fill: "var(--carmine)" }),
      svg("circle", { r: 5, fill: "var(--gamboge)" }));
    study.append(dial, h("div", {}, "Nearest distinct site in this atlas",
      h("button", { type: "button", class: "link", onclick: () => act.go(near) }, near.n),
      h("p", { class: "credit" }, `About ${Number(distance.toFixed(1)).toLocaleString("en")} NM away. Not for navigation.`)));
  });
  return panel;
}

function sourceNote(label, ...nodes) {
  const content = h("div", { hidden: true }, nodes);
  const toggle = h("button", { class: "engraving-toggle", type: "button", "aria-expanded": "false",
    onclick: () => {
      content.hidden = !content.hidden;
      toggle.setAttribute("aria-expanded", String(!content.hidden));
    } }, label);
  return h("div", { class: "entry-source" }, toggle, content);
}

// Commons' lat/lon parameters describe the camera, not the photographed site.
// Offer the subject in plain text only. The photographer chooses the licence.
function contribute(l, code) {
  const name = [l.n, land(l.c)].filter(Boolean).join(", ")
    .replace(/[^\p{L}\p{M}\p{N} .,’'()–-]/gu, " ").replace(/\s+/g, " ").trim();
  const description = `${name}. Light station near ${l.y.toFixed(5)}, ${l.x.toFixed(5)} (position of the site).`;
  const params = new URLSearchParams({ description, descriptionlang: "en" });
  const search = /^[A-Z]\d{4}(?:\.\d+)?$/.test(code ?? "");
  return h("div", { class: "contribute" }, sourceNote(search ? "Find or share a photograph" : "Have a photograph?",
    search ? h("p", { class: "credit" },
      h("a", { href: "https://listoflights.org/site/search?q=" + code,
        target: "_blank", rel: "noopener noreferrer" }, `Look up ${code} in the Online List of Lights ↗`),
      " Some entries have no picture.") : null,
    h("p", { class: "credit" }, "Share your own photograph on Wikimedia Commons. Check the name and position, then choose a free licence. Images are reviewed before inclusion here. ",
      h("a", { href: "https://commons.wikimedia.org/wiki/Special:UploadWizard?" + params,
        target: "_blank", rel: "noopener noreferrer" }, "Open the upload form ↗"))));
}

function voice(listen) {
  const icon = svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", stroke: "currentColor", "stroke-width": 1.5, fill: "none" },
    svg("path", { d: "M3 9H7L12 5V19L7 15H3Z", fill: "currentColor" }),
    svg("path", { class: "waves", d: "M15 8Q19 12 15 16M18 5Q25 12 18 19" }),
    svg("path", { class: "silent", d: "M15 9L21 15M15 15L21 9" }));
  return h("button", { class: "voice", onclick: listen }, icon, h("span"));
}

export function lightSheet(l, d, act) {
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

  const bands = d.mark?.bands;
  const drawTower = Boolean(m || profile(d) === "Sketch");
  if (!drawTower) entries.append(keyed("site", siteStudy(l, act)));
  if (drawTower || stuff || d.mark || d.lens || d.list?.structure) {
    const illustrate = drawTower || (bands && !bands.held);
    const shape = readable[d.mark?.shape], pattern = d.mark?.pattern;
    const paint = pattern === "horizontal bands"
      ? (!bands || bands.held ? null : bands.spans?.length === 1 ? "a horizontal band" : "horizontal bands")
      : pattern && !["unknown", "plain"].includes(pattern) ? pattern : null;
    const look = [bands?.held ? null : d.mark?.base, shape, paint ? `with ${paint}` : null].filter(Boolean).join(" ");
    const order = orderOf(d.lens);
    const study = h("figure", { class: "tower-figure" });
    const record = keyed("tower", fold("The tower", [m ? metres(m) : null, stuff ?? null].filter(Boolean).join(", ") || look || (d.lens ? "its optic" : "listed description"),
      illustrate ? study : null,
      d.list?.structure ? sourceNote("Original description", h("p", { class: "quote" }, `“${d.list.structure.replace(/\s+/g, " ").replace(/\.$/, "")}.”`, d.source === "nga" && /;\s*\d/.test(d.list.structure) ? " Height in feet." : null)) : !drawTower && look ? h("p", {}, `${cap(look)}.`) : null,
      stuff ? h("p", {}, `Built of ${stuff}.`) : null,
      d.lens ? h("p", {}, `${cap(d.lens.join(", "))}.`) : null,
      h("p", { class: "credit" }, d.outline ? ["Outline traced from a photograph by ", d.outline.by ?? "its author", ", ", link(d.outline.page, "Commons"), ", ", link(d.outline.license_url, d.outline.license), ". Height is to scale, width is as the camera saw it. "] : "", FROM[d.tower?.basis] ?? ""),
      m && act.stair || order && act.lens ? h("p", { class: "onward" },
        m && act.stair ? h("button", { class: "link", type: "button", "aria-haspopup": "dialog", onclick: () => act.stair(l) }, "Compare with every tower") : null,
        order && act.lens ? h("button", { class: "link", type: "button", "aria-haspopup": "dialog", onclick: () => act.lens(order) }, `How a ${ORDER_NAME[order]} lens works`) : null) : null));
    if (illustrate) record.addEventListener("toggle", () => {
      if (!record.open || study.childElementCount) return;
      const art = towerStudy(d);
      const caption = bands?.held ? "Paint unclear in the photograph" :
        bands?.disputed ? "Bands as photographed · The list differs" :
        bands?.photo ? "Band layout from the photograph" :
        art.classList.contains("paint-detail") ? bands.spans ? "Paint layout from the list" : "Paint detail · Band count unrecorded" :
        d.outline ? "Photographic outline · Height to scale" : !m ? "Type sketch · Height unknown" :
        profile(d) === "Height only" ? "Scale only · Form unrecorded" : "Schematic elevation · Only height to scale";
      study.append(art, h("figcaption", {}, caption));
    });
    entries.append(record);
  }

  if (d.fog) {
    const f = d.fog, name = cap(f.emitter);
    if (f.p) {
      const s = strip(f.s.map((v, i) => (i % 2 ? -v : v)), ["S"]), b = h("button", { class: "act", onclick: () => act.fog(f, b, s) }, "Sound one turn of it");
      horn = { s, b };
      entries.append(keyed("signal", fold("In fog", `${name}, every ${seconds(f.p)}`, h("p", {}, `${cap(word(f.n))} ${f.n === 1 ? "blast" : "blasts"} every ${seconds(f.p)}.`), s.el, b,
        h("p", { class: "note" }, "The list gives this station a real fog signal, a sound made for ships. The timing is the printed one. The voice is synthesised, not recorded."))));
    } else entries.append(keyed("signal", fold("In fog", name, h("p", {}, `A ${f.emitter} is listed, without timings that can be trusted. It is left silent.`))));
  }

  if (d.lit) entries.append(keyed("lit", fold("First lit", String(d.lit.y), h("p", {}, `A lamp was first shown from this place in ${d.lit.y}${d.lit.date ? `, on ${new Date(`${d.lit.date}T12:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" })}` : ""}. The present tower may be later.`),
    h("p", { class: "credit" }, link(d.lit.url, "See the record"), d.lit.license ? ` (${d.lit.license}).` : "."))));
  if (d.heritage) {
    const t = d.heritage, what = t.protection_status;
    entries.append(keyed("protection", fold("Protection", what?.replace("Listed Building C", "c") ?? "listed", h("p", {}, [what ? cap(what) : "Listed", t.designation_date ? `since ${t.designation_date.slice(0, 4)}` : null].filter(Boolean).join(", "), "."),
      t.architect_or_engineer ? h("p", {}, `Architect or engineer: ${t.architect_or_engineer.replaceAll(";", "; ")}.`) : null,
      h("p", { class: "credit" }, link(t.url, "See the register"), t.attribution ? `. ${t.attribution}` : ""))));
  }
  if (d.photo || d.oll) entries.append(keyed("photo", pictures(d, act)));
  else if (d.gallery) entries.append(keyed("photo", gallery(d.gallery)) ?? "");

  body.push(entries);
  if (!d.oll && (!d.photo || d.photo.kind === "archive")) body.push(contribute(l, d.photo_search));
  const from = given(d.license), tune = a && GIVERS[d.source];
  if (from || tune) body.push(h("p", { class: "credit source" }, tune && tune !== from ? `Rhythm: ${tune}. ` : "", from ? `Entry: ${from}.` : ""));
  return { body, hear, turn, horn, entries };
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

export function aboutSheet(stats, act = {}) {
  const n = (v) => v.toLocaleString("en-GB");
  return { body: [h("h2", {}, "About this chart"), h("div", { class: "prose" },
    h("p", {}, `Sailors tell one lighthouse from another by its rhythm. This chart places ${n(stats.all)} lights in ${n(stats.lands)} countries and territories, and lets ${n(stats.play)} of them keep it. Rest the pointer on a lamp to read its name. Choose it, or find it by name or by country, to open its sheet. Drag, scroll or pinch to cross the world and come close to a coast.`),
    h("p", {}, "Yellow stands for a white lamp; red, green and the rarer colours for their own. An open ring is a light whose rhythm has not been found. Lists do not record the instant at which a cycle begins, so the lamps start at arbitrary moments: never read two of them against each other. Where lamps crowd together, only some are drawn burning until you come nearer."),
    h("h3", {}, "Listening"),
    h("p", {}, "After your first touch or click, nearby lamps sound one note per flash. Rest the pointer on a lamp or choose it to hear the rhythm from the beginning. A higher lamp gives a higher note. A single dry tap marks a selection with no playable rhythm. Mute silences the lamps. The notes are a musical reading of the lights. Where a list gives the timing of a fog signal, it can be sounded separately; the voice is synthesised, not recorded."),
    h("h3", {}, "Distance and height"),
    h("p", {}, "Clear, haze and fog give the luminous range in nautical miles (NM) at visibilities of 20, 5 and 1 NM. The shaded water also accounts for headlands, curvature and an eye five metres above the sea. A listed range is the nominal value from the source."),
    h("p", {}, "Each figure stands 1.75 metres tall. Choose the drawing to enlarge it. Outlines follow photographs. Sketches show the type of structure, with only the height to scale. A graduated bar gives height alone."),
    h("p", {}, "Towers sets every known height side by side, tallest first, at one scale with the same figure, and shows how Fresnel’s lens gathers the light. Lights carried by buildings, chimneys or monuments are drawn as plain blocks, and heights known only from history are marked as estimates."),
    act.towers ? h("button", { class: "act", type: "button", "aria-haspopup": "dialog", onclick: act.towers }, "Compare the towers") : null,
    h("h3", {}, "On the sheets"),
    h("p", {}, "Where there are data, a sheet adds the days of fog at a nearby weather station, the height of the waves in the open sea nearby, the distance to the water in yearly maps made from satellite images, whether neighbouring lights share its rhythm, dated records of the station, and how much sea the land would hide from a lamp at different heights. Each says where it comes from and what it cannot tell. None is a forecast, and none explains why anything changed."),
    h("h3", {}, "Not for navigation"),
    h("p", {}, "The rhythms come from lists of 2022 and 2026 and from other sources of different dates. Lamps are changed and put out every year: a light on this chart may no longer burn, and some towers are unlit, demolished or of uncertain identity. Positions, timings and ranges may be approximate. Nobody has checked the chart by hand. Never use it to navigate."),
    h("h3", {}, "Data and citation"),
    h("p", {}, "Download the ", link("https://doi.org/10.5281/zenodo.25259968", "catalogue on Zenodo"), " in CSV and GeoJSON. Each station links back to its place on the chart."),
    h("p", {}, "Treny Ortega, A. (2026). Pharos Atlas — Global catalogue of 14,612 lighthouses and coastal lights. Version 1.0.0. Zenodo. ", link("https://doi.org/10.5281/zenodo.25259968", "doi:10.5281/zenodo.25259968")),
    h("p", {}, link("https://github.com/aleetreny/pharos-atlas#cómo-citar", "Source code and citations on GitHub")),
    h("h3", {}, "Sources"),
    h("p", {}, "PharosGlobal 0.5.6 and its supplements, joined by station. Rhythms, sectors and towers: List of Lights, publications 110–116, National Geospatial-Intelligence Agency, 2022, and Light List, U.S. Coast Guard, 2026, both works of the U.S. Government. Names, positions and some rhythms: Wikidata, CC0. National lists and registers, among them the Commissioners of Irish Lights, Väylävirasto, Kystverket, the Canadian Coast Guard and SHOM, are credited on each sheet that uses them, under their own terms."),
    h("p", {}, "First lightings, protection and other records: the sources linked on each sheet. Wikimedia Commons photographs and traced outlines carry their individual credits."),
    h("p", {}, "Additional photographs © OLL · Alexander Trabas. ", link(OLL + "/site/imprint", "Online List of Lights"), " serves them directly when you open the entry. Matches use the light number and position or, where indicated, a review of the name and position. A photograph may show an earlier appearance."),
    h("p", {}, "Days of fog: ", link("https://www.ncei.noaa.gov/data/global-summary-of-the-day/archive/", "Global Surface Summary of the Day"), ", NOAA National Centers for Environmental Information, 2015–2024. Some data from outside the United States may not be used commercially (WMO Resolution 40). Waves: ", link("https://registry.opendata.aws/noaa-gfs-bdp-pds/", "NOAA GFS-Wave"), " analyses, 2022–2025. The water’s edge: ", link("https://livingatlas.arcgis.com/landcover/", "10 m annual land cover"), " by Esri, Impact Observatory and Microsoft, CC BY 4.0, made from modified Copernicus Sentinel-2 data, 2017–2025. Lens orders: ", link("https://uslhs.org/node/1427", "U.S. Lighthouse Society"), "."),
    h("p", {}, "Lit water: computed over Copernicus DEM GLO-30, © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA, all rights reserved."),
    h("p", {}, "Coast and great lakes: ", link("https://www.soest.hawaii.edu/pwessel/gshhg/", "GSHHG 2.3.7"), " by Wessel and Smith, LGPL 3, simplified for this chart. Type by Igino Marini (IM Fell English), Alexey Kryukov (Old Standard) and Cadson Demak (Chonburi), all under the SIL Open Font License."),
    h("p", {}, "Every source, its licence and the limits of each layer are listed in ", h("a", { href: "data/credits.txt", target: "_blank", rel: "noopener" }, "the credits"), ". The lettering and layout take their cue from J. & A. Walker’s chart of the lighthouses of the British Isles, ", link("https://raremaps.com/gallery/detail/69221/chart-shewing-the-position-of-all-the-lighthouses-c-in-the-british-isles-and-describing-their-respective-appearances", "seen at Barry Lawrence Ruderman"), ". Nothing of that print is reproduced here."))] };
}
