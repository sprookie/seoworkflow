import ast
import asyncio
import json
import os
import re
import shutil
from typing import Any, Dict, List, Optional, Type

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from pydantic import BaseModel, ValidationError

class DeepSeekClient:
    def __init__(self, llm: Optional[ChatOpenAI] = None, mcp_config: Optional[Dict[str, Any]] = None, tools: Optional[List[Any]] = None) -> None:
        self.llm = llm
        self._agent = None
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
        api_key = os.getenv("DEEPSEEK_API_KEY")
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        notion_token = os.getenv("NOTION_TOKEN")
        llm = None
        if api_key:
            llm = ChatOpenAI(model_name=model_name, api_key=api_key, base_url=base_url)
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
            inst_tmp = cls(llm=llm, mcp_config=mcp_config)
            await inst_tmp._ensure_tools_loaded()
            return inst_tmp
        inst = cls(llm=llm, mcp_config=mcp_config, tools=tools)
        if tools:
            inst._tools_ready.set()
        return inst

    async def reformat_to_model(self, content: Any, model: Type[BaseModel]) -> Optional[BaseModel]:
        if not self.llm:
            raise RuntimeError("LLM client is not initialized")
        res = await self.agent_structured(
            "将用户提供的原始内容转换为严格符合目标schema的结构化输出。",
            content,
            model,
        )
        return res.get("parsed")

    def _stringify_payload(self, payload: Any) -> str:
        if isinstance(payload, str):
            return payload
        try:
            return json.dumps(payload, ensure_ascii=False)
        except Exception:
            return str(payload)

    def _extract_agent_text(self, agent_result: Dict[str, Any]) -> str:
        messages = agent_result.get("messages", [])
        if not messages:
            return ""
        last = messages[-1]
        content = getattr(last, "content", "")
        if isinstance(content, list):
            parts: List[str] = []
            for chunk in content:
                if isinstance(chunk, dict):
                    parts.append(chunk.get("text") or "")
                else:
                    parts.append(str(chunk))
            return "".join(parts)
        return str(content)

    def _parse_model_from_text(self, text: str, model: Type[BaseModel]) -> Optional[BaseModel]:
        if not text:
            return None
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

    async def agent_structured(self, system_prompt: str, payload: Any, model: Type[BaseModel]) -> Dict[str, Any]:
        user_content = self._stringify_payload(payload)
        result = await self.agent_invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_content),
            ]
        )
        text = self._extract_agent_text(result)
        parsed = self._parse_model_from_text(text, model)
        return {"parsed": parsed, "raw": text}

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

    async def _ensure_agent(self):
        if self._agent:
            return self._agent
        async with self._agent_lock:
            if self._agent:
                return self._agent
            await self._ensure_tools_loaded()
            if self._tools_error is not None:
                raise RuntimeError(f"MCP 工具加载失败: {self._tools_error}")
            if self.llm is None:
                raise RuntimeError("LLM 未初始化，请设置 DEEPSEEK_API_KEY 环境变量")
            self._agent = create_agent(
                model=self.llm,
                tools=self._tools,
                system_prompt="你是一个负责SEO与内容发布的多功能助手，需严格按照指令输出,注意只有在我提到使用工具时才调用工具同步内容到notion。",
            )
            return self._agent

    async def agent_invoke(self, messages: List[Any]) -> Dict[str, Any]:
        agent = await self._ensure_agent()
        if agent is None:
            raise RuntimeError("Agent is not initialized")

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

_CLIENT: Optional[DeepSeekClient] = None

async def get_client() -> DeepSeekClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = await DeepSeekClient.create()
    return _CLIENT
