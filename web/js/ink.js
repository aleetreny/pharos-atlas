// Paper and pen: everything that makes the sheet look printed, nothing that knows
// about lighthouses.
export const INK = "#37322a";
export const SOFT = "#5d5443";
export const PAPER = "#ebdcb7";
export const WATER = { W: "#f7c325", R: "#c9363c", G: "#3d8f6c", Y: "#f7c325", B: "#3b6f9c", O: "#e8862a" };
export const ROMAN = '"Old Standard", "Times New Roman", serif';
export const FAT = '"Chonburi", "Old Standard", serif';

const canvas = (w, h) => typeof document === "undefined"
  ? new OffscreenCanvas(w, h)
  : Object.assign(document.createElement("canvas"), { width: w, height: h });

function noise(seed, n = 64) {
  const g = new Float32Array(n * n);
  let s = seed;
  for (let i = 0; i < g.length; i++) g[i] = (s = (s * 16807) % 2147483647) / 2147483647;
  const f = (t) => t * t * (3 - 2 * t);
  return (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), u = f(x - xi), v = f(y - yi);
    const at = (i, j) => g[(((j % n) + n) % n) * n + (((i % n) + n) % n)];
    return (at(xi, yi) * (1 - u) + at(xi + 1, yi) * u) * (1 - v) + (at(xi, yi + 1) * (1 - u) + at(xi + 1, yi + 1) * u) * v;
  };
}

// The tooth of the sheet, as a tile that moves with the hand.
export function grain(dpr) {
  const n = 420 * dpr, c = canvas(n, n), x = c.getContext("2d"), im = x.createImageData(n, n), d = im.data;
  const a = noise(11), cells = [64, 32, 16];
  const tile = (px, py, size) => a((px / n) * size, (py / n) * size);
  for (let j = 0; j < n; j++)
    for (let i = 0; i < n; i++) {
      const v = (tile(i, j, cells[0] * 3) - 0.5) * 7 + (tile(i, j, cells[1] * 2) - 0.5) * 5 + (Math.random() - 0.5) * 7;
      const p = (j * n + i) * 4;
      d[p] = 235 + v;
      d[p + 1] = 220 + v;
      d[p + 2] = 183 + v * 1.15;
      d[p + 3] = 255;
    }
  x.putImageData(im, 0, 0);
  x.scale(dpr, dpr);
  x.lineWidth = 0.5;
  for (let i = 0; i < 46; i++) {
    const px = 20 + Math.random() * 380, py = 20 + Math.random() * 380, t = Math.random() * 6.3, l = 5 + Math.random() * 12;
    x.strokeStyle = Math.random() < 0.5 ? "rgba(120,92,48,.10)" : "rgba(255,248,224,.20)";
    x.beginPath();
    x.moveTo(px, py);
    x.quadraticCurveTo(px + Math.cos(t) * l, py + Math.sin(t) * l, px + Math.cos(t + 0.7) * l * 1.7, py + Math.sin(t + 0.7) * l * 1.7);
    x.stroke();
  }
  return c;
}

// The slow unevenness of an old sheet. It belongs to the sheet, so it is drawn in chart space.
// It repeats exactly once round the world, so no seam shows where the sheet meets itself.
export function toning(w, h) {
  const c = canvas(w, h), x = c.getContext("2d"), im = x.createImageData(w, h), d = im.data;
  const cells = 16, a = noise(5, cells), s = cells / w;
  for (let j = 0; j < h; j++)
    for (let i = 0; i < w; i++) {
      const n = 0.6 * a(i * s, j * s) + 0.28 * a(i * s * 2 + 9, j * s * 2) + 0.12 * a(i * s * 5, j * s * 5 + 4);
      const p = (j * w + i) * 4;
      d[p] = 152;
      d[p + 1] = 104;
      d[p + 2] = 48;
      d[p + 3] = 255 * Math.max(0, n - 0.36) * 0.26;
    }
  x.putImageData(im, 0, 0);
  return c;
}

// A dab of watercolour as a colourist leaves it: uneven, darker where it dried last.
export function dab(colour, dpr) {
  const n = 72 * dpr, c = canvas(n, n), x = c.getContext("2d");
  x.scale(dpr, dpr);
  x.translate(36, 36);
  x.fillStyle = x.strokeStyle = colour;
  const blob = (r, wob) => {
    x.beginPath();
    for (let i = 0; i <= 40; i++) {
      const t = (i / 40) * Math.PI * 2, q = r * (1 + wob * Math.sin(t * 2 + 1) + wob * 0.7 * Math.sin(t * 3 + 2.4) + wob * 0.4 * Math.sin(t * 5));
      x[i ? "lineTo" : "moveTo"](Math.cos(t) * q, Math.sin(t) * q);
    }
    x.closePath();
  };
  x.globalAlpha = 0.5;
  blob(24, 0.07);
  x.fill();
  x.globalAlpha = 0.28;
  blob(19, 0.12);
  x.fill();
  x.globalAlpha = 0.45;
  x.lineWidth = 1.6;
  blob(23.6, 0.07);
  x.stroke();
  return c;
}

