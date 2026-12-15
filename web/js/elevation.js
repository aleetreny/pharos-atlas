// A small engraved plate. Distances on the vertical axis are in metres.
// The profile is either a photographic tracing, an explicitly labelled type
// drawing, or a plain graduated measure where the structure is unknown.
const ink = "var(--ink)", paper = "var(--slip)";
const el = (tag, attrs, ...children) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
};
const line = (d, width = 0.8, fill = "none") => el("path", { d, stroke: ink, "stroke-width": width, fill, "stroke-linejoin": "round" });
let serial = 0;
// The figure that stands beside every tower: 1.75 m from the soles to the crown at scale 100.
export const PERSON = "M-4-87L-12-82L-16-54L-12-52L-8-73L-7-63L-11-42L-8-42L-9-5L-13 0H-3L0-38L5-4L4 0H15L10-5L9-42H12L8-62L9-73L14-51L17-53L12-82L4-87Z";

export function profile(d) {
  if (d.outline) return "Outline";
  return d.mark?.shape || /\b(tower|column|pillar|post|mast)\b/i.test(d.list?.structure ?? "") ? "Sketch" : "Height only";
}

// Both sizes share the same shaft coordinates. A plural is not a count.
function shaftTop(half, height) {
  return 1.9 * Math.min(half * .88, height * .16);
}

