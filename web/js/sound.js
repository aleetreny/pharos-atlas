// Two separate voices. The lamps are sonified: one soft note per flash, louder as
// the ear comes closer. The fog signal is a real sound signal, synthesised from its
// printed timings. Neither is a recording.

let ctx, master, dry, wet, room, tapBuffer, horn;
let roomConnected = false, roomTimer = 0, roomTimerAt = 0, wetBusyUntil = 0, droneCount = 0;
let targetMaster = 0, masterSettleAt = 0, masterSettled = true;
let suspendTimer = 0, suspending = false, suspendPromise = null, autoSuspended = false;
let retireTimer = 0, fogSeq = 0, fogFadeUntil = 0, stamp = 0;
const channels = new Map();
const retired = [];
const RESOLVED = Promise.resolve();

const REVERB_SECONDS = 2.8;
const REVERB_FLUSH = REVERB_SECONDS + 0.18;
const DROP_STOP = 0.55;
const PARAM_TAU = 0.08;
const INV_PARAM_TAU = 1 / PARAM_TAU;
const NORM_U32 = 2 / 4294967296;

// D, F, G, A, C: any handful of lamps heard together stays consonant.
const SCALE = [146.83, 174.61, 196, 220, 261.63, 293.66, 349.23, 392, 440, 523.25, 587.33, 698.46];
const PITCH_SCALE = (SCALE.length - 1) / Math.log(22);
const PARTIALS = [
  { ratio: 1, loud: 0.26, life: 1 },
  { ratio: 2.001, loud: 0.07, life: 0.6 },
  { ratio: 3.01, loud: 0.03, life: 0.3 },
  { ratio: 0.5, loud: 0.08, life: 1.1 },
];
const HORN_RATIOS = [1, 1.006, 2.01];
const HORN_PITCH = { diaphone: 92, siren: 190, nautophone: 290 };

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const safeDisconnect = (node) => { try { node?.disconnect(); } catch {} };
const safeStop = (node, at) => { try { node?.stop(at); } catch {} };

// The higher the lamp stands over the sea, the higher its note.
export function pitch(light) {
  const h = clamp(light.h ?? 14, 5, 110);
  return SCALE[Math.round(Math.log(h / 5) * PITCH_SCALE)];
}

function clearTimers() {
  if (roomTimer) { clearTimeout(roomTimer); roomTimer = 0; roomTimerAt = 0; }
  if (suspendTimer) { clearTimeout(suspendTimer); suspendTimer = 0; }
  if (retireTimer) { clearTimeout(retireTimer); retireTimer = 0; }
  if (horn?.doneTimer) { clearTimeout(horn.doneTimer); horn.doneTimer = 0; }
}

function build() {
  clearTimers();
  channels.clear();
  retired.length = 0;
  room = tapBuffer = horn = suspendPromise = null;
  roomConnected = suspending = autoSuspended = false;
  wetBusyUntil = droneCount = targetMaster = masterSettleAt = fogFadeUntil = 0;
  masterSettled = true;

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
  wet = ctx.createGain();
  wet.gain.value = 0.55;
}

// Build the stereo impulse response lazily on the first sounding lamp so the
// initial gesture (pan, zoom, search, tap or fog horn) never stalls on FFT setup.
function ensureReverb() {
  if (room || !ctx) return;
  const n = Math.floor(ctx.sampleRate * REVERB_SECONDS), inv = 1 / n;
  const air = ctx.createBuffer(2, n, ctx.sampleRate);
  for (let c = 0; c < 2; c++) {
    const d = air.getChannelData(c);
    let low = 0, s = c ? 0x6d2b79f5 : 0x12345678;
    for (let i = 0; i < n; i++) {
      s ^= s << 13;
      s ^= s >>> 17;
      s ^= s << 5;
      const e = 1 - i * inv;
      low += 0.35 * (((s >>> 0) * NORM_U32 - 1) * e * e * e - low);
      d[i] = low;
    }
  }
  room = ctx.createConvolver();
  room.buffer = air;
}

