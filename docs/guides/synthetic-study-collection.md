This exercise starts with an empty PostgreSQL database and finishes with two OpenEP MATLAB files and a JSON table of interval areas. It uses the synthetic exports shipped with the revision source. The two exports describe the same generated surface at different decimal precision. The numerical targets below were calculated independently from the public fixture bytes. The unchanged Python example passed on file-backed embedded PostgreSQL 18.3 and on the SQLite test configuration. A native Docker deployment is documented below. The reference run used PGlite 0.5.7 and retained all 64 points per vendor across a database restart.

# Install the revision and initialize a disposable database

Run the following in the root of the unpacked revision source on macOS or Linux. Docker must be running. Use a fresh shell and keep the same shell for all commands. A disposable PostgreSQL 16 container avoids name collisions with existing studies. The container stores its database in a temporary filesystem; stopping it discards only this exercise database.

```bash
set -e
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[server]'
export R1_RUN_DIR="$(mktemp -d)"
export R1_PG_PASSWORD="$(python -c 'import secrets; print(secrets.token_hex(24))')"
R1_PG_ID=$(docker run -d --rm --tmpfs /var/lib/postgresql/data -e POSTGRES_DB=synthetic_r1 -e POSTGRES_USER=synthetic -e POSTGRES_PASSWORD="$R1_PG_PASSWORD" -p 127.0.0.1::5432 postgres:16-alpine)
trap 'docker stop "$R1_PG_ID" >/dev/null' EXIT
for i in $(seq 1 60); do
  if docker exec "$R1_PG_ID" pg_isready -U synthetic -d synthetic_r1 >/dev/null; then break; fi
  sleep 1
done
docker exec "$R1_PG_ID" pg_isready -U synthetic -d synthetic_r1
R1_PG_PORT=$(docker port "$R1_PG_ID" 5432/tcp | head -n 1 | awk -F: '{print $NF}')
export PULSE_EP_DATABASE_URL="postgresql://synthetic:$R1_PG_PASSWORD@127.0.0.1:$R1_PG_PORT/synthetic_r1"
export PULSE_EP_ENV_FILE="$R1_RUN_DIR/revision.env"
pulse-ep-init --non-interactive --database-url "$PULSE_EP_DATABASE_URL" --env-file "$PULSE_EP_ENV_FILE" --waveform-dir "$R1_RUN_DIR/waves" --drop-dir "$R1_RUN_DIR/drop" --admin-user synthetic-admin
```

# Import and verify both stored maps

Run `python examples/python/verify_synthetic_collection.py` from the source root. The script reopens the stored maps, checks independent reference areas and reads both exported MAT files.

# Expected results

| Fixture | Vertices | Faces | Recorded points | Faces in [0, 0.5) mV | Interval area (cm²) | Total surface (cm²) |
|---|---:|---:|---:|---:|---:|---:|
| CARTO 3 | 962 | 1,920 | 64 | 30 | 2.5683031424 | 99.7603908704 |
| EnSite X | 962 | 1,920 | 64 | 30 | 2.5681827810 | 99.7594558211 |

Coordinates in the CARTO file are rounded to three decimals in millimetres. The EnSite fixture retains four. Exact cross-vendor equality of the resulting areas would therefore be the wrong acceptance test. For this fixture all vertex values are finite and the analysis uses the native mesh without a measurement-distance cutoff. The two-bin call assigns a face at exactly 0.5 mV to the second interval.

The underlying EnSite fixture is intentionally generated as bipolar voltage, which is explicit in the revised fixture filename. Generic clinical DIF arrays require independent quantity evidence before an electrical unit can be assigned. Candidate changes to the synthetic header counts and filename preserve the coordinate, connectivity and voltage payloads tested here.

The two MATLAB files and `results.json` can be retained in `synthetic-results/`. Exiting the shell stops the disposable database. The temporary initializer configuration and waveform directory are local to this exercise.
