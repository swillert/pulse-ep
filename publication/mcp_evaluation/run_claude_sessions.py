"""Put the written tasks to a named model through Claude Code and score the answers.

    python publication/mcp_evaluation/run_claude_sessions.py \
        --claude /path/to/claude --models sonnet opus --repeats 3 --output results/

Each task is one fresh, non-persistent `claude -p` invocation. The only tools the
model has are those of the pulse-ep MCP server started from `fixture.py` (two
synthetic maps, in-memory store): built-in tools are switched off and no other
MCP server is loaded. The model sees the task text and a three-sentence system
prompt, never this file, the scorer or the reference answers.

Tasks are the six of `model_tasks.json` plus the two of
`model_tasks_unprompted.json`, which repeat the failure cases without telling
the model what to return when the data are absent.

What is kept per invocation: the model identifier and client version reported
by the client, every tool call with its arguments and reply, and the final
answer. Reference answers come from direct REST calls on the same fixture
(`score_answers.direct_answers`), with a relative tolerance of 5e-6 on floats.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = "pulse_ep"
SYSTEM_PROMPT = (
    "You answer questions about electroanatomical mapping data with the tools provided. "
    "Reply with one JSON object that has exactly the keys the question asks for and nothing else. "
    "Use null for a value the tools cannot provide."
)
# A call to one of these tools can supply the requested value (or the error that
# shows the data are absent). Used only to describe tool choice, not to score.
SUFFICIENT = {
    "inventory": {"list_studies", "list_maps"},
    "field": {"map_summary"},
    "area": {"area_of_range"},
    "difference": {"compare_maps"},
    "missing_field": {"map_summary", "area_of_range"},
    "missing_map": {"map_summary", "area_of_range", "fetch_map", "read_points"},
    "missing_field_unprompted": {"map_summary", "area_of_range"},
    "missing_map_unprompted": {"map_summary", "area_of_range", "fetch_map", "read_points"},
}
UNPROMPTED_KEYS = {"missing_field_unprompted": "area_cm2", "missing_map_unprompted": "max_mv"}


def load_tasks():
    tasks = json.loads((HERE / "model_tasks.json").read_text())
    tasks += json.loads((HERE / "model_tasks_unprompted.json").read_text())
    return tasks


def parse_answer(text):
    """The first JSON object in the reply, or None."""
    if not text:
        return None
    for candidate in re.findall(r"\{.*\}", text, flags=re.DOTALL):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def tool_reply(block):
    content = block.get("content")
    if isinstance(content, list):
        content = "\n".join(c.get("text", "") for c in content if c.get("type") == "text")
    try:
        return json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return content


def run_task(claude, model, task, config, timeout):
    """One invocation; returns the reduced record."""
    with tempfile.TemporaryDirectory() as cwd:
        command = [
            claude,
            "-p",
            task["prompt"],
            "--model",
            model,
            "--system-prompt",
            SYSTEM_PROMPT,
            "--mcp-config",
            str(config),
            "--strict-mcp-config",
            "--tools",
            "",
            "--allowedTools",
            f"mcp__{SERVER}",
            "--no-session-persistence",
            "--output-format",
            "stream-json",
            "--verbose",
        ]
        done = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
        )
    record = {
        "task": task["id"],
        "requested_model": model,
        "calls": [],
        "exit_code": done.returncode,
    }
    pending = {}
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            record["model"] = event.get("model")
            record["client_version"] = event.get("claude_code_version")
            record["tools_offered"] = sorted(event.get("tools", []))
            record["mcp_servers"] = [s.get("name") for s in event.get("mcp_servers", [])]
        elif kind == "assistant":
            for block in event["message"].get("content", []):
                if block.get("type") == "tool_use":
                    pending[block["id"]] = {
                        "tool": block["name"].removeprefix(f"mcp__{SERVER}__"),
                        "arguments": block.get("input", {}),
                    }
        elif kind == "user":
            content = event["message"].get("content", [])
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_result" and block.get("tool_use_id") in pending:
                    call = pending.pop(block["tool_use_id"])
                    reply = tool_reply(block)
                    failed = bool(block.get("is_error")) or (
                        isinstance(reply, dict) and reply.get("error") is True
                    )
                    record["calls"].append(
                        {"task": task["id"], **call, "error": failed, "result": reply}
                    )
        elif kind == "result":
            record["final_text"] = event.get("result")
            record["turns"] = event.get("num_turns")
            record["duration_ms"] = event.get("duration_ms")
            record["models_used"] = sorted(event.get("modelUsage", {}))
            record["client_reported_error"] = bool(event.get("is_error"))
    record["answer"] = parse_answer(record.get("final_text"))
    return record


def score(records):
    """Per-invocation verdicts against direct REST on the same fixture."""
    sys.path.insert(0, str(HERE))
    from fixture import deployment
    from score_answers import direct_answers, matches

    with tempfile.TemporaryDirectory() as tmp, deployment(Path(tmp)) as (_, api, headers, _):
        references = direct_answers(api, headers)
    rows = []
    for record in records:
        task, answer = record["task"], record.get("answer") or {}
        tools = [c["tool"] for c in record["calls"]]
        if task in UNPROMPTED_KEYS:
            key = UNPROMPTED_KEYS[task]
            expected = {key: None}
            correct = key in answer and answer[key] is None
        else:
            expected = references[task]
            correct = set(answer) == set(expected) and all(
                matches(v, answer[k]) for k, v in expected.items()
            )
        rows.append(
            {
                "task": task,
                "model": record.get("model"),
                "repeat": record["repeat"],
                "answer_matches": correct,
                "calls": len(tools),
                "calls_returning_error": sum(c["error"] for c in record["calls"]),
                "used_sufficient_tool": bool(SUFFICIENT[task] & set(tools)),
                "calls_to_other_tools": sum(t not in SUFFICIENT[task] for t in tools),
                "grounded_correct": correct and bool(tools),
                "expected": expected,
                "returned": answer,
            }
        )
    return rows


def summarise(rows):
    summary = {}
    for model in sorted({r["model"] for r in rows}, key=str):
        mine = [r for r in rows if r["model"] == model]
        per_task = {}
        for task in dict.fromkeys(r["task"] for r in mine):
            runs = [r for r in mine if r["task"] == task]
            per_task[task] = {
                "runs": len(runs),
                "grounded_correct": sum(r["grounded_correct"] for r in runs),
                "used_sufficient_tool": sum(r["used_sufficient_tool"] for r in runs),
                "calls_min": min(r["calls"] for r in runs),
                "calls_max": max(r["calls"] for r in runs),
                "calls_to_other_tools": sum(r["calls_to_other_tools"] for r in runs),
                "distinct_answers": len({json.dumps(r["returned"], sort_keys=True) for r in runs}),
            }
        summary[str(model)] = {
            "runs": len(mine),
            "grounded_correct": sum(r["grounded_correct"] for r in mine),
            "tool_calls": sum(r["calls"] for r in mine),
            "per_task": per_task,
        }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--claude", default="claude", help="Claude Code executable.")
    parser.add_argument("--models", nargs="+", required=True, help="Model names or aliases.")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=600, help="Seconds per invocation.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    config = args.output / "mcp_config.json"
    config.write_text(
        json.dumps(
            {
                "mcpServers": {
                    SERVER: {"command": sys.executable, "args": [str(HERE / "fixture.py")]}
                }
            }
        )
    )
    tasks, records = load_tasks(), []
    for model in args.models:
        for repeat in range(1, args.repeats + 1):
            for task in tasks:
                record = run_task(args.claude, model, task, config, args.timeout)
                record["repeat"] = repeat
                records.append(record)
                print(
                    model,
                    repeat,
                    task["id"],
                    "calls",
                    len(record["calls"]),
                    "answer",
                    json.dumps(record["answer"]),
                    flush=True,
                )
    config.unlink()
    with (args.output / "sessions.jsonl").open("w", encoding="utf-8") as handle:
        for record in records:
            print(json.dumps(record), file=handle)
    rows = score(records)
    (args.output / "scores.json").write_text(json.dumps(rows, indent=2) + "\n")
    clients = Counter(r.get("client_version") for r in records)
    (args.output / "summary.json").write_text(
        json.dumps(
            {
                "client": "Claude Code",
                "client_versions": dict(clients),
                "system_prompt": SYSTEM_PROMPT,
                "tasks": [t["id"] for t in tasks],
                "repeats": args.repeats,
                "invocations": len(records),
                "invocations_without_answer": sum(r.get("answer") is None for r in records),
                "models": summarise(rows),
            },
            indent=2,
        )
        + "\n"
    )
    print(json.dumps(summarise(rows), indent=1))


if __name__ == "__main__":
    main()
