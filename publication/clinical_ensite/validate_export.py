#!/usr/bin/env python3
"""Validate one clinical EnSite X export against pulse-ep; write aggregates only.

    python validate_export.py EXPORT --tag 2 \\
        --database-url postgresql://pulse@localhost:5433/pulse_clinical_a \\
        --workdir /scratch/a --out export2.json

EXPORT is an export folder or a ZIP of one. It is read in place and never
copied. The database named in --database-url is dropped and recreated
(--repeats times) so that every import starts from an empty schema; nothing
else on the server is touched.

Stages (``--stages``, default all):

  raw      this script's own reading of the export: DIF XML with
           ``xml.etree``, comments by regular expression, DxL tables by hand.
           pulse-ep is not imported in this stage.
  numpy    independent areas on the arrays of ``raw``: cross-product triangle
           areas, face means, half-open and strict bins, polygon clipping at
           the thresholds, the nearest-vertex distance mask by brute force
  memory   pulse-ep's reader and area code in this process
  db       pulse-ep-init, CLI dry run, CLI import into an empty schema,
           wall time and peak resident memory through a wrapper process,
           relation growth
  rest     pulse-ep-server on a loopback port; a ``requests`` client lists the
           study, loads every map and requests the interval areas
  openep   pulse-ep-export-openep for every electrical map, read back with SciPy
  signals  the opt-in signal import (--waveforms)
  scan     search of the JSON about to be written for identifiers

What is reported for every electrical surface array: the label the DIF file
carries and how the reader arrived at the kind; vertices, triangles, finite
values, ``Map_status`` counts, medians, whole-surface area. For an array the
export labels as bipolar or omnipolar voltage: areas of 0-0.5, 0.5-1.5 and
>1.5 mV under three rules, without a mask and — where the export has a point
table — within 5 mm of an acquired position. For a unipolar array: import and
medians only.

The export states its ``Map_status`` codes as ``0=good, 1=scar (lowV_id),
2=unsampled (beyond InterpDist)``. pulse-ep treats a vertex with any code other
than 0 or 1 as missing in every computation. The areas are therefore given by
two routes that must agree: as served (in-memory and over REST), and
``valid_vertices``, computed by this script alone on the arrays of ``raw``
after blanking every vertex whose status is neither 0 nor 1. A third route
reads the OpenEP file pulse-ep writes for the map and computes the same areas
from its bipolar column.

One extra block, ``if_status_were_ignored``, holds what the areas would be if
every finite value counted, as pulse-ep computed them up to 0.6.0, and
``effect_of_ignoring_status_cm2`` the difference. Nothing served is compared
with that block; it states the size of the effect the rule removes.

No file name, folder name, study identifier, map name, label text, coordinate,
per-point value, date or clock time is written. ``scan`` checks that.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path, PurePosixPath

import numpy as np

GUID = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")
INTERVALS = [(0.0, 0.5), (0.5, 1.5), (1.5, 1.0e9)]  # mV; the last bound stands for "no upper limit"
INTERVAL_LABELS = ["0-0.5", "0.5-1.5", ">1.5"]
METHODS = ("triangle_mean", "openep", "piecewise_linear")  # legacy, OpenEP rule, contour
MASK_MM = 5.0
#: ``Map_status`` codes of a vertex that carries a measurement, from the comment the export
#: writes in front of the element: 0=good, 1=scar (lowV_id), 2=unsampled (beyond InterpDist).
#: Stated here independently of pulse-ep; ``stage_raw`` keeps the comment of each file.
VALID_STATUS = (0, 1)
POLARITY_SUFFIX = re.compile(r"[-_ ]?(bi?polar|bipol|bi|uni?polar|unipol|uni)$", re.IGNORECASE)
LABEL_POLARITY = re.compile(r"\((bi|uni|omni)\)\s*$")
# File names the console gives every export; anything else may be operator text.
GENERIC_NAME = re.compile(
    r"^(Wave_[a-z0-9_]+|Map_[A-Za-z]+_(bi|uni|omni)|MapPointLocations|Contact_Mapping_Model|Model_Groups|"
    r"Model_Point_Cloud|Labels|Lesions|AutoMark_Data|dif\d{3}|ECG_Waveforms_\w+|"
    r"EP_Catheter_\w+|Contact_Force_\w+|Electrode_Locations|Contact_Index_Data_\w+|"
    r"\w*Magnetic_Location)\.(csv|xml)"
)


def r6(x):
    return None if x is None or not np.isfinite(x) else round(float(x), 6)


# ----------------------------------------------------------------------------- export access
class Export:
    """A folder or ZIP, read member by member with the standard library."""

    def __init__(self, path: str):
        self.path = Path(path).resolve()
        self.zip = None if self.path.is_dir() else zipfile.ZipFile(self.path)

    def names(self) -> list[str]:
        if self.zip is not None:
            names = [n for n in self.zip.namelist() if not n.endswith("/")]
        else:
            names = [str(p.relative_to(self.path)) for p in self.path.rglob("*") if p.is_file()]
        return sorted(n for n in names if not PurePosixPath(n).name.startswith("._"))

    def open(self, name: str):
        return self.zip.open(name) if self.zip is not None else open(self.path / name, "rb")

    def read(self, name: str, limit: int | None = None) -> bytes:
        with self.open(name) as fh:
            return fh.read() if limit is None else fh.read(limit)

    def matching(self, pattern: str) -> list[str]:
        return [n for n in self.names() if fnmatch.fnmatch(PurePosixPath(n).name, pattern)]


# ----------------------------------------------------------------------------- raw parse
def read_dif(raw: bytes) -> dict:
    """The first volume of a DIF file -> arrays, with the standard library only."""
    root = ElementTree.fromstring(raw)
    volumes = [v for v in root.iter("Volume") if v.find("Vertices") is not None]
    vol = volumes[0]

    def arr(tag):
        el = vol.find(tag)
        return None if el is None or el.text is None else np.array(el.text.split(), dtype=float)

    out = {
        "dif_version": (root.findtext(".//DIFHeader/Version") or "").strip(),
        "n_volumes": len(volumes),
        "V": arr("Vertices").reshape(-1, 3),
        "T": arr("Polygons").astype(np.int64).reshape(-1, 3) - 1,  # 1-based in the file
        "map_data": arr("Map_data"),
        "map_status": arr("Map_status"),
    }
    # XML comments are not part of the element tree: read them from the bytes.
    m = re.search(rb"<!--\s*Data values at each vertex of\s+(.*?)\s*-->\s*<Map_data\b", raw, re.S)
    out["label"] = " ".join(m.group(1).decode("utf-8", "replace").split()) if m else None
    m = re.search(rb"<!--\s*(Map_status for each vertex:.*?)\s*-->", raw, re.S)
    out["status_comment"] = " ".join(m.group(1).decode().split()) if m else None
    return out


def read_preamble(head: bytes) -> dict:
    meta = {}
    for line in head.decode("utf-8", "replace").splitlines()[:40]:
        for key in ("Export File Version", "Export Data Element", "Exported from Software Version"):
            if line.startswith(key + ":"):
                meta[key] = line.split(":", 1)[1].strip()
        if line.startswith("Map type:"):
            meta["Map type"] = line.split(",", 1)[1].strip()
    return meta


def read_dxl_points(raw: bytes) -> dict:
    """A DxL Map_*.csv: preamble facts and the columns this script needs."""
    lines = raw.decode("utf-8", "replace").splitlines()
    header_row = next(
        int(ln.split(",")[1]) for ln in lines[:80] if ln.lower().startswith("data starts in row")
    )
    pre = lines[: header_row - 1]
    header = [h.strip() for h in lines[header_row - 1].split(",")]
    rows = [ln.split(",") for ln in lines[header_row:] if ln.strip() and ln.strip() != "EOF"]
    facts = {}
    for i, ln in enumerate(pre):
        if ln.startswith("Map type:"):
            facts["map_type"] = ln.split(",", 1)[1].strip()
        elif ln.startswith("# mapping pts:"):
            facts["mapping_points_declared"] = int(ln.split(",")[1])
        elif ln.startswith("param:,Interior Projection Dist"):
            names = [s.strip() for s in ln.split(",")[1:]]
            values = [s.strip() for s in pre[i + 1].split(",")[1:]]
            params = dict(zip(names, values, strict=False))
            facts["projection_and_interpolation_mm"] = {
                k: params.get(k)
                for k in (
                    "Interior Projection Dist (mm)",
                    "Exterior Projection Dist (mm)",
                    "Interpolation Dist (mm)",
                )
            }
        elif ln.startswith("* Column 20 is "):
            facts["value_column_declaration"] = ln[len("* Column 20 is ") :].rstrip(". ")
        elif ln.startswith("* Column 18 is "):
            facts["utilized_declaration"] = ln[len("* Column 18 is ") :].strip()
    value_col = next(h for h in header if f"{h} valid" in header)

    def col(name):
        j = header.index(name)
        out = np.full(len(rows), np.nan)
        for i, r in enumerate(rows):
            try:
                out[i] = float(r[j])
            except (ValueError, IndexError):
                pass
        return out

    surface = np.c_[col("surface x"), col("surface y"), col("surface z")]
    roving = np.c_[col("roving x"), col("roving y"), col("roving z")]
    return {
        "facts": facts,
        "value": col(value_col),
        "valid": col(f"{value_col} valid") == 1,
        "utilized": col("utilized") == 1,
        "displayed": col("displayed") == 1,
        "surface": surface,
        "roving": roving,
        "no_position": (surface == 0).all(axis=1) & (roving == 0).all(axis=1),
        "freeze_groups": len({r[header.index("Freeze Grp #")] for r in rows}),
    }


def signal_file_structure(stream) -> dict:
    """Row structure of a DxL Wave_*.csv, streamed: declared and actual samples per row."""
    declared, header, rows, lengths = {}, None, 0, {}
    for raw_line in stream:
        line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
        if header is None:
            for key, name in (
                ("Sample rate:", "sample_rate_hz"),
                ("Waveform samples exported:", "samples_declared"),
            ):
                if line.startswith(key):
                    declared[name] = float(line.split(",")[1])
            if line.startswith("Trace,"):
                header = [c.strip() for c in line.split(",")]
            continue
        if not line.strip() or line.strip() == "EOF":
            continue
        rows += 1
        # a file that declares no exported samples has no sample columns at all
        n = max(len(line.rstrip(", ").split(",")) - header.index("0"), 0) if "0" in header else 0
        lengths[n] = lengths.get(n, 0) + 1
    n_declared = int(declared.get("samples_declared", 0))
    return {
        "rows": rows,
        **declared,
        "rows_by_sample_count": {str(k): v for k, v in sorted(lengths.items())},
        "rows_shorter_than_declared": sum(c for n, c in lengths.items() if n < n_declared),
    }


def polarity_of_name(name: str):
    """What the file name says about polarity, decoded by this script's own pattern."""
    m = POLARITY_SUFFIX.search(PurePosixPath(name).stem)
    if m is None:
        return None, PurePosixPath(name).stem
    return ("bipolar" if m.group(1).lower().startswith("b") else "unipolar"), PurePosixPath(
        name
    ).stem[: m.start()]


