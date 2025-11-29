import ast
import asyncio
import json
import os
import shutil
from typing import Any, Dict, List, Optional, Type

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
try:
    from langchain_google_genai import ChatGoogleGenerativeAI
except ImportError:
    ChatGoogleGenerativeAI = None

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from pydantic import BaseModel, ValidationError

class LLMClient:
    def __init__(
        self, 
        llms: Dict[str, Any], 
        default_provider: str = "deepseek",
        mcp_config: Optional[Dict[str, Any]] = None, 
        tools: Optional[List[Any]] = None
    ) -> None:
        self.llms = llms
        self.default_provider = default_provider
        self._agents: Dict[str, Any] = {}
        self._agent_lock = asyncio.Lock()
        self._mcp_config: Optional[Dict[str, Any]] = mcp_config
        self._tools_error: Optional[Exception] = None
        self._tools: List[Any] = tools or []
        self._tools_ready = asyncio.Event()
        self._tools_loading_task: Optional[asyncio.Task] = None
        if not mcp_config or self._tools:
            self._tools_ready.set()

    @classmethod
    async def create(cls):
        # Load DeepSeek config
        ds_api_key = os.getenv("DEEPSEEK_API_KEY")
        ds_base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        ds_model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        
        # Load Google config
        google_api_key = os.getenv("GOOGLE_API_KEY")
        google_model_name = os.getenv("GOOGLE_MODEL", "gemini-2.5-pro")
        
        # Load OpenAI config
        openai_api_key = os.getenv("OPENAI_API_KEY")
        openai_base_url = os.getenv("OPENAI_BASE_URL")
        openai_model_name = os.getenv("OPENAI_MODEL", "gpt-5")
        
        llms = {}
        
        if ds_api_key:
            llms["deepseek"] = ChatOpenAI(
                model_name=ds_model_name, 
                api_key=ds_api_key, 
                base_url=ds_base_url
            )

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

        notion_token = os.getenv("NOTION_TOKEN")
        mcp_config = None
        tools: List[Any] = []
        if notion_token:
            npx_cmd = shutil.which("npx") or "C:\\Program Files\\nodejs\\npx.cmd"
            mcp_config = {
                "notion": {
                    "transport": "stdio",
                    "command": npx_cmd,
                    "args": ["-y", "@notionhq/notion-mcp-server"],
                    "env": {"NOTION_TOKEN": notion_token},
                }
            }
            inst_tmp = cls(llms=llms, mcp_config=mcp_config)
            await inst_tmp._ensure_tools_loaded()
            return inst_tmp
            
        inst = cls(llms=llms, mcp_config=mcp_config, tools=tools)
        if tools:
            inst._tools_ready.set()
        return inst

    async def reformat_to_model(self, content: Any, model: Type[BaseModel], provider: Optional[str] = None) -> Optional[BaseModel]:
        res = await self.agent_structured(
            "将用户提供的原始内容转换为严格符合目标schema的结构化输出。",
            content,
            model,
            provider=provider
        )
        return res.get("parsed")

    async def agent_structured(
        self, 
        prompt: str, 
        content: Any, 
        response_model: Type[BaseModel],
        provider: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Call the agent with a prompt and content, expecting a structured response matching response_model.
        Returns a dict with "parsed" (BaseModel instance) and "raw" (str response).
        """
        provider = provider or self.default_provider
        if provider not in self.llms:
            # Fallback or error
            if self.llms:
                provider = list(self.llms.keys())[0]
            else:
                raise RuntimeError("No LLM providers available")

        agent = await self._ensure_agent(provider)
        
        content_str = json.dumps(content, ensure_ascii=False, default=str) if not isinstance(content, str) else content
        
        schema_json = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        full_prompt = (
            f"{prompt}\n\n"
            f"Input Data:\n{content_str}\n\n"
            f"Please output ONLY a JSON object matching this schema:\n{schema_json}\n"
            "Do not include markdown formatting like ```json ... ```."
        )

        try:
            res = await agent.ainvoke({"messages": [HumanMessage(content=full_prompt)]})
            output_text = res.get("output", "")
            if isinstance(output_text, list):
                output_text = output_text[0] if output_text else ""
            
            parsed = self._parse_model_from_text(str(output_text), response_model)
            return {"parsed": parsed, "raw": output_text}
        except Exception as e:
            return {"parsed": None, "raw": str(e)}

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

    async def _load_tools(self):
        if not self._mcp_config:
            self._tools = []
            self._tools_ready.set()
            return
        try:
            client = MultiServerMCPClient(self._mcp_config)
            self._tools = await client.get_tools()
        except Exception as exc:
            self._tools_error = exc
            self._tools = []
        finally:
            self._tools_ready.set()

    async def _ensure_tools_loaded(self):
        if self._tools_ready.is_set():
            return
        if not self._tools_loading_task:
            self._tools_loading_task = asyncio.create_task(self._load_tools())
        await self._tools_loading_task

    async def _ensure_agent(self, provider: str):
        if provider in self._agents:
            return self._agents[provider]
            
        async with self._agent_lock:
            if provider in self._agents:
                return self._agents[provider]
            
            await self._ensure_tools_loaded()
            if self._tools_error is not None:
                # Log warning but continue? Or fail?
                print(f"MCP 工具加载失败: {self._tools_error}")
            
            llm = self.llms.get(provider)
            if llm is None:
                raise RuntimeError(f"LLM provider '{provider}' not initialized.")
                
            self._agents[provider] = create_agent(
                model=llm,
                tools=self._tools,
                system_prompt="你是一个负责SEO与内容发布的多功能助手，需严格按照指令输出,注意只有在我提到使用工具时才调用工具同步内容到notion。",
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
