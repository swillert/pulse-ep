# Synthetic study collection: from an empty database to exported results

This exercise starts with an empty PostgreSQL database and finishes with two
OpenEP MATLAB files and a JSON table of interval areas. It uses the two
synthetic exports shipped in `tests/fixtures/synthetic/` — one CARTO 3, one
EnSite X — which describe the same generated surface at different decimal
precision. Nothing in it is clinical data.

The steps are: install, initialise the database (`pulse-ep-init`), queue,
review-plan and commit both exports, reopen the stored maps, compute an
interval area, and export each map for OpenEP. The script compares the
interval area the stored map yields with a calculation of its own on the
stored vertices and triangles, and with the reference values in the table
below.

For release 0.7.0 the exercise was run from the unpacked source archive in a
fresh virtual environment against a PostgreSQL 16 server installed on the
host. `tests/test_synthetic_collection_example.py` repeats it, and compares
the output with the table on this page, whenever `PULSE_EP_TEST_DATABASE_URL`
is set (see [Installation](../getting-started/installation.md#verify-the-installation)).

## Install and initialise a disposable database

Run the following in the root of the source tree on macOS or Linux, in one
shell. The block starts a disposable PostgreSQL 16 container with Docker; its
database lives in a temporary filesystem and is discarded when the shell
exits.

```bash
set -e
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[server]'
export EXAMPLE_RUN_DIR="$(mktemp -d)"
export EXAMPLE_PG_PASSWORD="$(python -c 'import secrets; print(secrets.token_hex(24))')"
EXAMPLE_PG_ID=$(docker run -d --rm --tmpfs /var/lib/postgresql/data -e POSTGRES_DB=synthetic -e POSTGRES_USER=synthetic -e POSTGRES_PASSWORD="$EXAMPLE_PG_PASSWORD" -p 127.0.0.1::5432 postgres:16-alpine)
trap 'docker stop "$EXAMPLE_PG_ID" >/dev/null' EXIT
for i in $(seq 1 60); do
  if docker exec "$EXAMPLE_PG_ID" pg_isready -U synthetic -d synthetic >/dev/null; then break; fi
  sleep 1
done
docker exec "$EXAMPLE_PG_ID" pg_isready -U synthetic -d synthetic
EXAMPLE_PG_PORT=$(docker port "$EXAMPLE_PG_ID" 5432/tcp | head -n 1 | awk -F: '{print $NF}')
export PULSE_EP_DATABASE_URL="postgresql://synthetic:$EXAMPLE_PG_PASSWORD@127.0.0.1:$EXAMPLE_PG_PORT/synthetic"
export PULSE_EP_ENV_FILE="$EXAMPLE_RUN_DIR/example.env"
pulse-ep-init --non-interactive --database-url "$PULSE_EP_DATABASE_URL" --env-file "$PULSE_EP_ENV_FILE" --waveform-dir "$EXAMPLE_RUN_DIR/waves" --drop-dir "$EXAMPLE_RUN_DIR/drop" --admin-user synthetic-admin
```

**Without Docker**, leave out the lines from `EXAMPLE_PG_PASSWORD` to
`EXAMPLE_PG_PORT` and point `PULSE_EP_DATABASE_URL` at an empty database of
your own, for example:

```bash
createdb synthetic_example
export PULSE_EP_DATABASE_URL="postgresql://$USER@localhost:5432/synthetic_example"
```

`pulse-ep-init` writes the settings file with a generated signing key,
applies the migrations, seeds the colormaps, creates the administrator and
prints its generated password once.

## Import and verify both stored maps

```bash
python examples/python/verify_synthetic_collection.py
```

The script queues each export, prepares and commits its import plan, reads
the stored map back in a new session, checks the counts and the interval
area, writes `synthetic-results/carto.mat`, `synthetic-results/ensite.mat`
and `synthetic-results/results.json`, and prints the table as JSON. `--out`
names another directory. A second run finds both studies in the database and
adds nothing.

## Expected results

| Fixture | Vertices | Faces | Recorded points | Faces in [0, 0.5) mV | Interval area (cm²) | Total surface (cm²) |
|---|---:|---:|---:|---:|---:|---:|
| CARTO 3 | 962 | 1,920 | 64 | 30 | 2.5683031424 | 99.7603908704 |
| EnSite X | 962 | 1,920 | 64 | 30 | 2.5681827810 | 99.7594558211 |

Coordinates in the CARTO file are rounded to three decimals in millimetres;
the EnSite X fixture retains four. Equal areas across the two vendors would
therefore be the wrong acceptance test. All vertex values of this fixture are
finite, and the analysis uses the stored mesh without a measurement-distance
cutoff and the `triangle_mean` rule. The two-bin call assigns a face whose
mean is exactly 0.5 mV to the second interval.

The EnSite X fixture is `Contact_Mapping_Model-bipolar.xml`: its file name
states the quantity, and the field is stored as `voltage_bipolar` in mV. How
the quantity of a DIF surface field is settled when the name says nothing is
described in the [EnSite X guide](ensite-import.md).

The two MATLAB files and `results.json` remain in `synthetic-results/`.
Exiting the shell stops the disposable container. The settings file and the
waveform and drop directories are in `$EXAMPLE_RUN_DIR`.
