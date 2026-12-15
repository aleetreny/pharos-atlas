// Read the packaged DuckDB and GeoParquet locally in WebAssembly. No server or browser.
const engine = require("@duckdb/duckdb-wasm/blocking")
const fs = require("node:fs")
const path = require("node:path")
const assert = require("node:assert/strict")
const folder = process.argv[2] || "data/processed/release"
async function check() {
  const db = await engine.createDuckDB(
    {eh:{mainModule:require.resolve("@duckdb/duckdb-wasm/dist/duckdb-eh.wasm")},mvp:{mainModule:require.resolve("@duckdb/duckdb-wasm/dist/duckdb-mvp.wasm")}},
    new engine.VoidLogger(), engine.NODE_RUNTIME
  )
  await db.instantiate()
  db.open({})
  db.registerFileBuffer("atlas.duckdb", new Uint8Array(fs.readFileSync(path.join(folder,"pharos.duckdb"))))
  const c = db.connect()
  c.query("ATTACH 'atlas.duckdb' AS pharos (READ_ONLY)")
  c.query("USE pharos")
  const count = sql => Number(c.query(sql).getChildAt(0).get(0))
  const stations = count("SELECT count(*) FROM stations")
  const observations = count("SELECT count(*) FROM lights")
  assert(stations > 0 && observations > 0)
  const counted = count("SELECT count(*) FROM counted_stations")
  const signals = count("SELECT count(*) FROM station_signals")
  assert.equal(counted,stations-count("SELECT count(*) FROM code_conflicts"))
  assert.equal(count("SELECT count(*) FROM station_signals WHERE is_primary"),observations)
  assert(signals>observations)
  assert.equal(count("SELECT count(*) FROM station_signals WHERE parent_light_id='nga:114-132' AND kind='light'"),2)
  assert.equal(count("SELECT count(*) FROM station_signals WHERE parent_light_id='nga:114-132' AND kind='racon'"),1)
  assert.equal(count("SELECT count(*) FROM station_lights"),observations)
  assert.equal(count("SELECT count(*) FROM station_lights WHERE present_day_claim_allowed"),0)
  assert.equal(count("SELECT count(*) FROM catalog_light_candidates WHERE suppress_current_display"),0)
  assert(count("SELECT count(*) FROM catalog_light_candidates")>0)
  assert.equal(count("SELECT count(*) FROM station_images JOIN details USING(qid,sha1)"),count("SELECT count(*) FROM heroes"))
  assert.equal(count("SELECT count(*) FROM details WHERE scored IS NOT TRUE"),0)
  assert.equal(count("SELECT count(*) FROM shortlist WHERE gallery_decision IS DISTINCT FROM 'no_obvious_defect'"),0)
  assert.equal(count("SELECT count(*) FROM neighbors"),count("SELECT count(*) FROM heroes")*10)
  assert.equal(count("SELECT count(*) FROM stations WHERE year_first_lit=1803 AND year_fresnel_upgrade=1854 AND year_tower_built=1870 AND station_id='wd:Q2508238'"),1)
  db.registerFileBuffer("parquet_probe.parquet", new Uint8Array(fs.readFileSync(path.join(folder,"global/stations.parquet"))))
  assert.equal(count("SELECT count(*) FROM read_parquet('parquet_probe.parquet') WHERE station_id IS NOT NULL"),stations)
  const visible = count("SELECT count(*) FROM optics WHERE status='visible'")
  assert(visible > 0)
  const queries = {}, query_sha256 = {}, coverage = {}
  for (const file of ["queries.sql", "side_queries.sql"]) {
    const sql = fs.readFileSync(path.join(__dirname,file), "utf8")
    query_sha256[file] = require("node:crypto").createHash("sha256").update(sql).digest("hex")
    const sources = new Set([...sql.matchAll(/read_parquet\('([^']+)'\)/g)].map(x=>x[1]))
    for (const src of sources) {
      assert((src.startsWith("separate/") || src === "hybrid/triage.parquet") && !src.includes(".."))
      db.registerFileBuffer(src,new Uint8Array(fs.readFileSync(path.join(folder,src))))
    }
    queries[file] = sql.split(";").filter(q=>q.trim()).map(q=>{
      const table = c.query(q)
      const rows = table.numRows
      assert(rows > 0, q)
      if (file === "queries.sql" && table.getChild("positioned")) {
        assert.equal(rows,1)
        for (const field of table.schema.fields) {
          const n = Number(table.getChild(field.name).get(0))
          assert(Number.isSafeInteger(n) && n >= 0 && n <= counted)
          coverage[field.name] = n
        }
      }
      return rows
    })
  }
  assert.equal(coverage.positioned,count("SELECT count(*) FROM counted_stations WHERE has_coordinates"))
  console.log(JSON.stringify({version:db.getVersion(),stations,counted,signals,observations,visible,queries,query_sha256,coverage}))
  c.close()
  db.reset()
}
check().catch(error => {console.error(error);process.exitCode=1})
