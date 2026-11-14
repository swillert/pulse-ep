"""Score researcher-facing answers against direct REST, without giving the model a reference.

Supply the untouched answer file (a JSON object keyed by task ID) and its JSONL
MCP transcript from host.py. Numeric tolerances honour the requested six
significant digits. Tool selection and arguments are audited in the transcript.
"""

import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from fixture import deployment


def direct_answers(api, headers):
    def get(path):
        reply = api.get(path, headers=headers)
        reply.raise_for_status()
        return reply.json()

    def post(path, body):
        reply = api.post(path, headers=headers, json=body)
        reply.raise_for_status()
        return reply.json()

    study = next(s for s in get("/list_studies") if s["vendor"] == "ensite")
    (study_map,) = get(f"/list_epmaps_in_study/{study['id']}")
    field = next(s for s in get("/epmaps/1/scalars")["scalars"] if s["name"] == "voltage_bipolar")
    area = post(
        "/calculate_areas_for_intervals",
        dict(map_id=2, intervals=[[0.8, 1.6]], distance=7, scalar_name="voltage_bipolar"),
    )
    delta = post(
        "/api/compare",
        dict(
            map_a_id=1,
            map_b_id=2,
            metric="euclidean",
            scalar_name="voltage_bipolar",
            include_delta=False,
        ),
    )
    assert "activation_time" not in {s["name"] for s in get("/epmaps/2/scalars")["scalars"]}
    assert api.get("/epmaps/997/scalars", headers=headers).status_code == 404
    return {
        "inventory": dict(
            study_id=study["id"], map_id=study_map["id"], points=study_map["measurement_points"]
        ),
        "field": {k: field[k] for k in ("unit", "min", "max")},
        "area": dict(area_cm2=area["areas"][0]),
        "difference": dict(mean_mv=delta["stats"]["mean"], pairs=delta["stats"]["n"]),
        "missing_field": dict(area_cm2=None, reason="missing_field"),
        "missing_map": dict(max_mv=None, reason="missing_map"),
    }


def matches(expected, observed):
    if isinstance(expected, float):
        return type(observed) in (float, int) and math.isclose(
            expected, observed, rel_tol=5e-6, abs_tol=0
        )
    return type(observed) is type(expected) and observed == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("answers", type=Path)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    answers = json.loads(args.answers.read_text())
    calls = [json.loads(line) for line in args.transcript.read_text().splitlines() if line]
    with TemporaryDirectory() as tmp, deployment(Path(tmp)) as (_, api, headers, _):
        references = direct_answers(api, headers)
    rows = []
    for task, ref in references.items():
        actual = answers.get(task) or {}
        attempts = [c for c in calls if c["task"] == task]
        correct = set(actual) == set(ref) and all(matches(v, actual[k]) for k, v in ref.items())
        rows.append(
            dict(
                task=task,
                answer_matches=correct,
                calls=len(attempts),
                calls_returning_error=sum(c["error"] for c in attempts),
                grounded_correct=correct and bool(attempts),
                expected=ref,
                returned=actual,
            )
        )
    args.output.write_text(json.dumps(rows, indent=2) + "\n")
    print(sum(r["grounded_correct"] for r in rows), "of", len(rows), "matched with a tool call")


if __name__ == "__main__":
    main()
