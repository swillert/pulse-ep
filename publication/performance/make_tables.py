#!/usr/bin/env python3
"""Numbers for the manuscript, each with the summary.json key it comes from.

    python publication/performance/make_tables.py publication/performance/results

Writes into the results directory:

* ``manuscript_numbers.md``   trace table: name, value as printed, unit, JSON key
* ``manuscript_numbers.tex``  one ``\\newcommand`` per number, for the LaTeX sources
* ``summary_table.md``        the per-size table (both vendors)

A number in the text is to be taken from these files and from nowhere else, so that
a new run of the benchmark changes text and table together.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

SIZES = ("962", "3970", "16130", "65026")
VENDORS = (("carto", "Carto"), ("ensite", "Ensite"))
SIZE_NAME = {"962": "A", "3970": "B", "16130": "C", "65026": "D"}


DIGITS = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")


def macro(name: str) -> str:
    """A LaTeX control word for a number's name (letters only: digits are spelled)."""
    return "\\Perf" + "".join(DIGITS[int(c)] if c.isdigit() else c for c in name)


def lookup(data, path: str):
    node = data
    for part in path.split("/"):
        if isinstance(node, list):
            node = node[int(part)]
        else:
            node = node[part]
    return node


def entries() -> list[tuple[str, str, float, int, str]]:
    """(name, key, divisor, decimals, unit)."""
    out = []
    for vendor, tag in VENDORS:
        for size in SIZES:
            s = SIZE_NAME[size]
            base = f"import/{vendor}/{size}"
            out += [
                (f"{tag}{s}DecodeS", f"{base}/decode_ms/median", 1000, 2, "s"),
                (f"{tag}{s}WriteS", f"{base}/write_ms/median", 1000, 2, "s"),
                (f"{tag}{s}ImportS", f"{base}/import_ms/median", 1000, 2, "s"),
                (f"{tag}{s}ImportMinS", f"{base}/import_ms/min", 1000, 2, "s"),
                (f"{tag}{s}ImportMaxS", f"{base}/import_ms/max", 1000, 2, "s"),
                (f"{tag}{s}WriteShare", f"{base}/write_share_of_import", 0.01, 0, "%"),
                (f"{tag}{s}RssBefore", f"{base}/rss_before_mib/median", 1, 0, "MiB"),
                (f"{tag}{s}RssPeak", f"{base}/peak_rss_after_write_mib/median", 1, 0, "MiB"),
                (f"{tag}{s}RssDecode", f"{base}/rss_attributable_to_decode_mib/median", 1, 0, "MiB"),
                (f"{tag}{s}RssImport", f"{base}/rss_attributable_to_import_mib/median", 1, 0, "MiB"),
                (f"{tag}{s}GrowthMiB", f"{base}/rel_growth_bytes/median_mib", 1, 2, "MiB"),
                (f"{tag}{s}GrowthBytes", f"{base}/rel_growth_bytes/median", 1, 0, "bytes"),
                (f"{tag}{s}DbGrowthMiB", f"{base}/db_growth_bytes/median_mib", 1, 2, "MiB"),
                (f"{tag}{s}ReloadMs", f"{base}/reload_with_points_ms/median", 1, 0, "ms"),
                (f"{tag}{s}CliS", f"cli_import/{vendor}/{size}/wall_s/median", 1, 1, "s"),
                (f"{tag}{s}CliRss", f"cli_import/{vendor}/{size}/peak_rss_mib/median", 1, 0, "MiB"),
                (f"{tag}{s}CliGrowthMiB", f"cli_import/{vendor}/{size}/rel_growth_bytes/median_mib", 1, 2, "MiB"),
            ]  # fmt: skip
            area = f"area_in_memory/{vendor}/{size}"
            out += [
                (f"{tag}{s}AreaFirstMs", f"{area}/triangle_mean|none/first_call_ms/median", 1, 1, "ms"),
                (f"{tag}{s}AreaWarmMs", f"{area}/triangle_mean|none/warm_ms/median", 1, 1, "ms"),
                (f"{tag}{s}AreaMaskWarmMs", f"{area}/triangle_mean|5mm/warm_ms/median", 1, 1, "ms"),
                (f"{tag}{s}AreaPlMaskWarmMs", f"{area}/piecewise_linear|5mm/warm_ms/median", 1, 1, "ms"),
                (f"{tag}{s}AreaOeMaskWarmMs", f"{area}/openep|5mm/warm_ms/median", 1, 1, "ms"),
            ]  # fmt: skip
            rest = f"rest/map_size/{vendor}/{size}"
            routes = [
                ("StudyList", "study_list"), ("MapList", "map_list"), ("Points", "points_page"),
                ("RawAll", "raw_map_all"), ("RawMesh", "raw_map_mesh_fields"),
                ("OpenEP", "openep_export"), ("AreaTm", "area|triangle_mean|none"),
                ("AreaTmMask", "area|triangle_mean|5mm"), ("AreaPl", "area|piecewise_linear|none"),
                ("AreaPlMask", "area|piecewise_linear|5mm"), ("AreaOe", "area|openep|none"),
                ("AreaOeMask", "area|openep|5mm"),
            ]  # fmt: skip
            for name, route in routes:
                out += [
                    (f"{tag}{s}Rest{name}Ms", f"{rest}/{route}/warm_ms/median", 1, 0, "ms"),
                    (f"{tag}{s}Rest{name}Lo", f"{rest}/{route}/warm_ms/p05", 1, 0, "ms"),
                    (f"{tag}{s}Rest{name}Hi", f"{rest}/{route}/warm_ms/p95", 1, 0, "ms"),
                    (f"{tag}{s}Rest{name}N", f"{rest}/{route}/warm_ms/n", 1, 0, "requests"),
                    (f"{tag}{s}Rest{name}First", f"{rest}/{route}/first_call_ms", 1, 0, "ms"),
                    (f"{tag}{s}Rest{name}KiB", f"{rest}/{route}/response_bytes", 1024, 0, "KiB"),
                    (f"{tag}{s}Rest{name}ServerRss", f"{rest}/{route}/server_rss_sum_mib", 1, 0, "MiB"),
                    (f"{tag}{s}Rest{name}WorkerPeak", f"{rest}/{route}/server_worker_hwm_max_mib", 1, 0, "MiB"),
                ]  # fmt: skip
        for clients in (1, 4, 16):
            node = f"concurrency_area_route/{vendor}/clients={clients}"
            out += [
                (f"{tag}Conc{clients}PerS", f"{node}/throughput_per_s", 1, 1, "requests/s"),
                (f"{tag}Conc{clients}Ms", f"{node}/latency_ms/median", 1, 0, "ms"),
                (f"{tag}Conc{clients}Hi", f"{node}/latency_ms/p95", 1, 0, "ms"),
                (f"{tag}Conc{clients}ServerRss", f"{node}/server_rss_sum_mib", 1, 0, "MiB"),
            ]
        for quantity, name in (
            ("decode_ms", "Decode"),
            ("write_ms", "Write"),
            ("import_ms", "Import"),
        ):
            out.append((f"{tag}Fit{name}Exponent", f"fits/{vendor}/{quantity}/b", 1, 2, ""))
        out += [
            (f"{tag}FitAreaRestExponent", f"fits/{vendor}/rest_warm_ms|area|triangle_mean|5mm/b", 1, 2, ""),
            (f"{tag}FitGrowthBytesPerVertex", f"fits/{vendor}/rel_growth_bytes/b", 1, 1, "bytes/vertex"),
            (f"{tag}FitRssMiBPerKVertex", f"fits/{vendor}/rss_attributable_to_import_mib/b", 0.001, 2, "MiB per 1,000 vertices"),
        ]  # fmt: skip
    for studies in (1, 16, 64, 256):
        node = f"rest/collection/ensite/studies={studies}"
        out += [
            (f"Coll{studies}GrowthMiB", f"collection/{studies}/rel_growth_bytes/median", 1024**2, 2, "MiB"),
            (f"Coll{studies}GrowthBytes", f"collection/{studies}/rel_growth_bytes/median", 1, 0, "bytes"),
            (f"Coll{studies}StudyListMs", f"{node}/study_list/warm_ms/median", 1, 1, "ms"),
            (f"Coll{studies}StudyListHi", f"{node}/study_list/warm_ms/p95", 1, 1, "ms"),
            (f"Coll{studies}MapListMs", f"{node}/map_list/warm_ms/median", 1, 1, "ms"),
            (f"Coll{studies}AreaMs", f"{node}/area|triangle_mean|5mm/warm_ms/median", 1, 1, "ms"),
            (f"Coll{studies}WriteMs", f"collection/{studies}/write_ms_per_study_since_previous_size/median", 1, 0, "ms"),
        ]  # fmt: skip
    out.append(("CollFitBytesPerStudy", "fits/collection/rel_growth_bytes/b", 1, 0, "bytes/study"))
    for maps in (1, 4, 16, 64):
        out += [
            (f"Maps{maps}ListMs", f"rest/maps_per_study/ensite/maps={maps}/map_list/warm_ms/median", 1, 1, "ms"),
            (f"Maps{maps}WriteMs", f"maps_per_study/{maps}/write_ms", 1, 0, "ms"),
            (f"Maps{maps}GrowthMiB", f"maps_per_study/{maps}/rel_growth_bytes", 1024**2, 2, "MiB"),
        ]  # fmt: skip
    for windows in (16, 64, 256):
        node = f"signal_import/{windows}"
        out += [
            (f"Sig{windows}IngestS", f"{node}/waveform_ingest_ms/median", 1000, 2, "s"),
            (f"Sig{windows}TotalS", f"{node}/import_with_signals_ms/median", 1000, 2, "s"),
            (f"Sig{windows}ParquetMiB", f"{node}/parquet_bytes/0", 1024**2, 2, "MiB"),
            (f"Sig{windows}SourceMiB", f"{node}/source_signal_bytes", 1024**2, 1, "MiB"),
            (f"Sig{windows}TableKiB", f"{node}/waveforms_table_growth_bytes/0", 1024, 0, "KiB"),
            (f"Sig{windows}PeakRss", f"{node}/peak_rss_mib/median", 1, 0, "MiB"),
            (f"Sig{windows}ListMs", f"{node}/rest/waveform_list/warm_ms/median", 1, 1, "ms"),
            (f"Sig{windows}DownloadMs", f"{node}/rest/waveform_download/warm_ms/median", 1, 1, "ms"),
        ]  # fmt: skip
    out += [
        ("SigFitIngestMsPerWindow", "fits/signals/waveform_ingest_ms/b", 1, 1, "ms/window"),
        ("SigFitParquetKiBPerWindow", "fits/signals/parquet_bytes/b", 1024, 1, "KiB/window"),
        ("SigFitTableBytesPerWindow", "fits/signals/waveforms_table_growth_bytes/b", 1, 0, "bytes/window"),
    ]  # fmt: skip
    for samples in (2500, 10000, 40000, 160000):
        out += [
            (f"Store{samples}Bytes", f"signal_store/{samples}/parquet_bytes/0", 1, 0, "bytes"),
            (f"Store{samples}WriteMs", f"signal_store/{samples}/write_ms/median", 1, 2, "ms"),
            (f"Store{samples}ReadMs", f"signal_store/{samples}/read_two_channels_warm_ms/median", 1, 2, "ms"),
        ]  # fmt: skip
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.results / "summary.json").read_text())
    rows, macros = [], []
    for name, key, divisor, decimals, unit in entries():
        try:
            value = lookup(summary, key)
        except (KeyError, IndexError, TypeError):
            continue
        if value is None:
            continue
        text = f"{value / divisor:,.{decimals}f}"
        rows.append(f"| {name} | {text} | {unit} | `{key}` | `{macro(name)}` |")
        macros.append(f"\\newcommand{{{macro(name)}}}{{{text}}}  % {key}")
    header = [
        "| Name | Value | Unit | summary.json key | LaTeX macro |",
        "| --- | ---: | --- | --- | --- |",
    ]
    (args.results / "manuscript_numbers.md").write_text("\n".join(header + rows) + "\n")
    (args.results / "manuscript_numbers.tex").write_text("\n".join(macros) + "\n")

    def cell(path, divisor=1, decimals=0):
        try:
            return f"{lookup(summary, path) / divisor:,.{decimals}f}"
        except (KeyError, IndexError, TypeError):
            return "-"

    def spread(path, divisor=1, decimals=0, low="min", high="max"):
        return (
            f"{cell(path + '/median', divisor, decimals)} "
            f"({cell(path + '/' + low, divisor, decimals)}-{cell(path + '/' + high, divisor, decimals)})"
        )

    def values(path):
        try:
            return ", ".join(f"{v:,}" for v in lookup(summary, path))
        except (KeyError, IndexError, TypeError):
            return "-"

    # (title, kind, path below the vendor and size placeholders, divisor, decimals)
    table = [
        ("Decode, s, median (min-max), n=5", "range", "import/{v}/{s}/decode_ms", 1000, 3),
        ("Write to PostgreSQL, s", "range", "import/{v}/{s}/write_ms", 1000, 3),
        ("Import = decode + write, s", "range", "import/{v}/{s}/import_ms", 1000, 3),
        ("Import command, whole process, s, n=3", "range", "cli_import/{v}/{s}/wall_s", 1, 2),
        ("Resident memory before import, MiB", "value", "import/{v}/{s}/rss_before_mib/median", 1, 0),
        ("Peak resident memory after import, MiB", "value",
         "import/{v}/{s}/peak_rss_after_write_mib/median", 1, 0),
        ("Peak above pre-import memory, MiB", "range",
         "import/{v}/{s}/rss_attributable_to_import_mib", 1, 1),
        ("Import command, peak resident memory, MiB", "value",
         "cli_import/{v}/{s}/peak_rss_mib/median", 1, 0),
        ("Relation growth, bytes (independent databases)", "values",
         "import/{v}/{s}/rel_growth_bytes/distinct_values", 1, 0),
        ("Relation growth, import command, bytes", "values",
         "cli_import/{v}/{s}/rel_growth_bytes/distinct_values", 1, 0),
        ("Database size growth, bytes", "values",
         "import/{v}/{s}/db_growth_bytes/distinct_values", 1, 0),
        ("Reload map with points from database, ms", "range",
         "import/{v}/{s}/reload_with_points_ms", 1, 0),
        ("Area on decoded arrays, first call, ms", "range",
         "area_in_memory/{v}/{s}/triangle_mean|none/first_call_ms", 1, 1),
        ("Area on decoded arrays, warm, ms (p5-p95)", "pct",
         "area_in_memory/{v}/{s}/triangle_mean|none/warm_ms", 1, 1),
        ("Area with 5 mm mask on decoded arrays, warm, ms (p5-p95)", "pct",
         "area_in_memory/{v}/{s}/triangle_mean|5mm/warm_ms", 1, 1),
        ("REST study list, ms, warm median (p5-p95)", "pct",
         "rest/map_size/{v}/{s}/study_list/warm_ms", 1, 1),
        ("REST map list", "pct", "rest/map_size/{v}/{s}/map_list/warm_ms", 1, 1),
        ("REST point page (500 points)", "pct", "rest/map_size/{v}/{s}/points_page/warm_ms", 1, 0),
        ("REST raw map, mesh and fields", "pct",
         "rest/map_size/{v}/{s}/raw_map_mesh_fields/warm_ms", 1, 0),
        ("REST raw map, all components", "pct", "rest/map_size/{v}/{s}/raw_map_all/warm_ms", 1, 0),
        ("- timed requests, n", "value", "rest/map_size/{v}/{s}/raw_map_all/warm_ms/n", 1, 0),
        ("- response, KiB", "value", "rest/map_size/{v}/{s}/raw_map_all/response_bytes", 1024, 0),
        ("REST OpenEP export", "pct", "rest/map_size/{v}/{s}/openep_export/warm_ms", 1, 0),
        ("REST area, triangle mean, no mask", "pct",
         "rest/map_size/{v}/{s}/area|triangle_mean|none/warm_ms", 1, 0),
        ("REST area, triangle mean, 5 mm mask", "pct",
         "rest/map_size/{v}/{s}/area|triangle_mean|5mm/warm_ms", 1, 0),
        ("- first request after server start, ms", "value",
         "rest/map_size/{v}/{s}/area|triangle_mean|5mm/first_call_ms", 1, 0),
        ("- timed requests, n", "value",
         "rest/map_size/{v}/{s}/area|triangle_mean|5mm/warm_ms/n", 1, 0),
        ("Server resident memory after the area series, MiB (sum of 3 processes)", "value",
         "rest/map_size/{v}/{s}/area|triangle_mean|5mm/server_rss_sum_mib", 1, 0),
        ("Server worker peak after the raw-map series, MiB", "value",
         "rest/map_size/{v}/{s}/raw_map_all/server_worker_hwm_max_mib", 1, 0),
    ]  # fmt: skip
    lines = []
    for vendor, label in (("carto", "CARTO 3"), ("ensite", "EnSite X")):
        sizes = [s for s in SIZES if s in summary.get("import", {}).get(vendor, {})]
        lines += [
            f"### {label}",
            "",
            "| Quantity | " + " | ".join(f"{int(s):,} vertices" for s in sizes) + " |",
            "| --- | " + " | ".join("---:" for _ in sizes) + " |",
        ]
        for title, kind, template, divisor, decimals in table:
            cells = []
            for size in sizes:
                path = template.format(v=vendor, s=size)
                if kind == "value":
                    cells.append(cell(path, divisor, decimals))
                elif kind == "values":
                    cells.append(values(path))
                elif kind == "pct":
                    cells.append(spread(path, divisor, decimals, "p05", "p95"))
                else:
                    cells.append(spread(path, divisor, decimals))
            lines.append(f"| {title} | " + " | ".join(cells) + " |")
        lines.append("")
    (args.results / "summary_table.md").write_text("\n".join(lines))
    print(f"{len(rows)} numbers written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
