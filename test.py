import sys
import os
import asyncio
import shutil
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain.agents import create_agent

def require_env(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"缺少环境变量: {name}")
    return v

def ensure_npx() -> None:
    if not shutil.which("npx"):
        raise RuntimeError("未找到 npx，请安装 Node.js 并将其加入 PATH")

async def main():
    ensure_npx()
    notion_token = require_env("NOTION_TOKEN")
    deepseek_key = require_env("DEEPSEEK_API_KEY")

    client = MultiServerMCPClient(
        {
            "notionApi": {
                "transport": "stdio",
                "command": "npx",
                "args": ["-y", "@notionhq/notion-mcp-server"],
                "env": {"NOTION_TOKEN": notion_token},
            }
        }
    )

    try:
        tools = await client.get_tools()
    except Exception as e:
        raise RuntimeError(f"MCP 工具加载失败: {e}")

    agent = create_agent("deepseek-chat", tools)

    notion_response = await agent.ainvoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "请在我的 Notion 里创建一个名为'MCP测试'的页面，内容写'Hello from Python!'",
                }
            ]
        }
    )

    print("Agent response:", notion_response)

if __name__ == "__main__":
    asyncio.run(main())
