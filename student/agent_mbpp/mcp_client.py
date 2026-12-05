import asyncio
import shlex
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def _session(server: str):
    if server.startswith(("http://", "https://")):
        transport = streamable_http_client(server)
    else:
        command, *args = shlex.split(server)
        transport = stdio_client(
            StdioServerParameters(command=command, args=args)
        )
    async with transport as (read, write, *_):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def _call(server: str, name: str, arguments: dict) -> str:
    async with _session(server) as session:
        if name == "read_resource":
            result = await session.read_resource(arguments["uri"])
            return "".join(c.text for c in result.contents)
        if name == "get_prompt":
            result = await session.get_prompt(
                arguments["name"], arguments.get("arguments")
            )
            return "\n".join(m.content.text for m in result.messages)
        result = await session.call_tool(name, arguments)
        return "".join(c.text for c in result.content)


def call(server: str, name: str, arguments: dict) -> str:
    return asyncio.run(_call(server, name, arguments))


async def _list(server: str):
    async with _session(server) as session:
        return (
            (await session.list_tools()).tools,
            (await session.list_resources()).resources,
            (await session.list_prompts()).prompts,
        )


def list_all(server: str):
    return asyncio.run(_list(server))


def build_manual(tools, resources, prompts) -> str:
    lines = ["Tools:"]
    for tool in tools:
        params = ", ".join(
            f"{name}: {schema['type']}"
            for name, schema in tool.inputSchema["properties"].items()
        )
        lines.append(f"- {tool.name}({params}): {tool.description}")
    if resources:
        lines.append("Resources, read with read_resource(uri):")
        lines.extend(f"- {r.uri}: {r.description}" for r in resources)
    if prompts:
        lines.append("Prompts, get with get_prompt(name, arguments):")
        lines.extend(
            f"- {p.name}({', '.join(a.name for a in p.arguments or [])}): "
            f"{p.description}"
            for p in prompts
        )
    return "\n".join(lines)
