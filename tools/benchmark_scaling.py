#!/usr/bin/env python3
"""Time pulse-ep on synthetic vendor exports. See docs/guides/scaling-benchmark.md.

What the columns of ``maps.csv`` are, and are not:

* ``parse_ms`` is decoding into memory. Nothing is written to a database unless
  ``--with-postgres`` is given, and then the write is the separate ``persist_ms``.
* ``area_ms`` is one call, the first in a fresh process; it includes first-use
  initialisation and is not a warm computation time.
* ``*_peak_mib`` is the resident high-water mark of the whole worker process,
  interpreter and libraries included (``initial_peak_mib`` is that baseline).

``tools/benchmark_native.py`` measures decode, database write, REST requests, memory
and storage on a PostgreSQL server and reports cold and warm calls separately; use
it for any statement about import time, latency or memory.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import numpy as np
from make_synthetic_fixtures import build_carto, build_ensite

ROOT = Path(__file__).resolve().parents[1]
TIERS = ((32, 64), (64, 256), (128, 1024), (256, 4096))
VENDORS = ("carto", "ensite")


def timer(function, *args, **kwargs):
    start = time.perf_counter_ns()
    result = function(*args, **kwargs)
    return (time.perf_counter_ns() - start) / 1e6, result


def peak_mib():
    """Resident high-water mark of this process in MiB.

    On Linux ``ru_maxrss`` is not usable for a worker: exec carries the launching
    process's mark over, and the orchestrator has generated all fixtures in its own
    memory before it starts a worker, so every worker would report at least that
    value. ``VmHWM`` in /proc/self/status belongs to the worker's own address space.
    """
    try:
        with open("/proc/self/status") as stream:
            for line in stream:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    if sys.platform == "win32":  # peak working set of this process
        from benchmark_native import _windows_memory

        return _windows_memory()[1]
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024**2 if sys.platform == "darwin" else 1024)


def write_inputs(directory, tiers):
    fixture = ROOT / "tests" / "fixtures" / "synthetic"
    for resolution, points in tiers:
        dest = directory / str(resolution)
        for vendor, builder in (("carto", build_carto), ("ensite", build_ensite)):
            builder(
                str(fixture / vendor / "synthetic_study"),
                dest,
                resolution=resolution,
                n_points=points,
            )


def decode(directory, vendor):
    from pulse_ep.core.importers.base import commit_plan, detect_vendor, prepare_plan
    from pulse_ep.core.importers.source import source_for

    source = source_for(directory)
    importer = detect_vendor(source)
    if importer is None or importer.name != vendor:
        raise ValueError(f"Expected {vendor} export")
    (study,) = commit_plan(importer, prepare_plan(importer, source), source)
    return study


def independent_areas(epmap, intervals):
    xyz = epmap.vertices
    tri = epmap.triangles
    cross = np.cross(xyz[tri[:, 1]] - xyz[tri[:, 0]], xyz[tri[:, 2]] - xyz[tri[:, 0]])
    cm2 = np.linalg.norm(cross, axis=1) / 200.0
    means = epmap.get_scalar("voltage_bipolar")[tri].mean(axis=1)
    return [
        float(
            cm2[(means >= lo) & ((means < hi) if i + 1 < len(intervals) else (means <= hi))].sum()
        )
        for i, (lo, hi) in enumerate(intervals)
    ]


def pg_benchmark(study, dburl):
    """Query one freshly populated schema; never reuse or drop an existing schema."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from pulse_ep.core.models import Base, EPMapModel, StudyModel, persist_study

    admin = create_engine(dburl)
    if admin.dialect.name != "postgresql":
        raise ValueError("The database benchmark requires PostgreSQL")
    schema = "pulse_bench_" + uuid.uuid4().hex
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    engine = create_engine(dburl, connect_args={"options": f"-csearch_path={schema}"})
    size_sql = text("""SELECT COALESCE(SUM(pg_total_relation_size(c.oid)), 0)
                       FROM pg_class c WHERE relnamespace = to_regnamespace(:schema)
                       AND relkind = 'r'""")
    try:
        Base.metadata.create_all(engine)
        with engine.connect() as conn:
            size_before = int(conn.scalar(size_sql, {"schema": schema}))
            version = conn.exec_driver_sql("SHOW server_version").scalar()
        with Session(engine, expire_on_commit=False) as session:

            def persist():
                record = persist_study(session, study)
                return record.id

            write_ms, sid = timer(persist)

        def list_maps():
            with Session(engine) as session:
                return StudyModel.get_epmap_list_by_id(session, sid)

        ((mid, _, _, count),) = list_maps()
        if count != len(study.epmaps[0].measurement_points):
            raise ValueError("Database point count disagrees with decoded export")

        def retrieve():
            with Session(engine) as session:
                return session.get(EPMapModel, mid).to_epmap(include_points=True)

        recovered = retrieve()
        np.testing.assert_array_equal(study.epmaps[0].vertices, recovered.vertices)
        np.testing.assert_array_equal(study.epmaps[0].triangles, recovered.triangles)
        np.testing.assert_array_equal(
            study.epmaps[0].get_scalar("voltage_bipolar"), recovered.get_scalar("voltage_bipolar")
        )
        if len(recovered.measurement_points) != count:
            raise ValueError("Database round-trip lost points")
        catalogue_ms = float(np.median([timer(list_maps)[0] for _ in range(5)]))
        retrieve_ms = float(np.median([timer(retrieve)[0] for _ in range(5)]))
        with engine.connect() as conn:
            size_after = int(conn.scalar(size_sql, {"schema": schema}))
        return {
            "pg_version": version,
            "persist_ms": write_ms,
            "pg_catalogue_ms": catalogue_ms,
            "pg_retrieve_ms": retrieve_ms,
            "pg_growth_bytes": size_after - size_before,
        }
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def measure_map(directory, vendor, resolution, n_points, dburl=None):
    # Load the code before starting the clock. Each replicate is a fresh Python process.
    import pulse_ep.core.importers  # noqa: F401
    from pulse_ep.core import importer, mesh_proc  # noqa: F401

    files = list(p for p in directory.rglob("*") if p.is_file())
    before = peak_mib()
    parse_ms, study = timer(decode, directory, vendor)
    parse_peak = peak_mib()
    (epmap,) = study.epmaps
    v = resolution * (resolution - 2) + 2
    expected = (v, 2 * v - 4, n_points)
    actual = (len(epmap.vertices), len(epmap.triangles), len(epmap.measurement_points))
    if actual != expected:
        raise ValueError(f"Decoded dimensions {actual} differ from {expected}")
    intervals = [(0.0, 0.5), (0.5, 1.5), (1.5, 3.0)]
    runtime_ms, areas = timer(
        epmap.calculate_areas_for_intervals, intervals, scalar_name="voltage_bipolar", distance=None
    )
    analysis_peak = peak_mib()
    np.testing.assert_allclose(areas, independent_areas(epmap, intervals), rtol=2e-7, atol=1e-8)
    result = {
        "vendor": vendor,
        "resolution": resolution,
        "vertices": v,
        "triangles": actual[1],
        "points": n_points,
        "source_files": len(files),
        "source_bytes": sum(p.stat().st_size for p in files),
        "parse_ms": parse_ms,
        "area_ms": runtime_ms,
        "initial_peak_mib": before,
        "parse_peak_mib": parse_peak,
        "analysis_peak_mib": analysis_peak,
        "low_voltage_cm2": float(areas[0]),
    }
    if dburl:
        result.update(pg_benchmark(study, dburl))
    return result


