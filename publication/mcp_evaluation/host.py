"""Expose a synthetic stdio MCP session to a human or model using a line-based CLI.

    python host.py list
    python host.py call map_summary '{"map_id": 1}'

With --record, raw tool choices and responses are appended to a JSONL transcript.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def session(download_dir=None):
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("fixture.py"))],
        env={
            **{
                key: os.environ[key]
                for key in ("PYTHONPATH", "PATH", "MPLCONFIGDIR")
                if key in os.environ
            },
            **({"PULSE_TEST_DOWNLOAD_DIR": str(download_dir.resolve())} if download_dir else {}),
        },
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as connection:
        await connection.initialize()
        yield connection


async def call(connection, name, arguments):
    response = await connection.call_tool(name, arguments)
    if response.isError:
        return {
            "error": True,
            "message": "\n".join(c.text for c in response.content if c.type == "text"),
        }
    data = response.structuredContent
    if data is None:
        data = json.loads(next(c.text for c in response.content if c.type == "text"))
    return {"error": False, "result": data}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    parser.add_argument(
        "--download-dir",
        type=Path,
        default=Path("synthetic-downloads"),
        help="Location for synthetic data retrieved by bulk download tools.",
    )
    parser.add_argument("--task")
    parser.add_argument("action", choices=["list", "call"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("arguments", nargs="?", default="{}")
    args = parser.parse_args()
    async with session(args.download_dir) as connection:
        if args.action == "list":
            tools = (await connection.list_tools()).tools
            print(
                json.dumps(
                    [
                        {"name": t.name, "help": t.description, "parameters": t.inputSchema}
                        for t in tools
                    ]
                )
            )
            return
        arguments = json.loads(args.arguments)
        reply = await call(connection, args.name, arguments)
        if args.record is not None:
            with args.record.open("a", encoding="utf-8") as handle:
                print(
                    json.dumps(
                        {"task": args.task, "tool": args.name, "arguments": arguments, **reply}
                    ),
                    file=handle,
                )
        print(json.dumps(reply))


if __name__ == "__main__":
    asyncio.run(main())
