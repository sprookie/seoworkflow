import os
import sys
import shutil
from contextlib import asynccontextmanager
from typing import List, Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_core.tools import BaseTool

@asynccontextmanager
async def get_mcp_tools() -> List[BaseTool]:
    """
    Context manager that establishes a connection to the Notion MCP server
    and yields a list of LangChain-compatible tools.
    """
    token = os.getenv("NOTION_TOKEN")
    if not token:
        print("Warning: NOTION_TOKEN not found in environment.")
        yield []
        return

    # Resolve npx command (Windows compatibility)
    npx_cmd = shutil.which("npx") or "npx"
    if sys.platform == "win32" and not npx_cmd.lower().endswith((".cmd", ".exe")):
        # Try to find npx.cmd explicitly if 'npx' was returned but not executable directly
        explicit_cmd = shutil.which("npx.cmd")
        if explicit_cmd:
            npx_cmd = explicit_cmd
        else:
            # Fallback assumption
            npx_cmd = "npx.cmd"

    server_params = StdioServerParameters(
        command=npx_cmd,
        args=["-y", "@notionhq/notion-mcp-server"],
        env={
            "NOTION_TOKEN": token,
            **os.environ
        }
    )

    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await load_mcp_tools(session)
                yield tools
    except Exception as e:
        print(f"Error connecting to MCP server: {e}")
        yield []

