"""Generate the paper figure and summary table from the individual timing records."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

VENDORS = {"carto": ("CARTO 3", "#146484", "o"), "ensite": ("EnSite X", "#ad521d", "s")}


def read(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def draw(ax, rows, key, title, ylabel, unit=1, log=False):
    for vendor, (label, colour, marker) in VENDORS.items():
        subset = [r for r in rows if r["vendor"] == vendor]
        x = sorted({int(r["vertices"]) for r in subset})
        values = [[float(r[key]) / unit for r in subset if int(r["vertices"]) == n] for n in x]
        if len(x) != 4 or any(len(v) != 5 for v in values):
            raise ValueError(f"Incomplete {vendor} measurements for {key}")
        y = [median(v) for v in values]
        ax.errorbar(
            x,
            y,
            yerr=(
                [a - min(v) for a, v in zip(y, values, strict=True)],
                [max(v) - a for a, v in zip(y, values, strict=True)],
            ),
            color=colour,
            marker=marker,
            label=label,
            linewidth=1.6,
            ms=4,
            capsize=2,
        )
    ax.set_xscale("log")
    ax.set_xticks(x, [f"{v:,}" for v in x])
    if log:
        ax.set_yscale("log")
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", fontweight="bold", fontsize=10)
    ax.grid(axis="y", alpha=0.18, linewidth=0.7)
    ax.spines[["right", "top"]].set_visible(False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    folder = p.parse_args().folder
    maps = read(folder / "maps.csv")
    db = read(folder / "database_maps.csv") if (folder / "database_maps.csv").exists() else []
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "pdf.fonttype": 42})
    fig, axes = plt.subplots(2, 2, figsize=(7.3, 4.8), layout="constrained")
    panels = [
        (maps, "parse_ms", "A   Vendor import", "Time (s)", 1000, True),
        (maps, "area_ms", "B   Interval areas", "Time (ms)", 1, True),
        (maps, "parse_peak_mib", "C   Importer memory", "Peak RSS (MiB)", 1, False),
    ]
    panels.append(
        (
            db,
            "growth_bytes",
            "D   PostgreSQL storage",
            "Additional relation size (MiB)",
            2**20,
            True,
        )
        if db
        else (maps, "source_bytes", "D   Vendor input", "Export size (MiB)", 2**20, True)
    )
    for ax, (data, key, title, label, unit, log) in zip(axes.flat, panels, strict=True):
        draw(ax, data, key, title, label, unit, log)
    for ax in axes[1]:
        ax.set_xlabel("Mesh vertices")
    axes[0, 0].legend(frameon=False)
    fig.savefig(folder / "scaling.pdf")
    fig.savefig(folder / "scaling.png", dpi=240)
    plt.close(fig)
    sources = [
        (maps, ("vendor", "vertices"), ("parse_ms", "area_ms", "parse_peak_mib", "source_bytes")),
        (
            read(folder / "signals.csv"),
            ("samples",),
            ("parquet_bytes", "write_ms", "projected_read_ms"),
        ),
    ]
    if db:
        sources.extend(
            [
                (db, ("vendor", "vertices"), ("growth_bytes", "catalogue_ms", "indexed_point_ms")),
                (
                    read(folder / "database_catalogue.csv"),
                    ("studies",),
                    ("growth_bytes", "catalogue_ms"),
                ),
            ]
        )
    with (folder / "summary.csv").open("w", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(
            [
                "vendor",
                "vertices",
                "waveform_samples",
                "studies",
                "quantity",
                "n",
                "median",
                "minimum",
                "maximum",
            ]
        )
        for records, group, metrics in sources:
            keys = sorted(
                {tuple(r[k] for k in group) for r in records},
                key=lambda parts: tuple(int(v) if v.isdigit() else v for v in parts),
            )
            for key in keys:
                selected = [r for r in records if tuple(r[k] for k in group) == key]
                params = dict(zip(group, key, strict=True))
                for metric in metrics:
                    values = [float(r[metric]) for r in selected]
                    w.writerow(
                        [
                            params.get("vendor", ""),
                            params.get("vertices", ""),
                            params.get("samples", ""),
                            params.get("studies", ""),
                            metric,
                            len(values),
                            median(values),
                            min(values),
                            max(values),
                        ]
                    )


if __name__ == "__main__":
    main()
