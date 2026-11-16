"""Bipolar voltage within an approximate 10 mm surface neighbourhood of one vertex.

The example of the article's section on surface-based analysis. A client
retrieves the raw mesh and the bipolar voltage of one stored map over REST,
keeps the largest connected component, chooses an origin from geometry alone
and computes approximate geodesic distances with the heat method
(``potpourri3d``). It writes counts and voltage quantiles; no geometry and no
names.

    export PULSE_EP_BASE_URL=http://127.0.0.1:5000 PULSE_EP_USERNAME=... PULSE_EP_PASSWORD=...
    python surface_roi.py --map-id 12 --out surface_roi.json
"""

import argparse
import importlib.metadata
import json
import os
from pathlib import Path

import numpy as np
import requests
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

RADIUS_MM = 10.0


def prepare_surface(vertices, faces, values):
    """Largest connected component and an origin chosen without the scalar field.

    The origin is the vertex nearest the bounding-box centre in XY among the
    vertices in the lowest quartile of Z. It is a reproducible demonstration
    point, not an anatomical landmark.
    """
    edges = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    graph = coo_matrix(
        (np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(len(vertices), len(vertices))
    ).tocsr()
    count, labels = connected_components(graph, directed=False)
    largest = np.argmax(np.bincount(labels))
    selected = np.flatnonzero(labels == largest)
    remap = np.full(len(vertices), -1)
    remap[selected] = np.arange(len(selected))
    faces = remap[faces[np.all(labels[faces] == largest, axis=1)]]
    vertices, values = vertices[selected], values[selected]
    centre = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
    low = np.flatnonzero(vertices[:, 2] <= np.quantile(vertices[:, 2], 0.25))
    origin = low[np.argmin(np.sum((vertices[low, :2] - centre[:2]) ** 2, axis=1))]
    return int(count), vertices, faces, values, int(origin)


def fetch(base, map_id):
    login = requests.post(
        base + "/login_user",
        json={
            "username": os.environ["PULSE_EP_USERNAME"],
            "password": os.environ["PULSE_EP_PASSWORD"],
        },
        timeout=30,
    )
    login.raise_for_status()
    response = requests.get(
        base + "/get_mesh_data",
        params={"map_id": map_id, "representation": "raw", "scalar_name": "voltage_bipolar"},
        headers={"Authorization": "Bearer " + login.json()["access_token"]},
        timeout=120,
    )
    response.raise_for_status()
    mesh = response.json()["mesh_data"]
    field = mesh["scalar_fields"]["voltage_bipolar"]
    return (
        np.asarray(mesh["vertices"], dtype=float),
        np.asarray(mesh["faces"], dtype=int),
        np.asarray(field["values"], dtype=float),  # JSON null becomes NaN
        field.get("unit"),
    )


def main():
    import potpourri3d

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--map-id", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    vertices, faces, voltage, unit = fetch(os.environ["PULSE_EP_BASE_URL"].rstrip("/"), args.map_id)
    total = len(vertices)
    components, vertices, faces, voltage, origin = prepare_surface(vertices, faces, voltage)
    distance = potpourri3d.MeshHeatMethodDistanceSolver(vertices, faces).compute_distance(origin)
    inside = (distance <= RADIUS_MM) & np.isfinite(voltage)
    q25, median, q75 = np.quantile(voltage[inside], [0.25, 0.5, 0.75])
    result = {
        "what": "bipolar voltage at the vertices within an approximate 10 mm surface distance of a geometrically chosen origin",
        "distance": "heat method (potpourri3d " + importlib.metadata.version("potpourri3d") + ")",
        "origin_selection": "lowest-Z quartile, then nearest bounding-box centre in XY; independent of voltage",
        "map_vertices": total,
        "components": components,
        "component_vertices": len(vertices),
        "radius_mm": RADIUS_MM,
        "roi_vertices": int((distance <= RADIUS_MM).sum()),
        "roi_vertices_with_voltage": int(inside.sum()),
        "unit": unit,
        "median_voltage": float(median),
        "q25_voltage": float(q25),
        "q75_voltage": float(q75),
    }
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