function isPost(d) {
  return d.mark?.shape === "column or pillar" ||
    /^(?:\w+ )?(column|pillar|post|mast)\b/i.test(d.list?.structure ?? "");
}
// The cap and gallery are illustrative, with no inference of optical colour.
function drawing(d, half, height, large = false) {
  const g = el("g", {}), shape = d.mark?.shape;
  const post = isPost(d);
  const house = shape === "house" || shape === "hut or kiosk", open = shape === "skeletal", angular = shape === "square or rectangular" || shape === "polygonal" || house;
  const gallery = Math.min(half * 0.88, height * 0.16), neck = gallery * 0.5;
  const top = shaftTop(half, height), lo = height - 2, bottom = half * (post ? 0.24 : 0.89);
  const upper = post ? bottom : house ? bottom : open || shape === "pyramidal" ? bottom * 0.32 : angular ? bottom * 0.87 : bottom * 0.66;
  const body = `M${-upper} ${top}H${upper}L${bottom} ${lo}H${-bottom}Z`;
  const width = (t) => upper + (bottom - upper) * t;
  const y = (t) => top + (lo - top) * t;
  if (open) {
    for (let i = 0; i < 5; i++) {
      const a = i / 5, b = a + 0.2;
      g.append(line(`M${-width(a)} ${y(a)}L${width(b)} ${y(b)}H${-width(b)}L${width(a)} ${y(a)}`, 0.9));
    }
    g.append(line(body, 1.6), line(`M0 ${top}V${lo}`, 1.1));
  } else {
    const bands = d.mark?.bands;
    const hue = large && !bands?.held && PAINT[d.mark?.base] || paper;
    g.append(line(body, 1.1, hue));
    const motif = d.mark?.pattern;
    if (bands?.spans) {
      for (const [start, end] of bands.spans) {
        const a = start / 100, b = end / 100;
        const path = line(`M${-width(a)} ${y(a)}H${width(a)}L${width(b)} ${y(b)}H${-width(b)}Z`,
          .5, large ? PAINT[bands.colour] : ink);
        path.setAttribute("class", "shaft-band");
        g.append(path);
      }
    } else if (large && /\bstripe\b/i.test(d.list?.structure ?? "")) {
      if (motif === "vertical stripes")
        g.append(line(`M${-upper * .23} ${top}H${upper * .23}L${bottom * .23} ${lo}H${-bottom * .23}Z`, .5, ink));
      if (motif === "diagonal or spiral")
        g.append(line(`M${-width(.55)} ${y(.55)}L${width(.29)} ${y(.29)}L${width(.42)} ${y(.42)}L${-width(.68)} ${y(.68)}Z`, .5, ink));
    }
    // Short parallel strokes turn the shaded face.
    let strokes = "", shadow = "";
    for (let j = 1; j < lo - top; j += 1.65) {
      const w = width(j / (lo - top)), s = angular ? w * 0.33 : w * (0.1 + 0.16 * Math.sin(j * 0.93));
      strokes += `M${s} ${top + j}l${w - s} -0.8`;
      shadow += `M${w * 0.62} ${top + j + 0.5}h${w * 0.38}`;
    }
    if (large) {
      const id = `wash${++serial}`;
      const wash = el("linearGradient", { id },
        ...[[0, .13], [.28, 0], [.48, 0], [.86, .23], [1, .38]].map(([offset, opacity]) =>
          el("stop", { offset, "stop-color": ink, "stop-opacity": opacity })));
      g.append(el("defs", {}, wash), line(body, .8, `url(#${id})`),
        el("g", { opacity: .32 }, line(strokes, .38), line(shadow, .42)));
      if (!post) g.append(line(`M${-bottom} ${lo - 5}h${bottom * 2}M${-bottom} ${lo - 2}h${bottom * 2}`, .45));
    } else g.append(line(strokes, 0.58), line(shadow, 0.64));
    if (angular) g.append(line(`M${upper * 0.33} ${top}L${bottom * 0.33} ${lo}`));
    if (!post) {
      for (const v of [.19, .43, .67]) {
        g.append(line(`M-3 ${y(v)}v-4q1.2 -2 2.4 0v4Z`, 0.4, ink));
      }
      g.append(line(`M-5 ${lo}v-9q2.8 -3.5 5.6 0v9Z`, 0.6, ink));
    }
  }
  // Finial, roof, panes and the fine railing around the lantern.
  const r = gallery;
  g.append(line(`M0 0V${r * .34}M${-neck - 1} ${r * .77}Q0 ${-r * .21} ${neck + 1} ${r * .77}Z`, .8, ink),
    line(`M${-neck} ${r * .78}H${neck}V${top}H${-neck}Z`, .9, paper),
    line(`M${-neck * .35} ${r * .78}V${top}M${neck * .35} ${r * .78}V${top}M${-r} ${top}v-5H${r}v5`, .7),
    line(`M${-r - 1} ${top}H${r + 1}M${-bottom - 1} ${height - 1}H${bottom + 1}`, 2));
  if (large) {
    const rail = top - Math.min(8, r * .44);
    g.append(line(`M${-neck} ${r * .74}Q0 ${-r * .13} ${neck} ${r * .74}Z`, .6, "#816044"),
      line(`M0 ${r * .28}Q${neck * .5} ${r * .42} ${neck * .57} ${r * .74}
        M${-neck} ${r * 1.12}h${neck * 2}M${-r} ${rail}h${r * 2}M${-r} ${top + 3}h${r * 2}`, .65),
      el("circle", { cx: 0, cy: r * .12, r: 1.45, fill: ink }));
    for (let j = -5; j <= 5; j++) g.append(line(`M${j * r / 5} ${rail}V${top}`, .57));
  }
  return g;
}

function tracing(o, height) {
  const id = `outline${++serial}`, xy = o.xy, xs = xy.filter((v, i) => i % 2 === 0);
  const mid = (Math.max(...xs) + Math.min(...xs)) / 2, half = (Math.max(...xs) - mid) * height / 1000;
  let d = "";
  for (let i = 0; i < xy.length; i += 2)
    d += `${i ? "L" : "M"}${(xy[i] - mid) * height / 1000} ${(1 - xy[i + 1] / 1000) * height}`;
  d += "Z";
  const shade = el("g", { "clip-path": `url(#${id})` });
  let marks = "";
  for (let j = 1; j < height; j += 1.55) {
    const start = half * (0.04 + Math.sin(j * 1.05) * 0.17);
    marks += `M${start} ${j}L${half + 1} ${j - .6}M${half * .43} ${j + .5}H${half + 1}`;
    if (j % 3.1 < 1.55) marks += `M${-half} ${j}H${-half * .56}`;
  }
  shade.append(line(marks, .56));
  return el("g", {}, el("defs", {}, el("clipPath", { id }, el("path", { d }))),
    line(d, 0, paper), shade, line(d, 1.05));
}