def stage_raw(export: Export) -> tuple[dict, list[dict]]:
    """Inventory of the export and the arrays of every electrical surface file."""
    names = export.names()
    versions: dict[str, int] = {}
    builds: dict[str, int] = {}
    for n in names:
        if n.lower().endswith(".csv"):
            meta = read_preamble(export.read(n, 4096))
            if meta.get("Export Data Element"):
                key = f"{meta['Export Data Element']} / file version {meta.get('Export File Version')}"
                versions[key] = versions.get(key, 0) + 1
            if meta.get("Exported from Software Version"):
                b = meta["Exported from Software Version"]
                builds[b] = builds.get(b, 0) + 1
    surfaces = []
    for n in export.matching("*Contact_Mapping_Model*.xml"):
        dif = read_dif(export.read(n))
        polarity, base = polarity_of_name(n)
        folder = str(PurePosixPath(n).parent)
        tables = {}
        for t in names:
            p = PurePosixPath(t)
            if fnmatch.fnmatch(p.name, "Map_*.csv") and str(p.parent.parent) == folder:
                head = export.read(t, 4096).decode("utf-8", "replace").lower()
                if "data starts in row" in head and "map type:" in head:
                    tables[t] = read_dxl_points(export.read(t))
        surfaces.append(
            {
                "member": n,
                "name_polarity": polarity,
                "group": (folder, base.casefold()),
                "tables": tables,
                **dif,
            }
        )
    anatomy = []
    for n in names:
        base = PurePosixPath(n).name
        if fnmatch.fnmatch(base, "*Model_Groups*.xml") or re.fullmatch(r".*dif\d{3}\.xml", base):
            raw = export.read(n)
            anatomy.append(
                {
                    "volumes": raw.count(b"<Volume "),
                    "dif_version": (
                        re.search(rb"<Version>\s*(.*?)\s*</Version>", raw[:4000]) or [b"", b""]
                    )[1].decode(),
                }
            )
    signal = {}
    for n in export.matching("Wave_*.csv"):
        with export.open(n) as fh:
            signal[PurePosixPath(n).name] = signal_file_structure(fh)
    other_signal = [
        n
        for n in names
        if PurePosixPath(n).suffix.lower() == ".csv"
        and any(
            fnmatch.fnmatch(PurePosixPath(n).name, g)
            for g in (
                "*Waveforms*.csv",
                "*ECG*.csv",
                "*Contact_Force_*.csv",
                "*Electrode_Locations*.csv",
                "*Contact_Index*.csv",
                "*Magnetic_Location*.csv",
                "*Model_Point_Cloud*.csv",
            )
        )
    ]
    labels: dict[str, int] = {}
    for s in surfaces:
        labels[str(s["label"])] = labels.get(str(s["label"]), 0) + 1
    geometries = {(s["V"].tobytes(), s["T"].tobytes()) for s in surfaces}
    inventory = {
        "files": len(names),
        "console_build_by_csv_preamble": builds,
        "csv_files_by_element_and_file_version": dict(sorted(versions.items())),
        "dif_format_of_electrical_files": sorted({s["dif_version"] for s in surfaces}),
        "electrical_model_files": len(surfaces),
        "distinct_electrical_geometries": len(geometries),
        "dif_labels": labels,
        "map_status_comment": sorted({str(s["status_comment"]) for s in surfaces}),
        "anatomy_files": len(anatomy),
        "anatomy_volumes": sum(a["volumes"] for a in anatomy),
        "point_tables": sum(len(s["tables"]) for s in surfaces),
        "dxl_signal_files": signal,
        "per_timepoint_signal_files": len(other_signal),
        "name_polarity_vs_label": _name_label_agreement(surfaces),
    }
    return inventory, surfaces


def _name_label_agreement(surfaces: list[dict]) -> dict:
    out = {"files_with_polarity_in_name": 0, "agree": 0, "disagree": 0, "name_says_nothing": 0}
    for s in surfaces:
        m = LABEL_POLARITY.search(s["label"] or "")
        label_pol = (
            {"bi": "bipolar", "uni": "unipolar", "omni": "omnipolar"}.get(m.group(1)) if m else None
        )
        s["label_polarity"] = label_pol
        if s["name_polarity"] is None:
            out["name_says_nothing"] += 1
            continue
        out["files_with_polarity_in_name"] += 1
        out["agree" if s["name_polarity"] == label_pol else "disagree"] += 1
    return out


