# Performance on a PostgreSQL server

`tools/benchmark_native.py` measures pulse-ep on a PostgreSQL server through the
application's own code paths. This directory holds its output for the SoftwareX
revision (`results/`), the figures (`figures/`) and two helper scripts.

```sh
# a role that may CREATE DATABASE; the run creates pulse_perf_<run id>_* and drops them
export PULSE_BENCH_DATABASE_URL=postgresql+psycopg2://user@localhost:5432/postgres
python tools/benchmark_native.py --out publication/performance/results          # full run
python tools/benchmark_native.py --quick --out /tmp/quick                       # about 2 min
python publication/performance/plot_performance.py publication/performance/results
python publication/performance/compare_with_r1.py <first-round performance dir> publication/performance/results
PULSE_EP_TEST_DATABASE_URL=$PULSE_BENCH_DATABASE_URL pytest tests/test_benchmark_native.py
```

Run it from the checkout or another directory that holds no Python files: the server and
the import commands are started with `python -m`, which puts the working directory on the
module path.

Requirements: an installed pulse-ep with the `server` extra, a source checkout (the
synthetic exports are generated from `tests/fixtures/synthetic` with
`tools/make_synthetic_fixtures.py`), Linux for the memory columns (`/proc`).
No vendor export and no patient data are involved.

## The run archived here

| | |
| --- | --- |
| Run | `4e600d66`, 15 November 2026, full mode, `--quiet-wait 300 --verbose` |
| Duration | 2,329 s (38.8 min): setup 19 s, import 352 s, import command 129 s, REST 1,163 s, concurrency 90 s, collection 382 s, signals 194 s. 300 s of it were spent waiting for other work on the host to stop |
| Software | git commit `3b6eefd` (version string `0.6.0+softx.r1.1`), installed as a copy into its own virtual environment; SHA-256 over its 77 Python files `f5e934c8...607ca6`; `tools/benchmark_native.py` SHA-256 `fb3f52e5...ccfef0c85` |
| Host | virtual machine, 2 logical CPUs (Intel Xeon, 2.10 GHz), 7.8 GiB RAM, Ubuntu 24.04.5, Linux 6.18; client, server and database on this one machine |
| PostgreSQL | 16.15, distribution defaults: `shared_buffers` 128 MB, `fsync` on, `synchronous_commit` on, `full_page_writes` on, `work_mem` 4 MB, `autovacuum` on, `jit` on, block size 8,192, `default_toast_compression` pglz |
| Libraries | Python 3.13.18, SQLAlchemy 2.0.57, psycopg2-binary 2.9.13, NumPy 2.5.3, SciPy 1.18.1, pyarrow 25.0.1, Flask 3.1.3, gunicorn 23.0.0 |

All of this is in `results/environment.json`.

**The host was shared.** Other jobs ran on the machine during parts of the run. Every
measurement carries `host_busy_before_fraction`. Started on a busy host (value above
0.25): 2 of 40 import runs, 0 of 24 import-command runs, 4 of 72 request series of
the map-size sweep, 5 of 12 request series of the collection sweep, 3 of 4 of the
maps-per-study sweep, all 9 signal imports and their 6 request series. Storage
figures are not affected. Times of the flagged series are upper estimates.

**Run-to-run agreement.** A first run on the same host (`e2697dec`,
`results/aborted_run_e2697dec.log`) stopped in the concurrency step because of a fault
in the benchmark's client, since corrected; its log has the decode and write time of
every import run and the warm median of every request series of the map-size sweep.
Ratio of its medians to those of the archived run: decode 0.96 to 1.23 (8 cells),
write 0.93 to 1.21, import command 0.91 to 1.55, warm request medians 0.57 to 1.62
(72 series). Times from this host are therefore good to about two
significant figures at best, and single request medians to within a factor of 1.6.

**Reduced relative to the plan** (to stay within about 45 minutes on this host):

* `piecewise_linear` and `openep` over REST at 16,130 vertices only (computation time
  for all methods at all sizes is in `area_in_memory.csv`);
* 10 instead of 30 timed requests for the six series whose requests take longer than
  1.5 s: raw map (both forms) and OpenEP export at 65,026 vertices, both vendors;
