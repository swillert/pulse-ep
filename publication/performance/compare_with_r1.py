#!/usr/bin/env python3
"""Put the first-round package's published performance values beside this benchmark's.

    python publication/performance/compare_with_r1.py \
        /path/to/09_Validation_and_reproduction/performance publication/performance/results

Reads the package's CSV files as they were delivered (summary.csv, persistence.csv,
api_summary.csv, environment files) and ``results/summary.json``; writes
``results/comparison_with_r1.json`` and ``results/comparison_with_r1.md``. Each row
states what the package's number measured and what this benchmark's number measures;
``same_quantity`` says whether the two may be compared at all. The hosts differ, so
times are never expected to agree; byte counts are.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

VENDOR = {"carto": "CARTO 3", "ensite": "EnSite X"}
R1_LABEL = (
    "first-round package (unreleased build of 10 November 2026), Apple M4 (32 GB); database figures on "
    "PGlite 0.5.7 (PostgreSQL 18.3 compiled to WebAssembly, one connection)"
)


def read(path: Path) -> list[dict]:
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("package", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.results / "summary.json").read_text())
    environment = json.loads((args.results / "environment.json").read_text())
    r1 = {
        (r["vendor"], r["vertices"], r["waveform_samples"], r["studies"], r["quantity"]): r
        for r in read(args.package / "summary.csv")
    }
    persistence = {(r["vendor"], r["vertices"]): r for r in read(args.package / "persistence.csv")}
    api = {
        (r["route"], r["vendor"], r["vertices"]): r for r in read(args.package / "api_summary.csv")
    }
    rows = []

    def add(
        quantity, cell, published, source, measured_r1, ours, key, measured_here, same, note=""
    ):
        rows.append(
            {
                "quantity": quantity, "cell": cell, "r1_value": published, "r1_file": source,
                "r1_measures": measured_r1, "here_value": ours, "here_key": key,
                "here_measures": measured_here, "same_quantity": same, "note": note,
            }
        )  # fmt: skip

    for vendor, sizes in summary["import"].items():
        for vertices, cell in sizes.items():
            name = f"{VENDOR[vendor]}, {int(vertices):,} vertices"
            base = f"import.{vendor}.{vertices}"
            item = r1.get((vendor, vertices, "", "", "parse_ms"))
            if item:
                add("decode, ms", name, float(item["median"]), "summary.csv parse_ms (n=5)",
                    "decode into memory, fresh process", cell["decode_ms"]["median"],
                    f"{base}.decode_ms.median", "decode into memory, fresh process", True)  # fmt: skip
            item = persistence.get((vendor, vertices))
            if item:
                add("database write, ms", name, float(item["persist_ms"]), "persistence.csv (n=1)",
                    "persist_study into PGlite through a JSON-over-pipe adapter, after decode "
                    "in the same process", cell["write_ms"]["median"], f"{base}.write_ms.median",
                    "persist_study into PostgreSQL through psycopg2, fresh process", False,
                    "same call, different database engine and driver")  # fmt: skip
            item = r1.get((vendor, vertices, "", "", "parse_peak_mib"))
            if item:
                add("whole-process peak RSS after decode, MiB", name, float(item["median"]),
                    "summary.csv parse_peak_mib (n=5)", "ru_maxrss after decode (macOS)",
                    cell["peak_rss_after_decode_mib"]["median"],
                    f"{base}.peak_rss_after_decode_mib.median", "VmHWM after decode (Linux)", True,
                    "includes interpreter and libraries on both hosts; the baseline differs "
                    "by platform")  # fmt: skip
            item = r1.get((vendor, vertices, "", "", "growth_bytes"))
            if item:
                ours = cell["rel_growth_bytes"]
                add("relation growth, bytes", name, int(float(item["median"])),
                    "summary.csv growth_bytes (one database; listed with n=5)",
                    "sum of pg_total_relation_size above the empty schema; rows loaded with "
                    "json_populate_recordset", ours["distinct_values"],
                    f"{base}.rel_growth_bytes.distinct_values",
                    f"same sum after persist_study; {ours['n_databases']} fresh databases", True,
                    "equal" if ours["distinct_values"] == [int(float(item["median"]))] else "differs")  # fmt: skip
            area = (
                summary["area_in_memory"]
                .get(vendor, {})
                .get(vertices, {})
                .get("triangle_mean|none")
            )
            item = r1.get((vendor, vertices, "", "", "area_ms"))
            if item and area:
                add("three-band area on decoded arrays, first call, ms", name, float(item["median"]),
                    "summary.csv area_ms (n=5)", "one call per fresh process",
                    area["first_call_ms"]["median"],
                    f"area_in_memory.{vendor}.{vertices}.triangle_mean|none.first_call_ms.median",
                    "first call per fresh process", True)  # fmt: skip
                add("three-band area on decoded arrays, warm, ms", name, None, "not measured", "-",
                    area["warm_ms"]["median"],
                    f"area_in_memory.{vendor}.{vertices}.triangle_mean|none.warm_ms.median",
                    "later calls in the same process", False)  # fmt: skip
            rest = summary["rest"].get("map_size", {}).get(vendor, {}).get(vertices, {})
            item = api.get(("interval_areas", vendor, vertices))
            if item and "area|triangle_mean|none" in rest:
                add("area route, unmasked, ms", name, float(item["median_ms"]),
                    "api_summary.csv interval_areas (n=5)",
                    "Flask test client in the server's own process, PGlite, no socket",
                    rest["area|triangle_mean|none"]["warm_ms"]["median"],
                    f"rest.map_size.{vendor}.{vertices}.area|triangle_mean|none.warm_ms.median",
                    "HTTP over loopback to gunicorn, PostgreSQL, separate client process", False,
                    "same route and request, different transport and database engine")  # fmt: skip
            item = api.get(("list_maps", vendor, vertices))
            if item and "map_list" in rest:
                add("map list route, ms", name, float(item["median_ms"]),
                    "api_summary.csv list_maps (n=5)", "Flask test client, PGlite",
                    rest["map_list"]["warm_ms"]["median"],
                    f"rest.map_size.{vendor}.{vertices}.map_list.warm_ms.median",
                    "HTTP over loopback to gunicorn, PostgreSQL", False)  # fmt: skip

    for studies, cell in summary.get("collection", {}).items():
        item = r1.get(("", "", "", studies, "growth_bytes"))
        if item:
            ours = cell["rel_growth_bytes"]
            add("collection relation growth, bytes", f"{studies} studies in the database", int(float(item["median"])),
                "summary.csv growth_bytes (studies)", "copies inserted by SQL in PGlite",
                ours["distinct_values"], f"collection.{studies}.rel_growth_bytes.distinct_values",
                f"studies written by persist_study; {ours['n_databases']} fresh databases", True,
                "equal" if ours["distinct_values"] == [int(float(item["median"]))] else "differs")  # fmt: skip
        item = r1.get(("", "", "", studies, "catalogue_ms"))
        node = summary["rest"].get("collection", {}).get("ensite", {}).get(f"studies={studies}", {})
        if item and "map_list" in node:
            add("listing of one study's maps, ms", f"{studies} studies in the database", float(item["median"]),
                "summary.csv catalogue_ms", "one hand-written SQL statement timed inside Node (PGlite)",
                node["map_list"]["warm_ms"]["median"],
                f"rest.collection.ensite.studies={studies}.map_list.warm_ms.median",
                "the application's map-list route over HTTP", False,
                "different operation: SQL statement against REST route")  # fmt: skip

    for samples, cell in summary.get("signal_store", {}).items():
        for quantity, key, ours in (
            ("parquet_bytes", "parquet_bytes", cell["parquet_bytes"]),
            ("write_ms", "write_ms.median", cell["write_ms"]["median"]),
            ("projected_read_ms", "read_two_channels_warm_ms.median",
             cell["read_two_channels_warm_ms"]["median"]),
        ):  # fmt: skip
            item = r1.get(("", "", samples, "", quantity))
            if item:
                add(f"signal store {quantity}", f"{int(samples):,} samples x 16 channels",
                    float(item["median"]), f"summary.csv {quantity} (n=5)",
                    "FilesystemStore, pyarrow 20.0.0", ours, f"signal_store.{samples}.{key}",
                    f"FilesystemStore, pyarrow {environment['source']['libraries']['pyarrow']}",
                    True,
                    "byte counts depend on the pyarrow version" if quantity == "parquet_bytes" else "")  # fmt: skip

    result = {
        "r1": R1_LABEL,
        "here": {
            "host": environment["host"],
            "postgresql": environment["postgresql"]["version"],
            "git_commit": environment["source"]["git_commit"],
        },
        "rows": rows,
    }
    (args.results / "comparison_with_r1.json").write_text(json.dumps(result, indent=2) + "\n")

    def show(value):
        if value is None:
            return "-"
        if isinstance(value, list):
            return ", ".join(f"{v:,}" for v in value)
        if isinstance(value, float):
            return f"{value:,.3f}" if value < 100 else f"{value:,.1f}"
        return f"{value:,}"

    lines = [
        "| Quantity | Cell | First-round package | This benchmark | Same quantity | Note |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['quantity']} | {row['cell']} | {show(row['r1_value'])} | {show(row['here_value'])} "
            f"| {'yes' if row['same_quantity'] else 'no'} | {row['note']} |"
        )
    (args.results / "comparison_with_r1.md").write_text("\n".join(lines) + "\n")
    print(f"{len(rows)} rows written to {args.results / 'comparison_with_r1.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
