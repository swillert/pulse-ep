# Scaling benchmark

`tools/benchmark_native.py` measures import, storage, memory and response time of
pulse-ep on a PostgreSQL server, through the application's own code paths. It
generates its inputs from the redistributable fixtures in `tests/fixtures/synthetic`;
no vendor export and no patient data are involved. The memory columns need Linux
(`/proc`).

```sh
# a role that may CREATE DATABASE; the run creates pulse_perf_<run id>_* and drops them
export PULSE_BENCH_DATABASE_URL=postgresql+psycopg2://user@localhost:5432/postgres
python tools/benchmark_native.py --quick --out /tmp/quick                    # about 2 min
python tools/benchmark_native.py --out publication/performance/results       # full run
python publication/performance/plot_performance.py publication/performance/results
```

Run it from the checkout or from a directory that holds no Python files: the server
and the import commands are started with `python -m`, which puts the working
directory on the module path.

## What is measured

| Series | Quantity |
| --- | --- |
| Import | decode (vendor files to an in-memory study), write (`persist_study` to PostgreSQL including the commit), import = decode + write, each in a process started for the run and against a new database |
| Import command | `pulse-ep-import-carto` and `pulse-ep-import-ensite` as one child process: wall time and peak resident memory of the whole process |
| Storage | growth of `pg_total_relation_size` over the tables of the schema (heap, indexes, TOAST), and of `pg_database_size` |
| Memory | resident set before decoding, resident high-water mark after decoding and after the write |
| REST | study list, map list, point page, raw map, OpenEP export and the area route with and without the 5 mm mask, through gunicorn with an authenticated account; the first request after server start is reported apart from the timed ones |
| Area without database | `EPMap.calculate_areas_for_intervals` on decoded arrays, for the three area rules |
| Collection, maps per study, concurrency | list and area routes as the number of studies or maps grows, and under parallel clients |
| Signals | import of per-point ECG windows, and the Parquet store alone |

The synthetic maps have 962, 3,970, 16,130 and 65,026 vertices per vendor; acquisition
points grow with the vertices. Every column of every output file is defined in
[`publication/performance/README.md`](https://github.com/swillert/pulse-ep/blob/main/publication/performance/README.md),
which also describes the run archived with release 0.7.0 (host, PostgreSQL settings,
library versions) and its limits: one run on one host, client, server and database on
the same machine.

`tests/test_benchmark_native.py` runs the quick mode against a server when
`PULSE_EP_TEST_DATABASE_URL` is set.

## Earlier embedded-database benchmark

`tools/benchmark_scaling.py`, `tools/benchmark_postgres_storage.py` and
`publication/plot_scaling.py` belong to an earlier benchmark. It timed decoding only
and measured storage in PGlite, a build of PostgreSQL that runs inside a Node.js
process with a single connection. Its figures do not describe a PostgreSQL server and
are not used in the article for release 0.7.0. The tools remain in the source tree
because `tests/test_scaling_benchmark.py` exercises the decode path through them.