# ----------------------------------------------------------------------------- independent areas
def nearest(points: np.ndarray, queries: np.ndarray):
    """Brute-force nearest neighbour (NumPy only), chunked to about 160 MB."""
    dist = np.empty(len(queries))
    idx = np.empty(len(queries), dtype=np.int64)
    step = max(1, 20_000_000 // max(len(points) * 3, 1))
    for s in range(0, len(queries), step):
        q = queries[s : s + step]
        d2 = ((q[:, None, :] - points[None, :, :]) ** 2).sum(axis=2)
        j = d2.argmin(axis=1)
        idx[s : s + step] = j
        dist[s : s + step] = np.sqrt(d2[np.arange(len(q)), j])
    return dist, idx


def triangle_areas_cm2(V, T):
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    return np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2.0 / 100.0


def clip_polygon(poly, values, threshold, keep_above):
    """Sutherland-Hodgman against one iso-line of a linear field given at the polygon corners."""
    out_p, out_v = [], []
    n = len(poly)
    for k in range(n):
        p0, v0 = poly[k], values[k]
        p1, v1 = poly[(k + 1) % n], values[(k + 1) % n]
        in0 = v0 >= threshold if keep_above else v0 <= threshold
        in1 = v1 >= threshold if keep_above else v1 <= threshold
        if in0:
            out_p.append(p0)
            out_v.append(v0)
        if in0 != in1:
            s = (threshold - v0) / (v1 - v0)
            out_p.append(p0 + s * (p1 - p0))
            out_v.append(threshold)
    return out_p, out_v


def polygon_area(poly):
    if len(poly) < 3:
        return 0.0
    total = np.zeros(3)
    for k in range(1, len(poly) - 1):
        total += np.cross(poly[k] - poly[0], poly[k + 1] - poly[0])
    return float(np.linalg.norm(total)) / 2.0


def contour_areas_cm2(V, T, values, intervals, area):
    """Area of {lo <= f <= hi} for the piecewise-linear f, by clipping every straddling triangle.

    Faces need three finite values. A constant face goes to the half-open bin [lo, hi), the last
    bin closed; the iso-lines themselves have no area.
    """
    fv = values[T]
    complete = np.isfinite(fv).all(axis=1)
    last = max(hi for _, hi in intervals)
    with np.errstate(invalid="ignore"):
        fmin, fmax = fv.min(axis=1), fv.max(axis=1)
    out = []
    for lo, hi in intervals:
        flat = complete & (fmin == fmax)
        inside = complete & ~flat & (fmin >= lo) & (fmax <= hi)
        flat_in = flat & (fmin >= lo) & ((fmin <= hi) if hi == last else (fmin < hi))
        straddle = complete & ~flat & ~inside & (fmax > lo) & (fmin < hi)
        total = float(area[inside].sum() + area[flat_in].sum())
        for f in np.flatnonzero(straddle):
            poly = [V[T[f, 0]], V[T[f, 1]], V[T[f, 2]]]
            vals = [fv[f, 0], fv[f, 1], fv[f, 2]]
            poly, vals = clip_polygon(poly, vals, lo, keep_above=True)
            if len(poly) >= 3:
                poly, vals = clip_polygon(poly, vals, hi, keep_above=False)
            total += polygon_area(poly) / 100.0
        out.append(total)
    return out


def vertex_mask(V, positions, distance):
    """pulse-ep's documented rule: snap every position to its nearest vertex; keep the
    vertices within ``distance`` (Euclidean, mm) of any snapped vertex."""
    _, snapped = nearest(V, positions)
    d, _ = nearest(V[np.unique(snapped)], V)
    return d <= distance


def numpy_areas(V, T, values, keep=None) -> dict:
    area = triangle_areas_cm2(V, T)
    vals = values.astype(float).copy()
    if keep is not None:
        vals[~keep] = np.nan
    fv = vals[T]
    n_finite = np.isfinite(fv).sum(axis=1)
    complete = n_finite == 3
    with np.errstate(invalid="ignore"):
        partial_mean = np.where(
            n_finite > 0, np.nansum(fv, axis=1) / np.maximum(n_finite, 1), np.nan
        )
        full_mean = fv.mean(axis=1)
    last = max(hi for _, hi in INTERVALS)
    legacy, openep = [], []
    with np.errstate(invalid="ignore"):
        for lo, hi in INTERVALS:
            upper = partial_mean <= hi if hi == last else partial_mean < hi
            legacy.append(float(area[(partial_mean >= lo) & upper].sum()))
            openep.append(float(area[complete & (full_mean > lo) & (full_mean < hi)].sum()))
    thresholds = sorted({x for iv in INTERVALS for x in iv})
    return {
        "triangle_mean": legacy,
        "openep": openep,
        "piecewise_linear": contour_areas_cm2(V, T, vals, INTERVALS, area),
        "vertices_retained": int(np.isfinite(vals).sum()),
        "faces_complete": int(complete.sum()),
        "faces_partial": int(((n_finite > 0) & ~complete).sum()),
        "faces_with_mean_on_a_threshold": int(
            np.isin(partial_mean[n_finite > 0], thresholds).sum()
        ),
        "area_complete_faces_cm2": float(area[complete].sum()),
        "area_partial_faces_cm2": float(area[(n_finite > 0) & ~complete].sum()),
    }


def label_check(surface: dict) -> dict | None:
    """Does Map_data reproduce the point column its label names?

    EnSite's surface interpolation is not documented in the export, so none is reconstructed.
    Tested where a vertex coincides (<= 0.001 mm, the table's coordinate resolution) with the
    surface position of a utilised point carrying a valid value: |Map_data - value| <= 0.001.
    """
    if not surface["tables"]:
        return None
    V, D = surface["V"], surface["map_data"]
    out = {
        "criterion": "|Map_data - point value| <= 0.001 at vertices <= 0.001 mm from a utilised point",
        "by_map_type": {},
    }
    for table in surface["tables"].values():
        sel = (
            table["utilized"] & table["valid"] & np.isfinite(table["value"]) & ~table["no_position"]
        )
        entry = {
            "utilised_points_with_valid_value": int(sel.sum()),
            "declared": table["facts"].get("value_column_declaration"),
        }
        if sel.any():
            d, i = nearest(table["surface"][sel], V)
            coincident = d <= 0.001
            diff = np.abs(D - table["value"][sel][i])
            entry["coincident_vertices"] = int(coincident.sum())
            if coincident.any():
                entry["within_0.001"] = int((diff[coincident] <= 0.001).sum())
                entry["max_abs_diff"] = r6(diff[coincident].max())
        out["by_map_type"][table["facts"].get("map_type", "?")] = entry
    return out


def stage_numpy(surfaces: list[dict]) -> list[dict]:
    results = []
    for s in surfaces:
        V, T, D, S = s["V"], s["T"], s["map_data"], s["map_status"]
        status0 = np.ones(len(V), bool) if S is None else S == 0
        valid = np.ones(len(V), bool) if S is None else np.isin(S, VALID_STATUS)
        finite = np.isfinite(D)
        rec = {
            "dif_label": s["label"],
            "label_polarity": s["label_polarity"],
            "name_polarity": s["name_polarity"],
            "n_vertices": int(len(V)),
            "n_triangles": int(len(T)),
            "finite_values": int(finite.sum()),
            "map_status_counts": {}
            if S is None
            else {
                str(int(k)): int(v) for k, v in zip(*np.unique(S, return_counts=True), strict=True)
            },
            "status_0_and_finite": int((status0 & finite).sum()),
            "valid_and_finite": int((valid & finite).sum()),
            "finite_values_at_invalid_vertices": int((~valid & finite).sum()),
            "median_valid_mV": r6(np.median(D[valid & finite])) if (valid & finite).any() else None,
            "min_valid_mV": r6(D[valid & finite].min()) if (valid & finite).any() else None,
            "max_valid_mV": r6(D[valid & finite].max()) if (valid & finite).any() else None,
            "median_status_0_mV": r6(np.median(D[status0 & finite]))
            if (status0 & finite).any()
            else None,
            "median_all_finite_mV": r6(np.median(D[finite])),
            "values_not_positive": int((D[finite] <= 0).sum()),
            "surface_cm2": float(triangle_areas_cm2(V, T).sum()),
            "label_check": label_check(s),
        }
        table = next(iter(s["tables"].values()), None)
        if table is not None:
            same = all(
                np.array_equal(t["surface"], table["surface"])
                and np.array_equal(t["utilized"], table["utilized"])
                for t in s["tables"].values()
            )
            located = ~table["no_position"]
            rec["point_table"] = {
                "present": True,
                "tables": len(s["tables"]),
                "map_types": sorted(t["facts"].get("map_type", "?") for t in s["tables"].values()),
                "tables_share_positions_and_flags": bool(same),
                "rows": int(len(located)),
                "rows_without_position": int((~located).sum()),
                "utilized": int(table["utilized"].sum()),
                "displayed": int(table["displayed"].sum()),
                "rows_without_position_that_are_utilized": int(
                    (table["utilized"] & ~located).sum()
                ),
                "freeze_groups": table["freeze_groups"],
                "utilized_declaration": table["facts"].get("utilized_declaration"),
                "projection_and_interpolation_mm": table["facts"].get(
                    "projection_and_interpolation_mm"
                ),
            }
            d_nu, _ = nearest(
                table["surface"][table["utilized"] & located],
                table["surface"][~table["utilized"] & located],
            )
            rec["point_table"]["not_utilized_with_position"] = int(len(d_nu))
            rec["point_table"]["not_utilized_within_1mm_of_a_utilized_point"] = int(
                (d_nu <= 1.0).sum()
            )
            rec["point_table"]["not_utilized_max_distance_to_a_utilized_point_mm"] = (
                r6(d_nu.max()) if len(d_nu) else None
            )
        else:
            rec["point_table"] = {"present": False}
        if s["label_polarity"] in ("bipolar", "omnipolar"):
            areas = {
                "valid_vertices": {"unmasked": numpy_areas(V, T, D, valid)},
                "if_status_were_ignored": {"unmasked": numpy_areas(V, T, D)},
            }
            if table is not None:
                located = ~table["no_position"]
                sets = {
                    "5mm": table["surface"][located],
                    "5mm_utilized_points_only": table["surface"][located & table["utilized"]],
                    "5mm_rows_without_position_included": table["surface"],
                }
                for key, positions in sets.items():
                    keep = vertex_mask(V, positions, MASK_MM)
                    areas["valid_vertices"][key] = numpy_areas(V, T, D, keep & valid) | {
                        "positions": int(len(positions)),
                        "vertices_within_mask": int(keep.sum()),
                    }
                    if key == "5mm":
                        areas["if_status_were_ignored"][key] = numpy_areas(V, T, D, keep) | {
                            "positions": int(len(positions))
                        }
                base = areas["valid_vertices"]["5mm"]
                areas["effect_on_5mm"] = {
                    key: {
                        "vertices_retained": other["vertices_retained"] - base["vertices_retained"],
                        **{
                            meth: [
                                float(a - b) for a, b in zip(other[meth], base[meth], strict=True)
                            ]
                            for meth in METHODS
                        },
                    }
                    for key, other in (
                        (
                            "utilized_points_only_minus_all_positions",
                            areas["valid_vertices"]["5mm_utilized_points_only"],
                        ),
                        (
                            "rows_without_position_included_minus_all_positions",
                            areas["valid_vertices"]["5mm_rows_without_position_included"],
                        ),
                    )
                }
                if (~located).any():
                    d0, _ = nearest(V, table["surface"][~located][:1])
                    areas["distance_from_frame_origin_to_nearest_vertex_mm"] = r6(d0[0])
            else:
                areas["valid_vertices"]["5mm"] = areas["if_status_were_ignored"]["5mm"] = (
                    "not available: the export has no point table"
                )
            # What ignoring the status would add or remove: every finite value minus valid ones.
            areas["effect_of_ignoring_status_cm2"] = {
                key: {
                    "vertices_retained": areas["if_status_were_ignored"][key]["vertices_retained"]
                    - v["vertices_retained"],
                    **{
                        meth: [
                            float(a - b)
                            for a, b in zip(
                                areas["if_status_were_ignored"][key][meth], v[meth], strict=True
                            )
                        ]
                        for meth in METHODS
                    },
                }
                for key, v in areas["valid_vertices"].items()
                if key in ("unmasked", "5mm") and isinstance(v, dict)
            }
            # differences a text is likely to quote, so that it need not compute them
            areas["rule_differences"] = {
                key: {
                    "legacy_minus_openep": [
                        float(a - b) for a, b in zip(v["triangle_mean"], v["openep"], strict=True)
                    ],
                    "contour_minus_openep": [
                        float(a - b)
                        for a, b in zip(v["piecewise_linear"], v["openep"], strict=True)
                    ],
                }
                for key, v in areas["valid_vertices"].items()
                if key in ("unmasked", "5mm") and isinstance(v, dict)
            }
            rec["areas_cm2_numpy"] = areas
        else:
            rec["areas_cm2_numpy"] = "not computed: unipolar array (import and medians only)"
        results.append(rec)
    return results


# ----------------------------------------------------------------------------- pulse-ep in memory
def scrub(text: str) -> str:
    """Remove identifiers from a line of pulse-ep output before it is stored."""
    text = GUID.sub("<GUID withheld>", text)

    def name(match):
        return match.group(0) if GENERIC_NAME.fullmatch(match.group(0)) else "<file withheld>"

    return re.sub(r"[^\s'\"\[\](),:]+\.(?:xml|csv)", name, text)


def stage_memory(path: str) -> tuple[dict, list]:
    import warnings

    warnings.filterwarnings("ignore")
    import pulse_ep
    from pulse_ep.core.importers.ensite import EnsiteImporter
    from pulse_ep.core.importers.source import source_for

    src = source_for(path)
    importer = EnsiteImporter()
    t0 = time.perf_counter()
    plan = importer.prepare(src)
    t_prepare = time.perf_counter() - t0
    t0 = time.perf_counter()
    study = importer.commit(plan, src)[0]
    t_commit = time.perf_counter() - t0
    sp = plan.studies[0]
    import hashlib

    package = Path(pulse_ep.__file__).resolve().parent
    out = {
        "pulse_ep_version": pulse_ep.__version__,
        "reader_sha256": {
            name: hashlib.sha256((package / "core" / "importers" / name).read_bytes()).hexdigest()
            for name in ("ensite.py", "ensite_signal.py", "lexicon.py")
        },
        "area_code_sha256": {
            name: hashlib.sha256((package / "core" / name).read_bytes()).hexdigest()
            for name in ("epmap.py", "scalar_field.py", "surface_area.py")
        },
        "software_version_in_provenance": sp.provenance.get("software_version"),
        "prepare_s": round(t_prepare, 3),
        "commit_s": round(t_commit, 3),
        "plan": {
            "maps": [
                {
                    "fields": m.scalar_fields,
                    "n_vertices": m.n_vertices,
                    "point_files": len(m.points_files),
                    "issues": [scrub(i) for i in m.issues],
                }
                for m in sp.maps
            ],
            "plan_issues": [scrub(i) for i in plan.issues],
            "signal_files": len(sp.waveforms.files),
            "signal_bytes": int(sp.waveforms.estimated_bytes),
            "signals_included_by_default": bool(sp.waveforms.include),
            "placed_point_files": len(sp.placed_point_files),
            "anatomy_files": len(sp.anatomy_files),
            "anatomy_volumes": len(sp.anatomy_volumes),
        },
        "maps_committed": len(study.epmaps),
        "electrical_maps": sum(1 for m in study.epmaps if m.scalar_fields),
        "anatomy_maps": sum(
            1 for m in study.epmaps if (m.attributes or {}).get("kind") == "anatomy"
        ),
        "placed_points": {},
    }
    for p in getattr(study, "placed_points", None) or []:
        out["placed_points"][p.type] = out["placed_points"].get(p.type, 0) + 1
    fields = []
    for m in study.epmaps:
        if not m.scalar_fields:
            continue
        points = m.measurement_points or []
        measurements: dict[str, dict] = {}
        for p in points:
            for n, meas in p.measurements.items():
                e = measurements.setdefault(n, {"kind": meas.kind, "unit": meas.unit, "n": 0})
                e["n"] += 1
        for name, f in m.scalar_fields.items():
            rec = {
                "values": np.asarray(f.values, float),
                "vertices": np.asarray(m.vertices, float),
                "name": name,
                "kind": f.kind,
                "unit": f.unit,
                "source": scrub(f.source or ""),
                "status_valid": None
                if f.status_mask is None
                else int(np.asarray(f.status_mask).sum()),
                "finite_values_used": int(np.isfinite(np.asarray(m.get_scalar(name), float)).sum()),
                "points": len(points),
                "point_measurements": measurements,
            }
            if f.kind == "voltage_bipolar":
                rec["areas"] = {}
                for d in (None, MASK_MM) if points else (None,):
                    for meth in METHODS:
                        m.pv_mesh = None
                        rec["areas"][f"{meth}|{d}"] = [
                            float(x)
                            for x in m.calculate_areas_for_intervals(
                                INTERVALS, scalar_name=name, distance=d, method=meth
                            )
                        ]
                m.pv_mesh = None
                m.calculate_areas_for_intervals(INTERVALS, scalar_name=name, distance=None)
                rec["surface_cm2"] = float(m.area_of_surface())
            fields.append(rec)
    return out, fields


# ----------------------------------------------------------------------------- database + CLI
def pg_dsn(url: str) -> dict:
    from sqlalchemy.engine import make_url

    u = make_url(url)
    return {
        "host": u.host,
        "port": u.port or 5432,
        "user": u.username,
        "password": u.password,
        "dbname": u.database,
    }


def pg_query(dsn: dict, sql: str, autocommit=False):
    import psycopg2

    conn = psycopg2.connect(**{k: v for k, v in dsn.items() if v is not None})
    conn.autocommit = autocommit
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall() if cur.description else []
        if not autocommit:
            conn.commit()
        return rows
    finally:
        conn.close()


def relation_bytes(dsn: dict) -> int:
    return int(
        pg_query(
            dsn,
            "select coalesce(sum(pg_total_relation_size(c.oid)),0) from pg_class c "
            "join pg_namespace n on n.oid=c.relnamespace "
            "where n.nspname='public' and c.relkind='r'",
        )[0][0]
    )


_WRAPPER = r"""
import json, os, sys, time
t0 = time.perf_counter()
pid = os.posix_spawnp(sys.argv[2], sys.argv[2:], os.environ)
_, status, ru = os.wait4(pid, 0)
json.dump({"returncode": os.waitstatus_to_exitcode(status), "wall_s": round(time.perf_counter() - t0, 3),
           "peak_rss_mib": round(ru.ru_maxrss / (1048576.0 if sys.platform == "darwin" else 1024.0), 1),
           "cpu_user_s": round(ru.ru_utime, 3), "cpu_sys_s": round(ru.ru_stime, 3)}, open(sys.argv[1], "w"))
"""


def run_measured(cmd, env, cwd, timeout=7200):
    """Run a child; wall time and its peak resident set (ru_maxrss from wait4: KiB on Linux, bytes on macOS).

    Linux carries the resident-set high-water mark of the forking process across exec, so a
    child started directly from this script would report this script's own peak. The command
    is therefore started by a bare interpreter (about 10 MiB), which reports the usage.
    """
    with tempfile.TemporaryDirectory() as tmp:
        usage_file = os.path.join(tmp, "usage.json")
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _WRAPPER, usage_file, *cmd],
            env=env,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        usage = json.load(open(usage_file))
    return usage, proc.stdout.decode("utf-8", "replace")


