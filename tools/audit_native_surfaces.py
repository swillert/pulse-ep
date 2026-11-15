"""Compare imported geometry and per-vertex values to native export records.

Directory arguments are searched for loose files. ZIP or 7-Zip containers must
be passed explicitly. Outputs contain aggregate counts and errors only.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import numpy as np

from pulse_ep.core.epmap import EPMap
from pulse_ep.core.importers.carto import populate_carto_mesh
from pulse_ep.core.importers.ensite import dif_to_epmap, parse_dif, parse_map_descriptor

DIF_FILE = re.compile(r"(?:contact_mapping_model.*|model_groups|dif\d+)\.xml", re.I)


def eligible(name, vendor):
    base = Path(name).name
    if base.startswith("._"):
        return False
    if vendor == "carto":
        return base.casefold().endswith(".mesh")
    return bool(DIF_FILE.fullmatch(base))


def sources(inputs, vendor):
    """Yield one eligible member at a time, without retaining clinical material."""
    for path in inputs:
        if path.is_dir():
            for folder, dirs, files in os.walk(path):
                dirs.sort()
                for name in sorted(files):
                    if eligible(name, vendor):
                        yield name, (Path(folder) / name).read_bytes()
        elif eligible(path.name, vendor):
            yield path.name, path.read_bytes()
        elif zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for item in z.infolist():
                    if eligible(item.filename, vendor):
                        yield Path(item.filename).name, z.read(item)
        else:
            import py7zr

            with py7zr.SevenZipFile(path, "r") as z, tempfile.TemporaryDirectory() as folder:
                members = [n for n in z.getnames() if eligible(n, vendor)]
                z.extract(path=folder, targets=members)
                yield from sources([Path(folder)], vendor)


def carto_records(data):
    """Read indexed text records using the vendor's row IDs as keys."""
    sections = {}
    labels = {}
    section = ""
    count = None
    for line in data.decode("latin1").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]").lower()
        elif section == "generalattributes" and line.split("=")[0].strip() == "NumVertexColors":
            count = int(line.split("=")[1])
        elif section in {"verticessection", "trianglessection", "verticescolorssection"}:
            if line.startswith(";"):
                labels[section] = line[1:].strip().split()
            elif "=" in line:
                key, tokens = line.split("=", 1)
                sections.setdefault(section, {})[int(key)] = tokens.split()
    active = [
        [int(t) for t in row[:3]]
        for row in sections["trianglessection"].values()
        if int(row[6]) >= 0
    ]
    ids = sorted({i for face in active for i in face})
    rank = {value: index for index, value in enumerate(ids)}
    faces = np.asarray([[rank[i] for i in face] for face in active], dtype=int).reshape(-1, 3)
    xyz = np.array([[float(t) for t in sections["verticessection"][i][:3]] for i in ids])
    voltages = {}
    for i, label in enumerate(labels.get("verticescolorssection", [])):
        if label.casefold() in {"bipolar", "unipolar"}:
            values = np.array([float(sections["verticescolorssection"][j][i]) for j in ids])
            values[np.abs(values) >= 10000] = np.nan
            voltages["voltage_" + label.casefold()] = values
    return xyz, faces, voltages, count


def record_geometry(ep, xyz, faces, counts):
    if not np.array_equal(ep.vertices, xyz):
        raise ValueError("vertex coordinates differ")
    if not np.array_equal(ep.triangles, faces):
        raise ValueError("triangle connectivity differs")
    if not np.all(np.isfinite(xyz)) or np.any(faces < 0) or np.any(faces >= len(xyz)):
        raise ValueError("non-finite vertex or invalid reference")
    counts["surfaces"] += 1
    counts["vertices"] += len(xyz)
    counts["triangles"] += len(faces)


