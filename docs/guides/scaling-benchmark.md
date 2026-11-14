# Scaling benchmark

Run the commands from a pulse-ep source checkout with its Python dependencies installed. The synthetic inputs are generated from the redistributable fixtures in `tests/fixtures/synthetic`. No vendor export is required. macOS and Linux are supported.

```sh
export PYTHONPATH="$PWD/src"
python tools/benchmark_scaling.py --out results
npm install --no-save @electric-sql/pglite@0.5.7
python tools/benchmark_postgres_storage.py --out results
python publication/plot_scaling.py results
```

The optional `--module` argument to `benchmark_postgres_storage.py` accepts the path to PGlite's installed ES module (`dist/index.js`). For a two-vendor smoke test use `--smoke --repeats 1` with either runner. Plotting expects all four sizes and five repeats.

## Vendor decode and area analysis

The four one-map workloads have 962, 3,970, 16,130 and 65,026 vertices, and 64, 256, 1,024 and 4,096 sampled points. Each pair of formats encodes the same synthetic surface and bipolar field at the decimal precision of its respective export. Point selections and file layout differ by vendor. CARTO represents each point using separate XML and electrode files. The EnSite representation uses a DIF surface and one CSV point table.

Each vendor/size is decoded in five fresh Python worker processes. Within each worker, the clock starts before vendor detection and stops after the import plan has been prepared and committed into a domain study. Filesystem pages may already be cached. Generated inputs, interpreter launch and dependency startup are excluded. One area call computes all three bipolar bands on the original mesh with no distance restriction. Each area is checked against an independently implemented cross-product sum over qualifying triangles. `ru_maxrss` measures the lifetime high-water mark of the whole Python process sampled before and after parsing and after analysis. This includes the interpreter and libraries. The five replicate values, the number and total logical bytes of the source files and each low-voltage area appear in `maps.csv`.

## Signal store

Each workload writes a single synthetic recording of 2,500, 10,000, 40,000 or 160,000 float32 samples in 16 channels (fixed-seed Gaussian noise). The application writes Zstandard-compressed Parquet locally. One preliminary projected read is checked for exact equality, units and channel order. The median of five subsequent warm reads of two full channels is recorded per fresh worker. Byte counts are file lengths. Compression of this signal model need not match real recordings. Results appear in `signals.csv`.

## Database

The embedded database experiment uses PostgreSQL as compiled by PGlite. A fresh persistent NodeFS database is created at each vendor/size. The runner compiles the application's SQLAlchemy schema for PostgreSQL, including its indexes, and obtains values from the application's study, map and point converters. A bulk fixture loader writes those rows. Stored vertices, triangle indices and bipolar values are checked after closing and reopening the database. Storage is the increase above the empty-schema baseline in the sum of PostgreSQL table relation sizes, including indexes and TOAST. This omits WAL, the server's own catalogues, separately stored waveforms, backups and replication.

A study-specific catalogue query uses the map listing's grouped point count. An indexed lookup retrieves one point's position and measurement fields. Queries are warm, sequential and in-process; Node wall times include result decoding. Five blocks of five calls are reported as block medians in `database_maps.csv`. In a second experiment the smallest EnSite study is copied into separate study/map rows until the catalogue contains 1, 16 and 64 studies. The repeated records test catalogue growth, not biological diversity. The database is analysed at each checkpoint before a single study listing is timed. See `database_catalogue.csv`.

To measure the production ORM against a separately provisioned native PostgreSQL server, set `PULSE_BENCH_DATABASE_URL` to a dedicated benchmark database and run `python tools/benchmark_scaling.py --with-postgres --out native-results`. Each worker creates a uniquely named schema, inserts its domain study through `persist_study`, validates round-trip contents and removes that schema when finished. Output includes commit time, warm per-study listing and full map reconstruction with measurement points. This separate configuration does not measure HTTP transfer, authenticated route overhead or concurrent throughput.

