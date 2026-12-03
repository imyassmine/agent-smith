import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).parents[1] / "mcp_tools_mbpp.py"


@asynccontextmanager
async def _session():
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def _call(name: str, arguments: dict):
    async with _session() as session:
        result = await session.call_tool(name, arguments)
        return "".join(c.text for c in result.content)


def call_tool(name: str, arguments: dict) -> str:
    return asyncio.run(_call(name, arguments))


async def _list():
    async with _session() as session:
        result = await session.list_tools()
        return result.tools


def list_tools():
    return asyncio.run(_list())


def build_manual(tools) -> str:
    lines = ["Tools:"]
    for tool in tools:
        params = ", ".join(
            f"{name}: {schema['type']}"
            for name, schema in tool.inputSchema["properties"].items()
        )
        lines.append(f"- {tool.name}({params}): {tool.description}")
    return "\n".join(lines)


if __name__ == "__main__":
    tools = list_tools()
    manual = build_manual(tools)
    print(manual)