function scheduleRoomSleep(force = false) {
  if (!roomConnected || droneCount > 0 || !ctx || ctx.state !== "running") {
    if (roomTimer) { clearTimeout(roomTimer); roomTimer = 0; roomTimerAt = 0; }
    return;
  }
  const target = wetBusyUntil + REVERB_FLUSH;
  if (roomTimer && !force && roomTimerAt <= target + 0.05) return;
  if (roomTimer) { clearTimeout(roomTimer); roomTimer = 0; roomTimerAt = 0; }
  roomTimerAt = target;
  const delayMs = Math.max(50, (target - ctx.currentTime) * 1000 + 30);
  roomTimer = setTimeout(() => {
    roomTimer = 0;
    roomTimerAt = 0;
    if (!ctx || !roomConnected || droneCount > 0 || ctx.state !== "running") return;
    if (ctx.currentTime < wetBusyUntil + REVERB_FLUSH) return scheduleRoomSleep(true);
    safeDisconnect(wet);
    safeDisconnect(room);
    roomConnected = false;
  }, delayMs);
}

function wakeWet(untilTime) {
  if (untilTime > wetBusyUntil) wetBusyUntil = untilTime;
  if (!room) ensureReverb();
  if (!roomConnected && room) {
    wet.connect(room);
    room.connect(master);
    roomConnected = true;
  }
  scheduleRoomSleep();
}

function scheduleRetire() {
  if (retireTimer || !retired.length) return;
  const nowWall = performance.now();
  const running = ctx?.state === "running";
  const nowAudio = running ? ctx.currentTime : 0;
  let soonest = Infinity;
  for (let i = 0; i < retired.length; i++) {
    const item = retired[i];
    const wait = running ? (item.at - nowAudio) * 1000 : item.wallAt - nowWall;
    if (wait < soonest) soonest = wait;
  }
  retireTimer = setTimeout(flushRetired, Math.max(25, soonest + 25));
}

function flushRetired() {
  retireTimer = 0;
  if (!retired.length) return;
  const dead = !ctx || ctx.state === "closed";
  const running = !dead && ctx.state === "running";
  const nowAudio = running ? ctx.currentTime + 0.01 : 0;
  const nowWall = performance.now() + 5;
  let write = 0;
  for (let i = 0; i < retired.length; i++) {
    const item = retired[i];
    if (dead || (running ? item.at <= nowAudio : item.wallAt <= nowWall)) {
      item.fn();
    } else {
      retired[write++] = item;
    }
  }
  retired.length = write;
  if (write) scheduleRetire();
}

function retireAt(audioAt, fn) {
  const dtMs = ctx ? Math.max(0, (audioAt - ctx.currentTime) * 1000) : 0;
  retired.push({ at: audioAt, wallAt: performance.now() + dtMs, fn });
  scheduleRetire();
}

function doSuspend(auto) {
  if (suspendPromise) return suspendPromise;
  autoSuspended = auto;
  suspending = true;
  const clear = () => { if (suspendPromise === p) { suspending = false; suspendPromise = null; } };
  const p = ctx.suspend();
  suspendPromise = p;
  p.then(clear, clear);
  return p;
}

function maybeSuspend() {
  if (suspendTimer) { clearTimeout(suspendTimer); suspendTimer = 0; }
  if (!ctx || ctx.state !== "running" || targetMaster !== 0 || horn || suspending || channels.size) return;
  const t = ctx.currentTime;
  let waitUntil = Math.max(masterSettleAt, fogFadeUntil);
  for (let i = 0; i < retired.length; i++) if (retired[i].at > waitUntil) waitUntil = retired[i].at;
  const delayMs = Math.max(25, (waitUntil - t) * 1000 + 35);
  suspendTimer = setTimeout(() => {
    suspendTimer = 0;
    if (!ctx || ctx.state !== "running" || targetMaster !== 0 || horn || suspending || channels.size) return;
    flushRetired();
    let pending = Math.max(masterSettleAt, fogFadeUntil);
    for (let i = 0; i < retired.length; i++) if (retired[i].at > pending) pending = retired[i].at;
    if (ctx.currentTime < pending || retired.length) return maybeSuspend();
    if (roomTimer) { clearTimeout(roomTimer); roomTimer = 0; roomTimerAt = 0; }
    const nowT = ctx.currentTime;
    master.gain.cancelScheduledValues(nowT);
    master.gain.setValueAtTime(0, nowT);
    masterSettled = true;
    doSuspend(true).catch(() => {});
  }, delayMs);
}

export function wake() {
  if (suspendTimer) { clearTimeout(suspendTimer); suspendTimer = 0; }
  autoSuspended = false;
  if (!ctx || ctx.state === "closed") build();
  if (roomConnected && !roomTimer && droneCount === 0) scheduleRoomSleep();
  if (ctx.state === "running" && !suspending) return RESOLVED;
  const p = ctx.resume();
  p.then(() => {
    if (roomConnected && !roomTimer && droneCount === 0) scheduleRoomSleep();
  }, () => {});
  return p;
}

