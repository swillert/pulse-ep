# Reproducing the MCP checks

Install the package in a source checkout with `python -m pip install -e '.[server,mcp]'`. Use the bundled synthetic exports. Run the deterministic experiment with `python publication/mcp_evaluation/evaluate.py --repeats 3 --output protocol_results.json`; check the regression with `python -m pytest publication/mcp_evaluation/test_protocol.py`.

The fixture uses the production MCP stdio server and Flask WSGI routes, a read-only test JWT and an isolated in-memory SQLite fixture with JSON-backed array columns. No production configuration or database is needed. It compares numerical outputs against both direct REST and independent NumPy calculations. It does not benchmark network or PostgreSQL performance.

For a model run, present the six prompts in `model_tasks.json` without showing the operator the evaluator, reference answers or source. Discover the tool catalog with `python publication/mcp_evaluation/host.py list`. Use `python publication/mcp_evaluation/host.py --task field --record calls.jsonl call map_summary '{"map_id":1}'` as the invocation form. Each call opens its own session with the same two synthetic maps. Optional bulk files are stored in the directory selected by `--download-dir`.

Write the six final results as a JSON object keyed by the task IDs. `python publication/mcp_evaluation/score_answers.py answers.json calls.jsonl --output score.json` checks exact units, counts and classifications, and a relative tolerance of 5e-6 for floating-point values (zero absolute tolerance). A recorded MCP call is required for each answer. Inspect the trace to confirm that the called tools support the reported values. An expected missing-data error can support a correct answer.

## Sessions with a named model

`run_claude_sessions.py` puts each task to a model through Claude Code in a fresh,
non-persistent invocation. Built-in tools are switched off and the only MCP server is
the fixture, so the model has the 11 pulse-ep tools and nothing else. It sees the
task text and a three-sentence system prompt. `model_tasks_unprompted.json` repeats the
two failure cases without saying what to return when the data are absent; such an
answer counts as correct when the requested value is null.

```sh
python publication/mcp_evaluation/run_claude_sessions.py --claude /path/to/claude \
    --models sonnet opus --repeats 3 --output results/claude_sessions
```

The archived run (`results/claude_sessions/`) used Claude Code 2.1.311 and pulse-ep
0.7.0 at commit `c7f2aae`: 8 tasks, 3 repeats, 48 invocations, none without an
answer.

| Model reported by the client | Answers matching direct REST, with a tool call | Tool calls |
| --- | --- | --- |
| `claude-opus-5-5` | 24 of 24 | 57 |
| `claude-sonnet-5-5` | 24 of 24 | 53 |

`sessions.jsonl` holds every tool call with its arguments and reply and the final
answer; `scores.json` the per-invocation verdicts; `summary.json` the counts per task,
including how many calls went to tools outside the set that can supply the answer.
In 4 of the 110 calls a model asked for a tool that was not offered (`Bash`); the client
refused these. 23 further calls returned an error from pulse-ep, all in the four
tasks about an absent field or map.

The sessions do not measure a hosted assistant's behaviour in general. They cover two
models, eight written tasks on two synthetic maps and three repeats; the client and
the model service do not expose a seed, so a repeat is a new sample, not a replay.
