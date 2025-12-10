import os
import asyncio
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

try:
    from langchain_openai import ChatOpenAI
except ImportError:
    print("Error: langchain_openai not installed.")
    ChatOpenAI = None

async def main():
    # Load environment variables from .env file
    load_dotenv()

    google_api_key = os.getenv("GOOGLE_API_KEY")
    google_model_name = os.getenv("GOOGLE_MODEL", "gemini-1.5-pro")
    openai_base_url = os.getenv("OPENAI_BASE_URL")
    
    print(f"Testing Google Gemini Configuration...")
    print(f"API Key present: {bool(google_api_key)}")
    print(f"Model: {google_model_name}")
    print(f"Base URL: {openai_base_url}")

    if not google_api_key:
        print("Error: GOOGLE_API_KEY is missing in environment.")
        return

    if not ChatOpenAI:
        print("Error: langchain_google_genai library is missing.")
        return

    print("\nInitializing ChatOpenAI...")
    try:
        # Replicating the configuration requested by the user
        # Note: We are checking if this configuration works.
        llm = ChatOpenAI(
            model=google_model_name,
            openai_api_key=google_api_key,
            # Passing base_url as requested. 
            # Note: If the library doesn't support this argument, it will throw a TypeError.
            base_url=openai_base_url, 
        )

        print("Invoking model...")
        msg = HumanMessage(content="Hello! Please confirm you are receiving this message.")
        response = await llm.ainvoke([msg])
        
        print("\n--- Response Received ---")
        print(response.content)
        print("-------------------------")
        print("Test passed successfully.")

    except TypeError as te:
        print(f"\nConfiguration Error (TypeError): {te}")
        print("It seems 'base_url' might not be a valid argument for ChatGoogleGenerativeAI, or another parameter is incorrect.")
    except Exception as e:
        print(f"\nRuntime Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
