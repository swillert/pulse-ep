"""Format-version strings of the files in a tree of CARTO 3 exports. Counts only.

    python carto_format_versions.py DIRECTORY --output carto_format_versions.json

A CARTO 3 export does not state the version of the system software. Its files
state their own format: the first line of a mesh file, the first token of a
point (``*_car.txt``) file and the first line of a signal
(``*_ECG_Export_*.txt``) file. Mesh files are counted once per distinct content.
"""

import argparse
import collections
import hashlib
import json
import os
import re
from pathlib import Path

MESH = re.compile(r"#?TriangulatedMeshVersion ?[0-9.]+")
CAR = re.compile(r"VERSION_\d+_\d+")
ECG = re.compile(r"ECG_Export_[0-9.]+")


def first_line(path, size=200):
    with open(path, "rb") as stream:
        lines = stream.read(size).decode("latin-1").splitlines()
    return lines[0].strip() if lines else ""


def scan(root):
    mesh, car, ecg = collections.Counter(), collections.Counter(), collections.Counter()
    seen, directories, files_seen = set(), set(), 0
    for directory, _, files in os.walk(root):
        for name in files:
            path = os.path.join(directory, name)
            low = name.lower()
            if low.endswith(".mesh"):
                directories.add(directory)
                files_seen += 1
                digest = hashlib.sha256(Path(path).read_bytes()).digest()
                if digest in seen:
                    continue
                seen.add(digest)
                line = first_line(path)
                mesh[line if MESH.fullmatch(line) else "other"] += 1
            elif low.endswith("_car.txt"):
                match = CAR.match(first_line(path, 64))
                car[match.group(0) if match else "other"] += 1
            elif "_ecg_export_" in low and low.endswith(".txt"):
                line = first_line(path, 64)
                ecg[line if ECG.fullmatch(line) else "other"] += 1
    return {
        "mesh_files": files_seen,
        "distinct_mesh_files": len(seen),
        "directories_with_mesh_files": len(directories),
        "mesh_file_first_line": dict(mesh),
        "point_file_first_token": dict(car),
        "signal_file_first_line": dict(ecg),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    options.output.write_text(json.dumps(scan(options.directory), indent=2) + "\n")