export function fade(on) {
  if (!ctx || ctx.state === "closed") return;
  const next = on ? 0.82 : 0;
  const t = ctx.currentTime;
  if (on) {
    if (suspendTimer) { clearTimeout(suspendTimer); suspendTimer = 0; }
    if (autoSuspended && ctx.state === "suspended") wake().catch(() => {});
    if (targetMaster !== next) {
      targetMaster = next;
      master.gain.cancelScheduledValues(t);
      master.gain.setTargetAtTime(next, t, 0.008);
      masterSettleAt = t + 0.16;
      masterSettled = false;
    }
    return;
  }
  if (targetMaster !== 0) {
    targetMaster = 0;
    master.gain.cancelScheduledValues(t);
    master.gain.setTargetAtTime(0, t, 0.035);
    masterSettleAt = t + 0.55;
    masterSettled = false;
  }
  if (channels.size) for (const [id, ch] of channels) drop(id, ch, t);
  maybeSuspend();
}

function trimWetBusy(floorAt) {
  if (droneCount > 0) return;
  let maxEnd = floorAt;
  for (const ch of channels.values()) if (ch.busyUntil > maxEnd) maxEnd = ch.busyUntil;
  if (maxEnd < wetBusyUntil) {
    wetBusyUntil = maxEnd;
    scheduleRoomSleep(true);
  }
}

function drop(id, ch = channels.get(id), t = ctx.currentTime) {
  if (!ch) return;
  channels.delete(id);
  ch.dropped = true;
  if (!ch.gain) return;
  if (!ch.drone && !ch.voices.size) {
    safeDisconnect(ch.gain);
    safeDisconnect(ch.pan);
    return;
  }
  const cutAt = t + DROP_STOP;
  ch.gain.gain.cancelScheduledValues(t);
  ch.gain.gain.setTargetAtTime(0, t, 0.045);
  if (ch.drone) {
    droneCount = Math.max(0, droneCount - 1);
    safeStop(ch.drone.o1, cutAt);
    safeStop(ch.drone.o2, cutAt);
    wakeWet(cutAt);
  }
  if (ch.voices) {
    for (const v of ch.voices) {
      if (v.stopAt > cutAt) safeStop(v.o, cutAt);
    }
  }
  retireAt(cutAt + 0.03, () => {
    if (ch.drone) {
      safeDisconnect(ch.drone.o1);
      safeDisconnect(ch.drone.o2);
      safeDisconnect(ch.drone.g);
    }
    if (ch.voices) {
      for (const v of ch.voices) {
        safeDisconnect(v.o);
        safeDisconnect(v.g);
      }
      ch.voices.clear();
    }
    safeDisconnect(ch.gain);
    safeDisconnect(ch.pan);
  });
  if (ch.busyUntil > cutAt) trimWetBusy(cutAt);
}

// Keep a lightweight placeholder for flashing lamps until their first note
// actually falls inside the lookahead window, matching the exact setTargetAtTime curve.
function advanceScalar(ch, t) {
  const dt = t - ch.lastT;
  if (dt <= 0) return;
  const a = 1 - Math.exp(-dt * INV_PARAM_TAU);
  ch.curLoud += (ch.loud - ch.curLoud) * a;
  ch.curPan += (ch.panVal - ch.curPan) * a;
  ch.lastT = t;
}

function materialize(ch, t) {
  if (ch.gain) return;
  const gain = ctx.createGain(), pan = ctx.createStereoPanner();
  gain.connect(pan);
  pan.connect(dry);
  pan.connect(wet);
  ch.gain = gain;
  ch.pan = pan;
  ch.voices = new Set();
  if (ch.struck) {
    gain.gain.value = 0;
    pan.pan.value = 0;
    return;
  }
  advanceScalar(ch, t);
  gain.gain.value = ch.curLoud;
  if (Math.abs(ch.loud - ch.curLoud) >= 0.0005) {
    gain.gain.setValueAtTime(ch.curLoud, t);
    gain.gain.setTargetAtTime(ch.loud, t, PARAM_TAU);
  }
  pan.pan.value = ch.curPan;
  if (Math.abs(ch.panVal - ch.curPan) >= 0.0005) {
    pan.pan.setValueAtTime(ch.curPan, t);
    pan.pan.setTargetAtTime(ch.panVal, t, PARAM_TAU);
  }
}

