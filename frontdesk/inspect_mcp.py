"""Print the clinic tools exactly as an MCP client sees them.

    python -m frontdesk.inspect_mcp

Nothing in the agent layer is involved: this connects to the same stdio server
the agents connect to, lists the tool definitions and calls one.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import store
from .agents import REPO_ROOT


async def _inspect(db_path: str) -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "frontdesk.server", "--db", os.path.abspath(db_path)],
        env=env,
        cwd=REPO_ROOT,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            print(f"{len(listed.tools)} tools exposed over MCP:\n")
            for tool in listed.tools:
                print(f"  {tool.name}")
                print(f"    {tool.description.splitlines()[0]}")
                raw = tool.input_schema
                schema_dict = raw.model_dump() if hasattr(raw, "model_dump") else dict(raw)
                schema = json.dumps(schema_dict.get("properties", {}), ensure_ascii=False)
                print(f"    input: {schema}\n")
            result = await session.call_tool("check_availability", {"department": "Cardiology"})
            print("call_tool('check_availability', {'department': 'Cardiology'}):")
            print("  " + result.content[0].text)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="List the clinic MCP tools.")
    parser.add_argument("--db", default="clinic.db")
    args = parser.parse_args(argv)
    store.init_db(args.db)
    asyncio.run(_inspect(args.db))


if __name__ == "__main__":
    main()
