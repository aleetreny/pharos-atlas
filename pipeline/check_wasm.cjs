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
  assert.equal(count("SELECT count(*) FROM station_lights"),observations)
  assert.equal(count("SELECT count(*) FROM station_lights WHERE present_day_claim_allowed"),0)
  assert.equal(count("SELECT count(*) FROM catalog_light_candidates WHERE suppress_current_display"),0)
  assert(count("SELECT count(*) FROM catalog_light_candidates")>0)
  assert.equal(count("SELECT count(*) FROM station_images JOIN details USING(qid,sha1)"),count("SELECT count(*) FROM heroes"))
  assert.equal(count("SELECT count(*) FROM neighbors"),count("SELECT count(*) FROM heroes")*10)
  assert.equal(count("SELECT count(*) FROM stations WHERE year_first_lit=1803 AND year_fresnel_upgrade=1854 AND year_tower_built=1870 AND station_id='wd:Q2508238'"),1)
  db.registerFileBuffer("parquet_probe.parquet", new Uint8Array(fs.readFileSync(path.join(folder,"global/stations.parquet"))))
  assert.equal(count("SELECT count(*) FROM read_parquet('parquet_probe.parquet') WHERE station_id IS NOT NULL"),stations)
  const visible = count("SELECT count(*) FROM optics WHERE status='visible'")
  assert(visible > 0)
  console.log(JSON.stringify({version:db.getVersion(),stations,observations,visible}))
  c.close()
  db.reset()
}
check().catch(error => {console.error(error);process.exitCode=1})