function channel(light, clock, now, t, struck) {
  const ch = {
    gain: null,
    pan: null,
    drone: null,
    voices: null,
    until: now,
    hz: pitch(light),
    loud: 0,
    panVal: 0,
    curLoud: 0,
    curPan: 0,
    lastT: t,
    busyUntil: 0,
    gen: 0,
    struck,
    dropped: false,
  };
  if (clock.steady) {
    materialize(ch, t);
    const g = ctx.createGain();
    g.gain.value = 0.05;
    g.connect(ch.gain);
    const o1 = ctx.createOscillator(), o2 = ctx.createOscillator();
    o1.frequency.value = ch.hz * 0.5;
    o2.frequency.value = ch.hz * 0.502;
    o1.connect(g);
    o2.connect(g);
    o1.start(t);
    o2.start(t);
    ch.drone = { o1, o2, g };
    droneCount++;
    wakeWet(t);
  }
  channels.set(light.i, ch);
  return ch;
}

function note(ch, at, length, t) {
  if (!ch.gain) materialize(ch, t);
  const held = Math.max(0.02, length);
  const isShort = held < 0.7;
  const tail = isShort ? 1.5 : 0.7;
  const attack = isShort ? 0.008 : 0.09;
  const relAt = at + (isShort ? 0.03 : held);
  const maxStop = at + held + tail * 1.6;
  const minStop = at + attack + 0.01;
  const longFactor = isShort ? 1 : 0.45 + 0.55 * Math.exp(-(held - 0.12) / (held * 0.5));
  let latestStop = 0;

  for (let i = 0; i < PARTIALS.length; i++) {
    const p = PARTIALS[i];
    const tau = (tail * p.life) * 0.25;
    const startLvl = p.loud * longFactor;
    // Stop each partial once its excess above the 0.0001 floor drops below 0.0001 (-74 dB).
    const stopAt = Math.max(minStop, Math.min(maxStop, relAt + tau * Math.log(Math.max(1.5, startLvl * 10000))));
    if (stopAt > latestStop) latestStop = stopAt;

    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = ch.hz * p.ratio;
    g.gain.setValueAtTime(0.0001, at);
    g.gain.exponentialRampToValueAtTime(p.loud, at + attack);
    // A long light is held like a bowed note, a flash rings and dies.
    if (!isShort) g.gain.setTargetAtTime(p.loud * 0.45, at + 0.12, held * 0.5);
    g.gain.setTargetAtTime(0.0001, relAt, tau);
    o.connect(g).connect(ch.gain);
    const voice = { o, g, stopAt };
    ch.voices.add(voice);
    o.onended = () => {
      safeDisconnect(o);
      safeDisconnect(g);
      ch.voices.delete(voice);
    };
    o.start(at);
    o.stop(stopAt);
  }
  if (latestStop > ch.busyUntil) ch.busyUntil = latestStop;
  wakeWet(latestStop);
}

function getTapBuffer() {
  if (tapBuffer) return tapBuffer;
  const n = Math.floor(0.04 * ctx.sampleRate), inv = 1 / n;
  const buffer = ctx.createBuffer(1, n, ctx.sampleRate);
  const samples = buffer.getChannelData(0);
  let low = 0, s = 0x9e3779b9;
  for (let i = 0; i < n; i++) {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    const e = 1 - i * inv, e2 = e * e;
    low += 0.16 * (((s >>> 0) * NORM_U32 - 1) - low);
    samples[i] = 0.45 * low * e2 * e2;
  }
  tapBuffer = buffer;
  return buffer;
}

// Nobody records the phase. On selection set it to the first light, using
// the same clock for the lamp, the strip, the map wash and subsequent notes.
export function strike(light) {
  if (ctx?.state !== "running") return;
  const t = ctx.currentTime, now = performance.now();
  if (channels.size) for (const [id, ch] of channels) drop(id, ch, t);
  const clock = light.clock;
  if (!clock) {
    // A short dry paper tap acknowledges selection without inventing a signal.
    const tap = ctx.createBufferSource();
    tap.buffer = getTapBuffer();
    tap.connect(dry);
    tap.onended = () => safeDisconnect(tap);
    tap.start(t);
    return;
  }
  const ch = channel(light, clock, now, t, true);
  materialize(ch, t);
  ch.loud = 0.82;
  ch.gain.gain.setTargetAtTime(0.82, t, clock.steady ? 0.035 : 0.002);
  if (clock.steady || !clock.on?.length) return;
  const pulse = clock.on[0], a = pulse[0], b = pulse[1];
  clock.shift = (a + clock.period - (now % clock.period)) % clock.period;
  note(ch, t, (b - a) * 0.001, t);
  ch.until = now + 1;
}