* the import command with three instead of five runs per cell;
* the signal sweep stops at 256 windows of 16 channels;
* the collection uses copies of the smallest EnSite study only;
* the concurrency point at 16,130 vertices only;
* the `pulse-ep-server` entry point (Flask development server) was not measured;
  `--server flask` selects it.

Files: `results/*.csv` raw rows, `results/summary.json`, `results/environment.json`,
`results/run.log`, `results/summary_table.md`, `results/manuscript_numbers.md` and
`.tex` (every number for the text with its `summary.json` key),
`results/comparison_with_r1.json` and `.md` (side by side with the first round),
`figures/*.pdf` and `.png`.

## Workload

The generator and the sizes are those of the first revision round, so that results
can be set side by side.

| Size | Vertices | Triangles | Acquisition points | CARTO files | EnSite files |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 962 | 1,920 | 64 | 131 | 2 |
| 2 | 3,970 | 7,936 | 256 | 515 | 2 |
| 3 | 16,130 | 32,256 | 1,024 | 2,051 | 2 |
| 4 | 65,026 | 130,048 | 4,096 | 8,195 | 2 |

Each vendor pair encodes the same closed synthetic surface and bipolar voltage field.
Vertices and acquisition points grow together (a factor of four per size), so a
"per vertex" statement is a statement about this joint growth. One export holds one
study with one map. Size 3 is the size nearest to a clinical map (the manuscript's
clinical example has 13,545 vertices and 941 points) and is called "clinical-size"
below; it is synthetic.

Further series:

* **Collection.** 1, 16, 64 and 256 studies in one database, each a copy of the size-1
  EnSite study under its own name, written one after another by `persist_study`.
  Studies and maps grow together (one map per study).
* **Maps per study.** One study with 1, 4, 16 or 64 copies of the size-1 EnSite map.
* **Signals through the import.** The size-2 CARTO export with 16, 64 or 256 per-point
  ECG windows (2,500 samples by 16 channels, integers from fixed-seed Gaussian noise,
  one window per point). The package generator writes no signal files; the benchmark
  adds them in the layout used by the importer's own tests
  (`tests/test_carto_signal.py`). In clinical CARTO exports several points share one
  window and a window has more channels; neither is modelled here.
