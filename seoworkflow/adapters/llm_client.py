import ast
import asyncio
import json
import os
from typing import Any, Dict, List, Optional, Type

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
try:
    from langchain_google_genai import ChatGoogleGenerativeAI
except ImportError:
    ChatGoogleGenerativeAI = None

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

class LLMClient:
    def __init__(
        self, 
        llms: Dict[str, Any], 
        default_provider: str = "deepseek",
    ) -> None:
        self.llms = llms
        self.default_provider = default_provider
        self._agents: Dict[str, Any] = {}
        self._agent_lock = asyncio.Lock()

    @classmethod
    async def create(cls):
        # Load DeepSeek config
        ds_api_key = os.getenv("DEEPSEEK_API_KEY")
        ds_base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        
        # Load Google config
        google_api_key = os.getenv("GOOGLE_API_KEY")
        google_model_name = os.getenv("GOOGLE_MODEL", "gemini-3-pro-preview")
        
        # Load OpenAI config
        openai_api_key = os.getenv("OPENAI_API_KEY")
        openai_base_url = os.getenv("OPENAI_BASE_URL")
        openai_model_name = os.getenv("OPENAI_MODEL", "gpt-5")
        
        llms = {}
        
        if ds_api_key:
            # Initialize both Chat and Reasoner models
            llms["deepseek_chat"] = ChatOpenAI(
                model_name="deepseek-chat", 
                api_key=ds_api_key, 
                base_url=ds_base_url
            )
            llms["deepseek_reasoner"] = ChatOpenAI(
                model_name="deepseek-reasoner", 
                api_key=ds_api_key, 
                base_url=ds_base_url
            )
            # Default deepseek alias points to chat for speed/compatibility
            llms["deepseek"] = llms["deepseek_chat"]

        if openai_api_key:
            llms["openai"] = ChatOpenAI(
                model_name=openai_model_name,
                api_key=openai_api_key,
                base_url=openai_base_url if openai_base_url else None
            )
            
        if google_api_key and ChatGoogleGenerativeAI:
            llms["google"] = ChatGoogleGenerativeAI(
                model=google_model_name,
                google_api_key=google_api_key,
                base_url=openai_base_url,
                convert_system_message_to_human=True 
            )
        elif google_api_key and not ChatGoogleGenerativeAI:
            print("Warning: GOOGLE_API_KEY found but langchain-google-genai not installed.")

        inst = cls(llms=llms)
        return inst

    async def one_step_chat(
        self,
        messages: List[Any],
        provider: Optional[str] = None,
        response_format: str = "text"
    ) -> str:
        """
        Simple direct call to model, returning the content string.
        """
        provider = provider or self.default_provider
        agent = await self._ensure_agent(provider)
        
        normalized: List[BaseMessage] = []
        for msg in messages:
            if isinstance(msg, BaseMessage):
                normalized.append(msg)
            elif isinstance(msg, dict):
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role == "system":
                    normalized.append(SystemMessage(content=content))
                else:
                    normalized.append(HumanMessage(content=content))
            else:
                # Fallback
                normalized.append(HumanMessage(content=str(msg)))
        
        res = await agent.ainvoke({"messages": normalized})
        # User requested: response["messages"][-1].content
        # The agent executor returns a dict with "messages".
        # We need to access the last message's content.
        if "messages" in res and len(res["messages"]) > 0:
            return res["messages"][-1].content
        
        # Fallback if 'output' key is present (legacy langchain agent)
        return res.get("output", "")


    def _parse_model_from_text(self, text: str, model: Type[BaseModel]) -> Optional[BaseModel]:
        if not text:
            return None
        # Clean markdown code blocks
        text = text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
            if text.endswith("```"):
                text = text[:-3]
        text = text.strip()
        
        try:
            return model.model_validate_json(text)
        except ValidationError:
            pass
        except Exception:
            pass
        try:
            data = json.loads(text)
            return model.model_validate(data)
        except (ValidationError, json.JSONDecodeError):
            pass
        except Exception:
            pass
        try:
            data = ast.literal_eval(text)
            return model.model_validate(data)
        except Exception:
            return None

    async def _ensure_agent(self, provider: str):
        if provider in self._agents:
            return self._agents[provider]
            
        async with self._agent_lock:
            if provider in self._agents:
                return self._agents[provider]
            
            llm = self.llms.get(provider)
            if llm is None:
                raise RuntimeError(f"LLM provider '{provider}' not initialized.")
                
            self._agents[provider] = create_agent(
                model=llm,
                tools=[], # No tools anymore
                system_prompt="你是一个负责SEO与内容发布的多功能助手，需严格按照指令输出。",
            )
            return self._agents[provider]

    async def agent_invoke(self, messages: List[Any], provider: Optional[str] = None) -> Dict[str, Any]:
        provider = provider or self.default_provider
        agent = await self._ensure_agent(provider)

        normalized: List[BaseMessage] = []
        for msg in messages:
            if isinstance(msg, BaseMessage):
                normalized.append(msg)
            elif isinstance(msg, dict):
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role == "system":
                    normalized.append(SystemMessage(content=content))
                else:
                    normalized.append(HumanMessage(content=content))
            else:
                role = getattr(msg, "role", "user")
                content = getattr(msg, "content", str(msg))
                if role == "system":
                    normalized.append(SystemMessage(content=content))
                else:
                    normalized.append(HumanMessage(content=content))
        return await agent.ainvoke({"messages": normalized})

_CLIENT: Optional[LLMClient] = None

async def get_client() -> LLMClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = await LLMClient.create()
    return _CLIENT
