// Two separate voices. The lamps are sonified: one soft note per flash, louder as
// the ear comes closer. The fog signal is a real sound signal, synthesised from its
// printed timings. Neither is a recording.

let ctx, master, dry, wet;
const channels = new Map();
// D, F, G, A, C: any handful of lamps heard together stays consonant.
const SCALE = [146.83, 174.61, 196, 220, 261.63, 293.66, 349.23, 392, 440, 523.25, 587.33, 698.46];

// The higher the lamp stands over the sea, the higher its note.
export function pitch(light) {
  const h = Math.min(110, Math.max(5, light.h ?? 14));
  return SCALE[Math.round((Math.log(h / 5) / Math.log(22)) * (SCALE.length - 1))];
}

function build() {
  ctx = new (window.AudioContext || window.webkitAudioContext)();
  master = ctx.createGain();
  master.gain.value = 0;
  const limit = ctx.createDynamicsCompressor();
  limit.threshold.value = -16;
  limit.ratio.value = 5;
  master.connect(limit).connect(ctx.destination);
  dry = ctx.createGain();
  dry.gain.value = 0.75;
  dry.connect(master);
  const room = ctx.createConvolver(), seconds = 2.8, n = Math.floor(ctx.sampleRate * seconds);
  const air = ctx.createBuffer(2, n, ctx.sampleRate);
  for (let c = 0; c < 2; c++) {
    const d = air.getChannelData(c);
    let low = 0;
    for (let i = 0; i < n; i++) {
      low += 0.35 * ((Math.random() * 2 - 1) * (1 - i / n) ** 3 - low);
      d[i] = low;
    }
  }
  room.buffer = air;
  wet = ctx.createGain();
  wet.gain.value = 0.55;
  wet.connect(room).connect(master);
}

export function wake() {
  if (!ctx) build();
  return ctx.resume();
}

export function fade(on) {
  if (!ctx) return;
  const t = ctx.currentTime;
  master.gain.cancelScheduledValues(t);
  master.gain.setTargetAtTime(on ? 0.82 : 0, t, on ? 0.008 : 0.035);
  if (!on) for (const id of [...channels.keys()]) drop(id);
}

function drop(id) {
  const ch = channels.get(id);
  if (!ch) return;
  channels.delete(id);
  ch.gain.gain.setTargetAtTime(0, ctx.currentTime, 0.045);
  ch.drone?.forEach((o) => o.stop(ctx.currentTime + 1));
  setTimeout(() => ch.gain.disconnect(), 3500);
}

function channel(light, clock) {
  const gain = ctx.createGain(), pan = ctx.createStereoPanner();
  gain.gain.value = 0;
  gain.connect(pan);
  pan.connect(dry);
  pan.connect(wet);
  const ch = { gain, pan, until: performance.now(), hz: pitch(light) };
  if (clock.steady) {
    ch.drone = [1, 1.004].map((r) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = (ch.hz / 2) * r;
      g.gain.value = 0.05;
      o.connect(g).connect(gain);
      o.start();
      return o;
    });
  }
  channels.set(light.i, ch);
  return ch;
}

function note(ch, at, length) {
  const held = Math.max(0.02, length), tail = held < 0.7 ? 1.5 : 0.7;
  for (const [ratio, loud, life] of [[1, 0.26, 1], [2.001, 0.07, 0.6], [3.01, 0.03, 0.3], [0.5, 0.08, 1.1]]) {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = ch.hz * ratio;
    g.gain.setValueAtTime(0.0001, at);
    g.gain.exponentialRampToValueAtTime(loud, at + (held < 0.7 ? 0.008 : 0.09));
    // A long light is held like a bowed note, a flash rings and dies.
    if (held >= 0.7) g.gain.setTargetAtTime(loud * 0.45, at + 0.12, held / 2);
    g.gain.setTargetAtTime(0.0001, at + (held < 0.7 ? 0.03 : held), (tail * life) / 4);
    o.connect(g).connect(ch.gain);
    o.start(at);
    o.stop(at + held + tail * 1.6);
  }
}

