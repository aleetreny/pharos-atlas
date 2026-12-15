// Offline join between the original read-only catalog and the optional overlay.
const wasm = require("@duckdb/duckdb-wasm/blocking")
const fs = require("node:fs")
const assert = require("node:assert/strict")
async function check() {
  const engine = await wasm.createDuckDB({
    eh: {mainModule: require.resolve("@duckdb/duckdb-wasm/dist/duckdb-eh.wasm")},
    mvp: {mainModule: require.resolve("@duckdb/duckdb-wasm/dist/duckdb-mvp.wasm")}
  }, new wasm.VoidLogger(), wasm.NODE_RUNTIME)
  await engine.instantiate()
  engine.open({})
  const db = engine.connect()
  for (const [alias, source] of [["original","data/processed/release/pharos.duckdb"],["extra",process.argv[2]]]) {
    engine.registerFileBuffer(alias+".duckdb",new Uint8Array(fs.readFileSync(source)))
    db.query("ATTACH '"+alias+".duckdb' AS "+alias+" (READ_ONLY)")
  }
  const count = sql => Number(db.query(sql).getChildAt(0).get(0))
  const results = {
    version:engine.getVersion(),
    positions:count("SELECT count(*) FROM original.counted_stations JOIN extra.map_coverage USING(station_id) WHERE has_coordinates"),
    extra_programs:count("SELECT count(*) FROM original.station_assets JOIN extra.programs USING(station_id) WHERE playable_lights=0"),
    extra_views:count("SELECT count(*) FROM extra.sea JOIN extra.programs USING(station_id,light_id) WHERE status='visible'"),
    photos:count("SELECT count(*) FROM extra.photo_options JOIN extra.map_coverage USING(station_id) WHERE NOT base_hero"),
    heritage:count("SELECT count(DISTINCT station_id) FROM extra.heritage"),
    pulse_stations:count("SELECT count(DISTINCT station_id) FROM extra.pulse_index"),
  }
  assert.equal(results.positions,14744)
  assert.equal(results.extra_programs,1523)
  assert.equal(results.extra_views,131)
  assert.equal(results.photos,780)
  assert.equal(results.heritage,2342)
  assert.equal(results.pulse_stations,6779)
  assert.equal(count("SELECT count(*) FROM extra.heritage WHERE is_first_lit_claim OR is_substituting_release"),0)
  db.close()
  engine.reset()
  console.log(JSON.stringify(results))
}
check().catch(e=>{console.error(e);process.exitCode=1})
