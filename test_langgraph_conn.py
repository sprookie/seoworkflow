import asyncio
from langgraph_sdk import get_client

async def test_connection():
    try:
        # Assuming LangGraph server is running on localhost:8123
        client = get_client(url="http://localhost:8123")
        # List assistants to verify connection
        assistants = await client.assistants.search()
        print(f"Successfully connected! Found {len(assistants)} assistants.")
        for a in assistants:
            print(f"- {a['assistant_id']} (Graph: {a['graph_id']})")
        return True
    except Exception as e:
        print(f"Connection failed: {str(e)}")
        return False

if __name__ == "__main__":
    asyncio.run(test_connection())