// Nobody records the phase. On selection set it to the first light, using
// the same clock for the lamp, the strip, the map wash and subsequent notes.
export function strike(light) {
  if (ctx?.state !== "running") return;
  for (const id of [...channels.keys()]) drop(id);
  const clock = light.clock, t = ctx.currentTime, now = performance.now();
  if (!clock) {
    // A short dry paper tap acknowledges selection without inventing a signal.
    const n = Math.floor(.04 * ctx.sampleRate), buffer = ctx.createBuffer(1, n, ctx.sampleRate);
    const samples = buffer.getChannelData(0);
    let low = 0;
    for (let i = 0; i < n; i++) {
      low += .16 * (Math.random() * 2 - 1 - low);
      samples[i] = .45 * low * (1 - i / n) ** 4;
    }
    const tap = ctx.createBufferSource();
    tap.buffer = buffer;
    tap.connect(dry);
    tap.start();
    return;
  }
  const ch = channel(light, clock);
  ch.gain.gain.setTargetAtTime(.82, t, clock.steady ? .035 : .002);
  if (clock.steady) return;
  const [a, b] = clock.on[0];
  clock.shift = (a + clock.period - now % clock.period) % clock.period;
  note(ch, t, (b - a) / 1000);
  ch.until = now + 1;
}

// heard: [{ light, clock, loud 0..1, side -1..1 }], already limited to the nearest few.
export function listen(heard, now) {
  if (!ctx || ctx.state !== "running") return;
  const keep = new Set(heard.map((h) => h.light.i));
  for (const id of [...channels.keys()]) if (!keep.has(id)) drop(id);
  const t = ctx.currentTime;
  for (const { light, clock, loud, side } of heard) {
    const ch = channels.get(light.i) ?? channel(light, clock);
    ch.gain.gain.setTargetAtTime(loud, t, 0.08);
    ch.pan.pan.setTargetAtTime(side * 0.7, t, 0.08);
    if (clock.steady) continue;
    const ahead = now + 160;
    const from = Math.max(ch.until, now);
    if (from >= ahead) continue;
    for (const [a, b] of clock.on) {
      // first start of this pulse at or after `from`
      const phase = (from + clock.shift + clock.period - a) % clock.period;
      const start = phase === 0 ? from : from + clock.period - phase;
      if (start < ahead) note(ch, t + (start - now) / 1000, (b - a) / 1000);
    }
    ch.until = ahead;
  }
}

let horn;
export function stopFog() {
  if (!horn) return;
  const h = horn;
  horn = null;
  h.out.gain.cancelScheduledValues(ctx.currentTime);
  h.out.gain.setTargetAtTime(0, ctx.currentTime, 0.05);
  setTimeout(() => h.out.disconnect(), 600);
}

// One turn of the signal, blasts only. Returns the blasts in ms so the page can follow it.
export async function fogSignal({ emitter, s }) {
  await wake();
  stopFog();
  const out = ctx.createGain();
  out.gain.value = 0.5;
  out.connect(ctx.destination);
  const echo = ctx.createDelay(1), back = ctx.createGain();
  echo.delayTime.value = 0.38;
  back.gain.value = 0.22;
  out.connect(echo);
  horn = { out };
  echo.connect(back).connect(ctx.destination);
  const low = { diaphone: 92, siren: 190, nautophone: 290 }[emitter] ?? 118;
  let t = ctx.currentTime + 0.1, at = 100;
  const blasts = [];
  for (let i = 0; i < s.length; i += 2) {
    const long = s[i] / 1000, f = ctx.createBiquadFilter(), g = ctx.createGain();
    f.type = "lowpass";
    f.frequency.setValueAtTime(low * 2, t);
    f.frequency.linearRampToValueAtTime(low * 6, t + Math.min(0.35, long / 2));
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(0.5, t + 0.09);
    g.gain.setValueAtTime(0.5, t + long - 0.06);
    g.gain.linearRampToValueAtTime(0, t + long + 0.06);
    for (const r of [1, 1.006, 2.01]) {
      const o = ctx.createOscillator();
      o.type = "sawtooth";
      if (emitter === "siren") {
        o.frequency.setValueAtTime(low * r * 0.5, t);
        o.frequency.linearRampToValueAtTime(low * r, t + Math.min(0.9, long * 0.5));
      } else o.frequency.setValueAtTime(low * r, t);
      if (emitter === "diaphone") o.frequency.setTargetAtTime(low * r * 0.6, t + long - 0.35, 0.08);
      o.connect(f);
      o.start(t);
      o.stop(t + long + 0.1);
    }
    f.connect(g).connect(out);
    blasts.push([at, at + s[i]]);
    t += (s[i] + s[i + 1]) / 1000;
    at += s[i] + s[i + 1];
  }
  return blasts;
}

export const asleep = () => ctx?.suspend();
export const state = () => ({ context: ctx?.state ?? "none", voices: channels.size, master: master?.gain.value ?? 0 });
