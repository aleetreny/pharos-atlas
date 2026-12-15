import { runs } from "./underway.js";
// Mercator in degrees, y pointing south. A compass bearing is a straight line here,
// which is what lets the rhumb lines of the chart be true ones.
const RAD = Math.PI / 180;
export const my = (lat) => -Math.log(Math.tan(Math.PI / 4 + (lat * RAD) / 2)) / RAD;
export const lat = (y) => (2 * Math.atan(Math.exp(-y * RAD)) - Math.PI / 2) / RAD;
export const stretch = (la) => 1 / Math.cos(la * RAD);
// The sheet goes round: a longitude, or a difference of longitudes, brought into [-180, 180).
export const wrap = (lon) => ((((lon + 180) % 360) + 360) % 360) - 180;
// The copy of a longitude that lies nearest another one.
export const near = (lon, ref) => ref + wrap(lon - ref);

// Distance in degrees of a great circle, enough to sort neighbours.
export function apart(a, b) {
  const p = a.y * RAD, q = b.y * RAD, d = wrap(b.x - a.x) * RAD;
  return Math.acos(Math.min(1, Math.sin(p) * Math.sin(q) + Math.cos(p) * Math.cos(q) * Math.cos(d))) / RAD;
}

function reader(buffer) {
  const b = new Uint8Array(buffer);
  let p = 0;
  return () => {
    let v = 0, shift = 1, c;
    do {
      c = b[p++];
      v += (c & 127) * shift;
      shift *= 128;
    } while (c > 127);
    return v % 2 ? -(v + 1) / 2 : v / 2;
  };
}

// Each file holds cells of land: closed rings to fill and open lines to draw.
export function decodeCoast(bytes) {
  const next = reader(bytes);
  const scale = next(), count = next(), cells = [];
  const path = (close, trace) => {
    const p = new Path2D();
    let points = 0;
    for (let n = next(); n > 0; n--) {
      const many = next();
      let x = 0, y = 0;
      for (let i = 0; i < many; i++) {
        x += next();
        y += next();
        const u = x / scale, v = my(y / scale);
        p[i ? "lineTo" : "moveTo"](u, v);
        if (trace) trace.push(u, v);
      }
      if (trace) trace.push(NaN, NaN);
      points += many;
      if (close) p.closePath();
    }
    return [p, points];
  };
  for (let i = 0; i < count; i++) {
    const [w, s, e, n] = [next(), next(), next(), next()].map((v) => v / 1000);
    const trace = [], [fill, a] = path(true), [line, b] = path(false, trace);
    // the square of ten degrees the cell belongs to, named as the tiles are
    const key = `${Math.floor((w + 180) / 10 + 1e-6)}-${Math.floor((s + 90) / 10 + 1e-6)}`;
    cells.push({ w, s, e, n, key, x0: w, x1: e, y0: my(Math.min(n, 89.9)), y1: my(Math.max(s, -89.9)), fill, line, runs: runs(trace), points: a + b });
  }
  return cells;
}

// The water a lamp lights, keyed by visibility in nautical miles.
export function reachPaths(entry) {
  const out = {};
  for (const [nm, colours] of Object.entries(entry)) {
    out[nm] = colours.map(([colour, rings]) => {
      const path = new Path2D();
      let west = 999, east = -999, north = 999, south = -999;
      for (const ring of rings) {
        let x = 0, y = 0;
        for (let i = 0; i < ring.length; i += 2) {
          x += ring[i];
          y += ring[i + 1];
          const px = x / 5000, py = my(y / 5000);
          path[i ? "lineTo" : "moveTo"](px, py);
          west = Math.min(west, px); east = Math.max(east, px);
          north = Math.min(north, py); south = Math.max(south, py);
        }
        path.closePath();
      }
      return { colour, path, box: [west, north, east, south] };
    });
  }
  return out;
}

export function dms(value, positive, negative) {
  const tenths = Math.round(Math.abs(value) * 600);
  const d = Math.floor(tenths / 600), mm = Math.floor(tenths / 10) % 60, tt = tenths % 10;
  return `${d}° ${String(mm).padStart(2, "0")}′.${tt} ${value < 0 ? negative : positive}.`;
}