def audit_carto(data, counts):
    xyz, faces, fields, declared = carto_records(data)
    ep = EPMap("research-map", "research-export")
    with tempfile.TemporaryDirectory() as temporary:
        mesh = Path(temporary) / "surface.mesh"
        mesh.write_bytes(data)
        populate_carto_mesh(ep, str(mesh))
    record_geometry(ep, xyz, faces, counts)
    if declared == 0:
        counts["files_declaring_zero_colors"] += 1
    for name, expected in fields.items():
        native = ep.get_field(name)
        if np.isnan(expected).all():
            if native is not None:
                raise ValueError("all-missing voltage column advertised")
            counts["all_missing_voltage_columns"] += 1
        else:
            if native is None or not np.array_equal(native.values, expected, equal_nan=True):
                raise ValueError("voltage field differs")
            counts["voltage_columns"] += 1
            counts["finite_voltage_values"] += int(np.isfinite(expected).sum())


def audit_ensite(name, data, counts):
    # Count volume elements independently, including empty (non-surface) elements.
    dom = ElementTree.fromstring(data)
    raw = list(dom.iter("Volume"))
    reference = [
        v for v in raw if v.findtext("Vertices", "").strip() and v.findtext("Polygons", "").strip()
    ]
    decoded = parse_dif(data)
    if len(decoded) != len(reference):
        raise ValueError("surface count differs")
    counts["empty_geometry_elements"] += len(raw) - len(reference)
    counts["files_with_zero_surfaces"] += int(not reference)
    counts["electrical_model_files"] += int(name.casefold().startswith("contact_mapping_model"))
    for volume, native in zip(reference, decoded, strict=True):
        ep = dif_to_epmap(native, parse_map_descriptor(name), "research-export", "ensite")
        xyz = np.array([float(t) for t in volume.findtext("Vertices").split()]).reshape(-1, 3)
        # Native DIF writes integer indices; the public fixture writes them as 3.0000.
        polygons = np.array([float(t) for t in volume.findtext("Polygons").split()])
        if not np.array_equal(polygons, np.round(polygons)):
            raise ValueError("non-integral polygon index")
        faces = polygons.astype(np.int64).reshape(-1, 3) - 1
        record_geometry(ep, xyz, faces, counts)
        raw_values = volume.findtext("Map_data", "").split()
        raw_status = volume.findtext("Map_status", "").split()
        if raw_values:
            expected = np.array([float(x) for x in raw_values])
            (field,) = ep.scalar_fields.values()
            if len(expected) != len(xyz) or not np.array_equal(
                field.values, expected, equal_nan=True
            ):
                raise ValueError("DIF field differs")
            counts["map_data_arrays"] += 1
            counts["map_data_entries"] += len(expected)
            if raw_status:
                # 0 = good, 1 = scar (a measured low-voltage vertex), 2 = unsampled
                valid = np.array([int(x) in (0, 1) for x in raw_status])
                if len(valid) != len(xyz) or not np.array_equal(field.status_mask, valid):
                    raise ValueError("DIF status mask differs")
                counts["map_status_arrays"] += 1
                counts["map_status_entries"] += len(valid)
                counts["map_status_entries_valid"] += int(valid.sum())
                # How often each code occurs, so that a report can say whether
                # code 1 was present in the audited files at all.
                for code, n in Counter(int(x) for x in raw_status).items():
                    counts[f"map_status_code_{code}"] += n


def audit(inputs, vendor):
    seen = set()
    counts = Counter()
    errors = Counter()
    for name, data in sources(inputs, vendor):
        counts["candidate_files"] += 1
        digest = hashlib.sha256(data).digest()
        if digest in seen:
            counts["byte_identical_copies"] += 1
            continue
        seen.add(digest)
        # Accumulate only a complete comparison. On failure report the exception
        # class, never a source-derived filename, identifier or free-text field.
        fields = Counter()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                if vendor == "carto":
                    audit_carto(data, fields)
                else:
                    audit_ensite(name, data, fields)
        except Exception as exc:
            errors[type(exc).__name__] += 1
        else:
            counts.update(fields)
            counts["files_passing"] += 1
    counts["unique_files"] = len(seen)
    counts["files_failing"] = sum(errors.values())
    return {"counts": dict(sorted(counts.items())), "exceptions": dict(errors)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vendor", choices=["carto", "ensite"])
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    opts = parser.parse_args()
    result = audit(opts.inputs, opts.vendor)
    opts.output.write_text(json.dumps(result, indent=2) + "\n")
    return int(result["counts"]["files_failing"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
