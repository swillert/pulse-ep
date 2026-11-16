"""Join the R and MATLAB client results with native OpenEP, and time the area route.

Aggregates only: maps are identified by vendor, vertex count and a running id.
"""

import csv
import json
import os
import statistics
import time

import requests

W = os.environ["PULSE_EP_NATIVE_WORK"]
base = os.environ["PULSE_EP_BASE_URL"]
native = json.load(open(f"{W}/out/native_openep.json"))
r_rows = list(csv.DictReader(open(f"{W}/out/r_clinical_areas.csv")))
by_map = {}
for row in r_rows:
    by_map.setdefault(int(float(row["map"])), {})[row["band"]] = row
order = ["0-0.5", "0.5-1.5", ">1.5"]
joined, worst = [], {"r_vs_native_openep": 0.0, "r_vs_matlab_client": 0.0}
for m in native["maps"]:
    r = by_map[int(m["map"])]
    d_native = abs(float(r["0-0.5"]["openep_unmasked"]) - m["openep_low_cm2"])
    d_client = 0.0
    for col, key in [
        ("openep_unmasked", "client_openep_bands_cm2"),
        ("legacy_unmasked", "client_legacy_unmasked_bands_cm2"),
        ("contour_unmasked", "client_contour_unmasked_bands_cm2"),
        ("legacy_5mm", "client_legacy_5mm_bands_cm2"),
    ]:
        for i, band in enumerate(order):
            d_client = max(d_client, abs(float(r[band][col]) - m[key][i]))
    worst["r_vs_native_openep"] = max(worst["r_vs_native_openep"], d_native)
    worst["r_vs_matlab_client"] = max(worst["r_vs_matlab_client"], d_client)
    joined.append(
        {
            "vendor": m["vendor"],
            "vertices": m["vertices"],
            "study": m["study"],
            "native_openep_0_0.5_cm2": m["openep_low_cm2"],
            "r_openep_0_0.5_cm2": float(r["0-0.5"]["openep_unmasked"]),
            "r_minus_native_cm2": d_native,
            "r_vs_matlab_client_max_cm2": d_client,
        }
    )
token = requests.post(
    f"{base}/login_user",
    json={"username": os.environ["PULSE_EP_USERNAME"], "password": os.environ["PULSE_EP_PASSWORD"]},
).json()["access_token"]
head = {"Authorization": f"Bearer {token}"}
bands = [[0, 0.5], [0.5, 1.5], [1.5, 1e9]]
timing = []
for m in native["maps"]:
    if m["vertices"] < 10000:
        continue
    for method, distance in [("triangle_mean", 5), ("openep", None), ("piecewise_linear", None)]:
        body = {
            "map_id": int(m["map"]),
            "intervals": bands,
            "scalar_name": "voltage_bipolar",
            "method": method,
            "distance": distance,
        }
        first = None
        times = []
        for k in range(31):
            t = time.perf_counter()
            reply = requests.post(f"{base}/calculate_areas_for_intervals", json=body, headers=head)
            dt = (time.perf_counter() - t) * 1000
            reply.raise_for_status()
            if k == 0:
                first = dt
            else:
                times.append(dt)
        q = statistics.quantiles(times, n=20)
        timing.append(
            {
                "vendor": m["vendor"],
                "vertices": m["vertices"],
                "study": m["study"],
                "method": method,
                "distance_mm": distance,
                "mask_applied": reply.json().get("mask_applied"),
                "first_ms": round(first, 1),
                "median_ms": round(statistics.median(times), 1),
                "p5_ms": round(q[0], 1),
                "p95_ms": round(q[-1], 1),
                "n": len(times),
            }
        )
json.dump(
    {
        "n_maps": len(joined),
        "max_abs_difference_cm2": worst,
        "maps": joined,
        "area_route_timing": timing,
        "timing_note": "authenticated HTTP over loopback, client in a separate process, pulse-ep-server (Flask, one process), PostgreSQL 16 in Docker on the same host",
    },
    open(f"{W}/out/clients_clinical.json", "w"),
    indent=1,
)
print(len(joined), "maps;", worst)
for t in timing:
    if t["vertices"] in (13545, 65739) and t["method"] == "triangle_mean":
        print(t)
