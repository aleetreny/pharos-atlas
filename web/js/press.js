import { decodeCoast } from "./geo.js";

// Only one full-resolution print in flight. If the view changes before
// delivery the receiver closes the old bitmap and prints the latest view.
// Keep the compact bytes for the synchronous fallback, never refetch them.
export class Press {
  constructor(chart) {
    this.chart = chart;
    this.sources = new Map();
    this.pending = new Map();
    if (typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined") return;
    try {
      this.worker = new Worker(new URL("./engraver.js", import.meta.url), { type: "module" });
      this.worker.onerror = e => { e.preventDefault(); this.stop(); };
      this.worker.onmessageerror = () => this.stop();
      this.worker.onmessage = e => this.receive(e.data);
    } catch { this.stop(); }
  }

  stop() {
    this.worker?.terminate();
    this.worker = null;
    this.chart.mask?.close();
    this.chart.mask = null;
    this.busy = false;
    for (const [id, { bytes, cells }] of this.sources) {
      const full = decodeCoast(bytes);
      if (cells) {
        for (let i = 0; i < cells.length; i++) Object.assign(cells[i], full[i]);
      } else this.pending.get(id)?.(full);
    }
    this.sources.clear();
    this.pending.clear();
    this.chart.dirty = true;
  }

  async load(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(url);
    const bytes = await response.arrayBuffer();
    if (!this.worker) return decodeCoast(bytes);
    this.sources.set(url, { bytes });
    return new Promise(resolve => {
      this.pending.set(url, resolve);
      this.worker.postMessage({ id: url, bytes });
    });
  }

  forget(id) {
    this.sources.delete(id);
    this.worker?.postMessage({ forget: id });
  }

  print(serial, land) {
    const { view, dpr, W, H, cx, cy, home, cover, small, slip, title, grow, selected, seen } = this.chart;
    const dots = new Float32Array(seen.length * 3);
    for (let i = 0; i < seen.length; i++) {
      const l = seen[i];
      dots[3*i] = l.sx;
      dots[3*i+1] = l.sy;
      dots[3*i+2] = l.a ? l.size : -l.size;
    }
    this.busy = true;
    this.worker.postMessage({
      serial, dots, land, mask: !!selected,
      state: { view, dpr, W, H, cx, cy, home, cover, small, slip, title, grow, in: this.chart.in },
    }, [dots.buffer]);
  }

  receive(msg) {
    if (msg.error) return this.stop();
    if (msg.cells) {
      this.sources.get(msg.id).cells = msg.cells;
      this.pending.get(msg.id)(msg.cells);
      this.pending.delete(msg.id);
      return;
    }
    this.busy = false;
    const c = this.chart;
    if (c.dirty || c.serial !== msg.serial) {
      msg.bitmap.close();
      msg.mask?.close();
    } else c.finishPrint(msg);
  }
}
