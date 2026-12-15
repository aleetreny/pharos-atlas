// The rhythm of a lamp: what it says in words, and whether it is lit at an instant.
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
const TIMES = ["", "", "twice", "three times", "four times", "five times", "six times"];
const COLOURS = { W: "white", R: "red", G: "green", Y: "yellow", B: "blue", O: "orange" };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
export const word = (n) => WORDS[n] ?? String(n);

export function seconds(ms) {
  const s = ms / 1000, whole = Math.floor(s), half = s - whole;
  if (Math.abs(half - 0.5) < 0.01 && whole) return `${whole}½ seconds`;
  if (s === 1) return "second";
  if (s === 60) return "minute";
  return `${Number(s.toFixed(1))} seconds`;
}

const every = (a) => (a.p && a.t !== "assumed_period" ? ` every ${seconds(a.p)}` : "");

export const tints = (a) => [...new Set([...a.k].map((c) => COLOURS[c]).filter(Boolean))];

function list(items) {
  return items.length < 2 ? items[0] : `${items.slice(0, -1).join(", ")} ${items.at(-1) === items[0] ? "" : "and "}${items.at(-1)}`;
}

// The short form is written on the chart itself, the long one on the sheet.
export function phrase(a, long = false) {
  if (!a) return null;
  const n = a.g.reduce((x, y) => x + y, 0), single = tints(a).length === 1;
  const hue = single && (long || a.k !== "W") ? `${tints(a)[0]} ` : "";
  const flash = (count, kind = "") => `${count === 1 ? (long ? "one" : "a") : word(count)} ${kind}${hue}flash${count === 1 ? "" : "es"}`;
  let s;
  if (a.c === "F" || a.t === "constant") s = `Steady${hue ? `, ${hue.trim()}` : ""}`;
  else if (a.b) s = `Steady, with ${word(n)} brighter ${n === 1 ? "flash" : "flashes"}${every(a)}`;
  else if (a.c === "IVQ") s = `Interrupted very quick ${hue}flashes${every(a)}`;
  else if (a.c === "DIR") s = a.s ? `Shown along one bearing, dark once${every(a)}` : "Shown along one bearing only";
  else if (a.c === "MO") s = `${hue ? cap(hue) : ""}${hue ? "flashes" : "Flashes"} the letter ${a.l} in Morse${every(a)}`;
  else if (a.c === "ISO") s = `${cap(`${hue}light and dark in equal parts`.trim())}${a.p ? `, ${seconds(a.p)} in all` : ""}`;
  else if (a.c === "OC") {
    const groups = a.g.length > 1 ? a.g.map((g) => g === 1 ? "once" : TIMES[g] || word(g) + " times").join(", then ") : n > 1 ? TIMES[n] || word(n) + " times" : long ? "once" : "";
    s = `${hue ? `${cap(hue.trim())}, eclipsed` : "Eclipsed"}${groups ? ` ${groups}` : ""}${every(a)}`;
  } else if (a.c === "AL") s = `${cap(list(tints(a)))} by turns${every(a)}`;
  else if (a.g.length > 1) s = `${cap(flash(a.g[0]))}, then ${a.g.slice(1).map(word).join(", then ")},${every(a)}`;
  else if (a.c === "Q" || a.c === "VQ" || a.c === "UQ") {
    const kind = a.c === "Q" ? "quick " : a.c === "UQ" ? "ultra quick " : "very quick ";
    s = n > 1 ? `${cap(flash(n, kind))}${a.f ? ", then a long flash," : ""}${every(a)}` : `${cap(hue || "")}${hue ? "flashes" : "Flashes"} ${a.c === "Q" ? "quickly" : "very quickly"} without pause`;
  } else if (a.c === "LFL") s = `${cap(flash(n, "long "))}${every(a)}`;
  else s = n === 1 && !long ? `${hue ? `${cap(hue)}flash` : "Flashes"}${every(a)}` : `${cap(flash(n))}${every(a)}`;
  if (!single && a.c !== "AL") {
    const all = tints(a), last = all.pop();
    s += long ? `, ${all.join(", ")} or ${last} according to the bearing` : `, ${all.join(", ")} & ${last}`;
  }
  return s;
}

export const plays = (a) => !!a && (a.t === "constant" || !!a.s);

export function timingNote(a) {
  if (!a) return null;
  return {
    assumed_widths: "Flash lengths are approximate.",
    assumed_period: "Illustrative timing only.",
    timing_conflict: "Conflicting timings. This lamp stays silent.",
    insufficient: "Timing incomplete.",
  }[a.t];
}

// Precompute the cycle. Nobody records the instant at which a cycle begins,
// so each lamp gets an arbitrary phase until selected.
export function clockwork(light) {
  const a = light.a;
  if (!plays(a)) return null;
  if (a.t === "constant" || !a.s) return { steady: true };
  let seed = 7;
  for (const ch of light.i) seed = (seed * 31 + ch.charCodeAt(0)) % 99991;
  const on = [];
  let t = 0;
  for (const ms of a.s) {
    if (ms > 0) on.push([t, t + ms]);
    t += Math.abs(ms);
  }
  const alternating = a.c === "AL" && on.length === a.k.length ? a.k : null;
  return { period: t, on, alternating, shift: (seed / 99991) * t, base: a.b ? 0.42 : 0 };
}

const AFTERGLOW = 210;
export function level(clock, now) {
  if (!clock) return 0;
  if (clock.steady) return 0.82;
  const t = (now + clock.shift) % clock.period;
  let since = Infinity;
  for (const [a, b] of clock.on) {
    if (t >= a && t < b) return 1;
    since = Math.min(since, t >= b ? t - b : t + clock.period - b);
  }
  return Math.max(clock.base, Math.exp(-since / AFTERGLOW));
}
