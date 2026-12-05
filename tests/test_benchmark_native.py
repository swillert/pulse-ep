"""The PostgreSQL benchmark: its statistics, its memory measure, and one quick run.

The quick run needs a PostgreSQL server and a role that may create databases; it
runs when ``PULSE_EP_TEST_DATABASE_URL`` is set and is skipped otherwise.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
SCRIPT = TOOLS / "benchmark_native.py"


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    import benchmark_native

    return benchmark_native


def test_percentiles_use_linear_interpolation(bench):
    values = [4, 1, 3, 2]
    assert bench.percentile(values, 50) == 2.5
    assert bench.percentile(values, 0) == 1 and bench.percentile(values, 100) == 4
    assert bench.percentile(list(range(101)), 5) == 5
    described = bench.describe(values, percentiles=True)
    assert described["n"] == 4 and described["min"] == 1 and described["max"] == 4
    assert described["p05"] == pytest.approx(1.15) and described["p95"] == pytest.approx(3.85)


def test_fits_report_their_residuals_and_range(bench):
    x = [962, 3970, 16130, 65026]
    power = bench.power_fit(x, [3.0 * v**1.25 for v in x])
    assert power["b"] == pytest.approx(1.25) and power["c"] == pytest.approx(3.0)
    assert max(abs(r) for r in power["relative_residual"]) < 1e-9
    assert power["valid_range_x"] == [962, 65026]
    linear = bench.linear_fit(x, [100.0 + 2.0 * v for v in x])
    assert linear["a"] == pytest.approx(100.0) and linear["b"] == pytest.approx(2.0)
    assert max(abs(r) for r in linear["residual"]) < 1e-6
    assert len(linear["observed"]) == len(linear["fitted"]) == 4


def test_urls_for_the_driver_and_for_libpq(bench):
    url = "postgresql://user:secret@db.example:5433/postgres"
    assert bench.with_database(url, "x") == "postgresql+psycopg2://user:secret@db.example:5433/x"
    assert bench.libpq_dsn("postgresql+psycopg2://user@h:1/d") == "postgresql://user@h:1/d"


def test_area_variants_cover_three_methods_with_and_without_mask(bench):
    calls = bench.map_calls(7, 9, [(m, k) for m in bench.METHODS for k in bench.MASKS])
    labels = [c["label"] for c in calls]
    assert len(labels) == len(set(labels)) == 12
    area = [c for c in calls if c["label"].startswith("area|")]
    assert {(c["json"]["method"], c["json"]["distance"]) for c in area} == {
        (m, k) for m in ("triangle_mean", "piecewise_linear", "openep") for k in (None, 5.0)
    }
    assert all(c["json"]["map_id"] == 9 for c in area)


def test_a_fresh_process_does_not_report_its_parent_s_peak(tmp_path):
    """A parent that has touched 300 MiB starts the probe; the probe's own mark stays small.

    ``ru_maxrss`` is reported beside it: on Linux it carries the parent's mark over,
    which is why the benchmark does not use it there. Windows reports the working
    set of the new process, macOS its own ``ru_maxrss``.
    """
    parent = tmp_path / "parent.py"
    parent.write_text(
        "import subprocess, sys\n"
        "block = bytearray(300 * 1024 * 1024)\n"
        "for i in range(0, len(block), 4096):\n"
        "    block[i] = 1\n"
        "out = subprocess.run([sys.executable, sys.argv[1], '--worker', 'rss-probe'],\n"
        "                     capture_output=True, text=True, check=True).stdout\n"
        "print(out.splitlines()[-1])\n"
    )
    out = subprocess.run(
        [sys.executable, str(parent), str(SCRIPT)], capture_output=True, text=True, check=True
    ).stdout
    probe = json.loads(out.splitlines()[-1])
    expected = {"linux": "/proc/self/status", "win32": "GetProcessMemoryInfo"}
    assert probe["source"] == expected.get(sys.platform, "getrusage")
    assert probe["hwm_mib"] < 100, probe
    assert 0 < probe["rss_mib"] <= probe["hwm_mib"] + 1
    if sys.platform != "win32":
        assert probe["ru_maxrss_mib"] >= probe["hwm_mib"]


def test_a_child_s_own_peak_is_measured(tmp_path, bench):
    """The peak of a child that touches 200 MiB is reported, also behind a venv launcher."""
    script = tmp_path / "touch.py"
    script.write_text(
        "block = bytearray(200 * 1024 * 1024)\n"
        "for i in range(0, len(block), 4096):\n"
        "    block[i] = 1\n"
    )
    with open(tmp_path / "log", "ab") as log:
        code, wall, usage = bench.measured_child([sys.executable, str(script)], log)
    assert code == 0 and wall > 0
    assert usage["peak_rss_mib"] > 200, usage
    if not sys.platform.startswith("linux"):
        # On Linux the mark of this (larger) test process is carried over at exec,
        # which is why the benchmark starts its import commands from a small wrapper.
        assert usage["peak_rss_mib"] < 400, usage
    assert usage["user_cpu_s"] + usage["system_cpu_s"] > 0


@pytest.mark.skipif(
    not os.getenv("PULSE_EP_TEST_DATABASE_URL"), reason="PULSE_EP_TEST_DATABASE_URL is not set"
)
def test_quick_mode_runs_against_postgresql(tmp_path):
    url = os.environ["PULSE_EP_TEST_DATABASE_URL"]
    out = tmp_path / "results"
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--quick", "--out", str(out), "--database-url", url],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert completed.returncode == 0, completed.stdout[-2000:] + completed.stderr[-4000:]
    environment = json.loads((out / "environment.json").read_text())
    summary = json.loads((out / "summary.json").read_text())
    assert environment["mode"] == "quick"
    assert environment["postgresql"]["version"].startswith("PostgreSQL")
    assert environment["source"]["pulse_ep_source_sha256"]

    # decode and write are separate, and import is their sum, in every raw row
    with (out / "import_runs.csv").open(newline="") as stream:
        runs = list(csv.DictReader(stream))
    assert {r["vendor"] for r in runs} == {"carto", "ensite"}
    for row in runs:
        total = float(row["decode_ms"]) + float(row["write_ms"])
        assert float(row["import_ms"]) == pytest.approx(total)
        assert float(row["rss_before_mib"]) <= float(row["hwm_after_write_mib"])
        assert int(row["rel_growth_bytes"]) > 0

    # the same export gives the same relation growth in independent databases
    for vendor in ("carto", "ensite"):
        (cell,) = summary["import"][vendor].values()
        assert cell["rel_growth_bytes"]["n_databases"] == 2
        assert cell["rel_growth_bytes"]["identical_in_all_databases"]
        routes = next(iter(summary["rest"]["map_size"][vendor].values()))
        assert {r for r in routes if r.startswith("area|")} == {
            f"area|{m}|{k}"
            for m in ("triangle_mean", "piecewise_linear", "openep")
            for k in ("none", "5mm")
        }
        for route in routes.values():
            assert route["warm_ms"]["n"] == 5 and route["first_call_ms"] > 0
            assert route["server_rss_sum_mib"] > 0
    assert set(summary["collection"]) == {"1", "4"}
    assert all(v["waveform_rows"] == int(k) for k, v in summary["signal_import"].items())

    # every database the run created is gone again
    import psycopg2

    sys.path.insert(0, str(TOOLS))
    try:
        from benchmark_native import libpq_dsn
    finally:
        sys.path.remove(str(TOOLS))
    connection = psycopg2.connect(libpq_dsn(url))
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT count(*) FROM pg_database WHERE datname LIKE %s",
            (f"pulse_perf_{environment['run_id']}%",),
        )
        assert cursor.fetchone()[0] == 0
    finally:
        connection.close()