def spread(values):
    return {
        "n": len(values),
        "median": round(statistics.median(values), 3),
        "min": min(values),
        "max": max(values),
    }


def recreate_database(dsn: dict) -> None:
    name = dsn["dbname"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise SystemExit("refusing to recreate a database with an unusual name")
    admin = dict(dsn, dbname="postgres")
    pg_query(admin, f'drop database if exists "{name}"', autocommit=True)
    pg_query(admin, f'create database "{name}"', autocommit=True)


def stage_db(path: str, url: str, workdir: Path, password: str, repeats: int) -> tuple[dict, dict]:
    """drop/create database -> pulse-ep-init -> import, ``repeats`` times; the last one stays."""
    dsn = pg_dsn(url)
    workdir.mkdir(parents=True, exist_ok=True)
    env_file = workdir / ".env"
    env = dict(os.environ, PULSE_EP_ENV_FILE=str(env_file), PYTHONWARNINGS="ignore")
    out: dict = {"database_url_form": url.split("://", 1)[0] + "://", "runs": []}
    init_cmd = [
        "pulse-ep-init",
        "--non-interactive",
        "--env-file",
        str(env_file),
        "--database-url",
        url,
        "--waveform-dir",
        str(workdir / "waveforms"),
        "--drop-dir",
        str(workdir / "drop"),
        "--admin-user",
        "admin",
        "--admin-password",
        password,
        "--no-mcp",
    ]
    out["commands"] = {
        "init": "pulse-ep-init --non-interactive --database-url <url> --admin-user admin --no-mcp",
        "dry_run": "pulse-ep-import-ensite --input <export> --dry-run",
        "import": "pulse-ep-import-ensite --input <export>",
    }
    for run in range(repeats):
        rec: dict = {}
        recreate_database(dsn)
        if env_file.exists():
            env_file.unlink()
        res, text = run_measured(init_cmd, env, str(workdir))
        rec["init_returncode"] = res["returncode"]
        if res["returncode"] != 0:
            raise SystemExit("pulse-ep-init failed: " + scrub(text.strip().splitlines()[-1]))
        before = relation_bytes(dsn)
        if run == 0:
            out["postgresql"] = pg_query(dsn, "show server_version")[0][0].split()[0]
            res, text = run_measured(
                ["pulse-ep-import-ensite", "--input", path, "--dry-run"], env, str(workdir)
            )
            lines = [ln for ln in text.splitlines() if ln.strip() and "Warning" not in ln]
            out["dry_run"] = res | {
                "output": [
                    scrub(
                        re.sub(
                            r"^study \S+",
                            "study <withheld>",
                            re.sub(r"map .*?  verts=", "map <name withheld>  verts=", ln),
                        )
                    )
                    for ln in lines
                ],
                "wrote_nothing": relation_bytes(dsn) == before,
            }
        res, text = run_measured(["pulse-ep-import-ensite", "--input", path], env, str(workdir))
        lines = [ln for ln in text.splitlines() if ln.startswith(("imported", "skip"))]
        rec["import"] = res | {
            "summary": [
                re.sub(
                    r"^(imported|skip existing study) .*?(:| \()",
                    r"\1 <study withheld>\2",
                    ln,
                    count=1,
                )
                for ln in lines
            ]
        }
        if res["returncode"] != 0:
            raise SystemExit("import failed: " + scrub(text.strip().splitlines()[-1]))
        rec["relation_growth_mib"] = round((relation_bytes(dsn) - before) / 2**20, 3)
        out["runs"].append(rec)
    out["import_summary"] = {
        "wall_s": spread([r["import"]["wall_s"] for r in out["runs"]]),
        "peak_rss_mib": spread([r["import"]["peak_rss_mib"] for r in out["runs"]]),
        "cpu_user_plus_sys_s": spread(
            [round(r["import"]["cpu_user_s"] + r["import"]["cpu_sys_s"], 3) for r in out["runs"]]
        ),
        "relation_growth_mib": spread([r["relation_growth_mib"] for r in out["runs"]]),
        "definition": (
            "one new process per run into an empty schema: interpreter start, plan, decode of every "
            "DIF, point and placed-point file, database write; signals not imported. Peak resident "
            "memory from wait4 of the import process, started by a bare wrapper interpreter. Relation "
            "growth: sum of pg_total_relation_size over public tables (heap, indexes, TOAST); WAL and "
            "source files excluded"
        ),
    }
    out["row_counts"] = {
        t: int(pg_query(dsn, f"select count(*) from {t}")[0][0])
        for t in ("studies", "epmaps", "measurement_points", "placed_points", "waveforms")
    }
    return out, {"env": env, "dsn": dsn}


# ----------------------------------------------------------------------------- REST client
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Rest:
    """A plain HTTP client issuing the calls of the shipped example clients."""

    def __init__(self, base):
        import requests

        self.base, self.s = base, requests.Session()
        self.s.trust_env = False  # never route a loopback call through a proxy

    def login(self, user, password):
        r = self.s.post(
            f"{self.base}/login_user", json={"username": user, "password": password}, timeout=30
        )
        r.raise_for_status()
        self.s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def get(self, path, **params):
        r = self.s.get(f"{self.base}{path}", params=params, timeout=600)
        r.raise_for_status()
        return r.json()

    def areas(self, map_id, scalar, method, distance):
        body = {
            "map_id": map_id,
            "scalar_name": scalar,
            "intervals": [list(iv) for iv in INTERVALS],
            "method": method,
            "distance": distance,
        }
        t0 = time.perf_counter()
        r = self.s.post(f"{self.base}/calculate_areas_for_intervals", json=body, timeout=600)
        dt = time.perf_counter() - t0
        r.raise_for_status()
        return r.json(), dt


def stage_rest(ctx: dict, workdir: Path, password: str, n_calls: int) -> tuple[dict, list]:
    port = free_port()
    env = dict(ctx["env"], PULSE_EP_HOST="127.0.0.1", PULSE_EP_PORT=str(port))
    log = open(workdir / "server.log", "wb")
    server = subprocess.Popen(
        ["pulse-ep-server"], env=env, cwd=str(workdir), stdout=log, stderr=subprocess.STDOUT
    )
    out: dict = {
        "server": "pulse-ep-server (Flask development server, one process), 127.0.0.1",
        "client": "Python requests session: login_user, list_studies, list_epmaps_in_study, "
        "epmaps/<id>/scalars, get_mesh_data?representation=raw, calculate_areas_for_intervals",
        "r_client": "available"
        if shutil.which("Rscript")
        else "not run: Rscript is not installed on this host",
        "matlab_client": "available"
        if shutil.which("matlab")
        else "not run: MATLAB is not installed on this host",
    }
    fields = []
    try:
        client = Rest(f"http://127.0.0.1:{port}")
        for _ in range(240):
            try:
                client.login("admin", password)
                break
            except Exception:
                if server.poll() is not None:
                    raise RuntimeError("server exited; see server.log") from None
                time.sleep(0.5)
        else:
            raise RuntimeError("server did not answer")
        studies = client.get("/list_studies")
        out["studies_listed"] = len(studies)
        out["vendor"] = sorted({s["vendor"] for s in studies})
        maps = [m for s in studies for m in client.get(f"/list_epmaps_in_study/{s['id']}")]
        out["maps_listed"] = len(maps)
        out["maps_with_a_scalar_field"] = 0
        latencies = []
        for m in sorted(maps, key=lambda m: m["id"]):
            sc = client.get(f"/epmaps/{m['id']}/scalars")
            if not sc["scalars"]:
                continue
            out["maps_with_a_scalar_field"] += 1
            t0 = time.perf_counter()
            mesh = client.get("/get_mesh_data", map_id=m["id"], representation="raw")
            load_s = round(time.perf_counter() - t0, 3)
            data = mesh["mesh_data"]
            verts = np.asarray(data["vertices"], float)
            faces = np.asarray(data["faces"], np.int64) - int(mesh.get("index_base", 0))
            n_points = len(mesh["point_data"]["measurement_points"])
            for s in sc["scalars"]:
                served = data["scalar_fields"][s["name"]]
                rec = {
                    "map_id": m["id"],
                    "name": s["name"],
                    "kind": s["kind"],
                    "unit": s["unit"],
                    "source": scrub(s.get("source") or ""),
                    "n_valid_as_listed": s.get("n_valid"),
                    "n_status_invalid_as_listed": s.get("n_status_invalid"),
                    "min_as_listed": s.get("min"),
                    "max_as_listed": s.get("max"),
                    "status_mask_applied_to_raw_mesh": (mesh.get("processing") or {}).get(
                        "status_mask_applied"
                    ),
                    "is_primary": s["name"] == sc["primary"],
                    "vertices": verts,
                    "faces": faces,
                    "values": np.array(
                        [np.nan if x is None else x for x in served["values"]], float
                    ),
                    "status_mask": None
                    if served.get("status_mask") is None
                    else np.asarray(served["status_mask"], bool),
                    "points_listed": m.get("measurement_points"),
                    "points_in_raw_mesh": n_points,
                    "raw_mesh_load_s": load_s,
                }
                if s["kind"] == "voltage_bipolar":
                    rec["areas"], rec["mask_applied"] = {}, {}
                    for d in (None, MASK_MM):
                        for meth in METHODS:
                            first, _ = client.areas(m["id"], s["name"], meth, d)  # also the warm-up
                            times, same = [], True
                            for _ in range(n_calls):
                                resp, dt = client.areas(m["id"], s["name"], meth, d)
                                times.append(dt * 1000)
                                same &= resp["areas"] == first["areas"]
                            key = f"{meth}|{d}"
                            rec["areas"][key] = first["areas"]
                            rec["mask_applied"][key] = bool(first.get("mask_applied"))
                            rec.setdefault("repeat_identical", True)
                            rec["repeat_identical"] &= same
                            latencies.append(statistics.median(times))
                            rec.setdefault("latency_ms", {})[key] = {
                                "n": len(times),
                                "median": round(statistics.median(times), 1),
                                "min": round(min(times), 1),
                                "max": round(max(times), 1),
                            }
                fields.append(rec)
        if latencies:
            out["area_request_latency_ms"] = {
                "settings": len(latencies),
                "calls_per_setting": n_calls,
                "median_of_setting_medians": round(statistics.median(latencies), 1),
                "min_setting_median": round(min(latencies), 1),
                "max_setting_median": round(max(latencies), 1),
                "definition": "client-side wall time of one authenticated POST over loopback HTTP after one "
                "warm-up per setting; includes database read, mask, calculation and JSON",
            }
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()
    return out, fields


# ----------------------------------------------------------------------------- OpenEP
def stage_openep(ctx: dict, workdir: Path, map_ids: list[int]) -> dict:
    from scipy.io import loadmat

    out = {}
    for map_id in map_ids:
        target = workdir / f"export_{map_id}.mat"
        res, text = run_measured(
            ["pulse-ep-export-openep", "--map-id", str(map_id), "-o", str(target)],
            ctx["env"],
            str(workdir),
        )
        rec = {"export": res}
        if res["returncode"] != 0 or not target.exists():
            rec["error"] = scrub(text.strip().splitlines()[-1]) if text.strip() else "no output"
            out[map_id] = rec
            continue
        rec["file_mib"] = round(target.stat().st_size / 2**20, 2)
        ud = loadmat(target, simplify_cells=True)["userdata"]
        tri = ud["surface"]["triRep"]
        rec["X"] = np.asarray(tri["X"], float)
        rec["Triangulation"] = np.asarray(tri["Triangulation"])
        rec["act_bip"] = np.asarray(ud["surface"]["act_bip"], float)
        uni = ud["surface"].get("uni_imp_frc")
        rec["uni_imp_frc"] = None if uni is None else np.asarray(uni, float)
        electric = ud.get("electric") if isinstance(ud, dict) else None
        if isinstance(electric, dict):
            if "egmX" in electric:
                rec["egmX_shape"] = list(np.asarray(electric["egmX"]).shape)
            volt = electric.get("voltages")
            if isinstance(volt, dict) and "bipolar" in volt:
                rec["electric_voltages_bipolar_finite"] = int(
                    np.isfinite(np.asarray(volt["bipolar"], float)).sum()
                )
        target.unlink()  # holds clinical geometry: not kept
        out[map_id] = rec
    return out


# ----------------------------------------------------------------------------- opt-in signals
def stage_signals(ctx: dict, path: str, workdir: Path, inventory: dict) -> dict:
    """The opt-in signal import (--waveforms). The Parquet copies are counted and then removed."""
    n_files = len(inventory["dxl_signal_files"]) + inventory["per_timepoint_signal_files"]
    if n_files == 0:
        return {"attempted": False, "reason": "the export holds no signal file"}
    store = workdir / "waveforms"
    if store.exists():
        shutil.rmtree(store)
    store.mkdir(parents=True)
    cmd = [
        "pulse-ep-import-ensite",
        "--input",
        path,
        "--clear",
        "--waveforms",
        "--store-dir",
        str(store),
    ]
    res, text = run_measured(cmd, ctx["env"], str(workdir))
    out = {
        "attempted": True,
        "signal_files_in_export": n_files,
        "completed": res["returncode"] == 0,
        "run": res,
        "command": "pulse-ep-import-ensite --input <export> --clear --waveforms --store-dir <dir>",
    }
    if res["returncode"] != 0:
        out["error"] = scrub(text.strip().splitlines()[-1])[:300]
    out["reported_by_the_import"] = [
        scrub(ln)[:300]
        for ln in text.splitlines()
        if not ln.startswith("  map ")
        and (
            "rows hold fewer samples" in ln
            or "rows not imported" in ln
            or ln.strip().startswith("+ ")
        )
    ]
    out["reported_by_the_import"] = [
        re.sub(r"-> \S+", "-> <dir>", ln) for ln in out["reported_by_the_import"]
    ]
    files = [f for f in store.rglob("*.parquet")]
    dsn = ctx["dsn"]
    out["parquet_files"] = len(files)
    out["parquet_mib"] = round(sum(f.stat().st_size for f in files) / 2**20, 2)
    out["waveform_rows"] = int(pg_query(dsn, "select count(*) from waveforms")[0][0])
    out["distinct_files_referenced"] = int(
        pg_query(dsn, "select count(distinct data_uri) from waveforms")[0][0]
    )
    out["parquet_files_without_a_row"] = out["parquet_files"] - out["distinct_files_referenced"]
    rows = pg_query(
        dsn,
        "select signal_type, n_samples, count(*), count(point_source_id), count(map_id), "
        "min(sample_rate), max(sample_rate) from waveforms group by 1, 2 order by 1, 2",
    )
    by_type: dict[str, dict] = {}
    for signal_type, n_samples, count, with_point, with_map, rate_lo, rate_hi in rows:
        e = by_type.setdefault(
            signal_type or "",
            {
                "rows": 0,
                "rows_by_n_samples": {},
                "rows_with_point_id": 0,
                "rows_with_map_id": 0,
                "sample_rate_hz": [rate_lo, rate_hi],
            },
        )
        e["rows"] += int(count)
        e["rows_by_n_samples"][str(n_samples)] = int(count)
        e["rows_with_point_id"] += int(with_point)
        e["rows_with_map_id"] += int(with_map)
    # per-timepoint tables have one length each; a histogram of lengths says nothing there
    for e in by_type.values():
        if len(e["rows_by_n_samples"]) > 4:
            lengths = [int(k) for k in e["rows_by_n_samples"]]
            e["rows_by_n_samples"] = {
                "distinct_lengths": len(lengths),
                "min": min(lengths),
                "max": max(lengths),
            }
    out["rows_by_signal_type"] = by_type
    out["rows_with_map_id"] = sum(e["rows_with_map_id"] for e in by_type.values())
    out["rows_without_map_id"] = sum(e["rows"] - e["rows_with_map_id"] for e in by_type.values())
    out["rows_with_point_id_and_without_map_id"] = int(
        pg_query(
            dsn,
            "select count(*) from waveforms where point_source_id is not null and map_id is null",
        )[0][0]
    )
    out["maps_that_signal_rows_are_linked_to"] = int(
        pg_query(dsn, "select count(distinct map_id) from waveforms where map_id is not null")[0][0]
    )
    out["units"] = sorted(
        {
            str(unit)
            for (units,) in pg_query(dsn, "select distinct units::text from waveforms")
            for unit in json.loads(units or "[]")
        }
    )
    out["rows_after_the_command"] = {
        t: int(pg_query(dsn, f"select count(*) from {t}")[0][0])
        for t in ("studies", "epmaps", "measurement_points", "waveforms")
    }
    # one short window read back from the store
    short = pg_query(
        dsn,
        "select data_uri, n_samples from waveforms where signal_type like 'egm_%' "
        "order by n_samples asc limit 1",
    )
    if short:
        import pyarrow.parquet as pq

        table = pq.read_table(store / short[0][0])
        meta = json.loads(table.schema.metadata[b"pulse_ep_waveform"])["meta"]
        out["shortest_stored_window"] = {
            "n_samples_in_row": int(short[0][1]),
            "rows_in_parquet": table.num_rows,
            "samples_declared": meta.get("samples_declared"),
            "samples_missing_at_end": meta.get("samples_missing_at_end"),
            "non_finite_samples": int(
                sum(np.isnan(np.asarray(table.column(c))).sum() for c in table.column_names)
            ),
        }
    shutil.rmtree(store)
    return out


# ----------------------------------------------------------------------------- assembly
def match(field_values: np.ndarray, vertices: np.ndarray, raw_surfaces: list[dict]) -> int | None:
    """Index of the export file whose arrays a served or decoded field reproduces exactly."""
    for i, s in enumerate(raw_surfaces):
        if (
            len(s["map_data"]) == len(field_values)
            and np.array_equal(s["map_data"], field_values)
            and np.array_equal(s["V"], vertices)
        ):
            return i
    return None


def assemble(raw_surfaces, numpy_out, memory_fields, rest_fields, openep) -> list[dict]:
    """One record per electrical surface array, ordered by map and field as the service lists them."""
    rest_by_file = {match(f["values"], f["vertices"], raw_surfaces): f for f in rest_fields or []}
    mem_by_file = {match(f["values"], f["vertices"], raw_surfaces): f for f in memory_fields or []}
    order = sorted(
        range(len(raw_surfaces)),
        key=lambda i: (
            (rest_by_file[i]["map_id"], rest_by_file[i]["name"])
            if i in rest_by_file
            else (10**9, str(i))
        ),
    )
    map_numbers: dict = {}
    records = []
    for i in order:
        raw, npy = raw_surfaces[i], numpy_out[i]
        rec = {"map": None, "field": None}
        rec.update(npy)
        mem, rest = mem_by_file.get(i), rest_by_file.get(i)
        if mem is not None:
            rec["field"] = mem["name"]
            rec["reader"] = {
                "kind": mem["kind"],
                "unit": mem["unit"],
                "source": mem["source"],
                "status_valid": mem["status_valid"],
                "finite_values_used": mem["finite_values_used"],
                "finite_values_used_equal_valid_and_finite": mem["finite_values_used"]
                == npy.get("valid_and_finite"),
                "points_imported": mem["points"],
                "point_measurements": mem["point_measurements"],
                "values_identical_to_file": True,
            }
        if rest is not None:
            rec["map"] = map_numbers.setdefault(rest["map_id"], len(map_numbers) + 1)
            rec["field"] = rest["name"]
            rec["client"] = {
                "kind": rest["kind"],
                "unit": rest["unit"],
                "source": rest["source"],
                "n_valid_as_listed": rest["n_valid_as_listed"],
                "n_valid_as_listed_equals_valid_and_finite": rest["n_valid_as_listed"]
                == npy.get("valid_and_finite"),
                "n_status_invalid_as_listed": rest["n_status_invalid_as_listed"],
                "n_status_invalid_as_listed_equals_invalid_vertices": None
                if raw["map_status"] is None
                else rest["n_status_invalid_as_listed"]
                == int((~np.isin(raw["map_status"], VALID_STATUS)).sum()),
                "min_max_as_listed_equal_valid_range": None
                if npy.get("min_valid_mV") is None or rest["min_as_listed"] is None
                else bool(
                    r6(rest["min_as_listed"]) == npy["min_valid_mV"]
                    and r6(rest["max_as_listed"]) == npy["max_valid_mV"]
                ),
                "raw_mesh_says_status_mask_applied": rest["status_mask_applied_to_raw_mesh"],
                "is_primary_field_of_its_map": rest["is_primary"],
                "points_listed": rest["points_listed"],
                "points_in_raw_mesh": rest["points_in_raw_mesh"],
                "raw_mesh_load_s": rest["raw_mesh_load_s"],
                "vertices_max_abs_diff_mm": float(np.abs(rest["vertices"] - raw["V"]).max()),
                "triangles_identical": bool(np.array_equal(rest["faces"], raw["T"])),
                "values_max_abs_diff": float(np.abs(rest["values"] - raw["map_data"]).max()),
                "status_mask_identical": None
                if rest["status_mask"] is None or raw["map_status"] is None
                else bool(
                    np.array_equal(rest["status_mask"], np.isin(raw["map_status"], VALID_STATUS))
                ),
            }
            if "latency_ms" in rest:
                rec["client"]["latency_ms"] = rest["latency_ms"]
        if isinstance(npy.get("areas_cm2_numpy"), dict):
            served = npy["areas_cm2_numpy"]["valid_vertices"]  # the independent value
            has_points = isinstance(served.get("5mm"), dict)
            agreement = {
                "values_compared": 0,
                "rest_vs_memory": None,
                "memory_vs_numpy": None,
                "rest_vs_numpy": None,
            }
            table = {}
            for d in (None, MASK_MM):
                for meth in METHODS:
                    key = f"{meth}|{d}"
                    row = {}
                    ref = served["unmasked"] if d is None else served.get("5mm")
                    n = np.array(ref[meth]) if isinstance(ref, dict) else None
                    m_ = (
                        np.array(mem["areas"][key])
                        if mem is not None and key in mem.get("areas", {})
                        else None
                    )
                    r_ = (
                        np.array(rest["areas"][key], float)
                        if rest is not None and key in rest.get("areas", {})
                        else None
                    )
                    if d is not None and not has_points:
                        # no positions: the service answers with the unmasked areas and says so
                        if r_ is not None:
                            row["rest"] = [r6(x) for x in r_]
                            row["mask_applied"] = rest["mask_applied"][key]
                            row["equals_unmasked_response"] = bool(
                                np.array_equal(r_, np.array(rest["areas"][f"{meth}|None"], float))
                            )
                        table[key] = row
                        continue
                    for label, value in (("numpy", n), ("memory", m_), ("rest", r_)):
                        if value is not None:
                            row[label] = [r6(x) for x in value]
                    if r_ is not None:
                        row["mask_applied"] = rest["mask_applied"][key]
                    for label, a, b in (
                        ("rest_vs_memory", r_, m_),
                        ("memory_vs_numpy", m_, n),
                        ("rest_vs_numpy", r_, n),
                    ):
                        if a is not None and b is not None:
                            diff = float(np.abs(a - b).max())
                            agreement[label] = (
                                diff if agreement[label] is None else max(agreement[label], diff)
                            )
                    if r_ is not None and m_ is not None and n is not None:
                        agreement["values_compared"] += len(n)
                    table[key] = row
            rec["areas_cm2_by_route"] = table
            rec["area_agreement_max_abs_diff_cm2"] = agreement
            if mem is not None and "surface_cm2" in mem:
                rec["surface_cm2_reader"] = mem["surface_cm2"]
                rec["surface_cm2_abs_diff"] = abs(mem["surface_cm2"] - npy["surface_cm2"])
            if rest is not None:
                rec["client"]["area_responses_identical_on_repeat"] = rest.get("repeat_identical")
        if rest is not None and openep and rest["map_id"] in openep:
            o = openep[rest["map_id"]]
            if "X" not in o:
                rec["openep"] = {"export": o["export"], "error": o.get("error")}
            else:
                valid = (
                    np.ones(len(raw["V"]), bool)
                    if raw["map_status"] is None
                    else np.isin(raw["map_status"], VALID_STATUS)
                )
                col = None
                if rest["kind"] == "voltage_bipolar":
                    col = o["act_bip"][:, 1]
                elif rest["kind"] == "voltage_unipolar" and o["uni_imp_frc"] is not None:
                    col = o["uni_imp_frc"][:, 0]
                rec["openep"] = {
                    "export_wall_s": o["export"]["wall_s"],
                    "file_mib": o["file_mib"],
                    "X": list(o["X"].shape),
                    "Triangulation": list(o["Triangulation"].shape),
                    "X_max_abs_diff_mm": float(np.abs(o["X"] - raw["V"]).max()),
                    "Triangulation_one_based_identical": bool(
                        np.array_equal(o["Triangulation"], raw["T"] + 1)
                    ),
                    "act_bip": list(o["act_bip"].shape),
                    "column": {
                        "voltage_bipolar": "surface.act_bip(:,2)",
                        "voltage_unipolar": "surface.uni_imp_frc(:,1)",
                    }.get(rest["kind"]),
                }
                if col is not None:
                    fin = np.isfinite(col)
                    rec["openep"]["finite_values"] = int(fin.sum())
                    rec["openep"]["finite_values_equal_valid_count"] = bool(
                        fin.sum() == valid.sum()
                    )
                    rec["openep"]["finite_exactly_at_valid_vertices"] = bool(
                        np.array_equal(fin, valid & np.isfinite(raw["map_data"]))
                    )
                    rec["openep"]["max_abs_diff_to_file_where_finite"] = (
                        float(np.abs(col[fin] - raw["map_data"][fin]).max()) if fin.any() else None
                    )
                for k in ("egmX_shape", "electric_voltages_bipolar_finite"):
                    if k in o:
                        rec["openep"][k] = o[k]
                # Third route: the same areas from the file pulse-ep wrote, with this
                # script's rules, against what the service answered without a mask.
                if (
                    col is not None
                    and rest["kind"] == "voltage_bipolar"
                    and isinstance(rec.get("areas_cm2_by_route"), dict)
                ):
                    from_file = numpy_areas(o["X"], o["Triangulation"].astype(np.int64) - 1, col)
                    worst, compared = 0.0, 0
                    by_method = {}
                    for meth in METHODS:
                        answered = np.array(rest["areas"][f"{meth}|None"], float)
                        worst = max(worst, float(np.abs(answered - from_file[meth]).max()))
                        compared += len(answered)
                        by_method[meth] = [r6(x) for x in from_file[meth]]
                    rec["openep"]["areas_cm2_from_the_file"] = by_method
                    rec["openep"]["rest_unmasked_vs_areas_from_the_file"] = {
                        "values_compared": compared,
                        "max_abs_diff_cm2": worst,
                    }
        records.append(rec)
    return records


def stage_scan(payload: dict, export: Export) -> dict:
    """Search the text that will be written for anything that identifies the study.

    The console names most files after their ``Export Data Element``
    (``Notebook_By_Time.csv``); those names are the vendor's and appear in the
    inventory on purpose. The search therefore runs on the text with the
    declared element names removed, and reports separately a string that
    occurs only inside one of them.
    """
    text = json.dumps(payload)
    needles: set[str] = set()
    elements: set[str] = set()
    for n in export.names():
        p = PurePosixPath(n)
        head = (
            export.read(n, 4096).decode("utf-8", "replace")
            if p.suffix.lower() in (".csv", ".xml")
            else ""
        )
        element = read_preamble(head.encode()).get("Export Data Element") if head else None
        if element:
            elements.add(element)
        for part in p.parts[:-1]:
            if part not in ("Contact_Mapping",):
                needles.add(part)
        if not GENERIC_NAME.fullmatch(p.name) and p.stem != element:
            needles.add(p.name)
            needles.add(p.stem)
        needles.update(GUID.findall(head))
        for ln in head.splitlines()[:25]:
            key = ln.split(":", 1)[0].strip()
            if (
                key in ("Export files Stored in Dir", "Export from Segment", "Export from Study")
                and ":" in ln
            ):
                needles.add(ln.split(":", 1)[1].strip())
            if ln.startswith("Map name"):
                needles.update(
                    s.strip()
                    for s in re.split(r"[\t,]", ln.split(":", 1)[-1])
                    if len(s.strip()) > 3
                )
    for n in export.matching("Labels.csv") + export.matching("Lesions.csv"):
        lines = export.read(n).decode("utf-8", "replace").splitlines()
        start = next((i for i, ln in enumerate(lines) if ln.startswith("Text,Type,")), None)
        if start is not None:
            needles.update(
                ln.split(",")[0].strip()
                for ln in lines[start + 1 :]
                if len(ln.split(",")[0].strip()) > 3
            )
    for n in export.matching("*Contact_Mapping_Model*.xml") + export.matching("*Model_Groups*.xml"):
        raw = export.read(n)
        needles.update(
            m.decode("utf-8", "replace").strip()
            for m in re.findall(rb'<Volume name="([^"]+)"', raw)
        )
        needles.update(
            m.decode("utf-8", "replace").strip()
            for m in re.findall(rb"<Label[^>]*>([^<]{4,})</Label>", raw)
        )
    needles.add(export.path.stem)
    needles = {n for n in needles if len(n) > 3 and n not in ("Surface1", "DxL")}
    outside = text
    for element in sorted(elements, key=len, reverse=True):
        outside = outside.replace(element, "")
    hits = sorted(n for n in needles if n in outside)
    inside_only = sorted(n for n in needles if n in text and n not in outside)
    date = r"(?:19|20)\d{2}[-_/.](?:0?[1-9]|1[0-2])[-_/.](?:0?[1-9]|[12]\d|3[01])"
    date_dmy = r"(?:0?[1-9]|[12]\d|3[01])[./](?:0?[1-9]|1[0-2])[./](?:19|20)\d{2}"
    return {
        "guid_pattern_matches": len(GUID.findall(text)),
        "identifier_strings_searched": len(needles),
        "identifier_strings_found": len(hits),
        "found_only_inside_a_console_element_name": len(inside_only),
        "dates": len(re.findall(rf"\b{date}\b", text)) + len(re.findall(rf"\b{date_dmy}\b", text)),
        "epoch_second_values": len(re.findall(r"\b1[5-9]\d{8}(?:\.\d+)?\b", text)),
        "clock_times": len(re.findall(r"\b\d{1,2}:\d{2}:\d{2}\b", text)),
        "paths": len(re.findall(r"(?:/home/|/var/|/mnt/|/tmp/|/Users/|[A-Za-z]:\\\\)", text)),
        "what_was_searched": "GUID pattern; every folder name of the export; every file name the console did "
        "not derive from its Export Data Element; study, segment, directory and map-name lines of every "
        "preamble; label and lesion texts; volume names; dates; epoch seconds; clock times; file-system paths",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("export", help="export folder or ZIP")
    ap.add_argument(
        "--tag", required=True, help="neutral name of the export in the output (e.g. 2)"
    )
    ap.add_argument("--database-url", default=None)
    ap.add_argument(
        "--workdir", default=None, help="scratch directory for the environment file and server log"
    )
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=5, help="imports into an empty schema")
    ap.add_argument(
        "--calls", type=int, default=5, help="timed area requests per setting after one warm-up"
    )
    ap.add_argument("--stages", default="raw,numpy,memory,db,rest,openep,signals,scan")
    ap.add_argument(
        "--admin-password",
        default=os.environ.get("PULSE_EP_VALIDATION_PASSWORD", "validation-local-only"),
    )
    ap.add_argument(
        "--scan-only",
        action="store_true",
        help="repeat the identifier scan on the existing --out file and rewrite only that entry",
    )
    args = ap.parse_args(argv)
    stages = set(args.stages.split(","))
    export = Export(args.export)
    if args.scan_only:
        existing = json.loads(Path(args.out).read_text())
        existing.pop("identifier_scan", None)
        existing["identifier_scan"] = stage_scan(existing, export)
        Path(args.out).write_text(json.dumps(existing, indent=1, allow_nan=False) + "\n")
        print(json.dumps(existing["identifier_scan"]))
        return 0
    workdir = Path(args.workdir or tempfile.mkdtemp(prefix="pulse_ep_validate_")).resolve()
    import scipy

    results: dict = {
        "script": "publication/clinical_ensite/validate_export.py",
        "export": f"clinical EnSite X export {args.tag} (path, study identifier and names withheld)",
        "interval_labels_mV": INTERVAL_LABELS,
        "interval_bounds_sent": INTERVALS,
        "methods": {
            "triangle_mean": "legacy",
            "openep": "OpenEP rule",
            "piecewise_linear": "contour",
        },
        "mask_mm": MASK_MM,
        "validity_rule": {
            "status_codes_as_the_export_states_them": "0=good, 1=scar (lowV_id), "
            "2=unsampled (beyond InterpDist)",
            "valid_codes": list(VALID_STATUS),
            "served": "a vertex with any other code is missing in every computation",
            "valid_vertices": "this script's own areas after blanking those vertices",
            "if_status_were_ignored": "this script's own areas with every finite value "
            "counted; not served, kept to state the size of the effect",
        },
        "host": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "cpus": os.cpu_count(),
            "platform": sys.platform,
        },
    }
    inventory, raw_surfaces = stage_raw(export)
    results["inventory"] = inventory
    numpy_out = stage_numpy(raw_surfaces) if "numpy" in stages else [{} for _ in raw_surfaces]
    memory_fields = rest_fields = None
    if "memory" in stages:
        results["reader_in_memory"], memory_fields = stage_memory(args.export)
    ctx = openep = None
    if "db" in stages and args.database_url:
        import sqlalchemy

        results["host"]["sqlalchemy"] = sqlalchemy.__version__
        results["database"], ctx = stage_db(
            str(export.path), args.database_url, workdir, args.admin_password, args.repeats
        )
    if "rest" in stages and ctx is not None:
        results["client_path"], rest_fields = stage_rest(
            ctx, workdir, args.admin_password, args.calls
        )
    if "openep" in stages and rest_fields:
        openep = stage_openep(ctx, workdir, sorted({f["map_id"] for f in rest_fields}))
    results["surfaces"] = assemble(raw_surfaces, numpy_out, memory_fields, rest_fields, openep)
    worst = {
        "rest_vs_memory": None,
        "memory_vs_numpy": None,
        "rest_vs_numpy": None,
        "values_compared": 0,
    }
    for s in results["surfaces"]:
        a = s.get("area_agreement_max_abs_diff_cm2")
        if a:
            worst["values_compared"] += a["values_compared"]
            for k in ("rest_vs_memory", "memory_vs_numpy", "rest_vs_numpy"):
                if a[k] is not None:
                    worst[k] = a[k] if worst[k] is None else max(worst[k], a[k])
    results["area_agreement_all_surfaces_max_abs_diff_cm2"] = worst
    file_route = [
        s["openep"]["rest_unmasked_vs_areas_from_the_file"]
        for s in results["surfaces"]
        if isinstance(s.get("openep"), dict)
        and "rest_unmasked_vs_areas_from_the_file" in s["openep"]
    ]
    if file_route:
        results["rest_vs_openep_file_all_surfaces"] = {
            "values_compared": sum(f["values_compared"] for f in file_route),
            "max_abs_diff_cm2": max(f["max_abs_diff_cm2"] for f in file_route),
        }
    listed = [s["client"] for s in results["surfaces"] if "client" in s]
    if listed:
        results["scalar_listing_all_arrays"] = {
            "arrays": len(listed),
            "n_valid_equals_valid_and_finite": sum(
                1 for c in listed if c["n_valid_as_listed_equals_valid_and_finite"]
            ),
            "n_status_invalid_equals_invalid_vertices": sum(
                1 for c in listed if c["n_status_invalid_as_listed_equals_invalid_vertices"]
            ),
            "min_max_equal_valid_range": sum(
                1 for c in listed if c["min_max_as_listed_equal_valid_range"]
            ),
        }
    if "signals" in stages and ctx is not None:
        results["signals_opt_in"] = stage_signals(ctx, str(export.path), workdir, inventory)
    if "scan" in stages:
        results["identifier_scan"] = stage_scan(results, export)
    Path(args.out).write_text(json.dumps(results, indent=1, allow_nan=False) + "\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
