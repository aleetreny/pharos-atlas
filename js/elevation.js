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

// The shape of the body and the presence of a band come from the list.
// The cap and gallery are illustrative, with no inference of optical colour.
function drawing(d, half, height) {
  const g = el("g", {}), shape = d.mark?.shape;
  const post = /^(?:\w+ )?(column|pillar|post|mast)\b/i.test(d.list?.structure ?? "");
  const house = shape === "house", open = shape === "skeletal", angular = shape === "square or rectangular" || shape === "polygonal" || house;
  const gallery = Math.min(half * 0.88, height * 0.16), neck = gallery * 0.5;
  const top = gallery * 1.9, lo = height - 2, bottom = half * (post ? 0.24 : 0.89);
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
    g.append(line(body, 1.1, paper));
    // Short parallel strokes turn the shaded face.
    let strokes = "", shadow = "";
    for (let j = 1; j < lo - top; j += 1.65) {
      const w = width(j / (lo - top)), s = angular ? w * 0.33 : w * (0.1 + 0.16 * Math.sin(j * 0.93));
      strokes += `M${s} ${top + j}l${w - s} -0.8`;
      shadow += `M${w * 0.62} ${top + j + 0.5}h${w * 0.38}`;
    }
    g.append(line(strokes, 0.58), line(shadow, 0.64));
    if (angular) g.append(line(`M${upper * 0.33} ${top}L${bottom * 0.33} ${lo}`));
    if (d.mark?.pattern === "horizontal bands") {
      g.append(line(`M${-width(.35)} ${y(.35)}H${width(.35)}L${width(.52)} ${y(.52)}H${-width(.52)}Z`, 0.5, ink));
    }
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