def measure_signals(directory, samples):
    from pulse_ep.core.waveform import FilesystemStore, Waveform

    rng = np.random.default_rng(314159)
    channels = [f"EGM{i:02}" for i in range(16)]
    # Fixed white-noise input makes the compression experiment exactly reproducible.
    data = rng.normal(size=(samples, len(channels))).astype("float32")
    waveform = Waveform(
        data=data,
        channels=channels,
        sample_rate=1000.0,
        signal_type="egm_bipolar",
        units=["mV"] * len(channels),
    )
    store = FilesystemStore(directory)
    write_ms, uri = timer(store.write, waveform, "series")
    wanted = [channels[0], channels[-1]]

    def read():
        return store.read(uri, channels=wanted)

    recovered = read()
    np.testing.assert_array_equal(recovered.data, data[:, [0, -1]])
    assert recovered.channels == wanted and recovered.units == ["mV", "mV"]
    read_ms = float(np.median([timer(read)[0] for _ in range(5)]))
    return {
        "samples": samples,
        "channels": len(channels),
        "signal_bytes": data.nbytes,
        "parquet_bytes": store.size(uri),
        "write_ms": write_ms,
        "projected_read_ms": read_ms,
    }


def source_digest():
    """Path-ordered digest of the Python sources used by the map experiment."""
    sources = list((ROOT / "src/pulse_ep").rglob("*.py"))
    sources.extend(
        ROOT / "tools" / stem for stem in ("make_synthetic_fixtures.py", "benchmark_scaling.py")
    )
    digest = hashlib.sha256()
    for file in sorted(sources):
        digest.update(file.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def hardware():
    if sys.platform == "darwin":
        metadata = json.loads(
            subprocess.check_output(["system_profiler", "SPHardwareDataType", "-json"], text=True)
        )["SPHardwareDataType"][0]
        return {
            k: metadata.get(k)
            for k in ("chip_type", "machine_model", "number_processors", "physical_memory")
        }
    return {
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
    }


def write_table(output, filename, rows):
    with (output / filename).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--smoke", action="store_true", help="Only perform the smallest workload.")
    p.add_argument(
        "--with-postgres",
        action="store_true",
        help="Use PULSE_BENCH_DATABASE_URL; temporary schemas are created and removed.",
    )
    p.add_argument("--worker", choices=(*VENDORS, "signals"), help=argparse.SUPPRESS)
    p.add_argument("--input", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--resolution", type=int, help=argparse.SUPPRESS)
    p.add_argument("--points", type=int, help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.with_postgres and not os.getenv("PULSE_BENCH_DATABASE_URL"):
        p.error("--with-postgres requires PULSE_BENCH_DATABASE_URL")
    if args.worker:
        if args.worker == "signals":
            result = measure_signals(args.input, 2500 * args.points // 64)
        else:
            result = measure_map(
                args.input,
                args.worker,
                args.resolution,
                args.points,
                os.getenv("PULSE_BENCH_DATABASE_URL") if args.with_postgres else None,
            )
        print(json.dumps(result, allow_nan=False))
        return
    if args.out is None or args.repeats < 1:
        p.error("Supply --out and a positive --repeats")
    args.out.mkdir(parents=True, exist_ok=True)
    tiers = TIERS[:1] if args.smoke else TIERS
    jobs = [
        (r, n, vendor, repeat)
        for r, n in tiers
        for vendor in (*VENDORS, "signals")
        for repeat in range(1, args.repeats + 1)
    ]
    random.Random(1907).shuffle(jobs)
    maps, signals = [], []
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
    }
    with tempfile.TemporaryDirectory(prefix="pulse-bench-") as tmp:
        folder = Path(tmp)
        write_inputs(folder, tiers)
        for r, n, vendor, repeat in jobs:
            source = folder / str(r) / vendor / "synthetic_study"
            with tempfile.TemporaryDirectory(dir=folder) as signal_dir:
                cmd = [
                    sys.executable,
                    __file__,
                    "--worker",
                    vendor,
                    "--resolution",
                    str(r),
                    "--points",
                    str(n),
                    "--input",
                    signal_dir if vendor == "signals" else str(source),
                ]
                if args.with_postgres:
                    cmd.append("--with-postgres")
                run = subprocess.run(cmd, capture_output=True, text=True, env=env)
                if run.returncode:
                    raise RuntimeError(
                        f"{vendor}, resolution {r}, replicate {repeat}:\n{run.stderr[-2000:]}"
                    )
                row = json.loads(run.stdout.splitlines()[-1])
                row["replicate"] = repeat
                (signals if vendor == "signals" else maps).append(row)
                print(f"Completed {vendor}, resolution {r}, replicate {repeat}", flush=True)
    write_table(
        args.out,
        "maps.csv",
        sorted(maps, key=lambda r: (r["vendor"], r["resolution"], r["replicate"])),
    )
    write_table(
        args.out, "signals.csv", sorted(signals, key=lambda r: (r["samples"], r["replicate"]))
    )
    versions = {
        pkg: importlib.metadata.version(pkg)
        for pkg in ("numpy", "scipy", "pyvista", "vtk", "sqlalchemy", "pyarrow", "lxml")
    }
    info = {
        "source_sha256": source_digest(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "hardware": hardware(),
        "libraries": versions,
        "postgres": args.with_postgres,
        "repeats": args.repeats,
        "job_order_seed": 1907,
        "tiers": tiers,
    }
    (args.out / "environment.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