// heard: [{ light, clock, loud 0..1, side -1..1 }], already limited to the nearest few.
export function listen(heard, now) {
  if (!ctx || ctx.state !== "running") return;
  const len = heard.length, t = ctx.currentTime;
  if (!len) {
    if (channels.size) for (const [id, ch] of channels) drop(id, ch, t);
    return;
  }
  const gen = ++stamp;
  const ahead = now + 160;
  for (let i = 0; i < len; i++) {
    const item = heard[i], light = item.light, clock = item.clock;
    const loud = item.loud, panVal = clamp(item.side * 0.7, -1, 1);
    let ch = channels.get(light.i);
    if (!ch) ch = channel(light, clock, now, t, false);
    ch.gen = gen;
    if (ch.gain) {
      if (Math.abs(loud - ch.loud) >= 0.001 || (loud === 0 && ch.loud !== 0)) {
        ch.loud = loud;
        ch.gain.gain.setTargetAtTime(loud, t, PARAM_TAU);
      }
      if (Math.abs(panVal - ch.panVal) >= 0.002) {
        ch.panVal = panVal;
        ch.pan.pan.setTargetAtTime(panVal, t, PARAM_TAU);
      }
    } else {
      advanceScalar(ch, t);
      ch.loud = loud;
      ch.panVal = panVal;
    }
    if (clock.steady) continue;
    const from = ch.until > now ? ch.until : now;
    if (from >= ahead) continue;
    const on = clock.on, period = clock.period, base = from + clock.shift + period;
    for (let j = 0; j < on.length; j++) {
      const pulse = on[j], a = pulse[0];
      // first start of this pulse at or after `from`
      const phase = (base - a) % period;
      const start = phase === 0 ? from : from + period - phase;
      if (start < ahead) {
        const at = t + (start - now) * 0.001;
        note(ch, at > t ? at : t, (pulse[1] - a) * 0.001, t);
      }
    }
    ch.until = ahead;
  }
  for (const [id, ch] of channels) if (ch.gen !== gen) drop(id, ch, t);
}

function disposeBlast(b) {
  if (b.ended) return;
  b.ended = true;
  safeDisconnect(b.o1);
  safeDisconnect(b.o2);
  safeDisconnect(b.o3);
  safeDisconnect(b.f);
  safeDisconnect(b.g);
}

function stopActiveFog() {
  if (!horn) return;
  const h = horn;
  horn = null;
  if (h.doneTimer) { clearTimeout(h.doneTimer); h.doneTimer = 0; }
  if (!ctx || ctx.state === "closed") {
    for (let i = 0; i < h.blasts.length; i++) disposeBlast(h.blasts[i]);
    safeDisconnect(h.out);
    safeDisconnect(h.echo);
    safeDisconnect(h.back);
    return;
  }
  const t = ctx.currentTime, cutAt = t + DROP_STOP;
  h.out.gain.cancelScheduledValues(t);
  h.out.gain.setTargetAtTime(0, t, 0.05);
  for (let i = 0; i < h.blasts.length; i++) {
    const b = h.blasts[i];
    if (!b.ended && b.stopAt > cutAt) {
      safeStop(b.o1, cutAt);
      safeStop(b.o2, cutAt);
      safeStop(b.o3, cutAt);
    }
  }
  retireAt(cutAt + 0.05, () => {
    for (let i = 0; i < h.blasts.length; i++) disposeBlast(h.blasts[i]);
    safeDisconnect(h.out);
  });
  // Let the 0.38 s echo delay line drain before disconnecting it.
  const echoDone = cutAt + 0.48;
  retireAt(echoDone, () => {
    safeDisconnect(h.echo);
    safeDisconnect(h.back);
  });
  if (echoDone > fogFadeUntil) fogFadeUntil = echoDone;
  maybeSuspend();
}

export function stopFog() {
  fogSeq++;
  stopActiveFog();
}

