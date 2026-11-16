"""Area and correspondence sensitivity on analytic fields; outputs contain no clinical arrays."""

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from pulse_ep import EPMap
from pulse_ep.core.comparison import compare_maps, geometry_distances


def plane(spacing):
    axis = np.arange(0, 40 + spacing / 2, spacing)
    x, y = np.meshgrid(axis, axis, indexing="xy")
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
    ids = np.arange(x.size).reshape(x.shape)
    lo, right, up, far = (
        ids[:-1, :-1].ravel(),
        ids[:-1, 1:].ravel(),
        ids[1:, :-1].ravel(),
        ids[1:, 1:].ravel(),
    )
    faces = np.vstack((np.column_stack((lo, right, far)), np.column_stack((lo, far, up))))
    return vertices, faces


def map_with(vertices, faces, voltage):
    m = EPMap("plane", "control", vertices=vertices, triangles=faces)
    m.register_scalar("voltage_bipolar", voltage, "voltage_bipolar", unit="mV")
    return m


def area_experiment():
    rows = []
    for spacing in (8, 4, 2, 1, 0.5):
        vertices, faces = plane(spacing)
        x, y = vertices[:, 0], vertices[:, 1]
        for phase in range(16):
            shift = (phase + 0.5) / 16
            boundary = 12 + 6 * shift
            radius = 9.3
            cx = 18 + 4 * shift
            cy = 18 + 4 * ((phase * 7 % 16 + 0.5) / 16)
            fields = {
                "ramp": (0.5 + 0.025 * (x - boundary), 40 * boundary / 100),
                "radial": (
                    0.1 + 0.4 * ((x - cx) ** 2 + (y - cy) ** 2) / radius**2,
                    np.pi * radius**2 / 100,
                ),
            }
            for name, (voltage, analytic) in fields.items():
                m = map_with(vertices, faces, voltage)
                for method in ("triangle_mean", "piecewise_linear"):
                    (area,) = m.calculate_areas_for_intervals([(0, 0.5)], method=method)
                    rows.append(
                        {
                            "field": name,
                            "spacing_mm": spacing,
                            "phase": phase,
                            "method": method,
                            "analytic_cm2": analytic,
                            "estimate_cm2": area,
                            "signed_error_pct": 100 * (area / analytic - 1),
                        }
                    )
    return rows


def registration_experiment():
    def field(x, y):
        return 1.0 + 0.4 * np.sin(np.pi * x / 10) + 0.25 * np.cos(np.pi * y / 10)

    va, fa = plane(1)
    a = map_with(va, fa, field(va[:, 0], va[:, 1]))
    # Prespecify one common interior region for every displacement and spacing.
    roi = ((va[:, :2] >= 8) & (va[:, :2] <= 32)).all(axis=1)
    rows = []
    for spacing in (1, 2, 4, 8):
        v, f = plane(spacing)
        # Small known grid-phase offsets remove Euclidean nearest-neighbour ties.
        if spacing != 1:
            v += [0.137, 0.083, 0]
        voltage = field(v[:, 0], v[:, 1])
        for shift in (0, 1, 2, 4, 6):
            b = map_with(v + [shift, 0, 0], f, voltage)
            qc = geometry_distances(a, b)
            for metric in ("euclidean", "geodesic"):
                comp = compare_maps(a, b, "voltage_bipolar", metric=metric)
                difference = comp.delta[roi]
                assert np.isfinite(difference).all()
                rows.append(
                    {
                        "metric": metric,
                        "spacing_mm": spacing,
                        "shift_mm": shift,
                        "n": int(roi.sum()),
                        "rmse_mV": np.sqrt(np.mean(difference**2)),
                        "p95_abs_mV": np.quantile(np.abs(difference), 0.95),
                        "a_to_b_p95_mm": qc["a_to_b"]["p95_mm"],
                        "b_to_a_p95_mm": qc["b_to_a"]["p95_mm"],
                    }
                )
    return rows


def write_csv(path, rows):
    with path.open("w", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def figure(out, area, registration):
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
            "font.family": "DejaVu Sans",
        }
    )
    fig = plt.figure(figsize=(7.2, 5.5), layout="constrained")
    grid = fig.add_gridspec(2, 2, height_ratios=[1.42, 1])
    ax, bx = fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[0, 1])
    cx = fig.add_subplot(grid[1, :])
    palette = {"ramp": "#0072B2", "radial": "#D55E00"}
    for field in ("ramp", "radial"):
        for method, style, marker in (
            ("triangle_mean", "-", "o"),
            ("piecewise_linear", "--", "s"),
        ):
            xs = (0.5, 1, 2, 4, 8)
            ys = [
                np.median(
                    [
                        abs(row["signed_error_pct"])
                        for row in area
                        if row["field"] == field
                        and row["method"] == method
                        and row["spacing_mm"] == x
                    ]
                )
                for x in xs
            ]
            ax.plot(
                xs,
                ys,
                ls=style,
                marker=marker,
                markersize=4,
                color=palette[field],
                label=f"{field.title()}, {'mean' if method == 'triangle_mean' else 'contour'}",
            )
    ax.set(
        xlabel="Mesh spacing (mm)",
        ylabel="Median absolute area error (%)",
        title="A   Low-voltage area",
        xscale="log",
    )
    ax.set_xticks([0.5, 1, 2, 4, 8], ["0.5", "1", "2", "4", "8"])
    ax.minorticks_off()
    ax.legend(frameon=False, fontsize=7, loc="upper left")
    for spacing, color in zip(
        (1, 2, 4, 8), ("#0072B2", "#009E73", "#D55E00", "#7F4F95"), strict=False
    ):
        subset = [
            r for r in registration if r["metric"] == "euclidean" and r["spacing_mm"] == spacing
        ]
        bx.plot(
            [r["shift_mm"] for r in subset],
            [r["rmse_mV"] for r in subset],
            marker="o",
            color=color,
            markersize=4,
            label=f"{spacing} mm",
        )
    bx.set(
        xlabel="Translation along the surface (mm)",
        ylabel="Voltage difference RMSE (mV)",
        title="B   Identical underlying field",
    )
    bx.legend(
        frameon=False,
        fontsize=7,
        title="Source spacing",
        title_fontsize=7,
        loc="upper left",
    )
    # Use distributable aggregates only; the clinical source exports stay with the study team.
    cases = json.loads(Path(__file__).with_name("clinical_area.json").read_text())
    case = next(case for case in cases if case["vertices"] == 13545)
    row = next(row for row in case["rows"] if row["radius_mm"] == 5)
    labels = [
        "OpenEP, complete faces",
        "Contour, complete faces",
        "Legacy, partial faces allowed",
    ]
    values = [
        row["openep_rule_cm2"],
        row["low_voltage_contour_cm2"],
        row["low_voltage_triangle_mean_cm2"],
    ]
    bars = cx.barh(labels, values, height=0.56, color=["#51677A", "#0072B2", "#9A7655"])
    cx.invert_yaxis()
    cx.bar_label(bars, fmt="%.2f", padding=4, fontsize=8)
    cx.tick_params(axis="y", length=0)
    cx.set(
        xlim=(0, 42),
        xlabel="Low-voltage area (cm²)",
        title="C   Clinical CARTO map at 0.5 mV and a 5 mm sampling radius",
    )
    fig.savefig(
        out / "numerical_sensitivity.pdf",
        metadata={"Creator": "Matplotlib", "CreationDate": None},
    )
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=True)
    a, r = area_experiment(), registration_experiment()
    write_csv(out / "analytic_area.csv", a)
    write_csv(out / "registration.csv", r)
    figure(out, a, r)
