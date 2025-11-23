import os
import re
from typing import Any, Dict, List, Optional, Type, Tuple
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
from pydantic import BaseModel

class DeepSeekClient:
    def __init__(self) -> None:
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        load_dotenv(dotenv_path=os.path.join(project_root, ".env"), override=False)
        self.api_key = os.getenv("DEEPSEEK_API_KEY")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        self.model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.llm: Optional[ChatOpenAI] = None
        if self.api_key:
            self.llm = ChatOpenAI(
                model_name=self.model,
                api_key=self.api_key,
                base_url=self.base_url,
            )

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

    def structured_chat(self, messages: List[Dict[str, str]], model: Type[BaseModel]) -> Optional[BaseModel]:
        if not self.llm:
            print("Structured chat error: LLM not initialized")
            raise RuntimeError("LLM client is not initialized")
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
        try:
            llm_structured = self.llm.with_structured_output(model, include_raw=True, method="function_calling", strict=True)
            res = llm_structured.invoke(prompt)
            print(f"[structured_chat] response type: {type(res)}")
            if isinstance(res, dict):
                print(f"[structured_chat] response keys: {list(res.keys())}")
                parsed = res.get("parsed")
                raw = res.get("raw")
                parsing_error = res.get("parsing_error")
                if parsing_error is not None:
                    try:
                        print(f"[structured_chat] parsing_error: {parsing_error}")
                    except Exception:
                        pass
                if parsed is not None:
                    print("[structured_chat] parsed present")
                    return parsed
                try:
                    if raw is not None:
                        raw_type = type(raw).__name__
                        raw_content = getattr(raw, "content", None)
                        add_kwargs = getattr(raw, "additional_kwargs", {})
                        print(f"[structured_chat] raw type: {raw_type}")
                        print(f"[structured_chat] raw additional_kwargs keys: {list(add_kwargs.keys())}")
                        tool_calls = add_kwargs.get("tool_calls") or add_kwargs.get("function_call")
                        if tool_calls:
                            print(f"[structured_chat] raw tool_calls: {tool_calls}")
                        preview = None
                        if isinstance(raw_content, list):
                            preview = "".join(x.get("text") or "" for x in raw_content)[:400]
                        elif isinstance(raw_content, str):
                            preview = raw_content[:400]
                        print(f"[structured_chat] raw content preview: {preview}")
                except Exception:
                    pass
                print("[structured_chat] parsed missing; raising error")
                raise ValueError("Structured response missing parsed field")
            if hasattr(res, "parsed") and getattr(res, "parsed") is not None:
                print("[structured_chat] parsed attribute present")
                return getattr(res, "parsed")
            if isinstance(res, model):
                print("[structured_chat] direct model instance returned")
                return res
            print(f"Structured chat error: unexpected response type {type(res)}")
            raise ValueError("Unexpected structured response type")
        except Exception as e:
            print(f"Structured chat parsing failed: {e}")
            raise

    def structured_both(self, messages: List[Dict[str, str]], model: Type[BaseModel]) -> Dict[str, Any]:
        if not self.llm:
            print("Structured chat error: LLM not initialized")
            raise RuntimeError("LLM client is not initialized")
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
        llm_structured = self.llm.with_structured_output(model, include_raw=True, method="function_calling", strict=True)
        res = llm_structured.invoke(prompt)
        out: Dict[str, Any] = {}
        if isinstance(res, dict):
            out = {k: res.get(k) for k in ["parsed", "raw", "parsing_error"]}
        elif hasattr(res, "parsed"):
            out["parsed"] = getattr(res, "parsed")
        return out

    def reformat_to_model(self, content: Any, model: Type[BaseModel]) -> Optional[BaseModel]:
        if not self.llm:
            print("Reformat error: LLM not initialized")
            raise RuntimeError("LLM client is not initialized")
        text = content if isinstance(content, str) else str(content)
        msgs = [
            {"role": "system", "content": "将用户提供的原始内容转换为严格符合目标schema的结构化输出。仅返回结构化对象。"},
            {"role": "user", "content": text},
        ]
        return self.structured_chat(msgs, model)

_CLIENT: Optional[DeepSeekClient] = None

def get_client() -> DeepSeekClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = DeepSeekClient()
    return _CLIENT