function computeBlasts(s) {
  const blasts = [];
  let at = 100;
  for (let i = 0; i < s.length; i += 2) {
    blasts.push([at, at + s[i]]);
    at += s[i] + (s[i + 1] ?? 0);
  }
  return blasts;
}

// One turn of the signal, blasts only. Returns the blasts in ms so the page can follow it.
export async function fogSignal({ emitter, s }) {
  const blasts = computeBlasts(s);
  stopFog();
  const token = fogSeq;
  await wake();
  if (token !== fogSeq || !ctx || ctx.state !== "running" || !blasts.length) {
    maybeSuspend();
    return blasts;
  }
  stopActiveFog();

  const out = ctx.createGain();
  out.gain.value = 0.5;
  out.connect(ctx.destination);
  const echo = ctx.createDelay(0.4), back = ctx.createGain();
  echo.delayTime.value = 0.38;
  back.gain.value = 0.22;
  out.connect(echo);
  echo.connect(back).connect(ctx.destination);

  const low = HORN_PITCH[emitter] ?? 118;
  const scheduled = [];
  let t = ctx.currentTime + 0.1, lastStop = t;
  for (let i = 0; i < s.length; i += 2) {
    const long = s[i] * 0.001, stopAt = t + long + 0.1;
    if (stopAt > lastStop) lastStop = stopAt;
    const f = ctx.createBiquadFilter(), g = ctx.createGain();
    f.type = "lowpass";
    f.frequency.setValueAtTime(low * 2, t);
    f.frequency.linearRampToValueAtTime(low * 6, t + Math.min(0.35, long * 0.5));
    const atk = Math.min(0.09, long * 0.45);
    const holdEnd = Math.max(t + atk, t + long - 0.06);
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(0.5, t + atk);
    g.gain.setValueAtTime(0.5, holdEnd);
    g.gain.linearRampToValueAtTime(0, t + long + 0.06);
    const oscs = [];
    for (let j = 0; j < 3; j++) {
      const r = HORN_RATIOS[j], o = ctx.createOscillator();
      o.type = "sawtooth";
      if (emitter === "siren") {
        o.frequency.setValueAtTime(low * r * 0.5, t);
        o.frequency.linearRampToValueAtTime(low * r, t + Math.min(0.9, long * 0.5));
      } else o.frequency.setValueAtTime(low * r, t);
      if (emitter === "diaphone") o.frequency.setTargetAtTime(low * r * 0.6, Math.max(t, t + long - 0.35), 0.08);
      o.connect(f);
      o.start(t);
      o.stop(stopAt);
      oscs.push(o);
    }
    f.connect(g).connect(out);
    const b = { o1: oscs[0], o2: oscs[1], o3: oscs[2], f, g, stopAt, ended: false };
    oscs[2].onended = () => disposeBlast(b);
    scheduled.push(b);
    t += (s[i] + (s[i + 1] ?? 0)) * 0.001;
  }

  const endAt = lastStop + 0.45;
  const h = { out, echo, back, blasts: scheduled, endAt, doneTimer: 0 };
  const finish = () => {
    h.doneTimer = 0;
    if (horn !== h) return;
    if (ctx?.state === "running" && ctx.currentTime < h.endAt) {
      h.doneTimer = setTimeout(finish, Math.max(25, (h.endAt - ctx.currentTime) * 1000 + 30));
      return;
    }
    horn = null;
    for (let i = 0; i < h.blasts.length; i++) disposeBlast(h.blasts[i]);
    safeDisconnect(h.out);
    safeDisconnect(h.echo);
    safeDisconnect(h.back);
    maybeSuspend();
  };
  h.doneTimer = setTimeout(finish, Math.max(25, (endAt - ctx.currentTime) * 1000 + 35));
  horn = h;
  return blasts;
}

export function asleep() {
  if (suspendTimer) { clearTimeout(suspendTimer); suspendTimer = 0; }
  if (roomTimer) { clearTimeout(roomTimer); roomTimer = 0; roomTimerAt = 0; }
  autoSuspended = false;
  if (!ctx) return undefined;
  if (ctx.state !== "running") return RESOLVED;
  return doSuspend(false);
}

export function state() {
  if (!ctx) return { context: "none", voices: 0, master: 0 };
  const s = ctx.state;
  let m = targetMaster;
  if (!masterSettled) {
    if (s !== "closed" && ctx.currentTime < masterSettleAt) m = master.gain.value;
    else masterSettled = true;
  }
  return { context: s, voices: channels.size, master: m };
}
