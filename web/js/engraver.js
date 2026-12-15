// Off the event loop: decode GSHHG, clip the rhumb lines and modelled water,
// and rasterise the two vector impressions at the final display resolution.
// Text stays in the document so it uses the same loaded fonts as the controls.
import { Chart } from "./chart.js";
import { decodeCoast } from "./geo.js";
import { toning, grain } from "./ink.js";

const sources = new Map();
const plate = Object.create(Chart.prototype);
const canvas = (w = 1, h = 1) => new OffscreenCanvas(w, h);
const context = c => c.getContext("2d", { willReadFrequently: true });

function decode(id, bytes) {
  const full = decodeCoast(bytes);
  sources.set(id, full);
  const transfer = [];
  const cells = full.map(({ fill, line, ...cell }, index) => {
    transfer.push(cell.runs.data.buffer, cell.runs.blocks.buffer);
    return { ...cell, id, index };
  });
  postMessage({ id, cells }, transfer);
}

function paint({ state, serial, dots, land, mask }) {
  const c = plate;
  const w = Math.round(state.W * state.dpr), h = Math.round(state.H * state.dpr);
  if (w !== c.base?.width || h !== c.base?.height || state.dpr !== c.dpr) {
    c.base = canvas(w, h);
    c.b = context(c.base);
    c.seaCanvas = canvas(w, h);
    c.s = context(c.seaCanvas);
    c.shore = context(canvas());
    c.tile = c.b.createPattern(grain(state.dpr), "repeat");
    c.tone ??= toning(640, 640);
  }
  Object.assign(c, state);
  const cells = land.map(([id, index, turn]) => [sources.get(id)[index], turn]);
  c.land = () => cells;
  c.seen = [];
  for (let i = 0; i < dots.length; i += 3) {
    c.seen.push({ sx: dots[i], sy: dots[i+1], a: dots[i+2] > 0, size: Math.abs(dots[i+2]) });
  }
  c.ground(c.b);
  c.shorelines(c.b);
  c.marks(c.b);
  c.b.restore();
  const bitmap = c.base.transferToImageBitmap(), transfer = [bitmap];
  const result = { serial, bitmap, fleurs: c.fleurs };
  if (c.hasTowns()) {
    result.tally = c.tally();
    transfer.push(result.tally.sum.buffer);
  }
  if (mask) {
    c.s.setTransform(1, 0, 0, 1, 0, 0);
    c.s.fillStyle = "#000";
    c.s.fillRect(0, 0, w, h);
    c.cutLand(c.s);
    result.mask = c.seaCanvas.transferToImageBitmap();
    transfer.push(result.mask);
  }
  postMessage(result, transfer);
}

self.onmessage = ({ data }) => {
  try {
    if (data.forget) sources.delete(data.forget);
    else if (data.bytes) decode(data.id, data.bytes);
    else paint(data);
  } catch (error) { postMessage({ error: String(error) }); }
};
