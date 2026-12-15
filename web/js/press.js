import { decodeCoast } from "./geo.js";

// The first chart and the station index load in parallel. Retain the bytes
// only until decoding succeeds, even on long journeys through many tiles.
export class Press {
  constructor() {
    this.pending = new Map();
    this.sequence = 0;
    if (typeof Worker === "undefined") return;
    try {
      this.worker = new Worker(new URL("./engraver.js", import.meta.url), { type: "module" });
      this.worker.onerror = e => { e.preventDefault(); this.stop(); };
      this.worker.onmessageerror = () => this.stop();
      this.worker.onmessage = ({ data: { id, cells, error } }) => {
        const request = this.pending.get(id);
        if (!request) return;
        this.pending.delete(id);
        if (error) request.reject(new Error(error));
        else request.resolve(cells);
      };
    } catch { this.stop(); }
  }

  stop() {
    this.worker?.terminate();
    this.worker = null;
    for (const { bytes, resolve, reject } of this.pending.values()) {
      try { resolve(decodeCoast(bytes)); } catch (e) { reject(e); }
    }
    this.pending.clear();
  }

  async load(url, { initial = false } = {}) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(url);
    const bytes = await response.arrayBuffer();
    // The small world outline can be ready before the worker's modules
    // have arrived. Never put that second network round trip on startup.
    if (initial || !this.worker) return decodeCoast(bytes);
    const id = ++this.sequence;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { bytes, resolve, reject });
      try { this.worker.postMessage({ id, bytes }); }
      catch { this.stop(); }
    });
  }
}
