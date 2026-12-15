// One cached engraving at every speed. Ink and its sea stencil share a
// projection and travel together, even as a gesture crosses the date line.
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
function line(p, w, h, x, y, u, v, radius) {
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
    if (radius > .56) {
      // The darker cut, plus the lighter impression to the southeast.
      const r = radius + .5;
      if (a > 0) ink(p, off - stride, 240 * (r - 1 - f));
      ink(p, off, 240 * Math.min(1, r - f));
      ink(p, off + stride, 245 * Math.min(1, r - 1 + f + .37));
      if (a + 1 < limit) ink(p, off + 2 * stride, 132 * (r - 2 + f + .68));
      continue;
    }
    ink(p, off, 235 - 205 * f);
    ink(p, off + stride, 50 + 197 * f);
  }
}

// At each scanline toggle parity where a closed ring crosses a pixel
// centre. Clip edges left of the viewport to zero so enclosing polygons
// still fill the visible area. Horizontal edges and shared endpoints count
// once at most, including the shared borders between neighbouring cells.
function edges(p, w, h, left, top, k, { data, blocks }) {
  const stride = w >>> 5;
  for (let j = 0; j < blocks.length; j += 6) {
    if (blocks[j]*k + left >= w || blocks[j+1]*k + top >= h || blocks[j+3]*k + top < 0) continue;
    let i = blocks[j+4], end = blocks[j+5];
    let x = left + data[i]*k, y = top + data[i+1]*k;
    let start = Math.round(y);
    // A whole run left of the stencil has the same crossing parity at
    // column zero as the segment joining its endpoints.
    if (blocks[j+2]*k + left <= 0) {
      const last = Math.round(top + data[end-1]*k);
      const stop = Math.min(h, Math.max(start, last));
      for (let row = Math.max(0, Math.min(start, last)); row < stop; row++) p[row * stride] ^= 1;
      continue;
    }
    for (i += 2; i < end; i += 2) {
      const u = left + data[i]*k, v = top + data[i+1]*k;
      const last = Math.round(v);
      if (start !== last) {
        const a = Math.max(0, Math.min(start, last)), b = Math.min(h, Math.max(start, last));
        const slope = (u - x) / (v - y);
        for (let row = a; row < b; row++) {
          const col = Math.max(0, Math.round(x + (row + .5 - y) * slope));
          if (col < w) p[row * stride + (col >>> 5)] ^= 1 << (col & 31);
        }
      }
      x = u; y = v; start = last;
    }
  }
}

function surface(w, h) {
  const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
  const context = canvas.getContext("2d");
  const image = context.createImageData(w, h);
  return { canvas, context, image, pixels: new Uint32Array(image.data.buffer) };
}

export class Engraving {
  constructor(w, h, dpr) {
    this.pad = Math.min(156, Math.round(Math.min(w, h) * .2));
    // One bit per pixel, padded so each scanline begins at a word.
    this.w = (w + 2 * this.pad + 31) & ~31;
    this.h = h + 2 * this.pad;
    this.res = Math.min(dpr, Math.max(1, Math.sqrt(3_100_000 / (this.w * this.h))));
    this.print = surface(Math.round(this.w * this.res), Math.round(this.h * this.res));
    this.land = new Uint32Array((this.w >>> 5) * this.h);
  }

  // Keep a border around the current view. Small pans and zooms reuse
  // both surfaces without re-running the scan converter.
  prepare(chart) {
    const { x, y, k } = chart.view, pad = this.pad, a = this.anchor;
    const detail = chart.detail;
    let dx = 0, dy = 0, scale = 1;
    if (a) {
      const delta = a.x - x;
      scale = k / a.k;
      dx = chart.cx + (delta - Math.round(delta / 360) * 360) * k - (chart.cx + pad) * scale;
      dy = chart.cy + (a.y - y) * k - (chart.cy + pad) * scale;
    }
    if (!a || a.version !== chart.version || a.detail !== detail ||
        scale < .84 || scale > 1.24 || dx > 0 || dy > 0 ||
        dx + (chart.W + 2*pad) * scale < chart.W || dy + this.h * scale < chart.H) {
      this.render(chart);
      this.anchor = { x, y, k, version: chart.version, detail };
      dx = dy = -pad;
      scale = 1;
    }
    this.dx = dx; this.dy = dy; this.scale = scale;
  }

  water(x, y) {
    const a = (x - this.dx) / this.scale, b = (y - this.dy) / this.scale;
    return a >= 0 && b >= 0 && a < this.w && b < this.h && !(this.land[(b|0)*(this.w >>> 5) + (a >>> 5)] & (1 << (a & 31)));
  }

  // Walk only the part of a rhumb crossing this sheet. Clip individual
  // strokes to the sea rather than blending a whole extra screen per frame.
  ray(c, x, y, dx, dy, from, far) {
    const a = dx ? (this.dx - x) / dx : -Infinity, b = dx ? a + this.w*this.scale/dx : Infinity;
    const d = dy ? (this.dy - y) / dy : -Infinity, e = dy ? d + this.h*this.scale/dy : Infinity;
    const start = Math.max(from, Math.min(a,b), Math.min(d,e));
    const stop = Math.min(far, Math.max(a,b), Math.max(d,e));
    let wet = false;
    for (let t = start; t < stop; t += 1) {
      const u = x + dx*t, v = y + dy*t;
      const water = !!this.water(u, v);
      if (wet !== water) {
        if (water) c.moveTo(u, v);
        else c.lineTo(u, v);
        wet = water;
      }
    }
    if (wet) c.lineTo(x + dx*stop, y + dy*stop);
  }

