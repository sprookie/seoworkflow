import asyncio
import os
from dotenv import load_dotenv
from seoworkflow.adapters.llm_client import get_client

# Load env manually to ensure we get the latest changes
load_dotenv(override=True)

# Disable Notion MCP for this test to avoid npx/tool loading issues
if "NOTION_TOKEN" in os.environ:
    del os.environ["NOTION_TOKEN"]

async def test_openai():
    print("Testing OpenAI Provider...")
    print(f"API Key: {os.getenv('OPENAI_API_KEY')[:10]}...")
    print(f"Base URL: {os.getenv('OPENAI_BASE_URL')}")
    print(f"Model: {os.getenv('OPENAI_MODEL')}")

    try:
        client = await get_client()
        
        # Check if openai provider is loaded
        if "openai" not in client.llms:
            print("Error: 'openai' provider not found in client.llms")
            return

        print("\nSending request to OpenAI...")
        response = await client.agent_invoke(
            [{"role": "user", "content": "Hello! Are you GPT-5? Please reply with 'Yes, I am working'."}],
            provider="openai"
        )
        
        print("\nResponse:")
        print(response)
        
        if "output" in response:
             print(f"\nOutput Content: {response['output']}")
        
    except Exception as e:
        print(f"\nError occurred: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_openai())
