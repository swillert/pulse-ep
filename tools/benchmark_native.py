#!/usr/bin/env python3
"""Performance benchmark of pulse-ep on a PostgreSQL server, through the application's own paths.

Every reported quantity is named for what it is; see publication/performance/README.md
for the definition of each column. In short:

* decode   vendor files -> in-memory study   (detect_vendor, prepare_plan, commit_plan)
* write    in-memory study -> PostgreSQL     (persist_study, commit included)
* import   decode + write (the sequence pulse_ep.core.ingest_queue.commit_job runs)
* cli      one ``pulse-ep-import-<vendor>`` process from start to exit (wall clock)
* REST     requests over loopback TCP from a separate client process to the server
           started with the command line of the project's Dockerfile (gunicorn)
* memory   VmRSS / VmHWM of a fresh process, read from /proc/self/status, before
           and after the workload
* storage  pg_total_relation_size per table and pg_database_size, one fresh
           database per run

Usage (a role that may CREATE DATABASE; the benchmark creates databases named
``pulse_perf_<run id>_*`` and drops exactly those again)::

    export PULSE_BENCH_DATABASE_URL=postgresql+psycopg2://user@localhost:5432/postgres
    python tools/benchmark_native.py --out publication/performance/results
    python tools/benchmark_native.py --quick --out /tmp/quick     # about two minutes
    python publication/performance/plot_performance.py publication/performance/results

The orchestrator imports only the standard library and psycopg2 and never holds
study data, so that no measurement can inherit its memory high-water mark.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
TIERS = ((32, 64), (64, 256), (128, 1024), (256, 4096))  # (generator resolution, points)
VENDORS = ("carto", "ensite")
INTERVALS = [(0.0, 0.5), (0.5, 1.5), (1.5, 3.0)]
METHODS = ("triangle_mean", "piecewise_linear", "openep")
MASKS = (None, 5.0)
SCALAR = "voltage_bipolar"
#: The server command of the project's Dockerfile (``pulse-ep-migrate`` is replaced by
#: the benchmark's own schema initialisation through ``init_db``).
GUNICORN_ARGS = ["--workers", "2", "--threads", "4", "--timeout", "120"]
SIGNAL_CHANNELS = [
    "M1(1)", "M2(2)", "M3(3)", "M4(4)", "CS1(11)", "CS2(12)", "CS3(13)", "CS4(14)",
    "M1-M2(101)", "M3-M4(102)", "CS1-CS2(103)", "CS3-CS4(104)",
    "I(201)", "II(202)", "V1(203)", "V6(204)",
]  # fmt: skip
SIGNAL_SAMPLES = 2500  # one CARTO window: 2.5 s at 1 kHz


def vertices_of(resolution: int) -> int:
    return resolution * (resolution - 2) + 2


def variant_key(method: str, mask) -> str:
    return f"{method}|{'none' if mask is None else f'{mask:g}mm'}"


# ───────────────────────────── process memory ─────────────────────────────


def _windows_memory(pid: int | None = None) -> tuple[float, float] | None:
    """(working set, peak working set) in MiB of this or another process on Windows."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t)
            for name in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                "PagefileUsage", "PeakPagefileUsage",
            )
        ]  # fmt: skip

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD,
    ]  # fmt: skip
    if pid is None:
        handle = kernel32.GetCurrentProcess()
    else:  # PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ
        handle = kernel32.OpenProcess(0x1010, False, pid)
        if not handle:
            return None
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    ok = kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    if pid is not None:
        kernel32.CloseHandle(handle)
    if not ok:
        return None
    return counters.WorkingSetSize / 2**20, counters.PeakWorkingSetSize / 2**20


def _macos_resident(pid: int) -> float | None:
    """Resident size in MiB of a process on macOS, from proc_pidinfo (PROC_PIDTASKINFO)."""
    import ctypes

    class TaskInfo(ctypes.Structure):
        _fields_ = [("virtual_size", ctypes.c_uint64), ("resident_size", ctypes.c_uint64),
                    ("rest", ctypes.c_uint8 * 80)]  # fmt: skip

    info = TaskInfo()
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
    size = libproc.proc_pidinfo(pid, 4, ctypes.c_uint64(0), ctypes.byref(info), ctypes.sizeof(info))
    return info.resident_size / 2**20 if size == ctypes.sizeof(info) else None


def process_memory() -> dict:
    """Resident memory of *this* process in MiB.

    ``rss`` is the current resident set, ``hwm`` its high-water mark since the
    last exec. On Linux both come from /proc/self/status (VmRSS, VmHWM), which
    belong to the address space created by exec and therefore start from zero
    in a new program. ``ru_maxrss`` is recorded beside them because on Linux
    it does *not* start from zero: exec carries over the larger of the
    parent's and the previous image's mark. On Windows both come from
    GetProcessMemoryInfo (working set and its peak; a new process starts from
    zero) and there is no ``ru_maxrss``. On macOS ``rss`` comes from
    proc_pidinfo and ``hwm`` is ``ru_maxrss``.
    """
    if sys.platform == "win32":
        current, peak = _windows_memory() or (None, None)
        return {
            "rss_mib": current,
            "hwm_mib": peak,
            "ru_maxrss_mib": None,
            "source": "GetProcessMemoryInfo",
        }
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    ru = peak / (1024**2 if sys.platform == "darwin" else 1024)
    out = {"rss_mib": None, "hwm_mib": ru, "ru_maxrss_mib": ru, "source": "getrusage"}
    if sys.platform == "darwin":
        out["rss_mib"] = _macos_resident(os.getpid())
        return out
    try:
        with open("/proc/self/status") as stream:
            fields = dict(line.split(":", 1) for line in stream if ":" in line)
        out["rss_mib"] = int(fields["VmRSS"].split()[0]) / 1024
        out["hwm_mib"] = int(fields["VmHWM"].split()[0]) / 1024
        out["source"] = "/proc/self/status"
    except (OSError, KeyError, ValueError):
        pass
    return out


def pid_memory(pid: int) -> dict | None:
    """Resident memory of another process. ``ppid`` is known on Linux only.

    Windows gives the working set and its peak. macOS gives the current
    resident size; the peak of another process is not available there and is
    recorded as the current value.
    """
    if sys.platform == "win32":
        found = _windows_memory(pid)
        if found is None:
            return None
        return {"pid": pid, "ppid": None, "rss_mib": found[0], "hwm_mib": found[1]}
    if sys.platform == "darwin":
        resident = _macos_resident(pid)
        if resident is None:
            return None
        return {"pid": pid, "ppid": None, "rss_mib": resident, "hwm_mib": resident}
    try:
        with open(f"/proc/{pid}/status") as stream:
            fields = dict(line.split(":", 1) for line in stream if ":" in line)
        return {
            "pid": pid,
            "ppid": int(fields["PPid"]),
            "rss_mib": int(fields["VmRSS"].split()[0]) / 1024,
            "hwm_mib": int(fields["VmHWM"].split()[0]) / 1024,
        }
    except (OSError, KeyError, ValueError):
        return None


