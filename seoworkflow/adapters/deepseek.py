import ast
import asyncio
import json
import os
import re
import shutil
import sys
from threading import Lock
from typing import Any, Dict, List, Optional, Type, Tuple

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from pydantic import BaseModel, ValidationError

class DeepSeekClient:
    def __init__(self) -> None:
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        load_dotenv(dotenv_path=os.path.join(project_root, ".env"), override=False)
        self.api_key = os.getenv("DEEPSEEK_API_KEY")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        self.model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.notion_token = os.getenv("NOTION_TOKEN")
        self.llm: Optional[ChatOpenAI] = None
        self._agent = None
        self._agent_lock = Lock()
        self._mcp_config: Optional[Dict[str, Any]] = None
        if self.api_key:
            self.llm = ChatOpenAI(
                model_name=self.model,
                api_key=self.api_key,
                base_url=self.base_url,
            )
        if self.notion_token:
            self._mcp_config = self._build_mcp_config()

    def chat(self, messages: List[Dict[str, str]]) -> str:
        if not self.llm:
            return ""
        parts: List[str] = []
        for m in messages:
            role = m.get("role") or "user"
            content = m.get("content") or ""
            if role == "system":
                parts.append(f"[SYSTEM]\n{content}")
            elif role == "assistant":
                parts.append(f"[ASSISTANT]\n{content}")
            else:
                parts.append(f"[USER]\n{content}")
        prompt = "\n\n".join(parts)
        res = self.llm.invoke(prompt)
        return getattr(res, "content", "") or ""

    def reformat_to_model(self, content: Any, model: Type[BaseModel]) -> Optional[BaseModel]:
        if not self.llm:
            print("Reformat error: LLM not initialized")
            raise RuntimeError("LLM client is not initialized")
        res = self.agent_structured(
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

    def agent_structured(self, system_prompt: str, payload: Any, model: Type[BaseModel]) -> Dict[str, Any]:
        user_content = self._stringify_payload(payload)
        result = self.agent_invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_content),
            ]
        )
        text = self._extract_agent_text(result)
        parsed = self._parse_model_from_text(text, model)
        return {"parsed": parsed, "raw": text}

    def _build_mcp_config(self) -> Optional[Dict[str, Any]]:
        if not self.notion_token:
            return None
        npx_cmd = shutil.which("npx") or "npx"
        if sys.platform.startswith("win") and not npx_cmd.lower().endswith((".cmd", ".exe")):
            npx_cmd = shutil.which("npx.cmd") or f"{npx_cmd}.cmd"
        return {
            "notion": {
                "transport": "stdio",
                "command": npx_cmd,
                "args": ["-y", "@notionhq/notion-mcp-server"],
                "env": {**os.environ, "NOTION_TOKEN": self.notion_token},
            }
        }

    def _load_mcp_tools_sync(self) -> List[Any]:
        if not self._mcp_config:
            return []

        async def _load() -> List[Any]:
            client = MultiServerMCPClient(self._mcp_config)
            return await client.get_tools()

        try:
            return asyncio.run(_load())
        except RuntimeError as exc:
            if "asyncio.run()" not in str(exc):
                raise
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(_load())
            finally:
                loop.close()

    def _ensure_agent(self):
        if self._agent or not self.llm:
            return self._agent
        with self._agent_lock:
            if self._agent:
                return self._agent
            tools: List[Any] = []
            if self._mcp_config:
                try:
                    tools = self._load_mcp_tools_sync()
                except Exception as exc:
                    print(f"[DeepSeekClient] Failed to load MCP tools: {exc}")
            self._agent = create_agent(
                model=self.llm,
                tools=tools,
                system_prompt="你是一个负责SEO与内容发布的多功能助手，需严格按照指令输出并善用工具。",
            )
            return self._agent

    def agent_invoke(self, messages: List[Any]) -> Dict[str, Any]:
        agent = self._ensure_agent()
        if agent is None:
            raise RuntimeError("Agent is not initialized")

        normalized: List[BaseMessage] = []
        for msg in messages:
            if isinstance(msg, BaseMessage):
                normalized.append(msg)
                continue
            if isinstance(msg, dict):
                role = msg.get("role", "user")
                content = msg.get("content", "")
            else:
                role = getattr(msg, "role", "user")
                content = getattr(msg, "content", str(msg))
            if role == "system":
                normalized.append(SystemMessage(content=content))
            else:
                normalized.append(HumanMessage(content=content))
        return agent.invoke({"messages": normalized})

_CLIENT: Optional[DeepSeekClient] = None

def get_client() -> DeepSeekClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = DeepSeekClient()
    return _CLIENT
