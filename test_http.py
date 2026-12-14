"""Real loopback Streamable HTTP handshake; always stops its child server."""
import asyncio
import subprocess
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
import server


async def main():
    child = subprocess.Popen([sys.executable, str(server.BASE / "server.py"),
                              "--transport", "streamable-http"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(60):
                if child.poll() is not None:
                    raise RuntimeError("HTTP server exited; port 8766 may already be in use")
                try:
                    await client.get("http://127.0.0.1:8766/mcp", timeout=0.5)
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.1)
            else:
                raise RuntimeError("HTTP server failed to become ready")
        async with streamablehttp_client("http://127.0.0.1:8766/mcp") as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert "build_layered_rig" in {tool.name for tool in tools.tools}
                result = await session.call_tool("spine_status", {})
                assert not result.isError, result
                print(f"HTTP MCP initialize, {len(tools.tools)} tools and status call passed")
    finally:
        child.terminate()
        child.wait(timeout=10)


if __name__ == "__main__":
    asyncio.run(main())
