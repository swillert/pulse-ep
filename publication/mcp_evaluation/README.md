# Reproducing the MCP checks

Install the package in a source checkout with `python -m pip install -e '.[server,mcp]'`. Use the bundled synthetic exports. Run the deterministic experiment with `python publication/mcp_evaluation/evaluate.py --repeats 3 --output protocol_results.json`; check the regression with `python -m pytest publication/mcp_evaluation/test_protocol.py`.

The fixture uses the production MCP stdio server and Flask WSGI routes, a read-only test JWT and an isolated in-memory SQLite fixture with JSON-backed array columns. No production configuration or database is needed. It compares numerical outputs against both direct REST and independent NumPy calculations. It does not benchmark network or PostgreSQL performance.

For a model run, present the six prompts in `model_tasks.json` without showing the operator the evaluator, reference answers or source. Discover the tool catalog with `python publication/mcp_evaluation/host.py list`. Use `python publication/mcp_evaluation/host.py --task field --record calls.jsonl call map_summary '{"map_id":1}'` as the invocation form. Each call opens its own session with the same two synthetic maps. Optional bulk files are stored in the directory selected by `--download-dir`.

Write the six final results as a JSON object keyed by the task IDs. `python publication/mcp_evaluation/score_answers.py answers.json calls.jsonl --output score.json` checks exact units, counts and classifications, and a relative tolerance of 5e-6 for floating-point values (zero absolute tolerance). A recorded MCP call is required for each answer. Inspect the trace to confirm that the called tools support the reported values. An expected missing-data error can support a correct answer.