export function elevation(d) {
  const m = d.tower?.m ?? d.outline.m, kind = profile(d);
  const foot = 154, k = 145 / Math.max(m, 2.5), height = m * k, p = 1.75 * k;
  const house = d.mark?.shape === "house";
  const half = d.outline ? Math.max(...d.outline.xy.filter((v, i) => !(i % 2))) * height / 1000
    : kind === "Sketch" ? Math.min(house ? 37 : 24, Math.max(12, 290 / m + 6)) : 7;
  const cx = Math.min(77, 132 - half - .39 * p), px = Math.min(141 - p * .17, cx + half + 13 + .18 * p);
  const art = el("svg", { class: "elevation", viewBox: "0 0 148 162", role: "img",
    "aria-label": `${kind}. Tower height ${m} m, compared with a person 1.75 m tall.` });
  const step = [0.25, .5, 1, 2, 5, 10, 20, 50].find((v) => v * k >= 24) ?? 100;
  art.append(line(`M25 ${foot}V${foot - height}H${cx - 4}`, .6),
    line(`M18 ${foot}H146M${cx - half - 4} 156H${cx + half + 6}m4 0h4`, .9));
  for (let j = 0; j <= m + .00001; j += step / 2) {
    const y = foot - j * k, major = Number.isInteger(j / step);
    art.append(line(`M${major ? 20 : 22} ${y}H25`, .7));
    if (major) art.append(el("text", { x: 16.5, y: y + 3.8, "text-anchor": "end" }, String(j)));
  }
  const body = el("g", { transform: `translate(${cx} ${foot - height})` });
  if (d.outline) body.append(tracing(d.outline, height));
  else if (kind === "Sketch") body.append(drawing(d, half, height));
  else {
    body.append(line(`M-7 0H7V${height}H-7Z`, 1));
    let hatch = "";
    for (let y = 0; y <= height - 5; y += 3) hatch += `M-7 ${y + 5}l14 -5`;
    body.append(line(hatch, .66));
  }
  // Both figures use exactly the same projection, including for very short aids.
  art.append(body, el("g", { transform: `translate(${px} ${foot}) scale(${p / 100})`, fill: ink },
    el("circle", { cx: 0, cy: -93, r: 7 }),
    el("path", { d: PERSON })));
  return art;
}

// The printed entry identifies paint on the support. Never use the colour of
// the light. If only a pattern is known, its ink is a symbol, not a paint claim.
const PAINT = { white: "#fffaf0", black: "#49463d", gray: "#b2ada1", red: "#b53c2e",
  yellow: "#e6b947", green: "#508869", orange: "#d97c39", blue: "#52819b", brown: "#906549" };
const TYPES = {
  "round or cylindrical": "Round tower", "square or rectangular": "Rectangular",
  "column or pillar": "Pillar", "hut or kiosk": "Hut or kiosk", polygonal: "Polygonal",
  conical: "Conical", pyramidal: "Pyramidal", skeletal: "Open frame", house: "House", tower: "Tower",
};
const title = value => value ? value[0].toUpperCase() + value.slice(1) : "";
const bandLabel = (colour, count) => count > 1 ? count + " " + colour + " bands" :
  title(colour) + (count ? " band" : " bands");