  clipSea(c) {
    c.save();
    if (this.changed) {
      this.sea ??= surface(this.w, this.h);
      const pixels = this.sea.pixels;
      for (let i = 0; i < this.land.length; i++) {
        const word = this.land[i], offset = i << 5;
        if (word === 0 || word === 0xffffffff) pixels.fill(word, offset, offset + 32);
        else for (let j = 0; j < 32; j++) pixels[offset + j] = word & (1 << j) ? 0xff000000 : 0;
      }
      this.sea.context.putImageData(this.sea.image, 0, 0);
      this.changed = false;
    }
    c.globalCompositeOperation = "destination-out";
    c.drawImage(this.sea.canvas, this.dx, this.dy, this.w * this.scale, this.h * this.scale);
    c.restore();
  }

  // A port label occupies only a few dozen samples. Read the ink directly
  // inside its box instead of stroking and reading back the whole coast.
  crossing([x0, y0, x1, y1]) {
    const { pixels, canvas } = this.print, s = this.res / this.scale;
    let count = 0;
    for (let y = y0 + 1; y < y1; y += 3) {
      const start = Math.floor((y - this.dy)*s)*canvas.width;
      for (let x = x0 + 1; x < x1; x += 3) {
        const at = start + Math.floor((x - this.dx)*s);
        if ((pixels[at] | pixels[at+1] | pixels[at+canvas.width]) >>> 24 > 64) count += 3;
      }
    }
    return count;
  }

  trace(chart, target) {
    target.save();
    if (chart.titled >= .5) {
      const [x0, y0, x1, y1] = chart.titleBox(), p = new Path2D();
      p.rect(0, 0, chart.W, chart.H);
      p.rect(x0 - 8, y0 - 8, x1 - x0 + 16, y1 - y0 + 16);
      target.clip(p, "evenodd");
    }
    target.drawImage(this.print.canvas, this.dx, this.dy, this.w * this.scale, this.h * this.scale);
    target.restore();
  }

  render(chart) {
    const { width: w, height: h } = this.print.canvas, p = this.print.pixels;
    const mask = this.land, r = this.res;
    mask.fill(0);
    const { x, y, k: zoom } = chart.view, k = r * zoom;
    const top = (this.pad + chart.cy) * r - y*k;
    const radius = r * (.36 + .11 * Math.min(1, zoom / 24) + .14 * Math.min(1, zoom / 600));
    p.fill(0);
    for (const [cell, n] of chart.land(this.pad)) {
      const left = (this.pad + chart.cx) * r + (360 * n - x) * k;
      edges(mask, this.w, this.h, left/r, top/r, zoom, cell.rings);
      const { data: d, blocks: b } = cell.lines;
      for (let j = 0; j < b.length; j += 6) {
        if (b[j] * k + left >= w || b[j+1] * k + top >= h ||
            b[j+2] * k + left < 0 || b[j+3] * k + top < 0) continue;
        let i = b[j+4], end = b[j+5];
        let a = left + d[i] * k, e = top + d[i+1] * k;
        for (i += 2; i < end; i += 2) {
          const u = left + d[i] * k, v = top + d[i+1] * k;
          if (i + 2 < end && Math.abs(u - a) + Math.abs(v - e) < .85) continue;
          line(p, w, h, a, e, u, v, radius);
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
      const a = (this.pad + chart.cx) * r + (d - Math.round(d / 360) * 360) * k;
      const l = chart.lights[i >> 1], s = l.size * chart.grow;
      const radius = r * (l.a ? 2.1 * s + .35 : (1.5 * s + .4) * .86);
      if (a >= -4 && a <= w + 4) stamp(p, w, h, a, b, radius, !!l.a, r);
      if (a + period < w + 4) stamp(p, w, h, a + period, b, radius, !!l.a, r);
      if (a - period > -4) stamp(p, w, h, a - period, b, radius, !!l.a, r);
    }
    // Prefix parity of the crossings, 32 samples at once. The top bit
    // of each word carries into its neighbour but never into another row.
    const stride = this.w >>> 5;
    for (let y = 0; y < this.h; y++) {
      let carry = 0;
      for (let i = y * stride, end = i + stride; i < end; i++) {
        let word = mask[i];
        word ^= word << 1;
        word ^= word << 2;
        word ^= word << 4;
        word ^= word << 8;
        word ^= word << 16;
        word ^= carry;
        mask[i] = word;
        carry = word >> 31;
      }
    }
    this.changed = true;
    this.print.context.putImageData(this.print.image, 0, 0);
  }
}

function stamp(p, w, h, a, b, r, known, scale) {
  const reach = r + .5 + (known ? 0 : .3 * scale);
  const endX = Math.min(w, a + reach), endY = Math.min(h, b + reach);
  for (let j = Math.max(0, Math.floor(b - reach)); j < endY; j++) {
    const dy = j + .5 - b;
    for (let i = Math.max(0, Math.floor(a - reach)); i < endX; i++) {
      const dx = i + .5 - a;
      const edge = r - Math.sqrt(dx * dx + dy * dy);
      const alpha = known ? Math.min(1, .5 + edge) : .5 + .3 * scale - Math.abs(edge);
      if (alpha > 0) ink(p, j * w + i, Math.min(1, alpha) * 255);
    }
  }
}
