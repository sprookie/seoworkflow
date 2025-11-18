import os
from typing import Any, Dict, List, Optional
from langchain_deepseek import ChatDeepSeek
from dotenv import load_dotenv

class DeepSeekClient:
    def __init__(self) -> None:
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        load_dotenv(dotenv_path=os.path.join(project_root, ".env"), override=False)
        self.api_key = os.getenv("DEEPSEEK_API_KEY")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        self.model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.llm: Optional[ChatDeepSeek] = None
        if self.api_key:
            self.llm = ChatDeepSeek(
                model_name=self.model,
                api_key=self.api_key,
                api_base=self.base_url,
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

_CLIENT: Optional[DeepSeekClient] = None

def get_client() -> DeepSeekClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = DeepSeekClient()
    return _CLIENT
