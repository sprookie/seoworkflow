import sys
import os
import asyncio
from contextlib import contextmanager
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain.agents import create_agent
os.environ["DEEPSEEK_API_KEY"] = "sk-615da80ffcdb4f87994ee56fd4d15cd3"
client = MultiServerMCPClient(  
{  
    "notionApi": {
      "transport": "stdio",
      "command": "npx",
      "args": ["-y", "@notionhq/notion-mcp-server"],
      "env": {
        "NOTION_TOKEN": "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"
      },
    }
}
)
tools = client.get_tools()
print(tools)
agent = create_agent(
    "deepseek-chat",
    tools
)

    

notion_response = asyncio.run(agent.ainvoke(
    {"messages": [{"role": "user", "content": "请在我的 Notion 里创建一个名为'MCP测试'的页面，内容写'Hello from Python!'"}]})
    )
    
print(notion_response)