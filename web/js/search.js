// A light can have several names. Keep one result and rank the best matching name.
export const plain = (s) => (s ?? "").normalize("NFD").replace(/[\u0300-\u036f’'.]/g, "")
  .toLowerCase().replace(/[\s,\-–—/]+/g, " ").trim();

export function makeIndex(lights, land) {
  const by = new Intl.Collator("en", { sensitivity: "base" });
  const order = [...lights].sort((a, b) => by.compare(a.n, b.n));
  const regions = new Map();
  const locales = new Set(["en", "es", "fr", "de", "pt", "it", "nl", "ja", ...navigator.languages]);
  const languages = [];
  for (const locale of locales) {
    try { languages.push(new Intl.DisplayNames([locale], { type: "region" })); } catch { /* optional locale */ }
  }
  for (const l of order) {
    l.land = land(l.c);
    l.names = [...new Set([l.n, ...(l.z || [])].map(plain))];
    if (!l.c || regions.has(l.c)) continue;
    const aliases = new Set([plain(l.land), plain(l.c)]);
    for (const lang of languages) {
      try { aliases.add(plain(lang.of(l.c))); } catch { /* unrecognised territory */ }
    }
    if (l.c === "US") aliases.add("usa").add("eeuu");
    if (l.c === "GB") aliases.add("uk").add("great britain");
    aliases.delete("");
    regions.set(l.c, aliases);
  }
  function search(q) {
    if (!q) return order;
    const matches = new Set(), partial = new Set();
    let country = null, name = q;
    for (const [code, aliases] of regions) {
      if (aliases.has(q)) matches.add(code);
      for (const alias of aliases) {
        if (alias.length < 3) continue;
        if (alias.startsWith(q) || (q.length > 3 && alias.includes(q))) partial.add(code);
        // Only read a country at the edge of a combined query. A whole
        // station name (e.g. Port of Spain) takes precedence below.
        if (alias.length + 1 < q.length && q.length - alias.length - 1 < name.length) {
          if (q.startsWith(alias + " ")) { country = code; name = q.slice(alias.length + 1); }
          else if (q.endsWith(" " + alias)) { country = code; name = q.slice(0, -alias.length - 1); }
        }
      }
    }
    const words = name.split(" "), found = [];
    for (const l of order) {
      let score = 0;
      if (matches.size) {
        if (matches.has(l.c)) score = 1;
        else if (l.names[0] === q) score = 2;
      } else if (l.names.includes(q)) score = 6;
      else if (!country || l.c === country) {
        if (l.names.some(a => a === name)) score = 5;
        else if (l.names.some(a => a.startsWith(name))) score = 4;
        else if (l.names.some(a => a.includes(name))) score = 3;
        else if (words.length > 1 && l.names.some(a => words.every(w => a.startsWith(w) || a.includes(" " + w)))) score = 2;
        else if (!country && partial.has(l.c)) score = 1;
      }
      if (score) found.push({ l, score });
    }
    return found.sort((a,b) => b.score-a.score || b.l.rank-a.l.rank).map(r=>r.l);
  }
  return { order, search };
}
