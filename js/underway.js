// While the camera moves, trace only the visible lengths of shore. Sending a
// whole 10° Path2D to the browser (sometimes 200,000 vertices at street scale)
// for each brush stroke makes a short drag more expensive than a still chart.
// The ink is a reusable one-pixel-per-CSS-pixel plate. The original vector
// strokes, paper and type at device resolution return as soon as the hand rests.
const INK = 0x2a3237; // #37322a in a little-endian RGBA buffer

// Bounding boxes over short, contiguous runs let us skip whole fjords.
export function runs(points) {
  const data = new Float64Array(points), blocks = [];
  for (let i = 0; i < data.length;) {
    const start = i;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (; i < data.length && i <= start + 96 && !Number.isNaN(data[i]); i += 2) {
      x0 = Math.min(x0, data[i]); x1 = Math.max(x1, data[i]);
      y0 = Math.min(y0, data[i+1]); y1 = Math.max(y1, data[i+1]);
    }
    if (i > start + 2) blocks.push(x0, y0, x1, y1, start, i);
    if (i >= data.length) break;
    // Consecutive blocks share the endpoint. NaN separates distinct paths.
    i += Number.isNaN(data[i]) ? 2 : -2;
  }
  return { data, blocks: new Float64Array(blocks) };
}

function ink(p, i, a) {
  if (a > (p[i] >>> 24)) p[i] = (a << 24) | INK;
}

// Sample the dominant axis at pixel centres. A second, lighter impression
// southeast of the first approximates the double impression of the burin.
function line(p, w, h, x, y, u, v) {
  const vertical = Math.abs(u - x) < Math.abs(v - y);
  if (vertical) { const a = x, b = u; x = y; y = a; u = v; v = b; }
  if (u < x) { const a = x, b = y; x = u; y = v; u = a; v = b; }
  const m = (v - y) / (u - x || 1), stride = vertical ? 1 : w;
  const stop = Math.min(vertical ? h : w, Math.round(u));
  const limit = (vertical ? w : h) - 1;
  for (let i = Math.max(0, Math.round(x)); i < stop; i++) {
    const j = y + (i + .5 - x) * m - .36;
    if (j < 0 || j >= limit) continue;
    const a = j | 0, off = vertical ? i * w + a : a * w + i;
    const f = j - a;
    ink(p, off, 235 - 205 * f);
    ink(p, off + stride, 50 + 197 * f);
  }
}

export class MovingInk {
  constructor(w, h) {
    this.pad = Math.min(180, Math.round(Math.min(w, h) * .24));
    w += 2 * this.pad;
    h += 2 * this.pad;
    this.canvas = document.createElement("canvas");
    this.canvas.width = w;
    this.canvas.height = h;
    this.context = this.canvas.getContext("2d");
    this.image = this.context.createImageData(w, h);
    this.ink = new Uint32Array(this.image.data.buffer);
  }

  trace(chart, target) {
    const { x, y, k } = chart.view, pad = this.pad;
    const a = this.anchor, ratio = a ? k / a.k : 0;
    // Reuse the print beyond all four edges. Never interpolate stale
    // geography across a turn of the antimeridian.
    let dx = 0, dy = 0, scale = 1;
    if (a) {
      const delta = a.x - x;
      dx = chart.cx + (delta - Math.round(delta / 360) * 360) * k - (chart.cx + pad) * ratio;
      dy = chart.cy + (a.y - y) * k - (chart.cy + pad) * ratio;
      scale = ratio;
    }
    if (scale < .84 || scale > 1.26 || dx > 0 || dy > 0 ||
        dx + this.canvas.width * scale < chart.W || dy + this.canvas.height * scale < chart.H ||
        !a || a.version !== chart.version) {
      this.render(chart);
      this.anchor = { x, y, k, version: chart.version };
      dx = dy = -pad;
      scale = 1;
    }
    target.save();
    if (chart.titled >= .5) {
      const [x0, y0, x1, y1] = chart.titleBox(), p = new Path2D();
      p.rect(0, 0, chart.W, chart.H);
      p.rect(x0 - 8, y0 - 8, x1 - x0 + 16, y1 - y0 + 16);
      target.clip(p, "evenodd");
    }
    target.drawImage(this.canvas, dx, dy, this.canvas.width * scale, this.canvas.height * scale);
    target.restore();
  }

  render(chart) {
    const { width: w, height: h } = this.canvas, p = this.ink;
    const { x, y, k } = chart.view;
    const top = this.pad + chart.cy - y * k;
    p.fill(0);
    for (const [cell, n] of chart.land(this.pad)) {
      const left = this.pad + chart.cx + (360 * n - x) * k;
      const { data: d, blocks: b } = cell.runs;
      for (let j = 0; j < b.length; j += 6) {
        if (b[j] * k + left >= w || b[j+1] * k + top >= h ||
            b[j+2] * k + left < 0 || b[j+3] * k + top < 0) continue;
        let i = b[j+4], end = b[j+5];
        let a = left + d[i] * k, e = top + d[i+1] * k;
        for (i += 2; i < end; i += 2) {
          const u = left + d[i] * k, v = top + d[i+1] * k;
          if (i + 2 < end && Math.abs(u - a) + Math.abs(v - e) < .85) continue;
          line(p, w, h, a, e, u, v);
          a = u; e = v;
        }
      }
    }
    // Include marks just beyond the edge and their adjacent world copy.
    const period = 360 * k, xy = chart.xy;
    for (let i = 0; i < xy.length; i += 2) {
      const b = top + xy[i+1] * k;
      if (b < -4 || b > h + 4) continue;
      const d = xy[i] - x;
      const a = this.pad + chart.cx + (d - Math.round(d / 360) * 360) * k;
      const l = chart.lights[i >> 1], s = l.size * chart.grow;
      const r = l.a ? 2.1 * s + .35 : (1.5 * s + .4) * .86;
      if (a >= -4 && a <= w + 4) stamp(p, w, h, a, b, r, !!l.a);
      if (a + period < w + 4) stamp(p, w, h, a + period, b, r, !!l.a);
      if (a - period > -4) stamp(p, w, h, a - period, b, r, !!l.a);
    }
    this.context.putImageData(this.image, 0, 0);
  }
}

function stamp(p, w, h, a, b, r, known) {
  const endX = Math.min(w, a + r + .5), endY = Math.min(h, b + r + .5);
  for (let j = Math.max(0, Math.floor(b - r - .5)); j < endY; j++) {
    const dy = j + .5 - b;
    for (let i = Math.max(0, Math.floor(a - r - .5)); i < endX; i++) {
      const dx = i + .5 - a;
      const edge = r - Math.sqrt(dx * dx + dy * dy);
      const alpha = known ? Math.min(1, .5 + edge) : .8 - Math.abs(edge);
      if (alpha > 0) ink(p, j * w + i, alpha * 255);
    }
  }
}