* **Signal store alone.** One recording of 2,500 to 160,000 samples by 16 channels
  written to and read from the Parquet store (the first round's series, unchanged).

## What each quantity is

Every measurement runs in a process started for it (`subprocess`, i.e. fork and exec
of a new interpreter). Numerical libraries are limited to one thread in these
processes (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`), as in the first round;
the server process is not limited.

### Import (`import_runs.csv`, `import_tables.csv`)

One row per run; each run has its own new database, a copy of a template that
`pulse_ep.core.database.init_db` initialised (the function the server calls at start)
and that holds one read-only account.

| Column | Definition |
| --- | --- |
| `startup_s` | Process creation until the pulse-ep modules are imported. Not part of any other column. |
| `connect_ms` | Creating the engine and the first database connection. Not part of `write_ms`. |
| `decode_ms` | `source_for`, `detect_vendor`, `prepare_plan`, `commit_plan`: vendor files to an in-memory study. No database. File contents may come from the page cache. |
| `write_ms` | `persist_study(session, study)` including its commit: in-memory study to PostgreSQL through SQLAlchemy and psycopg2. |
| `import_ms` | `decode_ms + write_ms`. This is the sequence `ingest_queue.commit_job` runs; the job bookkeeping rows of the queue are not written. |
| `decode_cpu_ms`, `write_client_cpu_ms` | CPU time of the measuring process over the same intervals (the PostgreSQL backend's CPU time is not included). |
| `reload_with_points_ms`, `reload_without_points_ms` | `EPMapModel.to_epmap(...)` from the database, median of the second and third call; `..._first_ms` is the first call. Every map-level REST route starts with this step. |
| `rss_before_mib` | Resident set (VmRSS) after imports and the first database connection, before decoding: interpreter, libraries, connection. |
| `hwm_after_decode_mib`, `hwm_after_write_mib` | Resident high-water mark (VmHWM) of the process after decoding and after the write. Whole process. |
| `hwm_at_start_mib`, `ru_maxrss_at_start_mib`, `ru_maxrss_after_write_mib` | Recorded to show that `ru_maxrss` starts at the launching process's mark on Linux and VmHWM does not. Not used for any result. |
| `rel_growth_bytes` | Sum of `pg_total_relation_size` over the tables of schema `public` after the commit minus the same sum before. Heap, indexes, TOAST, free-space and visibility maps. No vacuum is run. |
| `db_growth_bytes` | `pg_database_size` after minus before. |
| `host_busy_before_fraction` | Share of all CPUs that was busy in the half second before the run started. Above 0.25 means other work was running on the host. With `--quiet-wait S` the benchmark waits up to 8 s per measurement, and S seconds in total, for the value to fall below 0.25. |
| `host_cpu_busy_fraction` | Share of all CPUs busy while the run lasted (the run itself included). |
| `independent_low_voltage_cm2` | 0-0.5 mV area from a cross-product sum over triangles, used to check the library result. |

`import_tables.csv` gives, per run and table, `total_bytes`
(`pg_total_relation_size`), `heap_bytes` (`pg_relation_size`), `index_bytes`
(`pg_indexes_size`), `toast_and_aux_bytes` (the remainder) and `rows`; the values are
growth over the template.

In `summary.json`, `rss_attributable_to_decode_mib` is `hwm_after_decode_mib -
rss_before_mib` and `rss_attributable_to_import_mib` is `hwm_after_write_mib -
rss_before_mib`, per run.

### Area computation without database (`area_in_memory.csv`)

`EPMap.calculate_areas_for_intervals` on the decoded arrays for the three bands
0-0.5, 0.5-1.5 and 1.5-3.0 mV, for each method (`triangle_mean`, `piecewise_linear`,
`openep`) with no mask and with the 5 mm mask. `phase=first` is the first call of
that variant in the process, `phase=warm` the ten following calls. The variant
`triangle_mean`, no mask is called first; its first call is what the first round
reported as "area_ms". The first calls of the other variants follow it in the same
process and are not cold in the same sense.

### Import command (`cli_runs.csv`, `cli_tables.csv`)

`python -m pulse_ep.cli.import_carto --input <export>` and
`python -m pulse_ep.cli.import_ensite --input <export>` (the console scripts
`pulse-ep-import-carto` and `pulse-ep-import-ensite`) as one child process.

| Column | Definition |
| --- | --- |
| `wall_s` | From starting the command to its exit: interpreter start, imports, decoding, writing. |
| `peak_rss_mib` | `ru_maxrss` of that child as returned by `wait4`. The launching wrapper imports only the standard library and psycopg2 (`wrapper_hwm_mib`), so the inherited mark is below the child's own. |
| `user_cpu_s`, `system_cpu_s` | CPU time of the child. |

The CARTO command is a different code path from `persist_study`: it also fills the
legacy table `ep_map_points`. Its storage is therefore reported separately.

### REST (`rest_calls.csv`, `rest_series.csv`, `server_memory.csv`)

Server: `python -m gunicorn --bind 127.0.0.1:<port> --workers 2 --threads 4 --timeout 120
pulse_ep.server.app:app`, the command of the project's `Dockerfile`. Client: a separate
process using `http.client` on one keep-alive connection per series, HTTP/1.1 over
loopback TCP, no TLS. A read-only account's token is obtained through `/login_user`
from an earlier server instance with the same signing key.

For each series in the full run the server is started anew and declared ready when
the unauthenticated index page has answered four times (the Dockerfile's health
check; no database access). Then:

| `phase` | Definition |
| --- | --- |
| `first` | The first API request this server instance receives (`server_fresh=1`). Includes creating the engine, the database connection and any modules a route imports on first use. In `--quick` runs the server is kept between series and only the first series of a database is of this kind (`server_fresh=0` otherwise). |
| `warmup` | Three further requests, not reported (one for a slow series, see below). |
| `warm` | 30 further requests on the same connection. A series whose first warm-up request takes more than 1.5 s is limited to 10 (`warm_calls` in `rest_series.csv`). |

`ms` runs from sending the request to the last byte of the response body. JSON is
parsed after the clock has stopped. `bytes` is the body length. Responses are checked
after timing: areas against the values computed on the decoded arrays (relative
tolerance 2e-7), counts of vertices, faces and points against the generator.

| `route` | Request |
| --- | --- |
| `study_list` | `GET /list_studies` |
| `map_list` | `GET /list_epmaps_in_study/<study>` |
| `points_page` | `GET /epmaps/<map>/points?limit=500` |
| `raw_map_all` | `GET /get_mesh_data?representation=raw&map_id=<map>` |
| `raw_map_mesh_fields` | the same with `&include=mesh,fields` |
| `openep_export` | `GET /epmaps/<map>/openep` |
| `area\|<method>\|<mask>` | `POST /calculate_areas_for_intervals` with three bands, `distance` null or 5 |
| `waveform_list`, `waveform_download` | `GET /epmaps/<map>/waveforms`, `GET /waveforms/<id>/download` (signal series) |

All sizes are measured with `triangle_mean`; the other two methods are measured over
REST at size 3 only. Their computation time at every size is in `area_in_memory.csv`.

`server_memory.csv`: after each series, VmRSS and VmHWM of the gunicorn master and of
each worker process. `server_rss_sum_mib` in `summary.json` is the sum of VmRSS over
the three processes; shared pages are counted once per process, so it is an upper
bound of the memory the server occupies. `server_worker_hwm_max_mib` is the larger
worker high-water mark.

### Concurrency (`concurrency_calls.csv`, `concurrency_runs.csv`)

Size 3, area route (`triangle_mean`, 5 mm mask), a newly started server, 1, 4 and 16
client threads in one client process, each with its own connection. Every client sends
one untimed request, then all start together and send 32, 8 and 4 timed requests each.
`ms` is per request, `throughput_per_s` the number of timed requests over the time
from the common start to the last response.

### Collection and maps per study (`collection.csv`, `collection_writes.csv`, `maps_per_study.csv`)

`rel_growth_bytes` is cumulative over the template, in three independent databases.
`collection_writes.csv` has `write_ms` of every single `persist_study` call. At each
size, study list, map list of the first study and the masked area request on its map
are measured over REST in the first database.

### Signals (`signal_import.csv`, `signal_store.csv`)

`signal_import.csv`: decode with waveforms selected in the plan, `persist_study`,
then `ingest_waveforms` (`waveform_ingest_ms`: reading the vendor text files,
writing one Parquet file per window, building one row per point) and adding and
committing the rows (`waveform_commit_ms`). `parquet_bytes` is the sum of file
lengths, `source_signal_bytes` that of the vendor text files,
`float64_sample_bytes` the size of the samples as 8-byte numbers.
`waveforms_table_growth_bytes` is the growth of the `waveforms` table.
`signal_store.csv`: as in the first round, with `read_two_channels_warm_ms` the
median of five reads after a first one.

### `summary.json`

Derived from the CSV files only (`python tools/benchmark_native.py --summarise
<results>` rebuilds it). Fresh-process replicates are summarised as median, minimum
and maximum with `n`; warm request series as median with the 5th and 95th percentile
(linear interpolation), minimum, maximum and `n`. Storage entries list every distinct
value found over the independent databases.

`fits` holds least-squares fits of the medians against the size variable, with the
fitted values and the residual at every point. They describe the four (or three)
measured sizes and say nothing outside `valid_range_x`. Four points do not support a
confidence interval and none is given.

## What was not measured

* No network: client, server and database run on one host; the client reaches the
  server over the loopback interface. No TLS, no reverse proxy.
* One host, one configuration of PostgreSQL (the settings are in `environment.json`).
* Synthetic exports only. One map per study; a clinical study has several maps and
  per-map scalar fields that this generator does not produce.
* Cache state is not controlled: operating-system page cache and PostgreSQL buffers
  are whatever the preceding steps left. `first` requests are cold with respect to
  the server process, not with respect to the database or the file system.
* No write-ahead log volume, no backup size, no replication.
* No vacuum: sizes are those directly after the commit.
* The import queue's own bookkeeping (`import_jobs` rows) and the browser client.
* Concurrent imports, and requests during an import.
* Clinical exports. The figures of the first round that rest on clinical exports
  cannot be reproduced from this directory.
