import ast
import asyncio
import json
import os
from typing import Any, Dict, List, Optional, Type

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

class LLMClient:
    def __init__(
        self,
        llms: Dict[str, Any],
        default_provider: str = "openrouter_claude",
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
        google_flash_model_name = os.getenv("GOOGLE_FLASH_MODEL", "google/gemini-3-flash-preview")
        google_translate_model_name = os.getenv("GOOGLE_TRANSLATE_MODEL", "google/gemini-2.0-flash-001")

        # Load OpenAI config
        openai_api_key = os.getenv("OPENAI_API_KEY")
        openai_base_url = os.getenv("OPENAI_BASE_URL")
        openai_model_name = os.getenv("OPENAI_MODEL", "gpt-5")
        openai_gpt5mini_model_name = os.getenv("OPENAI_GPT5MINI_MODEL", "openai/gpt-5-mini")
        grok_model_name = os.getenv("GROK_MODEL", "x-ai/grok-4.1-fast")

        # Load OpenRouter config for Claude
        openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
        openrouter_base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
        openrouter_claude_model = os.getenv("OPENROUTER_CLAUDE_MODEL", "anthropic/claude-4.5-sonnet")

        print(f"[DEBUG] LLMClient.create - DeepSeek Key: {'Yes' if ds_api_key else 'No'}, Google Key: {'Yes' if google_api_key else 'No'}, OpenAI Key: {'Yes' if openai_api_key else 'No'}, OpenRouter Key: {'Yes' if openrouter_api_key else 'No'}")
        
        llms = {}

        # OpenRouter Claude (Default)
        if openrouter_api_key:
            llms["openrouter_claude"] = ChatOpenAI(
                model_name=openrouter_claude_model,
                api_key=openrouter_api_key,
                base_url=openrouter_base_url,
            )
            # Also register as 'claude' for convenience
            llms["claude"] = llms["openrouter_claude"]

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
            llms["openai_gpt5mini"] = ChatOpenAI(
                model_name=openai_gpt5mini_model_name,
                api_key=openai_api_key,
                base_url=openai_base_url if openai_base_url else None
            )
            llms["grok"] = ChatOpenAI(
                model_name=grok_model_name,
                api_key=openai_api_key,
                base_url=openai_base_url if openai_base_url else "https://openrouter.ai/api/v1"
            )
            
        if google_api_key:
            llms["google"] = ChatOpenAI(
                model_name=google_model_name,
                api_key=google_api_key,
                base_url=openai_base_url,
            )
            llms["google_flash"] = ChatOpenAI(
                model_name=google_flash_model_name,
                api_key=google_api_key,
                base_url=openai_base_url,
            )
            llms["google_translate"] = ChatOpenAI(
                model_name=google_translate_model_name,
                api_key=google_api_key,
                base_url=openai_base_url,
            )
        elif google_api_key:
            print("Warning: GOOGLE_API_KEY found but langchain-openai not installed.")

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
                elif role == "assistant":
                    normalized.append(AIMessage(content=content))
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
        print(f"[DEBUG] _ensure_agent requested: {provider}")
        if provider in self._agents:
            return self._agents[provider]
            
        async with self._agent_lock:
            if provider in self._agents:
                return self._agents[provider]
            
            # Fallback for deepseek if only deepseek is passed but deepseek_chat is meant
            target_llm = provider
            if provider == "deepseek":
                target_llm = "deepseek_chat"
                
            llm = self.llms.get(target_llm)
            
            # If still None, try generic fallback if available
            if llm is None and provider == "deepseek_reasoner":
                 # If reasoner requested but not found, fallback to chat
                 llm = self.llms.get("deepseek_chat")

            if llm is None:
                # Last resort fallback to default provider if specific one missing
                llm = self.llms.get(self.default_provider)
                if llm is None:
                     # Absolute last resort, pick any available
                     if self.llms:
                         llm = next(iter(self.llms.values()))
            
            if llm is None:
                raise RuntimeError(f"LLM provider '{provider}' not initialized and no fallback available.")
                
            # Direct LLM invocation agent (simple wrapper)
            # We don't use 'create_agent' complex structure for simple chat anymore to avoid overhead
            # We just return an object that has .ainvoke method matching the expected interface
            
            class SimpleAgent:
                def __init__(self, llm_instance):
                    self.llm = llm_instance
                
                async def ainvoke(self, input_dict):
                    msgs = input_dict.get("messages", [])
                    resp = await self.llm.ainvoke(msgs)
                    # Return structure compatible with expected output
                    return {"messages": msgs + [resp], "output": resp.content}

            self._agents[provider] = SimpleAgent(llm)
            # Safe access to model_name and base_url (they might be private or named differently)
            m_name = getattr(llm, "model_name", getattr(llm, "model", "unknown"))
            b_url = getattr(llm, "base_url", getattr(llm, "openai_api_base", "default"))
            print(f"[DEBUG] _ensure_agent resolved to: {m_name} (Base URL: {b_url})")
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
                elif role == "assistant":
                    normalized.append(AIMessage(content=content))
                else:
                    normalized.append(HumanMessage(content=content))
            else:
                role = getattr(msg, "role", "user")
                content = getattr(msg, "content", str(msg))
                if role == "system":
                    normalized.append(SystemMessage(content=content))
                elif role == "assistant":
                    normalized.append(AIMessage(content=content))
                else:
                    normalized.append(HumanMessage(content=content))
        return await agent.ainvoke({"messages": normalized})

_CLIENT: Optional[LLMClient] = None

async def get_client() -> LLMClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = await LLMClient.create()
    return _CLIENT
