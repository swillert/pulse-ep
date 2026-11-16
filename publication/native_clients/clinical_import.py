"""Time the import command on local exports and measure what each adds to PostgreSQL.

    python clinical_import.py --server-url postgresql+psycopg2://user@host:5432/postgres \\
           --repeats 3 --output clinical_import.json carto=/path/to/export ensite=/path/to/export

For every export and repeat the script creates a database, initialises it with
``init_db`` (the function the server calls at start), runs
``python -m pulse_ep.cli.import_carto`` or ``import_ensite`` as one child process
and drops the database. It records wall time, the child's peak resident memory
(``ru_maxrss`` from ``wait4``), the growth of ``pg_total_relation_size`` summed
over the tables of schema ``public``, the growth of ``pg_database_size`` and the
row counts. Exports are identified in the output by their position on the command line
(``input``), vendor and counts.
No path, name or identifier is written.
"""

import argparse
import json
import os
import platform
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from benchmark_native import _growth, _sizes, libpq_dsn, with_database  # noqa: E402

MODULES = {"carto": "pulse_ep.cli.import_carto", "ensite": "pulse_ep.cli.import_ensite"}
INIT = "from pulse_ep.core.database import create_db_engine, init_db; import os; e = create_db_engine(os.environ['PULSE_EP_DATABASE_URL']); init_db(e); e.dispose()"


def one_run(server_url, vendor, path, scratch):
    import psycopg2

    name = f"pulse_clin_{secrets.token_hex(5)}"
    admin = psycopg2.connect(libpq_dsn(server_url))
    admin.autocommit = True
    admin.cursor().execute(f'CREATE DATABASE "{name}"')
    url = with_database(server_url, name)
    env = {
        **os.environ,
        "PULSE_EP_DATABASE_URL": url,
        "PULSE_EP_ENV_FILE": os.devnull,
        "PULSE_EP_JWT_SECRET_KEY": secrets.token_hex(32),
        "PULSE_EP_WAVEFORM_STORE_DIR": str(Path(scratch) / name),
    }
    try:
        subprocess.run([sys.executable, "-c", INIT], env=env, check=True, capture_output=True)
        connection = psycopg2.connect(libpq_dsn(url))
        connection.autocommit = True
        before = _sizes(connection)
        command = [sys.executable, "-m", MODULES[vendor], "--input", str(path)]
        start = time.perf_counter()
        child = subprocess.Popen(
            command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        _, status, usage = os.wait4(child.pid, 0)
        wall = time.perf_counter() - start
        if os.waitstatus_to_exitcode(status):
            raise RuntimeError(f"import of export ({vendor}) failed")
        after = _sizes(connection)
        cursor = connection.cursor()
        cursor.execute("SELECT count(*), coalesce(sum(cardinality(vertices) / 3), 0) FROM epmaps")
        maps, vertices = cursor.fetchone()
        connection.close()
    finally:
        admin.cursor().execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()
    growth = _growth(before, after)
    return {
        "wall_s": wall,
        "user_cpu_s": usage.ru_utime,
        "system_cpu_s": usage.ru_stime,
        "peak_rss_mib": usage.ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024),
        "rel_growth_bytes": growth["rel_growth_bytes"],
        "db_growth_bytes": growth["db_growth_bytes"],
        "maps": int(maps),
        "vertices_all_maps": int(vertices),
        "rows": {
            table: after["tables"][table]["rows"] - before["tables"].get(table, {"rows": 0})["rows"]
            for table in ("studies", "epmaps", "measurement_points")
        },
        "table_growth_bytes": {
            table: sizes["total_bytes"]
            for table, sizes in growth["tables"].items()
            if sizes["total_bytes"]
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("exports", nargs="+", help="vendor=path, vendor is carto or ensite")
    parser.add_argument("--server-url", required=True, help="role that may CREATE DATABASE")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    import psycopg2

    import pulse_ep

    connection = psycopg2.connect(libpq_dsn(args.server_url))
    cursor = connection.cursor()
    cursor.execute("SHOW server_version")
    server = cursor.fetchone()[0]
    connection.close()

    results = []
    with tempfile.TemporaryDirectory(prefix="pulse-ep-clin-") as scratch:
        for position, item in enumerate(args.exports, start=1):
            vendor, _, path = item.partition("=")
            runs = [one_run(args.server_url, vendor, path, scratch) for _ in range(args.repeats)]
            first = runs[0]
            for run in runs[1:]:
                if (run["maps"], run["rows"]) != (first["maps"], first["rows"]):
                    raise RuntimeError("repeats of one export stored different row counts")
            results.append(
                {
                    "input": position,
                    "vendor": vendor,
                    "maps": first["maps"],
                    "vertices_all_maps": first["vertices_all_maps"],
                    "rows": first["rows"],
                    "repeats": len(runs),
                    "wall_s_median": statistics.median(r["wall_s"] for r in runs),
                    "wall_s_min": min(r["wall_s"] for r in runs),
                    "wall_s_max": max(r["wall_s"] for r in runs),
                    "peak_rss_mib_median": statistics.median(r["peak_rss_mib"] for r in runs),
                    "rel_growth_bytes": sorted({r["rel_growth_bytes"] for r in runs}),
                    "db_growth_bytes": sorted({r["db_growth_bytes"] for r in runs}),
                    "table_growth_bytes_first_run": first["table_growth_bytes"],
                    "runs": [
                        {k: r[k] for k in ("wall_s", "user_cpu_s", "system_cpu_s", "peak_rss_mib")}
                        for r in runs
                    ],
                }
            )
    out = {
        "what": "import command as one child process, one new database per run; waveforms not imported",
        "pulse_ep_version": pulse_ep.__version__,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "system": f"{platform.system()} {platform.release()}",
        "postgresql": server,
        "exports": results,
    }
    args.output.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