// A cutaway shows the paint repeat without implying the number of bands.
// A complete strip keeps paint separate from traced silhouettes and open frames.
function paintDetail(mark, body) {
  const { spans } = mark.bands;
  const [ground, stripe] = mark.bands.pair ?? [mark.base, mark.bands.colour];
  const base = PAINT[ground] ? title(ground) : "";
  const name = bandLabel(stripe, spans?.length);
  const art = el("svg", { class: "tower-study paint-detail", viewBox: "0 0 310 156", role: "img",
    "aria-label": [body, base, name, spans ? "Paint layout." : "Paint sample. Band count unrecorded."].filter(Boolean).join(". ") });
  const edge = spans ? "M53 13H111V141H53Z" : "M43 22q17 6 37-1t41 0l7 110q-20-7-46 0t-45 0Z";
  const clip = "cut" + ++serial, wash = "turn" + serial;
  const shade = el("linearGradient", { id: wash },
    ...[[0,.16], [.24,0], [.45,0], [.88,.27], [1,.48]].map(([offset, opacity]) =>
      el("stop", { offset, "stop-color": ink, "stop-opacity": opacity })));
  art.append(el("defs", {}, el("clipPath", { id: clip }, el("path", { d: edge })), shade));
  let cuts = "";
  for (let j = 13; j < 140; j += 2)
    cuts += `M${89 + 3 * Math.sin(j)} ${j}l42 -1.6m-13 .3l14 -.9`;
  const swatch = el("g", { "clip-path": `url(#${clip})` }, line(edge, 0, PAINT[ground] ?? paper));
  const yPos = value => 13 + value * 1.28;
  if (spans) {
    for (const [a, b] of spans) swatch.append(el("rect", {
      class: "shaft-band", x: 53, width: 58, y: yPos(a), height: (b - a) * 1.28,
      fill: PAINT[stripe], stroke: ink, "stroke-width": .5
    }));
  } else swatch.append(line("M32 10H136V49Q84 55 32 49ZM32 100Q84 106 136 100V146H32Z", .65, PAINT[stripe]));
  swatch.append(line(edge, 0, `url(#${wash})`), el("g", { opacity: .35 }, line(cuts, .52)));
  art.append(swatch, line(edge, 1));
  if (!spans) art.append(line("M44 17q17 6 36-1t40 0M38 136q19 7 44 0t45 0", .55));
  const guide = (y, end, words) => {
    art.append(line(`M100 ${y}L168 ${end}`, .75),
      el("circle", { cx: 100, cy: y, r: 1.8, fill: ink, stroke: paper, "stroke-width": .55 }));
    words.forEach((word, j) => art.append(el("text", { x: 175, y: end + 5 + (j - (words.length - 1) / 2) * 19 }, word)));
  };
  const [groundY, bandY] = spans ? leaders(spans).map(yPos) : [76, 115];
  if (base || body) guide(groundY, groundY < bandY ? 51 : 111, [base, body].filter(Boolean));
  guide(bandY, groundY < bandY ? 111 : 51, [name]);
  return art;
}

// Place both leaders inside the corresponding paint, even if a band meets
// the gallery. Select a ground and a band whose centres are well apart.
function leaders(spans) {
  const edges = [0, ...spans.flat(), 100];
  let score = Infinity, pair;
  for (let i = 0; i < edges.length; i += 2) {
    const [a, b] = [edges[i], edges[i + 1]];
    if (b <= a) continue;
    const ground = (a + b) / 2;
    for (const [start, end] of spans) {
      const band = (start + end) / 2;
      const cost = Math.abs(ground - 23) + Math.abs(band - 59) + (ground > band ? 45 : 0);
      if (cost < score) { score = cost; pair = [ground, band]; }
    }
  }
  return pair;
}

