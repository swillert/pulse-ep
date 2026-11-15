#!/usr/bin/env python3
"""Figures from the output of tools/benchmark_native.py (summary.json and the raw CSV files).

    python publication/performance/plot_performance.py publication/performance/results

Writes PDF and PNG to ``<results>/../figures`` (or ``--out``). Two series per panel at
most where vendors are compared; they differ in grey level, marker shape and line
style, so the figures read in greyscale. Titles name the quantity, not a finding.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

VENDORS = {
    "carto": {"label": "CARTO 3", "color": "black", "marker": "o", "linestyle": "-"},
    "ensite": {"label": "EnSite X", "color": "0.45", "marker": "s", "linestyle": "--"},
}
MIB = 1024**2

plt.rcParams.update(
    {
        "font.size": 8,
        "axes.titlesize": 8.5,
        "axes.labelsize": 8,
        "legend.fontsize": 7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "0.88",
        "grid.linewidth": 0.5,
        "lines.linewidth": 1.2,
        "lines.markersize": 4.5,
        "pdf.fonttype": 42,
    }
)


def bars(stat, low="min", high="max"):
    return stat["median"], stat["median"] - stat[low], stat[high] - stat["median"]


def series(ax, x, stats, style, *, low="min", high="max", label=None, hollow=False, **kwargs):
    values = [bars(s, low, high) for s in stats]
    ax.errorbar(
        x,
        [v[0] for v in values],
        yerr=([max(v[1], 0) for v in values], [max(v[2], 0) for v in values]),
        color=style["color"],
        marker=style["marker"],
        linestyle=style["linestyle"],
        markerfacecolor="white" if hollow else style["color"],
        capsize=2,
        elinewidth=0.7,
        label=label or style["label"],
        **kwargs,
    )


def loglog(ax, title, xlabel, ylabel, xticks=None):
    """Logarithmic axes with plain-number tick labels; x ticks at the measured values."""
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_title(title, loc="left")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    low, high = ax.get_ylim()
    decades = math.log10(high / low) if low > 0 else 3
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5) if decades < 2.2 else (1,)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.10g}"))
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.xaxis.set_minor_formatter(NullFormatter())
    if xticks:
        ax.set_xticks(list(xticks))
        ax.set_xticklabels([f"{v:,}" for v in xticks], rotation=30, ha="right")
        ax.xaxis.set_minor_locator(LogLocator(base=10, subs=()))


def legend_below(fig, ax, columns):
    """One legend for the figure, under the panels, so that it covers no data."""
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=columns, frameon=False)


def save(fig, out: Path, name: str, bottom: float = 0.0) -> None:
    fig.tight_layout(rect=(0, bottom, 1, 1))
    fig.savefig(out / f"{name}.pdf")
    fig.savefig(out / f"{name}.png", dpi=200)
    plt.close(fig)


def sizes_of(node) -> list[int]:
    return sorted(int(v) for v in node)


SIZES = (962, 3970, 16130, 65026)


def figure_import(summary, out):
    fig, axes = plt.subplots(2, 3, figsize=(7.4, 5.0))
    panels = [
        (axes[0, 0], "decode_ms", "A  Decode:\nvendor files to memory", "ms"),
        (axes[0, 1], "write_ms", "B  Write:\nmemory to PostgreSQL", "ms"),
        (axes[0, 2], "import_ms", "C  Import:\ndecode + write", "ms"),
        (axes[1, 1], "rss_attributable_to_import_mib",
         "E  Peak resident memory above\nthe pre-import level", "MiB"),
    ]  # fmt: skip
    for ax, key, title, unit in panels:
        for vendor, style in VENDORS.items():
            node = summary["import"].get(vendor, {})
            x = sizes_of(node)
            if x:
                series(ax, x, [node[str(v)][key] for v in x], style)
        loglog(ax, title, "vertices", unit, SIZES)
    ax = axes[1, 0]
    for vendor, style in VENDORS.items():
        node = summary["import"].get(vendor, {})
        x = sizes_of(node)
        if x:
            y = [node[str(v)]["rel_growth_bytes"]["median"] / MIB for v in x]
            ax.plot(x, y, color=style["color"], marker=style["marker"],
                    linestyle=style["linestyle"], label=style["label"])  # fmt: skip
    cli = summary.get("cli_import", {}).get("carto", {})
    x = sizes_of(cli)
    if x:
        y = [cli[str(v)]["rel_growth_bytes"]["median_mib"] for v in x]
        ax.plot(x, y, color="black", marker="^", linestyle=":", markerfacecolor="white",
                label="CARTO 3, import command")  # fmt: skip
    loglog(ax, "D  Growth of tables,\nindexes and TOAST", "vertices", "MiB", SIZES)
    ax = axes[1, 2]
    for vendor, style in VENDORS.items():
        cli = summary.get("cli_import", {}).get(vendor, {})
        x = sizes_of(cli)
        if x:
            series(ax, x, [cli[str(v)]["wall_s"] for v in x], style)
    loglog(ax, "F  Import command,\nwhole process", "vertices", "s (wall clock)", SIZES)
    legend_below(fig, axes[1, 0], 3)
    save(fig, out, "import_storage_memory", bottom=0.06)


ROUTES = [
    ("study_list", "Study list"),
    ("map_list", "Map list of one study"),
    ("points_page", "Point page (500 points)"),
    ("raw_map_mesh_fields", "Raw map,\ninclude=mesh,fields"),
    ("raw_map_all", "Raw map,\nall components"),
    ("openep_export", "OpenEP export"),
    ("area|triangle_mean|none", "Three-band area,\nno mask"),
    ("area|triangle_mean|5mm", "Three-band area,\n5 mm mask"),
]


def figure_rest(summary, out):
    rest = summary.get("rest", {}).get("map_size", {})
    if not rest:
        return
    fig, axes = plt.subplots(2, 4, figsize=(7.4, 4.9))
    for index, ((route, title), ax) in enumerate(zip(ROUTES, axes.flat, strict=True)):
        for vendor, style in VENDORS.items():
            node = rest.get(vendor, {})
            x = [v for v in sizes_of(node) if route in node[str(v)]]
            if not x:
                continue
            series(ax, x, [node[str(v)][route]["warm_ms"] for v in x], style, low="p05",
                   high="p95", label=style["label"] + ", warm requests (median, 5th-95th percentile)")  # fmt: skip
            ax.plot(x, [node[str(v)][route]["first_call_ms"] for v in x], linestyle="none",
                    marker=style["marker"], markerfacecolor="white", color=style["color"],
                    label=style["label"] + ", first request after server start")  # fmt: skip
        loglog(ax, f"{'ABCDEFGH'[index]}  {title}", "vertices" if index > 3 else "", "ms", SIZES)
    legend_below(fig, axes[0, 0], 2)
    save(fig, out, "rest_latency", bottom=0.09)


def figure_collection(summary, out):
    fig, axes = plt.subplots(2, 3, figsize=(7.4, 6.6))
    fig.subplots_adjust(left=0.08, right=0.99, top=0.94, bottom=0.2, hspace=1.3, wspace=0.5)
    black = VENDORS["carto"]
    grey = VENDORS["ensite"]
    dotted = {"color": "0.25", "marker": "^", "linestyle": ":"}
    collection = summary.get("collection", {})
    x = sizes_of(collection)
    ax = axes[0, 0]
    if x:
        ax.plot(x, [collection[str(v)]["rel_growth_bytes"]["median"] / MIB for v in x],
                color="black", marker="o")  # fmt: skip
    loglog(ax, "A  Growth of tables,\nindexes and TOAST", "studies in the database", "MiB", x)
    ax = axes[0, 1]
    node = summary.get("rest", {}).get("collection", {}).get("ensite", {})
    styles = {
        "study_list": ("study list", black),
        "map_list": ("map list of one study", grey),
        "area|triangle_mean|5mm": ("area of one map, 5 mm mask", dotted),
    }
    for route, (label, style) in styles.items():
        xs = [v for v in x if route in node.get(f"studies={v}", {})]
        if xs:
            series(ax, xs, [node[f"studies={v}"][route]["warm_ms"] for v in xs], style,
                   low="p05", high="p95", label=label)  # fmt: skip
    loglog(ax, "B  Warm requests", "studies in the database", "ms", x)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.5), ncol=1)
    ax = axes[0, 2]
    maps = summary.get("maps_per_study", {})
    node = summary.get("rest", {}).get("maps_per_study", {}).get("ensite", {})
    xs = [v for v in sizes_of(maps) if "map_list" in node.get(f"maps={v}", {})]
    if xs:
        series(ax, xs, [node[f"maps={v}"]["map_list"]["warm_ms"] for v in xs], black,
               low="p05", high="p95")  # fmt: skip
    loglog(ax, "C  Map list of one study,\nwarm requests", "maps in the study", "ms", xs)

    signals = summary.get("signal_import", {})
    x = sizes_of(signals)
    ax = axes[1, 0]
    if x:
        series(ax, x, [signals[str(v)]["waveform_ingest_ms"] for v in x], black,
               label="read and store the windows")  # fmt: skip
        series(ax, x, [signals[str(v)]["write_ms"] for v in x], grey, label="write map and points")
    loglog(ax, "D  Import with\npoint-linked signals", "signal windows", "ms", x)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.5), ncol=1)
    ax = axes[1, 1]
    if x:
        ax.plot(x, [signals[str(v)]["source_signal_bytes"] / MIB for v in x], color="0.25",
                marker="^", linestyle=":", label="vendor text files")  # fmt: skip
        ax.plot(x, [signals[str(v)]["parquet_bytes"][0] / MIB for v in x], color="black",
                marker="o", label="Parquet files")  # fmt: skip
        ax.plot(x, [signals[str(v)]["waveforms_table_growth_bytes"][0] / MIB for v in x],
                color="0.45", marker="s", linestyle="--", label="waveforms table")  # fmt: skip
    loglog(ax, "E  Signal storage", "signal windows", "MiB", x)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.5), ncol=1)
    ax = axes[1, 2]
    xs = []
    for vendor, style in VENDORS.items():
        node = summary.get("concurrency_area_route", {}).get(vendor, {})
        xs = sorted(int(k.split("=")[1]) for k in node)
        if xs:
            series(ax, xs, [node[f"clients={v}"]["latency_ms"] for v in xs], style,
                   low="p05", high="p95")  # fmt: skip
    loglog(ax, "F  Area request,\nconcurrent clients", "concurrent clients", "ms per request", xs)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.5), ncol=1)
    fig.savefig(out / "collection_signals_concurrency.pdf", bbox_inches="tight")
    fig.savefig(out / "collection_signals_concurrency.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.results / "summary.json").read_text())
    out = args.out or args.results.parent / "figures"
    out.mkdir(parents=True, exist_ok=True)
    figure_import(summary, out)
    figure_rest(summary, out)
    figure_collection(summary, out)
    print(f"figures written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