def _windows_children(pid: int) -> list[int]:
    """Direct children of a process on Windows, from a process snapshot."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260),
        ]  # fmt: skip

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel32.Process32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    entry = Entry()
    entry.dwSize = ctypes.sizeof(Entry)
    found = []
    more = kernel32.Process32First(snapshot, ctypes.byref(entry))
    while more:
        if entry.th32ParentProcessID == pid:
            found.append(int(entry.th32ProcessID))
        more = kernel32.Process32Next(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return found


def child_pids(pid: int) -> list[int]:
    """Direct children of a process: /proc on Linux, ``pgrep -P`` on macOS, a snapshot on Windows.

    On Windows the interpreter of a virtual environment is a launcher that starts
    the real interpreter as its child, so the server itself appears here.
    """
    if sys.platform == "win32":
        return _windows_children(pid)
    if sys.platform == "darwin":
        listed = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout
        return [int(value) for value in listed.split()]
    found = []
    for entry in os.listdir("/proc") if os.path.isdir("/proc") else []:
        if entry.isdigit():
            info = pid_memory(int(entry))
            if info and info["ppid"] == pid:
                found.append(int(entry))
    return found


def host_cpu() -> tuple[int, int] | None:
    """(busy, total) CPU time of all processors since boot, in the system's own unit.

    /proc/stat on Linux, GetSystemTimes on Windows, host_statistics on macOS.
    Only differences of two readings are used.
    """
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.WinDLL("kernel32").GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return None
        ticks = [(t.dwHighDateTime << 32) | t.dwLowDateTime for t in (idle, kernel, user)]
        total = ticks[1] + ticks[2]  # kernel time includes idle time
        return total - ticks[0], total
    if sys.platform == "darwin":
        import ctypes

        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        system.mach_host_self.restype = ctypes.c_uint32
        ticks = (ctypes.c_uint32 * 4)()  # user, system, idle, nice
        count = ctypes.c_uint32(4)
        if system.host_statistics(system.mach_host_self(), 3, ticks, ctypes.byref(count)):
            return None
        return ticks[0] + ticks[1] + ticks[3], sum(ticks)
    try:
        with open("/proc/stat") as stream:
            fields = [int(v) for v in stream.readline().split()[1:]]
    except (OSError, ValueError):
        return None
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
    return sum(fields) - idle, sum(fields)


def load_average() -> float | None:
    """One-minute load average; Windows has none."""
    try:
        return os.getloadavg()[0]
    except (AttributeError, OSError):
        return None


def measured_child(command, log) -> tuple[int, float, dict]:
    """Run a child to its end: (exit code, wall seconds, its own resource use).

    POSIX: ``wait4`` gives the child's ``ru_maxrss`` and CPU times. Windows: the
    peak working set and the process times are read from the process handles
    after the child has ended (the larger peak and the summed times of a
    virtual environment's launcher and the interpreter it starts).
    """
    start = time.perf_counter()
    child = subprocess.Popen(command, stdout=log, stderr=log)
    if sys.platform != "win32":
        _, status, usage = os.wait4(child.pid, 0)
        wall = time.perf_counter() - start
        child.returncode = os.waitstatus_to_exitcode(status)
        peak = usage.ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024)
        return child.returncode, wall, {
            "user_cpu_s": usage.ru_utime, "system_cpu_s": usage.ru_stime, "peak_rss_mib": peak,
        }  # fmt: skip
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (f"field{i}", ctypes.c_size_t) for i in range(8)
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD,
    ]  # fmt: skip
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    # The interpreter of a virtual environment is a launcher: the program runs in
    # a child of it. That child is opened while it runs, so that its own peak and
    # processor time can be read after it has ended.
    opened: list = []
    in_venv = sys.prefix != sys.base_prefix and command[0] == sys.executable
    while in_venv and not opened and child.poll() is None and time.perf_counter() - start < 5:
        for pid in _windows_children(child.pid):
            # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ
            handle = kernel32.OpenProcess(0x00100000 | 0x1010, False, pid)
            if handle:
                opened.append(handle)
        if not opened:
            time.sleep(0.002)
    code = child.wait()
    wall = time.perf_counter() - start
    peak, user, system = 0.0, 0.0, 0.0
    for handle in [wintypes.HANDLE(int(child._handle)), *opened]:
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        peak = max(peak, counters.field0 / 2**20)  # PeakWorkingSetSize
        times = [wintypes.FILETIME() for _ in range(4)]  # creation, exit, kernel, user
        kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times])
        seconds = [((t.dwHighDateTime << 32) | t.dwLowDateTime) / 1e7 for t in times]
        user, system = user + seconds[3], system + seconds[2]
    for handle in opened:
        kernel32.CloseHandle(handle)
    return code, wall, {"user_cpu_s": user, "system_cpu_s": system, "peak_rss_mib": peak}


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def timer(function, *args, **kwargs):
    start = time.perf_counter_ns()
    result = function(*args, **kwargs)
    return (time.perf_counter_ns() - start) / 1e6, result


# ───────────────────────────── statistics (stdlib) ─────────────────────────────


def percentile(values, q: float) -> float:
    """Linear-interpolation percentile (the NumPy default), q in [0, 100]."""
    data = sorted(values)
    if not data:
        return float("nan")
    position = (len(data) - 1) * q / 100.0
    low = math.floor(position)
    high = min(low + 1, len(data) - 1)
    return data[low] + (data[high] - data[low]) * (position - low)


def describe(values, *, percentiles: bool = False) -> dict:
    values = [float(v) for v in values]
    out = {
        "n": len(values),
        "median": percentile(values, 50),
        "min": min(values) if values else float("nan"),
        "max": max(values) if values else float("nan"),
    }
    if percentiles:
        out["p05"] = percentile(values, 5)
        out["p95"] = percentile(values, 95)
    return out


def power_fit(x, y) -> dict:
    """Ordinary least squares of log10(y) on log10(x); descriptive, measured range only."""
    lx = [math.log10(v) for v in x]
    ly = [math.log10(v) for v in y]
    n = len(lx)
    mx, my = sum(lx) / n, sum(ly) / n
    sxx = sum((a - mx) ** 2 for a in lx)
    slope = sum((a - mx) * (b - my) for a, b in zip(lx, ly, strict=True)) / sxx
    intercept = my - slope * mx
    fitted = [10 ** (intercept + slope * a) for a in lx]
    return {
        "model": "y = c * x^b (least squares on log10 values)",
        "c": 10**intercept,
        "b": slope,
        "x": list(x),
        "observed": list(y),
        "fitted": fitted,
        "relative_residual": [o / f - 1 for o, f in zip(y, fitted, strict=True)],
        "valid_range_x": [min(x), max(x)],
        "note": "Descriptive fit of the listed medians; not valid outside valid_range_x.",
    }


def linear_fit(x, y) -> dict:
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True)) / sxx
    intercept = my - slope * mx
    fitted = [intercept + slope * a for a in x]
    return {
        "model": "y = a + b * x (least squares)",
        "a": intercept,
        "b": slope,
        "x": list(x),
        "observed": list(y),
        "fitted": fitted,
        "residual": [o - f for o, f in zip(y, fitted, strict=True)],
        "relative_residual": [(o / f - 1) if f else None for o, f in zip(y, fitted, strict=True)],
        "valid_range_x": [min(x), max(x)],
        "note": "Descriptive fit of the listed values; not valid outside valid_range_x.",
    }


# ───────────────────────────── workers (fresh processes) ─────────────────────────────


def worker_fixtures(args) -> dict:
    """Write the synthetic exports with the package's generator; add ECG windows."""
    import numpy as np
    from make_synthetic_fixtures import build_carto, build_ensite

    spec = json.loads(args.spec)
    out = Path(args.input)
    fixture = ROOT / "tests" / "fixtures" / "synthetic"
    for resolution, points in spec["tiers"]:
        dest = out / "maps" / str(resolution)
        for vendor, builder in (("carto", build_carto), ("ensite", build_ensite)):
            builder(
                str(fixture / vendor / "synthetic_study"), dest, resolution=resolution,
                n_points=points,
            )  # fmt: skip
    # Point-linked signals. The package generator writes none, so the benchmark adds
    # CARTO per-point ECG windows in the layout the importer's own tests use
    # (tests/test_carto_signal.py): "ECG_Export_4.1", a gain line, a channel header
    # and one row of raw integers per sample; the point XML names its window.
    from lxml import etree

    resolution, points = spec["signal_tier"]
    for windows in spec["signal_windows"]:
        dest = out / "signals" / str(windows)
        build_carto(
            str(fixture / "carto" / "synthetic_study"), dest, resolution=resolution,
            n_points=points,
        )  # fmt: skip
        study = dest / "carto" / "synthetic_study"
        rng = np.random.default_rng(314159)
        header = "".join(f"{c:<30s}" for c in SIGNAL_CHANNELS)
        xmls = sorted(study.glob("*_P*_Point_Export.xml"))[:windows]
        if len(xmls) != windows:
            raise ValueError("fewer points than requested signal windows")
        for xml in xmls:
            root = etree.fromstring(xml.read_bytes())
            start = root.find("Annotations").get("StartTime")
            map_name = xml.name.split("_P")[0]
            name = f"{map_name}_ECG_Export_{start}.txt"
            etree.SubElement(
                root, "ECG", FileName=name, UnipolarMappingChannel="M1",
                BipolarMappingChannel="M1-M2", ReferenceChannel="CS1-CS2",
            )  # fmt: skip
            xml.write_bytes(
                etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
            )
            data = rng.normal(0.0, 300.0, size=(SIGNAL_SAMPLES, len(SIGNAL_CHANNELS)))
            rows = ["".join(f"{int(v):<30d}" for v in row) for row in data.round()]
            text = "\n".join(["ECG_Export_4.1", "Raw ECG to MV (gain) = 0.003000", header, *rows])
            (study / name).write_text(text + "\n", encoding="latin-1")
    return {"ok": True, **{f"generator_{k}": v for k, v in process_memory().items()}}


def _decode(directory, vendor, *, waveforms=False):
    from pulse_ep.core.importers.base import commit_plan, detect_vendor, prepare_plan
    from pulse_ep.core.importers.source import source_for

    source = source_for(directory)
    importer = detect_vendor(source)
    if importer is None or importer.name != vendor:
        raise ValueError(f"Expected {vendor} export")
    plan = prepare_plan(importer, source)
    if waveforms:
        for study_plan in plan.studies:
            study_plan.waveforms.include = True
    (study,) = commit_plan(importer, plan, source)
    return study, plan, source


def _independent_areas(epmap, intervals):
    """Cross-product sum over triangles selected by their vertex mean (no library call)."""
    import numpy as np

    xyz, tri = epmap.vertices, epmap.triangles
    cross = np.cross(xyz[tri[:, 1]] - xyz[tri[:, 0]], xyz[tri[:, 2]] - xyz[tri[:, 0]])
    cm2 = np.linalg.norm(cross, axis=1) / 200.0
    means = epmap.get_scalar(SCALAR)[tri].mean(axis=1)
    return [
        float(
            cm2[(means >= lo) & ((means < hi) if i + 1 < len(intervals) else (means <= hi))].sum()
        )
        for i, (lo, hi) in enumerate(intervals)
    ]


TABLE_SQL = """
SELECT c.relname,
       pg_total_relation_size(c.oid)  AS total_bytes,
       pg_relation_size(c.oid)        AS heap_bytes,
       pg_indexes_size(c.oid)         AS index_bytes
FROM pg_class c
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
ORDER BY c.relname
"""


def _sizes(connection) -> dict:
    """Per-table sizes in bytes and the database size, read on one connection."""
    cursor = connection.cursor()
    cursor.execute(TABLE_SQL)
    tables = {}
    for name, total, heap, index in cursor.fetchall():
        cursor.execute(f'SELECT count(*) FROM "{name}"')
        tables[name] = {
            "total_bytes": int(total),
            "heap_bytes": int(heap),
            "index_bytes": int(index),
            # TOAST relation with its index, free-space map and visibility map
            "toast_and_aux_bytes": int(total) - int(heap) - int(index),
            "rows": int(cursor.fetchone()[0]),
        }
    cursor.execute("SELECT pg_database_size(current_database())")
    database = int(cursor.fetchone()[0])
    cursor.close()
    return {
        "tables": tables,
        "relations_total_bytes": sum(t["total_bytes"] for t in tables.values()),
        "database_bytes": database,
    }


def _raw_sizes(engine) -> dict:
    raw = engine.raw_connection()
    try:
        return _sizes(raw)
    finally:
        raw.close()


def _growth(before: dict, after: dict) -> dict:
    tables = {}
    for name, now in after["tables"].items():
        was = before["tables"].get(name, dict.fromkeys(now, 0))
        tables[name] = {key: now[key] - was[key] for key in now}
    return {
        "rel_growth_bytes": after["relations_total_bytes"] - before["relations_total_bytes"],
        "db_growth_bytes": after["database_bytes"] - before["database_bytes"],
        "tables": tables,
    }


def worker_import(args) -> dict:
    """Decode one export, write it through persist_study, measure time, memory, storage."""
    spawned = float(os.environ.get("PULSE_PERF_SPAWN_EPOCH", "nan"))
    start_memory = process_memory()
    import numpy as np
    from sqlalchemy.orm import Session

    import pulse_ep.core.importers  # noqa: F401  (registers the vendor importers)
    from pulse_ep.core import importer, mesh_proc  # noqa: F401
    from pulse_ep.core.database import create_db_engine
    from pulse_ep.core.models import EPMapModel, StudyModel, persist_study

    startup_s = time.time() - spawned  # interpreter start and library imports
    spec = json.loads(args.spec)
    directory, vendor = Path(args.input), spec["vendor"]
    files = [p for p in directory.rglob("*") if p.is_file()]
    engine = create_db_engine(args.dburl)  # the application's own engine factory
    connect_ms, _ = timer(lambda: engine.connect().close())
    before = _raw_sizes(engine)
    baseline = process_memory()  # interpreter, libraries, one database connection

    cpu = time.process_time()
    decode_ms, (study, _plan, _source) = timer(_decode, directory, vendor)
    decode_cpu_ms = (time.process_time() - cpu) * 1e3
    after_decode = process_memory()

    def persist():
        with Session(engine, expire_on_commit=False) as session:
            return persist_study(session, study).id  # commits before returning

    cpu = time.process_time()
    write_ms, study_id = timer(persist)
    write_cpu_ms = (time.process_time() - cpu) * 1e3  # this process only, not the database server
    after_write = process_memory()
    growth = _growth(before, _raw_sizes(engine))

    (epmap,) = study.epmaps
    expected = (vertices_of(spec["resolution"]), 2 * vertices_of(spec["resolution"]) - 4)
    if (len(epmap.vertices), len(epmap.triangles)) != expected:
        raise ValueError("decoded dimensions differ from the generator's")
    if len(epmap.measurement_points) != spec["points"]:
        raise ValueError("decoded point count differs from the generator's")

    # Area computation on the decoded arrays, no database. The first variant is the
    # package's "area_ms" (triangle mean, no mask): its first call in a fresh process
    # is reported as "cold", the following calls as "warm".
    area = {}
    for method in METHODS:
        for mask in MASKS:
            call = lambda method=method, mask=mask: epmap.calculate_areas_for_intervals(  # noqa: E731
                INTERVALS, scalar_name=SCALAR, distance=mask, method=method
            )
            first_ms, values = timer(call)
            warm = [timer(call)[0] for _ in range(spec["area_warm"])]
            area[variant_key(method, mask)] = {
                "first_ms": first_ms,
                "warm_ms": warm,
                "areas_cm2": [None if np.isnan(v) else float(v) for v in values],
            }
    reference = _independent_areas(epmap, INTERVALS)
    np.testing.assert_allclose(
        area[variant_key("triangle_mean", None)]["areas_cm2"], reference, rtol=2e-7, atol=1e-8
    )
    # Stored content equals decoded content (not timed as part of the import).
    with Session(engine) as session:
        ((map_id, _name, _declared, stored_points),) = StudyModel.get_epmap_list_by_id(
            session, study_id
        )
    if stored_points != spec["points"]:
        raise ValueError("stored point count differs from the decoded export")

    def reload(points):
        with Session(engine) as session:
            return session.get(EPMapModel, map_id).to_epmap(include_points=points)

    reload_points_ms, reload_plain_ms = [], []
    for _ in range(spec["reloads"]):
        ms, recovered = timer(reload, True)
        reload_points_ms.append(ms)
        reload_plain_ms.append(timer(reload, False)[0])
    np.testing.assert_array_equal(epmap.vertices, recovered.vertices)
    np.testing.assert_array_equal(epmap.triangles, recovered.triangles)
    np.testing.assert_array_equal(epmap.get_scalar(SCALAR), recovered.get_scalar(SCALAR))
    if len(recovered.measurement_points) != spec["points"]:
        raise ValueError("database round trip lost points")
    engine.dispose()

    return {
        "vendor": vendor,
        "resolution": spec["resolution"],
        "vertices": len(epmap.vertices),
        "triangles": len(epmap.triangles),
        "points": spec["points"],
        "source_files": len(files),
        "source_bytes": sum(p.stat().st_size for p in files),
        "study_id": study_id,
        "map_id": map_id,
        "startup_s": startup_s,
        "connect_ms": connect_ms,
        "decode_ms": decode_ms,
        "write_ms": write_ms,
        "import_ms": decode_ms + write_ms,
        "decode_cpu_ms": decode_cpu_ms,
        "write_client_cpu_ms": write_cpu_ms,
        "reload_with_points_first_ms": reload_points_ms[0],
        "reload_with_points_ms": percentile(reload_points_ms[1:] or reload_points_ms, 50),
        "reload_without_points_ms": percentile(reload_plain_ms[1:] or reload_plain_ms, 50),
        "ru_maxrss_at_start_mib": start_memory["ru_maxrss_mib"],
        "hwm_at_start_mib": start_memory["hwm_mib"],
        "rss_before_mib": baseline["rss_mib"],
        "hwm_before_mib": baseline["hwm_mib"],
        "hwm_after_decode_mib": after_decode["hwm_mib"],
        "hwm_after_write_mib": after_write["hwm_mib"],
        "ru_maxrss_after_write_mib": after_write["ru_maxrss_mib"],
        "memory_source": baseline["source"],
        **growth,
        "area": area,
        "independent_low_voltage_cm2": reference[0],
    }


def worker_collection(args) -> dict:
    """Write studies ``first..last`` (copies of one decoded study) or one study with M maps."""
    import copy

    from sqlalchemy.orm import Session

    from pulse_ep.core.database import create_db_engine
    from pulse_ep.core.models import persist_study

    spec = json.loads(args.spec)
    engine = create_db_engine(args.dburl)
    engine.connect().close()
    study, _plan, _source = _decode(Path(args.input), spec["vendor"])
    (template,) = study.epmaps
    base = study.name
    before = _raw_sizes(engine)
    rows, ids = [], []
    for index in range(spec["first"], spec["last"] + 1):
        study.name = f"{base}-{index:05d}"
        maps = []
        for number in range(spec["maps_per_study"]):
            epmap = copy.copy(template)
            epmap.study_name = study.name
            if spec["maps_per_study"] > 1:
                epmap.map_name = f"{template.map_name} {number + 1:03d}"
            maps.append(epmap)
        study.epmaps = maps

        def persist():
            with Session(engine, expire_on_commit=False) as session:
                return persist_study(session, study).id

        write_ms, study_id = timer(persist)
        ids.append(study_id)
        rows.append({"study_index": index, "write_ms": write_ms})
    after = _raw_sizes(engine)
    engine.dispose()
    return {
        "first": spec["first"],
        "last": spec["last"],
        "maps_per_study": spec["maps_per_study"],
        "study_ids": ids,
        "writes": rows,
        "sizes_after": after,
        **_growth(before, after),
        "points_per_map": len(template.measurement_points),
        "vertices_per_map": len(template.vertices),
    }


def worker_signal_store(args) -> dict:
    """One synthetic recording through the application's Parquet store (the package's series)."""
    import numpy as np

    from pulse_ep.core.waveform import FilesystemStore, Waveform

    spec = json.loads(args.spec)
    samples = spec["samples"]
    baseline = process_memory()
    rng = np.random.default_rng(314159)
    channels = [f"EGM{i:02}" for i in range(16)]
    data = rng.normal(size=(samples, len(channels))).astype("float32")
    waveform = Waveform(
        data=data, channels=channels, sample_rate=1000.0, signal_type="egm_bipolar",
        units=["mV"] * len(channels),
    )  # fmt: skip
    store = FilesystemStore(args.input)
    write_ms, uri = timer(store.write, waveform, "series")
    wanted = [channels[0], channels[-1]]

    def read():
        return store.read(uri, channels=wanted)

    first_read_ms, recovered = timer(read)
    np.testing.assert_array_equal(recovered.data, data[:, [0, -1]])
    warm = [timer(read)[0] for _ in range(spec["reads"])]
    return {
        "samples": samples,
        "channels": len(channels),
        "signal_bytes": data.nbytes,
        "parquet_bytes": store.size(uri),
        "write_ms": write_ms,
        "read_two_channels_first_ms": first_read_ms,
        "read_two_channels_warm_ms": percentile(warm, 50),
        "rss_before_mib": baseline["rss_mib"],
        "hwm_after_mib": process_memory()["hwm_mib"],
    }


def worker_signal_import(args) -> dict:
    """A CARTO export with W point-linked ECG windows through decode, write and waveform ingest."""
    start_memory = process_memory()
    from sqlalchemy.orm import Session

    import pulse_ep.core.importers  # noqa: F401
    from pulse_ep.core.database import create_db_engine
    from pulse_ep.core.importers.plan import ImportPlan
    from pulse_ep.core.models import EPMapModel, ingest_waveforms, persist_study
    from pulse_ep.core.waveform import FilesystemStore

    spec = json.loads(args.spec)
    directory = Path(args.input)
    signal_files = sorted(directory.glob("*_ECG_Export_*.txt"))
    engine = create_db_engine(args.dburl)
    engine.connect().close()
    before = _raw_sizes(engine)
    baseline = process_memory()
    decode_ms, (study, plan, source) = timer(_decode, directory, "carto", waveforms=True)
    (study_plan,) = plan.studies
    if len(study_plan.waveforms.files) != spec["windows"]:
        raise ValueError("the import plan does not list the generated signal files")
    store_root = Path(spec["store"])
    store = FilesystemStore(store_root)
    with Session(engine, expire_on_commit=False) as session:
        write_ms, model = timer(persist_study, session, study)
        map_ids = {m.map_name: m.id for m in session.query(EPMapModel).filter_by(study_id=model.id)}
        # the calls of ingest_queue.commit_job, timed one by one
        ingest_ms, rows = timer(
            ingest_waveforms, ImportPlan(studies=[study_plan]), source, store,
            study_id=model.id, map_ids=map_ids,
        )  # fmt: skip

        def commit():
            for row in rows:
                session.add(row)
            session.commit()

        commit_ms, _ = timer(commit)
        linked = sum(1 for r in rows if r.map_id is not None and r.point_source_id is not None)
        waveform_ids = [r.id for r in rows]
        (map_id,) = map_ids.values()
    after_memory = process_memory()
    growth = _growth(before, _raw_sizes(engine))
    engine.dispose()
    parquet = sorted(store_root.rglob("*.parquet"))
    if len(rows) != spec["windows"] or linked != spec["windows"] or len(parquet) != len(rows):
        raise ValueError("not every window was stored once and linked to its map and point")
    return {
        "windows": spec["windows"],
        "channels": len(SIGNAL_CHANNELS),
        "samples_per_window": SIGNAL_SAMPLES,
        "vertices": len(study.epmaps[0].vertices),
        "points": len(study.epmaps[0].measurement_points),
        "source_signal_files": len(signal_files),
        "source_signal_bytes": sum(p.stat().st_size for p in signal_files),
        "float64_sample_bytes": spec["windows"] * SIGNAL_SAMPLES * len(SIGNAL_CHANNELS) * 8,
        "parquet_files": len(parquet),
        "parquet_bytes": sum(p.stat().st_size for p in parquet),
        "waveform_rows": len(rows),
        "rows_linked_to_map_and_point": linked,
        "study_id": model.id,
        "map_id": map_id,
        "first_waveform_id": waveform_ids[0],
        "decode_ms": decode_ms,
        "write_ms": write_ms,
        "waveform_ingest_ms": ingest_ms,
        "waveform_commit_ms": commit_ms,
        "import_with_signals_ms": decode_ms + write_ms + ingest_ms + commit_ms,
        "hwm_at_start_mib": start_memory["hwm_mib"],
        "rss_before_mib": baseline["rss_mib"],
        "hwm_after_mib": after_memory["hwm_mib"],
        "waveforms_table_growth_bytes": growth["tables"]["waveforms"]["total_bytes"],
        "rel_growth_bytes": growth["rel_growth_bytes"],
        "db_growth_bytes": growth["db_growth_bytes"],
    }


def worker_cli(args) -> dict:
    """Run one import command as a child and report its wall time and resident peak.

    This wrapper imports only the standard library and psycopg2, so the mark the
    child inherits at exec (see process_memory) is a few MiB and cannot hide the
    child's own peak. ``peak_rss_mib`` is the child's own peak (see measured_child).
    """
    import psycopg2

    spec = json.loads(args.spec)
    connection = psycopg2.connect(libpq_dsn(args.dburl))
    connection.autocommit = True
    before = _sizes(connection)
    wrapper = process_memory()
    command = [sys.executable, "-m", spec["module"], "--input", args.input, *spec.get("extra", [])]
    with open(spec["log"], "ab") as log:
        returncode, wall, usage = measured_child(command, log)
    if returncode:
        raise RuntimeError(f"{' '.join(command)} exited with {returncode}")
    after = _sizes(connection)
    connection.close()
    return {
        "vendor": spec["vendor"],
        "vertices": vertices_of(spec["resolution"]),
        "points": spec["points"],
        "command": " ".join(["python", "-m", spec["module"], "--input", "<export>"]),
        "wall_s": wall,
        **usage,
        "wrapper_hwm_mib": wrapper["hwm_mib"],
        **_growth(before, after),
        "rows_after": {name: t["rows"] for name, t in after["tables"].items()},
    }


def _digest(label: str, payload: bytes) -> dict:
    """What the orchestrator needs to check a response; parsed after the clock stopped."""
    try:
        data = json.loads(payload)
    except ValueError:
        return {"parquet_magic": payload[:4] == b"PAR1" and payload[-4:] == b"PAR1"}
    if label.startswith("area"):
        return {"areas": data.get("areas"), "method": data.get("method")}
    if label in ("study_list", "map_list"):
        out = {"count": len(data)}
        if label == "map_list" and data:
            out["measurement_points"] = data[0].get("measurement_points")
        return out
    if label.startswith("raw"):
        mesh, points = data.get("mesh_data", {}), data.get("point_data", {})
        return {
            "vertices": len(mesh.get("vertices", [])),
            "faces": len(mesh.get("faces", [])),
            "points": len(points.get("measurement_points", [])) if points else None,
        }
    if label == "points_page":
        return {"count": data.get("count"), "returned": data.get("returned")}
    if label == "waveform_list":
        return {"count": data.get("count")}
    if label == "openep_export":
        return {"keys": sorted(data)[:40] if isinstance(data, dict) else None}
    return {}


def worker_rest_client(args) -> dict:
    """One request series on one keep-alive connection: first call, warm-ups, timed calls.

    The clock runs from sending the request line to the last byte of the body
    (http.client, loopback TCP). JSON is parsed after the clock has stopped.
    """
    import http.client

    spec = json.loads(args.spec)
    headers = {"Authorization": "Bearer " + spec["token"]}
    body = None
    if spec.get("json") is not None:
        body = json.dumps(spec["json"]).encode()
        headers["Content-Type"] = "application/json"
    state = {"connection": None, "reconnects": 0}

    def connect():
        connection = http.client.HTTPConnection(spec["host"], spec["port"], timeout=600)
        connection.connect()
        state["connection"] = connection

    def call():
        for attempt in range(3):
            try:
                start = time.perf_counter_ns()
                state["connection"].request(
                    spec["method"], spec["path"], body=body, headers=headers
                )
                response = state["connection"].getresponse()
                payload = response.read()
                return (time.perf_counter_ns() - start) / 1e6, response.status, payload
            except (http.client.HTTPException, ConnectionError, BrokenPipeError):
                if attempt == 2:
                    raise
                state["reconnects"] += 1
                connect()
        raise AssertionError

    connect()
    rows, payloads = [], set()
    last = b""

    def record(phase, index):
        nonlocal last
        ms, status, payload = call()
        if status != 200:
            raise RuntimeError(f"{spec['label']}: HTTP {status}: {payload[:300]!r}")
        rows.append({"phase": phase, "call": index, "ms": ms, "bytes": len(payload)})
        payloads.add(hashlib.sha256(payload).hexdigest())
        last = payload
        return ms

    record("first", 1)
    # A series whose requests take longer than ``slow_ms`` gets one warm-up and
    # ``n_slow`` timed calls instead of ``n``; the row count says which applied.
    slow = record("warmup", 1) > spec["slow_ms"]
    for index in range(2, (1 if slow else spec["warmups"]) + 1):
        record("warmup", index)
    for index in range(1, (spec["n_slow"] if slow else spec["n"]) + 1):
        record("warm", index)
    state["connection"].close()
    return {
        "rows": rows,
        "distinct_bodies": len(payloads),
        "reconnects": state["reconnects"],
        "digest": _digest(spec["label"], last),
    }


def worker_concurrency(args) -> dict:
    """C client threads, one keep-alive connection each, on the area route."""
    import http.client
    import threading

    spec = json.loads(args.spec)
    headers = {"Authorization": "Bearer " + spec["token"], "Content-Type": "application/json"}
    body = json.dumps(spec["json"]).encode()
    clients, per_client = spec["clients"], spec["requests_per_client"]
    ready, go = threading.Barrier(clients + 1), threading.Event()
    rows, errors, reconnects, lock = [], [], [], threading.Lock()

    def client(number):
        state = {"connection": None, "reconnects": 0}

        def connect():
            state["connection"] = http.client.HTTPConnection(
                spec["host"], spec["port"], timeout=600
            )
            state["connection"].connect()

        def call():
            # The server closes a connection that has been idle for its keep-alive
            # time (2 s); the client then opens a new one and times the request again.
            for attempt in range(3):
                try:
                    start = time.perf_counter_ns()
                    state["connection"].request("POST", spec["path"], body=body, headers=headers)
                    response = state["connection"].getresponse()
                    payload = response.read()
                    if response.status != 200:
                        raise RuntimeError(f"HTTP {response.status}")
                    return (time.perf_counter_ns() - start) / 1e6, payload
                except (http.client.HTTPException, OSError):
                    if attempt == 2:
                        raise
                    state["reconnects"] += 1
                    connect()
            raise AssertionError

        try:
            connect()
            call()  # one untimed request per connection
            ready.wait()
            go.wait()
            for index in range(per_client):
                ms, payload = call()
                with lock:
                    rows.append(
                        {"client": number, "call": index + 1, "ms": ms, "bytes": len(payload)}
                    )
            state["connection"].close()
            with lock:
                reconnects.append(state["reconnects"])
        except Exception as exc:  # reported, never swallowed
            with lock:
                errors.append(repr(exc))
            try:
                ready.abort()
            except Exception:
                pass

    threads = [threading.Thread(target=client, args=(i + 1,)) for i in range(clients)]
    for thread in threads:
        thread.start()
    ready.wait()
    start = time.perf_counter()
    go.set()
    for thread in threads:
        thread.join()
    wall = time.perf_counter() - start
    if errors:
        raise RuntimeError("; ".join(errors))
    return {
        "clients": clients,
        "requests": len(rows),
        "wall_s": wall,
        "throughput_per_s": len(rows) / wall,
        "reconnects": sum(reconnects),
        "rows": rows,
    }


def worker_initdb(args) -> dict:
    """Create the schema the way the server entry point does (init_db) and record versions."""
    import importlib.metadata

    from pulse_ep.core.database import create_db_engine, init_db

    engine = create_db_engine(args.dburl)
    init_db(engine)
    engine.dispose()
    import pulse_ep

    package = Path(pulse_ep.__file__).resolve().parent
    digest = hashlib.sha256()
    sources = sorted(package.rglob("*.py"))
    for file in sources:
        digest.update(file.relative_to(package).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    names = (
        "pulse-ep", "numpy", "scipy", "pyvista", "vtk", "lxml", "SQLAlchemy", "psycopg2-binary",
        "alembic", "pyarrow", "Flask", "Werkzeug", "Flask-JWT-Extended", "gunicorn", "waitress",
    )  # fmt: skip
    versions = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {
        "pulse_ep_location": str(package),
        "pulse_ep_python_files": len(sources),
        "pulse_ep_source_sha256": digest.hexdigest(),
        "libraries": versions,
    }


def worker_rss_probe(args) -> dict:
    """Used by the tests: report this fresh process's marks without doing any work."""
    return process_memory()


WORKERS = {
    "fixtures": worker_fixtures,
    "initdb": worker_initdb,
    "import": worker_import,
    "collection": worker_collection,
    "signal-store": worker_signal_store,
    "signal-import": worker_signal_import,
    "cli": worker_cli,
    "rest-client": worker_rest_client,
    "concurrency": worker_concurrency,
    "rss-probe": worker_rss_probe,
}


# ───────────────────────────── orchestrator ─────────────────────────────


def libpq_dsn(url: str) -> str:
    """A libpq URI from an SQLAlchemy URL (drops the ``+driver`` part)."""
    parts = urlsplit(url)
    return urlunsplit(("postgresql", parts.netloc, parts.path, parts.query, ""))


def with_database(url: str, name: str) -> str:
    parts = urlsplit(url)
    scheme = "postgresql+psycopg2" if parts.scheme.startswith("postgres") else parts.scheme
    return urlunsplit((scheme, parts.netloc, "/" + name, parts.query, ""))


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


class Run:
    """State of one benchmark run: databases, scratch directory, server, raw rows."""

    def __init__(self, args):
        import psycopg2  # the only non-stdlib import of the orchestrator

        self.args = args
        self.quick = args.quick
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        self.run_id = uuid.uuid4().hex[:8]
        self.prefix = f"pulse_perf_{self.run_id}"
        self.admin_url = args.database_url
        self.admin = psycopg2.connect(libpq_dsn(self.admin_url))
        self.admin.autocommit = True
        self.databases: list[str] = []
        self.tmp = Path(tempfile.mkdtemp(prefix="pulse-perf-"))
        self.server = None
        self.serving = None
        self.restart_per_route = (
            not args.quick if args.restart_per_route is None else args.restart_per_route
        )
        self.server_log = self.tmp / "server.log"
        self.jwt = secrets.token_urlsafe(48)
        self.password = secrets.token_urlsafe(18)
        self.env = {
            **os.environ,
            "PULSE_EP_ENV_FILE": os.devnull,
            "PULSE_EP_REPORTS_DIR": str(self.tmp / "reports"),
            "PULSE_EP_JWT_SECRET_KEY": self.jwt,
            "PYTHONWARNINGS": "ignore",
        }
        # as in the package's benchmark: numerical libraries single-threaded in workers
        self.worker_env = {
            **self.env,
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
        }
        self.rows: dict[str, list[dict]] = {}
        self.started = time.time()
        self.quiet_budget = float(args.quiet_wait)
        self.quiet_waited = 0.0
        self.timings: dict[str, float] = {}
        self.load: dict[str, float | None] = {"start": _rounded(load_average())}

    # ── databases ──
    def sql(self, statement: str, parameters=None):
        cursor = self.admin.cursor()
        cursor.execute(statement, parameters)
        result = cursor.fetchall() if cursor.description else None
        cursor.close()
        return result

    def create_database(self, label: str, template: str | None = None) -> str:
        name = f"{self.prefix}_{label}"
        self.sql(f'CREATE DATABASE "{name}"' + (f' TEMPLATE "{template}"' if template else ""))
        self.databases.append(name)
        return name

    def drop_database(self, name: str) -> None:
        if name in self.databases:
            self.sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            self.databases.remove(name)

    def url(self, name: str) -> str:
        return with_database(self.admin_url, name)

    # ── workers ──
    def worker(self, kind: str, *, spec=None, input=None, dburl=None, env=None) -> dict:
        command = [sys.executable, str(Path(__file__).resolve()), "--worker", kind]
        if spec is not None:
            command += ["--spec", json.dumps(spec)]
        if input is not None:
            command += ["--input", str(input)]
        if dburl is not None:
            command += ["--dburl", dburl]
        environment = dict(env or self.worker_env)
        if dburl is not None:
            environment["PULSE_EP_DATABASE_URL"] = dburl
        idle_check = self.settle() if kind in self.MEASURED else None
        environment["PULSE_PERF_SPAWN_EPOCH"] = repr(time.time())
        before = host_cpu()
        completed = subprocess.run(command, capture_output=True, text=True, env=environment)
        after = host_cpu()
        if completed.returncode:
            raise RuntimeError(f"worker {kind} failed:\n{completed.stderr[-3000:]}")
        result = json.loads(completed.stdout.splitlines()[-1])
        # Share of all CPUs that was busy while the worker ran (this benchmark plus
        # anything else on the host): the record of whether the host was quiet.
        if before and after and after[1] > before[1]:
            result["host_cpu_busy_fraction"] = round(
                (after[0] - before[0]) / (after[1] - before[1]), 3
            )
        if idle_check is not None:
            result["host_busy_before_fraction"] = idle_check
        return result

    MEASURED = frozenset(
        {
            "import",
            "cli",
            "rest-client",
            "concurrency",
            "collection",
            "signal-import",
            "signal-store",
        }
    )

    def settle(self) -> float | None:
        """Share of all CPUs busy in the half second before a measurement starts.

        Other work on the host distorts timings. The value is stored with the
        measurement. With ``--quiet-wait`` the benchmark also waits, at most 8 s
        per measurement and ``--quiet-wait`` seconds in total, for it to fall
        below 0.25; it then proceeds whatever the value.
        """
        waited = 0.0
        while True:
            first = host_cpu()
            if first is None:
                return None
            time.sleep(0.5)
            second = host_cpu()
            share = round((second[0] - first[0]) / max(second[1] - first[1], 1), 3)
            if share <= 0.25 or waited >= 8 or self.quiet_budget <= 0:
                return share
            time.sleep(1.5)
            waited += 2.0
            self.quiet_budget -= 2.0
            self.quiet_waited += 2.0

    def add(self, table: str, row: dict) -> None:
        self.rows.setdefault(table, []).append(row)

    def flush(self) -> None:
        """Write every raw table collected so far; called after each phase and on failure."""
        for table, rows in self.rows.items():
            write_csv(self.out / f"{table}.csv", rows)

    # ── server ──
    def start_server(self, database: str) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        env = {
            **self.env,
            "PULSE_EP_DATABASE_URL": self.url(database),
            "PULSE_EP_WAVEFORM_STORE_DIR": str(getattr(self, "store_dir", self.tmp / "store")),
        }
        if self.args.server == "gunicorn":
            command = [
                sys.executable, "-m", "gunicorn", "--bind", f"127.0.0.1:{self.port}",
                *GUNICORN_ARGS, "pulse_ep.server.app:app",
            ]  # fmt: skip
        elif self.args.server == "waitress":  # the production server on Windows
            command = [
                sys.executable, "-m", "waitress", f"--listen=127.0.0.1:{self.port}",
                "--threads=8", "pulse_ep.server.app:app",
            ]  # fmt: skip
        else:  # the ``pulse-ep-server`` console script (Flask development server)
            env.update(PULSE_EP_HOST="127.0.0.1", PULSE_EP_PORT=str(self.port))
            command = [sys.executable, "-c", "from pulse_ep.server.app import main; main()"]
        self.server_command = command[1:]
        log_stream = open(self.server_log, "ab")
        self.server = subprocess.Popen(command, stdout=log_stream, stderr=log_stream, env=env)
        self.serving = database
        log_stream.close()
        # Ready when the unauthenticated index page (the Dockerfile's health check)
        # answers on fresh connections. It touches neither the database nor an API route.
        import http.client

        deadline = time.time() + 120
        answered = 0
        while answered < 4:
            if self.server.poll() is not None or time.time() > deadline:
                raise RuntimeError("server did not start:\n" + self.server_log.read_text()[-3000:])
            try:
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                connection.request("GET", "/", headers={"Connection": "close"})
                answered += connection.getresponse().status in (200, 302)
                connection.close()
            except OSError:
                time.sleep(0.05)

    def server_memory(self) -> list[dict]:
        """Master and worker processes of the server: resident memory and its peak (pid_memory)."""
        if self.server is None:
            return []
        found = []
        master = pid_memory(self.server.pid)
        if master:
            found.append({"role": "master", **master})
        for pid in child_pids(self.server.pid):
            info = pid_memory(pid)
            if info:
                found.append({"role": "worker", **info})
        return found

    def stop_server(self) -> None:
        if self.server is not None:
            self.server.send_signal(signal.SIGTERM)
            try:
                self.server.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()
            self.server = None
            self.serving = None

    def login(self) -> str:
        import http.client

        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        payload = json.dumps({"username": "benchmark-reader", "password": self.password})
        connection.request(
            "POST", "/login_user", body=payload, headers={"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        data = json.loads(response.read())
        connection.close()
        if response.status != 200:
            raise RuntimeError(f"login failed: {data}")
        return data["access_token"]

    def token_for(self, database: str) -> str:
        """A read-only user's token. Issued by a server instance that is then stopped,
        so that the first measured request reaches a server that has served no API call.
        Every benchmark database is a copy of the template and holds the same account;
        the token is renewed after eight minutes (the server's tokens last fifteen)."""
        issued, token = getattr(self, "_token", (0.0, None))
        if token is None or time.time() - issued > 480:
            self.start_server(database)
            try:
                token = self.login()
            finally:
                self.stop_server()
            self._token = (time.time(), token)
        return token

    def map_id_of(self, database: str, study_id: int) -> int:
        import psycopg2

        connection = psycopg2.connect(libpq_dsn(self.url(database)))
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT min(id) FROM epmaps WHERE study_id = %s", (study_id,))
            return int(cursor.fetchone()[0])
        finally:
            connection.close()

    def series(self, database: str, token: str, context: dict, call: dict) -> dict:
        """One request series from a separate client process.

        With ``restart_per_route`` (the full run) the server is started anew for the
        series, so its first call reaches a server that has served no API request
        (``server_fresh`` = 1). Otherwise a server already running on this database
        is reused and the first call is only the first call *of this route*
        (``server_fresh`` = 0).
        """
        token = self.token_for(database)
        reuse = not self.restart_per_route and self.server is not None and self.serving == database
        if not reuse:
            self.stop_server()
            self.start_server(database)
        try:
            spec = {
                "host": "127.0.0.1", "port": self.port, "token": token,
                "warmups": self.warmups, "n": self.warm_n,
                "n_slow": min(self.warm_n, self.warm_n_slow), "slow_ms": self.slow_ms, **call,
            }  # fmt: skip
            result = self.worker("rest-client", spec=spec, env=self.env)
            memory = self.server_memory()
        finally:
            if self.restart_per_route:
                self.stop_server()
        fresh = int(not reuse)
        warm = [row["ms"] for row in result["rows"] if row["phase"] == "warm"]
        if self.args.verbose:
            log(f"  {call['label']}: first {result['rows'][0]['ms']:.1f} ms, warm median "
                f"{percentile(warm, 50):.1f} ms (n={len(warm)})")  # fmt: skip
        for row in result["rows"]:
            self.add(
                "rest_calls", {**context, "route": call["label"], "server_fresh": fresh, **row}
            )
        for process in memory:
            self.add("server_memory", {**context, "route": call["label"], **process})
        self.add(
            "rest_series",
            {
                **context,
                "route": call["label"],
                "server_fresh": fresh,
                "warm_calls": len(warm),
                "load_average_1min": load_average(),
                "host_cpu_busy_fraction": result.get("host_cpu_busy_fraction"),
                "host_busy_before_fraction": result.get("host_busy_before_fraction"),
                "method": call["method"],
                "path": call["path"],
                "request_json": json.dumps(call.get("json")) if call.get("json") else "",
                "distinct_bodies": result["distinct_bodies"],
                "reconnects": result["reconnects"],
                "digest": json.dumps(result["digest"]),
            },
        )
        return result


def area_request(map_id: int, method: str, mask) -> dict:
    return {
        "map_id": map_id, "scalar_name": SCALAR, "intervals": INTERVALS,
        "distance": mask, "method": method,
    }  # fmt: skip


def map_calls(study_id: int, map_id: int, methods_masks) -> list[dict]:
    calls = [
        {"label": "study_list", "method": "GET", "path": "/list_studies"},
        {"label": "map_list", "method": "GET", "path": f"/list_epmaps_in_study/{study_id}"},
        {"label": "points_page", "method": "GET", "path": f"/epmaps/{map_id}/points?limit=500"},
        {
            "label": "raw_map_all", "method": "GET",
            "path": f"/get_mesh_data?representation=raw&map_id={map_id}",
        },
        {
            "label": "raw_map_mesh_fields", "method": "GET",
            "path": f"/get_mesh_data?representation=raw&map_id={map_id}&include=mesh,fields",
        },
        {"label": "openep_export", "method": "GET", "path": f"/epmaps/{map_id}/openep"},
    ]  # fmt: skip
    for method, mask in methods_masks:
        calls.append(
            {
                "label": "area|" + variant_key(method, mask), "method": "POST",
                "path": "/calculate_areas_for_intervals",
                "json": area_request(map_id, method, mask),
            }
        )  # fmt: skip
    return calls


def close(a, b, rtol=2e-7, atol=1e-8) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= atol + rtol * abs(b)


def check(result: dict, call: dict, row: dict, context: str) -> None:
    """Compare a response with what the import worker decoded and computed."""
    digest, label = result["digest"], call["label"]
    problem = None
    if label.startswith("area|"):
        expected = row["area"][label.split("|", 1)[1]]["areas_cm2"]
        got = digest["areas"]
        if len(got) != len(expected) or not all(
            close(g, e) for g, e in zip(got, expected, strict=True)
        ):
            problem = f"areas {got} differ from in-memory {expected}"
    elif label == "map_list" and digest.get("measurement_points") != row["points"]:
        problem = f"map list reports {digest}"
    elif label == "points_page" and (
        digest["count"] != row["points"] or digest["returned"] != min(500, row["points"])
    ):
        problem = f"points page reports {digest}"
    elif label.startswith("raw") and (
        digest["vertices"] != row["vertices"] or digest["faces"] != row["triangles"]
    ):
        problem = f"raw map reports {digest}"
    elif label == "raw_map_all" and digest["points"] != row["points"]:
        problem = f"raw map reports {digest}"
    if problem:
        raise RuntimeError(f"{context} {label}: {problem}")


def environment_record(run: Run, versions: dict) -> dict:
    def read(path):
        try:
            return Path(path).read_text()
        except OSError:
            return ""

    cpu = next(
        (
            line.split(":", 1)[1].strip()
            for line in read("/proc/cpuinfo").splitlines()
            if "model name" in line
        ),
        platform.processor(),
    )
    memory = next(
        (
            int(line.split()[1]) / 1024**2
            for line in read("/proc/meminfo").splitlines()
            if "MemTotal" in line
        ),
        None,
    )
    settings = {}
    for name in (
        "server_version", "shared_buffers", "fsync", "synchronous_commit", "full_page_writes",
        "wal_level", "work_mem", "maintenance_work_mem", "effective_cache_size", "max_connections",
        "autovacuum", "jit", "block_size", "server_encoding", "default_toast_compression",
        "max_wal_size", "checkpoint_timeout", "random_page_cost",
    ):  # fmt: skip
        try:
            settings[name] = run.sql(f"SHOW {name}")[0][0]
        except Exception:
            settings[name] = None

    def git(*command):
        try:
            return subprocess.run(
                ["git", "-C", str(ROOT), *command], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    host = urlsplit(run.admin_url).hostname
    return {
        "run_id": run.run_id,
        "mode": "quick" if run.quick else "full",
        "host": {
            "cpu_model": cpu,
            "logical_cpus": os.cpu_count(),
            "memory_gib": memory,
            "machine": platform.machine(),
            "os": platform.platform(),
            "os_release": next(
                (
                    line.split("=", 1)[1].strip('"')
                    for line in read("/etc/os-release").splitlines()
                    if line.startswith("PRETTY_NAME=")
                ),
                None,
            ),  # fmt: skip
            "virtualisation": "hypervisor flag set"
            if " hypervisor" in read("/proc/cpuinfo")
            else None,
        },
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "postgresql": {
            "version": run.sql("SELECT version()")[0][0],
            "host": host,
            "same_host_as_application": host in ("localhost", "127.0.0.1", "::1", None),
            "settings": settings,
        },
        "server": {
            "kind": run.args.server,
            "command": getattr(run, "server_command", None),
            "transport": "HTTP/1.1 over loopback TCP (127.0.0.1), keep-alive, no TLS",
        },
        "worker_environment": {
            k: run.worker_env[k] for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")
        },
        "source": {
            "checkout": str(ROOT),
            "git_commit": git("rev-parse", "HEAD"),
            "git_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "git_status_src": git(
                "status", "--porcelain", "--", "src", "tools/make_synthetic_fixtures.py"
            ),
            "benchmark_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            **versions,
        },
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def flat(
    row: dict, drop=("area", "tables", "writes", "sizes_after", "rows", "study_ids", "rows_after")
):
    return {k: v for k, v in row.items() if k not in drop}


def orchestrate(args) -> int:
    run = Run(args)
    quick = run.quick
    tiers = TIERS[:1] if quick else TIERS
    if args.tiers:
        tiers = tuple(TIERS[int(i)] for i in args.tiers.split(","))
    repeats = 2 if quick else args.repeats
    run.warm_n = 5 if quick else args.warm
    run.warm_n_slow, run.slow_ms = args.warm_slow, args.slow_ms
    run.warmups = 1 if quick else 3
    area_warm = 3 if quick else 10
    collection_sizes = [1, 4] if quick else [int(v) for v in args.collection.split(",")]
    maps_per_study = [1, 4] if quick else [1, 4, 16, 64]
    signal_tier = TIERS[0] if quick else TIERS[1]
    signal_windows = [4, 8] if quick else [16, 64, 256]
    signal_repeats = 1 if quick else 3
    store_samples = [2500] if quick else [2500, 10000, 40000, 160000]
    cli_repeats = 1 if quick else 3
    concurrency = [(1, 4), (2, 4)] if quick else [(1, 32), (4, 8), (16, 4)]
    # all area variants over REST and the concurrency point: 16,130 vertices, the size
    # nearest to a clinical map; in a reduced run the largest size that is present
    clinical_tier = TIERS[2] if TIERS[2] in tiers else tiers[-1]
    concurrency_vendors = VENDORS[:1] if quick else VENDORS
    only = set(args.only.split(",")) if args.only else None

    def wanted(name):
        return only is None or name in only

    def phase(name, start):
        run.load[name] = _rounded(load_average())
        run.timings[name] = round(time.time() - start, 1)
        log(f"{name} finished in {run.timings[name]} s")
        run.flush()

    try:
        log(f"run {run.run_id}: {'quick' if quick else 'full'} mode, scratch {run.tmp}")
        t = time.time()
        fixtures = run.tmp / "fixtures"
        generator = run.worker(
            "fixtures", input=fixtures,
            spec={"tiers": tiers, "signal_tier": signal_tier, "signal_windows": signal_windows},
        )  # fmt: skip
        template = run.create_database("tpl")
        versions = run.worker("initdb", dburl=run.url(template))
        user = subprocess.run(
            [sys.executable, "-m", "pulse_ep.cli.create_user", "--username", "benchmark-reader",
             f"--password={run.password}", "--role", "readonly"],
            capture_output=True, text=True,
            env={**run.env, "PULSE_EP_DATABASE_URL": run.url(template)},
        )  # fmt: skip
        if user.returncode:
            raise RuntimeError("pulse-ep-create-user failed: " + user.stderr[-2000:])
        phase("setup", t)

        # ── 1. import: decode + write, one fresh process and one fresh database per run ──
        kept: dict[tuple[str, int], tuple[str, dict]] = {}
        if wanted("import") or wanted("rest") or wanted("concurrency"):
            t = time.time()
            jobs = [
                (resolution, points, vendor, repeat)
                for repeat in range(1, repeats + 1)
                for resolution, points in tiers
                for vendor in VENDORS
            ]
            for resolution, points, vendor, repeat in jobs:
                database = run.create_database(f"i_{vendor}_{resolution}_{repeat}", template)
                row = run.worker(
                    "import", dburl=run.url(database),
                    input=fixtures / "maps" / str(resolution) / vendor / "synthetic_study",
                    spec={"vendor": vendor, "resolution": resolution, "points": points,
                          "reloads": 3, "area_warm": area_warm},
                )  # fmt: skip
                row["replicate"] = repeat
                row["load_average_1min"] = load_average()
                run.add("import_runs", flat(row))
                for table, sizes in row["tables"].items():
                    run.add(
                        "import_tables",
                        {"vendor": vendor, "vertices": row["vertices"], "replicate": repeat,
                         "table": table, **sizes},
                    )  # fmt: skip
                for variant, values in row["area"].items():
                    method, mask = variant.split("|")
                    base = {"vendor": vendor, "vertices": row["vertices"], "replicate": repeat,
                            "method": method, "mask": mask}  # fmt: skip
                    run.add(
                        "area_in_memory",
                        {**base, "phase": "first", "call": 1, "ms": values["first_ms"]},
                    )
                    for index, ms in enumerate(values["warm_ms"]):
                        run.add(
                            "area_in_memory", {**base, "phase": "warm", "call": index + 1, "ms": ms}
                        )
                if repeat == 1:
                    kept[(vendor, resolution)] = (database, row)
                else:
                    run.drop_database(database)
                log(f"import {vendor} {row['vertices']} vertices, replicate {repeat}: "
                    f"decode {row['decode_ms']:.0f} ms, write {row['write_ms']:.0f} ms")  # fmt: skip
            phase("import", t)

        # ── 2. command-line import, whole process ──
        if wanted("cli"):
            t = time.time()
            modules = {"carto": "pulse_ep.cli.import_carto", "ensite": "pulse_ep.cli.import_ensite"}
            for repeat in range(1, cli_repeats + 1):
                for resolution, points in tiers:
                    for vendor in VENDORS:
                        database = run.create_database(
                            f"c_{vendor}_{resolution}_{repeat}", template
                        )
                        row = run.worker(
                            "cli", dburl=run.url(database),
                            input=fixtures / "maps" / str(resolution) / vendor / "synthetic_study",
                            spec={"vendor": vendor, "resolution": resolution, "points": points,
                                  "module": modules[vendor], "log": str(run.tmp / "cli.log")},
                        )  # fmt: skip
                        row["replicate"] = repeat
                        if row["rows_after"]["measurement_points"] != points:
                            raise RuntimeError("command-line import stored a different point count")
                        run.add("cli_runs", flat(row))
                        for table, sizes in row["tables"].items():
                            run.add(
                                "cli_tables",
                                {"vendor": vendor, "vertices": row["vertices"], "replicate": repeat,
                                 "table": table, **sizes},
                            )  # fmt: skip
                        run.drop_database(database)
                        log(
                            f"cli {vendor} {row['vertices']} vertices, replicate {repeat}: {row['wall_s']:.2f} s"
                        )
            phase("cli", t)

        # ── 3. REST over loopback, one study and one map per database ──
        if wanted("rest"):
            t = time.time()
            for resolution, points in tiers:
                for vendor in VENDORS:
                    database, row = kept[(vendor, resolution)]
                    token = run.token_for(database)
                    all_variants = (resolution, points) == clinical_tier
                    variants = (
                        [(m, k) for m in METHODS for k in MASKS]
                        if all_variants
                        else [("triangle_mean", k) for k in MASKS]
                    )
                    context = {"series": "map_size", "vendor": vendor, "vertices": row["vertices"],
                               "points": points, "studies": 1, "maps": 1}  # fmt: skip
                    for call in map_calls(row["study_id"], row["map_id"], variants):
                        result = run.series(database, token, context, call)
                        check(result, call, row, f"{vendor} {row['vertices']}")
                    run.stop_server()
                    log(f"rest {vendor} {row['vertices']} vertices done")
            phase("rest", t)

        # ── 4. concurrency on the area route (clinical-size tier) ──
        if wanted("concurrency"):
            t = time.time()
            resolution, points = clinical_tier
            for vendor in concurrency_vendors:
                database, row = kept[(vendor, resolution)]
                token = run.token_for(database)
                for clients, per_client in concurrency:
                    run.stop_server()
                    run.start_server(database)
                    try:
                        result = run.worker(
                            "concurrency", env=run.env,
                            spec={"host": "127.0.0.1", "port": run.port, "token": token,
                                  "clients": clients, "requests_per_client": per_client,
                                  "path": "/calculate_areas_for_intervals",
                                  "json": area_request(row["map_id"], "triangle_mean", 5.0)},
                        )  # fmt: skip
                        memory = run.server_memory()
                    finally:
                        run.stop_server()
                    base = {"vendor": vendor, "vertices": row["vertices"], "clients": clients}
                    for call_row in result["rows"]:
                        run.add("concurrency_calls", {**base, **call_row})
                    run.add(
                        "concurrency_runs",
                        {**base, "requests": result["requests"], "wall_s": result["wall_s"],
                         "throughput_per_s": result["throughput_per_s"],
                         "reconnects": result["reconnects"],
                         "host_busy_before_fraction": result.get("host_busy_before_fraction"),
                         "server_rss_sum_mib": sum(p["rss_mib"] for p in memory),
                         "server_worker_hwm_max_mib": max(
                             (p["hwm_mib"] for p in memory if p["role"] == "worker"), default=None)},
                    )  # fmt: skip
                    log(
                        f"concurrency {vendor}: {clients} clients, {result['throughput_per_s']:.2f} requests/s"
                    )
            phase("concurrency", t)
        for database, _row in list(kept.values()):
            run.drop_database(database)

        # ── 5. collection: N studies of the smallest EnSite export in one database ──
        smallest = fixtures / "maps" / str(tiers[0][0]) / "ensite" / "synthetic_study"
        if wanted("collection"):
            t = time.time()
            for repeat in range(1, (1 if quick else 3) + 1):
                database = run.create_database(f"col_{repeat}", template)
                token = run.token_for(database) if repeat == 1 else None
                previous, total_rel, total_db, first_ids = 0, 0, 0, None
                for size in collection_sizes:
                    part = run.worker(
                        "collection", dburl=run.url(database), input=smallest,
                        spec={"vendor": "ensite", "first": previous + 1, "last": size,
                              "maps_per_study": 1},
                    )  # fmt: skip
                    previous = size
                    total_rel += part["rel_growth_bytes"]
                    total_db += part["db_growth_bytes"]
                    first_ids = first_ids or part["study_ids"]
                    for write in part["writes"]:
                        run.add("collection_writes", {"replicate": repeat, **write})
                    run.add(
                        "collection",
                        {"replicate": repeat, "studies": size, "maps": size,
                         "points_total": size * part["points_per_map"],
                         "vertices_per_map": part["vertices_per_map"],
                         "rel_growth_bytes": total_rel, "db_growth_bytes": total_db,
                         **{f"{name}_total_bytes": sizes["total_bytes"]
                            for name, sizes in part["sizes_after"]["tables"].items()}},
                    )  # fmt: skip
                    if repeat == 1:
                        study_id = first_ids[0]
                        map_id = run.map_id_of(database, study_id)
                        context = {"series": "collection", "vendor": "ensite",
                                   "vertices": part["vertices_per_map"],
                                   "points": part["points_per_map"], "studies": size, "maps": size}  # fmt: skip
                        calls = [c for c in map_calls(study_id, map_id, [("triangle_mean", 5.0)])
                                 if c["label"] in ("study_list", "map_list", "area|triangle_mean|5mm")]  # fmt: skip
                        for call in calls:
                            result = run.series(database, token, context, call)
                            if call["label"] == "study_list" and result["digest"]["count"] != size:
                                raise RuntimeError("study list does not return every study")
                    run.stop_server()
                    log(f"collection replicate {repeat}: {size} studies, {total_rel} bytes")
                run.drop_database(database)
            # one study with M maps
            for count in maps_per_study:
                database = run.create_database(f"mps_{count}", template)
                part = run.worker(
                    "collection", dburl=run.url(database), input=smallest,
                    spec={"vendor": "ensite", "first": 1, "last": 1, "maps_per_study": count},
                )  # fmt: skip
                token = run.token_for(database)
                study_id = part["study_ids"][0]
                context = {"series": "maps_per_study", "vendor": "ensite",
                           "vertices": part["vertices_per_map"], "points": part["points_per_map"],
                           "studies": 1, "maps": count}  # fmt: skip
                call = {"label": "map_list", "method": "GET",
                        "path": f"/list_epmaps_in_study/{study_id}"}  # fmt: skip
                result = run.series(database, token, context, call)
                if result["digest"]["count"] != count:
                    raise RuntimeError("map list does not return every map")
                run.add(
                    "maps_per_study",
                    {"maps": count, "write_ms": part["writes"][0]["write_ms"],
                     "rel_growth_bytes": part["rel_growth_bytes"],
                     "db_growth_bytes": part["db_growth_bytes"]},
                )  # fmt: skip
                run.stop_server()
                run.drop_database(database)
            phase("collection", t)

        # ── 6. signals ──
        if wanted("signals"):
            t = time.time()
            for repeat in range(1, (1 if quick else 5) + 1):
                for samples in store_samples:
                    directory = Path(tempfile.mkdtemp(dir=run.tmp))
                    row = run.worker("signal-store", input=directory,
                                     spec={"samples": samples, "reads": 5})  # fmt: skip
                    run.add("signal_store", {"replicate": repeat, **row})
                    shutil.rmtree(directory)
            for repeat in range(1, signal_repeats + 1):
                for windows in signal_windows:
                    database = run.create_database(f"sig_{windows}_{repeat}", template)
                    run.store_dir = Path(tempfile.mkdtemp(dir=run.tmp))
                    row = run.worker(
                        "signal-import", dburl=run.url(database),
                        input=fixtures / "signals" / str(windows) / "carto" / "synthetic_study",
                        spec={"windows": windows, "store": str(run.store_dir)},
                    )  # fmt: skip
                    run.add("signal_import", {"replicate": repeat, **row})
                    if repeat == 1:
                        token = run.token_for(database)
                        context = {"series": "signals", "vendor": "carto", "vertices": row["vertices"],
                                   "points": row["points"], "studies": 1, "maps": 1, "windows": windows}  # fmt: skip
                        for call in (
                            {"label": "waveform_list", "method": "GET",
                             "path": f"/epmaps/{row['map_id']}/waveforms"},
                            {"label": "waveform_download", "method": "GET",
                             "path": f"/waveforms/{row['first_waveform_id']}/download"},
                        ):  # fmt: skip
                            result = run.series(database, token, context, call)
                            digest = result["digest"]
                            if call["label"] == "waveform_list" and digest.get("count") != windows:
                                raise RuntimeError(f"waveform list reports {digest}")
                            if call["label"] == "waveform_download" and not digest.get(
                                "parquet_magic"
                            ):
                                raise RuntimeError("download is not a Parquet file")
                    run.stop_server()
                    run.drop_database(database)
                    shutil.rmtree(run.store_dir)
                    log(f"signals: {windows} windows, replicate {repeat}: "
                        f"ingest {row['waveform_ingest_ms']:.0f} ms, {row['parquet_bytes']} Parquet bytes")  # fmt: skip
            phase("signals", t)

        # ── output ──
        environment = environment_record(run, {**versions, "fixture_generator": generator})
        environment["duration_s"] = round(time.time() - run.started, 1)
        environment["waited_for_quiet_host_s"] = run.quiet_waited
        environment["phase_duration_s"] = run.timings
        environment["load_average_1min_at_phase_end"] = run.load
        environment["started_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(run.started))
        environment["design"] = {
            "tiers_resolution_points": [list(tier) for tier in tiers],
            "import_repeats": repeats, "cli_repeats": cli_repeats, "rest_warm_calls": run.warm_n,
            "rest_warmups": run.warmups, "rest_warm_calls_slow_series": run.warm_n_slow,
            "rest_slow_series_threshold_ms": run.slow_ms,
            "area_in_memory_warm_calls_per_process": area_warm,
            "collection_sizes": collection_sizes, "maps_per_study": maps_per_study,
            "signal_tier": list(signal_tier), "signal_windows": signal_windows,
            "signal_repeats": signal_repeats, "store_samples": store_samples,
            "concurrency_clients_requests": [list(c) for c in concurrency],
            "all_area_variants_over_rest_at": list(clinical_tier),
            "server_restart_per_route": run.restart_per_route,
            "series_run": sorted(only) if only else "all",
        }  # fmt: skip
        (run.out / "environment.json").write_text(json.dumps(environment, indent=2) + "\n")
        run.flush()
        summary = summarise(run.rows, environment)
        (run.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        log(f"results in {run.out}; total {environment['duration_s']} s")
        return 0
    finally:
        run.stop_server()
        try:
            run.flush()
        except Exception as exc:
            log(f"could not write the raw tables: {exc}")
        for name in list(run.databases):
            try:
                run.drop_database(name)
            except Exception as exc:  # leave a trace, keep dropping the rest
                log(f"could not drop {name}: {exc}")
        run.admin.close()
        if not args.keep_scratch:
            shutil.rmtree(run.tmp, ignore_errors=True)


# ───────────────────────────── summary ─────────────────────────────


def group(rows, *keys):
    out: dict = {}
    for row in rows:
        out.setdefault(tuple(row[k] for k in keys), []).append(row)
    return out


def summarise(rows: dict, environment: dict) -> dict:
    """The table for the paper. Every entry is derived from the raw rows written beside it."""
    summary: dict = {
        "meta": {
            "run_id": environment["run_id"],
            "mode": environment["mode"],
            "duration_s": environment["duration_s"],
            "git_commit": environment["source"]["git_commit"],
            "postgresql": environment["postgresql"]["settings"]["server_version"],
            "units": "ms, s, bytes and MiB (2^20 bytes) as named in each key",
            "statistics": "median with min-max for fresh-process replicates (n given); "
            "median with 5th-95th percentile (linear interpolation) for warm request series",
        }
    }
    mib = 1024**2

    imports = {}
    for (vendor, vertices), runs in sorted(
        group(rows.get("import_runs", []), "vendor", "vertices").items()
    ):
        growth = sorted({r["rel_growth_bytes"] for r in runs})
        database = sorted({r["db_growth_bytes"] for r in runs})
        entry = {
            "points": runs[0]["points"],
            "triangles": runs[0]["triangles"],
            "source_files": runs[0]["source_files"],
            "source_bytes": runs[0]["source_bytes"],
            "decode_ms": describe(r["decode_ms"] for r in runs),
            "write_ms": describe(r["write_ms"] for r in runs),
            "import_ms": describe(r["import_ms"] for r in runs),
            "write_share_of_import": percentile([r["write_ms"] / r["import_ms"] for r in runs], 50),
            "decode_cpu_ms": describe(r["decode_cpu_ms"] for r in runs),
            "write_client_cpu_ms": describe(r["write_client_cpu_ms"] for r in runs),
            "host_cpu_busy_fraction": describe(r["host_cpu_busy_fraction"] for r in runs),
            "host_busy_before_fraction": describe(r["host_busy_before_fraction"] for r in runs),
            "runs_started_on_busy_host": sum(r["host_busy_before_fraction"] > 0.25 for r in runs),
            "startup_s": describe(r["startup_s"] for r in runs),
            "reload_with_points_ms": describe(r["reload_with_points_ms"] for r in runs),
            "reload_without_points_ms": describe(r["reload_without_points_ms"] for r in runs),
            "rss_before_mib": describe(r["rss_before_mib"] for r in runs),
            "peak_rss_after_decode_mib": describe(r["hwm_after_decode_mib"] for r in runs),
            "peak_rss_after_write_mib": describe(r["hwm_after_write_mib"] for r in runs),
            "rss_attributable_to_decode_mib": describe(
                r["hwm_after_decode_mib"] - r["rss_before_mib"] for r in runs
            ),
            "rss_attributable_to_import_mib": describe(
                r["hwm_after_write_mib"] - r["rss_before_mib"] for r in runs
            ),
            "rel_growth_bytes": {
                "n_databases": len(runs), "distinct_values": growth,
                "identical_in_all_databases": len(growth) == 1,
                "median": percentile([r["rel_growth_bytes"] for r in runs], 50),
                "median_mib": percentile([r["rel_growth_bytes"] for r in runs], 50) / mib,
            },
            "db_growth_bytes": {
                "n_databases": len(runs), "distinct_values": database,
                "identical_in_all_databases": len(database) == 1,
                "median": percentile([r["db_growth_bytes"] for r in runs], 50),
                "median_mib": percentile([r["db_growth_bytes"] for r in runs], 50) / mib,
            },
            "tables_total_bytes_replicate_1": {
                t["table"]: t["total_bytes"]
                for t in rows.get("import_tables", [])
                if (t["vendor"], t["vertices"], t["replicate"]) == (vendor, vertices, 1)
                and t["total_bytes"]
            },
        }  # fmt: skip
        imports.setdefault(vendor, {})[str(vertices)] = entry
    summary["import"] = imports

    cli = {}
    for (vendor, vertices), runs in sorted(
        group(rows.get("cli_runs", []), "vendor", "vertices").items()
    ):
        growth = sorted({r["rel_growth_bytes"] for r in runs})
        cli.setdefault(vendor, {})[str(vertices)] = {
            "wall_s": describe(r["wall_s"] for r in runs),
            "peak_rss_mib": describe(r["peak_rss_mib"] for r in runs),
            "rel_growth_bytes": {"n_databases": len(runs), "distinct_values": growth,
                                 "median_mib": percentile(sorted(r["rel_growth_bytes"] for r in runs), 50) / mib},
            "tables_total_bytes_replicate_1": {
                t["table"]: t["total_bytes"]
                for t in rows.get("cli_tables", [])
                if (t["vendor"], t["vertices"], t["replicate"]) == (vendor, vertices, 1)
                and t["total_bytes"]
            },
        }  # fmt: skip
    summary["cli_import"] = cli

    area = {}
    for (vendor, vertices, method, mask), calls in sorted(
        group(rows.get("area_in_memory", []), "vendor", "vertices", "method", "mask").items()
    ):
        area.setdefault(vendor, {}).setdefault(str(vertices), {})[f"{method}|{mask}"] = {
            "first_call_ms": describe(c["ms"] for c in calls if c["phase"] == "first"),
            "warm_ms": describe((c["ms"] for c in calls if c["phase"] == "warm"), percentiles=True),
        }
    summary["area_in_memory"] = area

    memory = group(
        rows.get("server_memory", []), "series", "vendor", "vertices", "studies", "maps", "route"
    )
    busy = {
        (r["series"], r["vendor"], r["vertices"], r["studies"], r["maps"], r["route"]): r.get(
            "host_busy_before_fraction"
        )
        for r in rows.get("rest_series", [])
        if r["series"] != "signals"
    }
    rest: dict = {}
    for key, calls in sorted(
        group(
            rows.get("rest_calls", []), "series", "vendor", "vertices", "studies", "maps", "route"
        ).items(),
        key=lambda item: tuple(str(v) for v in item[0]),
    ):
        series, vendor, vertices, studies, maps, route = key
        if series == "signals":
            continue
        processes = memory.get(key, [])
        entry = {
            "first_call_ms": next(c["ms"] for c in calls if c["phase"] == "first"),
            "first_call_on_fresh_server": bool(calls[0].get("server_fresh")),
            "host_busy_before_fraction": busy.get(key),
            "warm_ms": describe((c["ms"] for c in calls if c["phase"] == "warm"), percentiles=True),
            "response_bytes": calls[-1]["bytes"],
            "server_rss_sum_mib": sum(p["rss_mib"] for p in processes),
            "server_worker_hwm_max_mib": max(
                (p["hwm_mib"] for p in processes if p["role"] == "worker"), default=None
            ),
        }
        node = rest.setdefault(series, {}).setdefault(vendor, {})
        label = {"map_size": str(vertices), "collection": f"studies={studies}",
                 "maps_per_study": f"maps={maps}"}[series]  # fmt: skip
        node.setdefault(label, {})[route] = entry
    summary["rest"] = rest

    signal_rest: dict = {}
    for (windows, route), calls in sorted(
        group(
            [c for c in rows.get("rest_calls", []) if c["series"] == "signals"], "windows", "route"
        ).items()
    ):
        signal_rest.setdefault(str(windows), {})[route] = {
            "first_call_ms": next(c["ms"] for c in calls if c["phase"] == "first"),
            "warm_ms": describe((c["ms"] for c in calls if c["phase"] == "warm"), percentiles=True),
            "response_bytes": calls[-1]["bytes"],
        }

    collection = {}
    for (studies,), runs in sorted(group(rows.get("collection", []), "studies").items()):
        growth = sorted({r["rel_growth_bytes"] for r in runs})
        collection[str(studies)] = {
            "maps": runs[0]["maps"], "points_total": runs[0]["points_total"],
            "rel_growth_bytes": {"n_databases": len(runs), "distinct_values": growth,
                                 "identical_in_all_databases": len(growth) == 1,
                                 "median": percentile(sorted(r["rel_growth_bytes"] for r in runs), 50)},
            "db_growth_bytes": {"distinct_values": sorted({r["db_growth_bytes"] for r in runs})},
        }  # fmt: skip
    writes = rows.get("collection_writes", [])
    if writes:
        edges = [int(k) for k in collection]
        low = 0
        for edge in edges:
            part = [w["write_ms"] for w in writes if low < w["study_index"] <= edge]
            collection[str(edge)]["write_ms_per_study_since_previous_size"] = describe(
                part, percentiles=True
            )
            low = edge
    summary["collection"] = collection
    summary["maps_per_study"] = {str(r["maps"]): flat(r) for r in rows.get("maps_per_study", [])}

    store = {}
    for (samples,), runs in sorted(group(rows.get("signal_store", []), "samples").items()):
        store[str(samples)] = {
            "channels": runs[0]["channels"], "signal_bytes": runs[0]["signal_bytes"],
            "parquet_bytes": sorted({r["parquet_bytes"] for r in runs}),
            "write_ms": describe(r["write_ms"] for r in runs),
            "read_two_channels_warm_ms": describe(r["read_two_channels_warm_ms"] for r in runs),
        }  # fmt: skip
    summary["signal_store"] = store
    signals = {}
    for (windows,), runs in sorted(group(rows.get("signal_import", []), "windows").items()):
        entry = {
            key: runs[0][key]
            for key in ("channels", "samples_per_window", "vertices", "points", "source_signal_bytes",
                        "float64_sample_bytes", "parquet_files", "waveform_rows")
        }  # fmt: skip
        entry["parquet_bytes"] = sorted({r["parquet_bytes"] for r in runs})
        entry["waveforms_table_growth_bytes"] = sorted(
            {r["waveforms_table_growth_bytes"] for r in runs}
        )
        entry["rel_growth_bytes"] = sorted({r["rel_growth_bytes"] for r in runs})
        for key in ("decode_ms", "write_ms", "waveform_ingest_ms", "waveform_commit_ms",
                    "import_with_signals_ms"):  # fmt: skip
            entry[key] = describe(r[key] for r in runs)
        entry["rss_before_mib"] = describe(r["rss_before_mib"] for r in runs)
        entry["peak_rss_mib"] = describe(r["hwm_after_mib"] for r in runs)
        entry["rest"] = signal_rest.get(str(windows), {})
        signals[str(windows)] = entry
    summary["signal_import"] = signals

    concurrency = {}
    calls = group(rows.get("concurrency_calls", []), "vendor", "vertices", "clients")
    for r in rows.get("concurrency_runs", []):
        key = (r["vendor"], r["vertices"], r["clients"])
        concurrency.setdefault(r["vendor"], {})[f"clients={r['clients']}"] = {
            "vertices": r["vertices"], "requests": r["requests"], "wall_s": r["wall_s"],
            "reconnects": r.get("reconnects"),
            "host_busy_before_fraction": r.get("host_busy_before_fraction"),
            "throughput_per_s": r["throughput_per_s"],
            "latency_ms": describe((c["ms"] for c in calls[key]), percentiles=True),
            "server_rss_sum_mib": r["server_rss_sum_mib"],
            "server_worker_hwm_max_mib": r["server_worker_hwm_max_mib"],
        }  # fmt: skip
    summary["concurrency_area_route"] = concurrency

    # ── fits, measured range only ──
    fits: dict = {}
    for vendor, sizes in imports.items():
        x = sorted(int(v) for v in sizes)
        if len(x) < 3:
            continue

        def pick(key, sub="median", sizes=sizes, x=x):
            return [sizes[str(v)][key][sub] for v in x]

        fits[vendor] = {
            "x": "vertices (acquisition points grow in proportion: 64, 256, 1,024, 4,096)",
            "decode_ms": power_fit(x, pick("decode_ms")),
            "write_ms": power_fit(x, pick("write_ms")),
            "import_ms": power_fit(x, pick("import_ms")),
            "rel_growth_bytes": linear_fit(x, pick("rel_growth_bytes")),
            "rss_attributable_to_import_mib": linear_fit(x, pick("rss_attributable_to_import_mib")),
        }
        node = rest.get("map_size", {}).get(vendor, {})
        for route in (
            "area|triangle_mean|none",
            "area|triangle_mean|5mm",
            "raw_map_all",
            "openep_export",
        ):
            if all(route in node.get(str(v), {}) for v in x):
                fits[vendor][f"rest_warm_ms|{route}"] = power_fit(
                    x, [node[str(v)][route]["warm_ms"]["median"] for v in x]
                )
        variant = "triangle_mean|none"
        if all(variant in area.get(vendor, {}).get(str(v), {}) for v in x):
            fits[vendor]["area_in_memory_warm_ms|triangle_mean|none"] = power_fit(
                x, [area[vendor][str(v)][variant]["warm_ms"]["median"] for v in x]
            )
    if len(collection) >= 3:
        x = sorted(int(v) for v in collection)
        fits["collection"] = {
            "x": "studies in the database (one 962-vertex EnSite map with 64 points each)",
            "rel_growth_bytes": linear_fit(
                x, [collection[str(v)]["rel_growth_bytes"]["median"] for v in x]
            ),
        }
        node = rest.get("collection", {}).get("ensite", {})
        for route in ("study_list", "map_list", "area|triangle_mean|5mm"):
            if all(route in node.get(f"studies={v}", {}) for v in x):
                fits["collection"][f"rest_warm_ms|{route}"] = linear_fit(
                    x, [node[f"studies={v}"][route]["warm_ms"]["median"] for v in x]
                )
    if len(signals) >= 3:
        x = sorted(int(v) for v in signals)
        fits["signals"] = {
            "x": "point-linked windows (2,500 samples x 16 channels each)",
            "waveform_ingest_ms": linear_fit(
                x, [signals[str(v)]["waveform_ingest_ms"]["median"] for v in x]
            ),
            "parquet_bytes": linear_fit(x, [signals[str(v)]["parquet_bytes"][0] for v in x]),
            "waveforms_table_growth_bytes": linear_fit(
                x, [signals[str(v)]["waveforms_table_growth_bytes"][0] for v in x]
            ),
        }
    summary["fits"] = fits
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=ROOT / "publication/performance/results")
    parser.add_argument(
        "--database-url",
        default=os.getenv("PULSE_BENCH_DATABASE_URL") or os.getenv("PULSE_EP_TEST_DATABASE_URL"),
        help="Any database on the server; the role must be allowed to CREATE DATABASE.",
    )
    parser.add_argument(
        "--quick", action="store_true", help="Smallest size only, about two minutes."
    )
    parser.add_argument(
        "--repeats", type=int, default=5, help="Fresh processes per vendor and size."
    )
    parser.add_argument("--warm", type=int, default=30, help="Timed warm requests per series.")
    parser.add_argument(
        "--warm-slow",
        type=int,
        default=10,
        help="Timed warm requests for a series whose requests exceed --slow-ms.",
    )
    parser.add_argument("--slow-ms", type=float, default=1500.0)
    parser.add_argument("--verbose", action="store_true", help="Log every request series.")
    parser.add_argument(
        "--quiet-wait",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="Total time the run may spend waiting for other work on the host to stop.",
    )
    parser.add_argument("--collection", default="1,16,64,256", help="Collection sizes (studies).")
    parser.add_argument(
        "--server",
        choices=("gunicorn", "waitress", "flask"),
        default="waitress" if sys.platform == "win32" else "gunicorn",
        help="gunicorn as in the Dockerfile; waitress where gunicorn does not run (Windows)",
    )
    parser.add_argument(
        "--only", help="Comma-separated subset: import,cli,rest,concurrency,collection,signals"
    )
    parser.add_argument(
        "--tiers", help="Comma-separated size indices 0-3 (default: all; --quick: 0)."
    )
    parser.add_argument(
        "--restart-per-route",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Start the server anew before every request series (default: yes; --quick: no).",
    )
    parser.add_argument("--keep-scratch", action="store_true")
    parser.add_argument(
        "--summarise", type=Path, help="Rebuild summary.json from the CSV files here."
    )
    parser.add_argument("--worker", choices=tuple(WORKERS), help=argparse.SUPPRESS)
    parser.add_argument("--spec", help=argparse.SUPPRESS)
    parser.add_argument("--input", help=argparse.SUPPRESS)
    parser.add_argument("--dburl", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(WORKERS[args.worker](args), allow_nan=False))
        return 0
    if args.summarise:
        return resummarise(args.summarise)
    if not args.database_url:
        parser.error("set PULSE_BENCH_DATABASE_URL or pass --database-url")
    if args.repeats < 3 and not args.quick:
        parser.error("the storage statement needs at least three independent databases")
    return orchestrate(args)


def resummarise(directory: Path) -> int:
    def convert(value):
        if value == "":
            return None
        for cast in (int, float):
            try:
                return cast(value)
            except ValueError:
                continue
        return value

    rows = {}
    for path in sorted(directory.glob("*.csv")):
        with path.open(newline="") as stream:
            rows[path.stem] = [
                {k: convert(v) for k, v in row.items()} for row in csv.DictReader(stream)
            ]
    environment = json.loads((directory / "environment.json").read_text())
    (directory / "summary.json").write_text(
        json.dumps(summarise(rows, environment), indent=2) + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