export function towerStudy(d) {
  const kind = profile(d), mark = d.mark ?? {}, bands = mark.bands;
  const m = d.tower?.m ?? d.outline?.m;
  const xs = d.outline?.xy.filter((_, i) => i % 2 === 0);
  const full = xs ? Math.min(191, 84000 / (Math.max(...xs) - Math.min(...xs))) : 191;
  const unit = m ? full / Math.max(m, 2.5) : null;
  const h = m ? unit * m : 191, base = 207;
  const person = unit * 1.75;
  const half = xs ? (Math.max(...xs) - Math.min(...xs)) * h / 2000
    : kind === "Height only" ? 9 : mark.shape === "house" ? 40 : m ? Math.min(32, 500 / m + 17) : 28;
  const width = Math.min(half, 43);
  // On short lights the person would stand across the paint labels. Give
  // the figure its own space on the right, preserving the vertical scale.
  const short = m && m < 4.5;
  const x = 102, friend = short ? 272 : x + width + 11 + person * .18;
  const paint = !bands?.held && PAINT[mark.base] ? title(mark.base) : "";
  const body = TYPES[mark.shape] || (/\btower\b/i.test(d.list?.structure ?? "") ? "Tower" :
    kind === "Outline" ? "Outline" : kind === "Sketch" ? "Structure" : "");
  if (bands && !bands.held && (!bands.spans || kind !== "Sketch" || mark.shape === "skeletal"))
    return paintDetail(mark, body);
  const count = bands?.spans?.length;
  const pattern = count ? bandLabel(bands.colour, count)
    : ({ "upper/lower": "Divided", "vertical stripes": "Striped", "diagonal or spiral": "Diagonal",
      "checkerboard": "Chequered", "diamonds": "Diamonds", "other pattern": "Patterned" })[mark.pattern];
  const captions = [paint, body, pattern, m && "Person 1.75 m"].filter(Boolean);
  const art = el("svg", { class: "tower-study", viewBox: "0 0 310 225", role: "img",
    "aria-label": [kind, m ? Number(m.toFixed(1)) + " m" : "Not to scale", ...captions].join(". ") });
  const label = (x, y, words, attr = {}) => el("text", { x, y, ...attr }, words);
  const figure = el("g", { transform: `translate(${x} ${base - h})` });
  if (kind === "Outline") {
    // Preserve the original aspect ratio, including unusually wide traces.
    figure.append(tracing(d.outline, h));
  } else if (kind === "Sketch") figure.append(drawing(d, width, h, true));
  else {
    let ticks = "";
    for (let i = 1; i * 6 < h; i++) ticks += `M-9 ${i * 6}h${i % 5 === 0 ? 17 : 8}`;
    figure.append(line(`M-9 0H9V${h}H-9Z`, 1, paper), line(ticks));
  }
  art.append(line("M12 207H176M45 210H118M92 213H151M59 216H96" + (short ? "M176 207H304M249 210H288" : "")), figure);
  if (m) {
    const top = base - h, centre = base - h / 2;
    art.append(line(`M16 ${top}H${x - 2}M29 ${top}V${centre - 14}M29 ${centre + 14}V207
      M25 ${top + 7}l4 -7 4 7M25 200l4 7 4 -7`),
      label(29, centre + 5, Number(m.toFixed(1)) + " m", { class: "engraved", "text-anchor": "middle" }),
      el("g", { transform: `translate(${friend} ${base}) scale(${person / 100})`, fill: ink },
        el("circle", { cx: 0, cy: -93, r: 7 }), el("path", { d: PERSON })));
  }
  function guide(x0, y, end, lines) {
    art.append(line(`M${x0} ${y}L180 ${end}`, .7), el("circle", { cx: x0, cy: y, r: 1.6, fill: ink }));
    lines.forEach((word, j) => art.append(label(187, end + 5 + (j - (lines.length - 1) / 2) * 19, word)));
  }
  let groundY = base - h * .66, bandY = base - h * .45;
  if (count) {
    const top = shaftTop(width, h);
    const pos = t => base - h + top + t * (h - top - 2) / 100;
    [groundY, bandY] = leaders(bands.spans).map(pos);
  }
  const reversed = groundY > bandY;
  const high = short ? 26 : pattern ? 71 : 97, low = short ? 65 : 123;
  const origin = x + width * (isPost(d) ? .12 : .36);
  if (paint || body) guide(origin, groundY, reversed ? low : high, [paint, body].filter(Boolean));
  if (pattern) guide(origin, bandY, reversed ? high : low, [pattern]);
  if (short) art.append(line(`M235 178L${friend - person * .15} ${base - person * .52}`, .7), label(185, 182, "1.75 m"));
  else if (m) guide(friend + person * .11, base - person * .52, 180, ["1.75 m"]);
  if (!(paint || body || pattern)) art.append(label(179, short ? 52 : 104, "Height only"));
  return art;
}