const widths = new Map();
export function wide(ctx, text) {
  const key = ctx.font + text;
  let w = widths.get(key);
  if (w === undefined) {
    if (widths.size > 6000) widths.clear();
    widths.set(key, (w = ctx.measureText(text).width));
  }
  return w;
}

// Letter-spaced text, straight or bent, centred on (x, y). Returns the glyph centres.
export function letters(ctx, text, x, y, { space = 0, tilt = 0, bend = 0, draw = true, frame = null, avoid = null, pad = 0 } = {}) {
  const chars = [...text], w = chars.map((c) => wide(ctx, c));
  const total = w.reduce((a, b) => a + b, 0) + space * (chars.length - 1);
  const spots = [];
  let s = -total / 2, px = 0, py = 0, last = s;
  for (let i = 0; i < chars.length; i++) {
    const mid = s + w[i] / 2, angle = tilt + bend * ((2 * mid) / total);
    const half = tilt + bend * ((mid + last) / total);
    px += Math.cos(half) * (mid - last);
    py += Math.sin(half) * (mid - last);
    last = mid;
    spots.push([px, py, angle, chars[i], w[i]]);
    s += w[i] + space;
  }
  // centre the curve on its own middle
  const mx = (spots[0][0] + spots.at(-1)[0]) / 2, my = (spots[0][1] + spots.at(-1)[1]) / 2;
  // Check the entire curved label before drawing the first character.
  if (frame && spots.some(([gx, gy]) =>
    gx + x - mx < frame.x0 + pad || gx + x - mx > frame.x1 - pad ||
    gy + y - my < frame.y0 + pad || gy + y - my > frame.y1 - pad
  )) return [];
  if (avoid && spots.some(([gx, gy]) =>
    gx + x - mx > avoid[0] - pad && gx + x - mx < avoid[2] + pad &&
    gy + y - my > avoid[1] - pad && gy + y - my < avoid[3] + pad
  )) return [];
  ctx.textAlign = "center";
  for (const g of spots) {
    g[0] += x - mx;
    g[1] += y - my;
    if (!draw) continue;
    if (g[2]) {
      ctx.save();
      ctx.translate(g[0], g[1]);
      ctx.rotate(g[2]);
      ctx.fillText(g[3], 0, 0);
      ctx.restore();
    } else ctx.fillText(g[3], g[0], g[1]);
  }
  return spots;
}

// The fleur-de-lis of the north point. Unit height, foot at the origin.
export function fleur(ctx, x, y, size) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(size, size);
  ctx.beginPath();
  ctx.moveTo(0, -1);
  ctx.bezierCurveTo(0.03, -0.86, 0.13, -0.74, 0.13, -0.6);
  ctx.bezierCurveTo(0.13, -0.48, 0.06, -0.42, 0.045, -0.33);
  ctx.lineTo(-0.045, -0.33);
  ctx.bezierCurveTo(-0.06, -0.42, -0.13, -0.48, -0.13, -0.6);
  ctx.bezierCurveTo(-0.13, -0.74, -0.03, -0.86, 0, -1);
  for (const s of [1, -1]) {
    ctx.moveTo(s * 0.06, -0.33);
    ctx.bezierCurveTo(s * 0.08, -0.5, s * 0.2, -0.62, s * 0.29, -0.53);
    ctx.bezierCurveTo(s * 0.36, -0.46, s * 0.31, -0.36, s * 0.22, -0.39);
    ctx.bezierCurveTo(s * 0.28, -0.42, s * 0.28, -0.5, s * 0.22, -0.49);
    ctx.bezierCurveTo(s * 0.14, -0.47, s * 0.12, -0.38, s * 0.1, -0.33);
    ctx.closePath();
    ctx.moveTo(s * 0.04, -0.25);
    ctx.bezierCurveTo(s * 0.07, -0.16, s * 0.15, -0.16, s * 0.15, -0.23);
    ctx.bezierCurveTo(s * 0.21, -0.12, s * 0.08, -0.07, s * 0.03, -0.14);
    ctx.lineTo(0, 0.02);
    ctx.lineTo(0, -0.25);
    ctx.closePath();
  }
  ctx.rect(-0.15, -0.315, 0.3, 0.045);
  ctx.fill();
  ctx.restore();
}
