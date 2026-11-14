// PostgreSQL data files live in a unique temporary directory (NodeFS).
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { pathToFileURL } from "node:url";

const [file, base, vendor, mode, repeatArg, length, modulePath] = process.argv.slice(2);
const { PGlite } = await import(modulePath ? pathToFileURL(modulePath).href : "@electric-sql/pglite");
const repeats = Number(repeatArg);
const { ddl, tables } = JSON.parse(await fs.readFile(file, "utf8"));
const one = tables.epmaps[0];
const nPoints = tables.measurement_points.length;
const destination = await fs.mkdtemp(path.join(base, "postgres-"));
let db = await PGlite.create(destination);
const version = (await db.query("SELECT version() AS version")).rows[0].version;
const environment = { version, node: process.version, filesystem: "NodeFS" };
const result = { database_maps: [], database_catalogue: [], environment };
const sizeSQL = `SELECT COALESCE(SUM(pg_total_relation_size(oid)), 0) AS bytes
                  FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'`;
const size = async () => Number((await db.query(sizeSQL)).rows[0].bytes);

// Select only the columns populated by the ORM's conversion. Omitting other
// columns preserves database defaults. json_populate_recordset applies the
// declared PostgreSQL array/JSONB/native types during the bulk fixture load.
async function insert(tx, table, rows) {
    const columns = Object.keys(rows[0]);
    const allowed = new Set(Object.keys(tables));
    assert.ok(allowed.has(table));
    assert.ok(columns.every((c) => /^[a-z_]+$/.test(c)));
    const names = columns.join(", ");
    await tx.query(`INSERT INTO ${table} (${names}) SELECT ${names}
                    FROM json_populate_recordset(NULL::${table}, $1::json)`, [JSON.stringify(rows)]);
}

async function store(k) {
    await db.transaction(async (tx) => {
        await insert(tx, "studies", [{ ...tables.studies[0], id: k }]);
        await insert(tx, "epmaps", [{ ...one, study_id: k, id: k }]);
        await insert(tx, "epmap_attributes", [{ ...tables.epmap_attributes[0], map_id: k }]);
        await insert(tx, "measurement_points", tables.measurement_points.map((p) => ({...p, map_id: k})));
    });
}

// IEEE signed zeros denote the same coordinate; retain exact numerical
// equality for every component and exact shape at every nesting level.
function equalArray(stored, original, label) {
    assert.equal(stored.length, original.length, label);
    for (let i = 0; i < stored.length; i++) {
        if (Array.isArray(original[i])) equalArray(stored[i], original[i], label);
        else assert.ok(stored[i] === original[i], `${label}[${i}]: ${stored[i]} versus ${original[i]}`);
    }
}

async function warmBlocks(query, validate) {
    validate((await query()).rows);
    const medians = [];
    for (let i = 0; i < repeats; i++) {
        const times = [];
        for (let j = 0; j < 5; j++) {
            const start = performance.now();
            const { rows } = await query();
            times.push(performance.now() - start);
            validate(rows);
        }
        times.sort((a, b) => a - b);
        medians.push(times[2]);
    }
    return medians;
}

const catalogueText = `SELECT m.id, m.map_name, m.number_of_points, COALESCE(p.n, 0)::int AS n
    FROM epmaps m LEFT JOIN (SELECT map_id, count(*) AS n FROM measurement_points GROUP BY map_id) p
    ON m.id = p.map_id WHERE m.study_id = $1`;
const catalogue = (id) => db.query(catalogueText, [id]);
const validateCount = (rows) => {assert.equal(rows.length, 1); assert.equal(rows[0].n, nPoints);};
try {
    await db.exec(ddl.join(";") + ";");
    const baseline = await size();
    await store(1);
    await db.close();
    db = await PGlite.create(destination); // independently verify persisted, typed values
    const growth = await size() - baseline;
    const rows = await db.query("SELECT vertices, triangles, scalar_fields FROM epmaps WHERE id = 1");
    equalArray(rows.rows[0].vertices, one.vertices, "vertices");
    equalArray(rows.rows[0].triangles, one.triangles, "triangles");
    equalArray(rows.rows[0].scalar_fields.voltage_bipolar.values, one.scalar_fields.voltage_bipolar.values, "bipolar");
    const q = await warmBlocks(() => catalogue(1), validateCount);
    const point = tables.measurement_points[Math.floor(nPoints / 2)];
    const pointQuery = () => db.query(
        "SELECT source_id, position, measurements FROM measurement_points WHERE map_id = 1 AND point_index = $1",
        [point.point_index]
    );
    const p = await warmBlocks(pointQuery, (arr) => {
        assert.equal(arr.length, 1); equalArray(arr[0].position, point.position, "point");
    });
    for (let i = 0; i < repeats; i++) {
        result.database_maps.push({ vendor, vertices: one.vertices.length, triangles: one.triangles.length,
            points: nPoints, growth_bytes: growth, catalogue_ms: q[i], indexed_point_ms: p[i], block: i + 1 });
    }
    if (mode === "catalogue") {
        let current = 1;
        for (const target of (length === "short" ? [1,2] : [1,16,64])) {
            while (current < target) await store(++current);
            await db.exec("ANALYZE;");
            const count = (await db.query("SELECT count(*)::int AS n FROM studies")).rows[0].n;
            assert.equal(count, target);
            const pointCount = (await db.query("SELECT count(*)::int AS n FROM measurement_points")).rows[0].n;
            assert.equal(pointCount, target*nPoints);
            const latency = await warmBlocks(() => catalogue(target), validateCount);
            const storage = await size() - baseline;
            for (let i = 0; i < repeats; i++) {
                result.database_catalogue.push({ studies: count, maps: count, total_points: pointCount,
                    growth_bytes: storage, catalogue_ms: latency[i], block: i + 1 });
            }
        }
    }
    console.log(JSON.stringify(result));
} finally {
    await db.close();
}
