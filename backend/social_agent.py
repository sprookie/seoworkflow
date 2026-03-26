"""
Social Media Campaign — Deep Agent
=====================================

架构说明
--------
本模块使用 LangChain deepagents 的 create_deep_agent 构建社媒内容自动化 Agent。

  Tools（工具）= Agent 能调用的原子函数，定义在 backend/tools/，绑定到 Agent。
                 功能：文档解析 / LLM 生成 / 存帖子 / 查帖子
                 文件系统能力（read_file/write_file/exec_shell）由 deepagents backend 内置提供

  Skills（技能规范）= skills/<name>/SKILL.md 文件，遵循 Agent Skills 规范。
                      包含 YAML frontmatter（name / description / allowed-tools）+ Markdown 指令。
                      create_deep_agent 自动通过"渐进式披露"机制加载：
                        1. 启动时只读每个 SKILL.md 的 frontmatter（省 Token）
                        2. 收到任务后，Agent 自行匹配相关 skill，读取完整内容
                        3. 按 SKILL.md 中的指令自主调用 Tools

  关系：Tools 是"手"，Skills 是"规程手册"，Agent 是"执行主体"。

参考文档：https://docs.langchain.com/oss/python/deepagents/skills
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from deepagents import create_deep_agent
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from langchain_core.callbacks.base import BaseCallbackHandler
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.config import REDIS_URL
from backend.db.models import Organization, ScheduledPost, SocialCampaign, User
from backend.db.session import SessionLocal, get_db
from backend.org import get_current_org
from backend.tools import (
    generate_text_with_llm,
    get_campaign_posts,
    parse_documents,
    save_posts_to_db,
)

router = APIRouter(prefix="/api/social", tags=["social_agent"])

# 项目根目录（skills 等静态资源仍从这里读取）
PROJECT_ROOT = Path(__file__).parent.parent.resolve()
SOCIAL_AGENT_SHARED_ROOT = Path(os.getenv("SOCIAL_AGENT_SHARED_DIR", "/shared/social_agent_assets"))
SOCIAL_AGENT_WORKSPACE_ROOT = Path(os.getenv("SOCIAL_AGENT_WORKSPACE_DIR", "/shared/social_agent_workspaces"))
TRACE_ROOT = Path(os.getenv("SOCIAL_AGENT_TRACE_DIR", str(Path(tempfile.gettempdir()) / "social_agent_traces")))
_CAMPAIGN_TASKS_INMEM: Dict[str, Dict[str, Any]] = {}
_CAMPAIGN_RUNNERS_INMEM: Dict[str, asyncio.Task] = {}

try:
    import anyio
except Exception:
    anyio = None

try:
    from redis import Redis
    from rq import Queue
    from rq.job import Job
    try:
        from rq.command import send_stop_job_command
    except Exception:
        send_stop_job_command = None
except Exception:
    Redis = None
    Queue = None
    Job = None
    send_stop_job_command = None


def _resolve_meco_archive_path() -> Path:
    """解析可用的 MECO 测试素材路径。"""
    configured = os.getenv("SOCIAL_AGENT_MECO_ARCHIVE", "").strip()
    candidates = [
        Path(configured) if configured else None,
        SOCIAL_AGENT_SHARED_ROOT / "meco材料.zip",
        PROJECT_ROOT / "meco材料.zip",
        Path("/home/ubuntu/seoworkflow/meco材料.zip"),
    ]
    for candidate in candidates:
        if candidate and candidate.exists():
            return candidate
    return PROJECT_ROOT / "meco材料.zip"


def _tenant_scope_parts(user_id: int, organization_id: Optional[int]) -> List[str]:
    parts: List[str] = []
    if organization_id is not None:
        parts.append(f"org_{organization_id}")
    parts.append(f"user_{user_id}")
    return parts


def _tenant_assets_root(user_id: int, organization_id: Optional[int]) -> Path:
    return SOCIAL_AGENT_SHARED_ROOT.joinpath(*_tenant_scope_parts(user_id=user_id, organization_id=organization_id))


def _tenant_current_material_dir(user_id: int, organization_id: Optional[int]) -> Path:
    return _tenant_assets_root(user_id=user_id, organization_id=organization_id) / "current"


def _tenant_workspace_root(user_id: int, organization_id: Optional[int]) -> Path:
    return SOCIAL_AGENT_WORKSPACE_ROOT.joinpath(*_tenant_scope_parts(user_id=user_id, organization_id=organization_id))


def _tenant_trace_dir(user_id: int, organization_id: Optional[int]) -> Path:
    return TRACE_ROOT.joinpath(*_tenant_scope_parts(user_id=user_id, organization_id=organization_id))


def _archive_suffix(filename: str) -> str:
    lowered = (filename or "").lower()
    if lowered.endswith(".tar.gz"):
        return ".tar.gz"
    suffix = Path(filename or "upload").suffix
    return suffix or ".zip"


async def _prepare_user_workspace_material(
    *,
    user_id: int,
    organization_id: Optional[int],
    source_filename: str,
    source_bytes: Optional[bytes] = None,
    source_path: Optional[Path] = None,
) -> Tuple[Path, Path, Path]:
    current_material_dir = _tenant_current_material_dir(user_id=user_id, organization_id=organization_id)
    workspace_root = _tenant_workspace_root(user_id=user_id, organization_id=organization_id)
    trace_dir = _tenant_trace_dir(user_id=user_id, organization_id=organization_id)
    archive_suffix = _archive_suffix(source_filename)
    shared_material_path = current_material_dir / f"upload{archive_suffix}"
    workspace_material_dir = workspace_root / "current"
    workspace_material_path = workspace_material_dir / f"upload{archive_suffix}"

    def _do_prepare() -> None:
        shutil.rmtree(current_material_dir, ignore_errors=True)
        shutil.rmtree(workspace_root, ignore_errors=True)
        shutil.rmtree(trace_dir, ignore_errors=True)

        current_material_dir.mkdir(parents=True, exist_ok=True)
        workspace_material_dir.mkdir(parents=True, exist_ok=True)
        trace_dir.mkdir(parents=True, exist_ok=True)

        if source_path is not None:
            shutil.copy2(source_path, shared_material_path)
        else:
            shared_material_path.write_bytes(source_bytes or b"")

        shutil.copy2(shared_material_path, workspace_material_path)

    await asyncio.to_thread(_do_prepare)
    return shared_material_path, workspace_root, workspace_material_path


def _redis_client() -> Optional[Any]:
    if not Redis:
        return None
    try:
        return Redis.from_url(REDIS_URL, decode_responses=True)
    except Exception:
        return None


def _social_agent_queue() -> Optional[Any]:
    if not Queue:
        return None
    r = _redis_client()
    if not r:
        return None
    try:
        return Queue("publish", connection=r)
    except Exception:
        return None


def _append_campaign_log(db: Session, campaign: SocialCampaign, msg: str) -> None:
    ts = datetime.utcnow().strftime("%H:%M:%S")
    campaign.agent_log = (campaign.agent_log or "") + f"\n[{ts}] {msg}"
    db.commit()


async def _stop_active_campaigns_for_scope(
    *,
    db: Session,
    user_id: int,
    organization_id: Optional[int],
) -> None:
    query = db.query(SocialCampaign).filter(
        SocialCampaign.user_id == user_id,
        SocialCampaign.status.in_(["pending", "running"]),
    )
    if organization_id is None:
        query = query.filter(SocialCampaign.organization_id.is_(None))
    else:
        query = query.filter(SocialCampaign.organization_id == organization_id)

    active_campaigns = query.all()
    if not active_campaigns:
        return

    for campaign in active_campaigns:
        await asyncio.to_thread(_cancel_campaign_job_sync, campaign.id)
        ts = datetime.utcnow().strftime("%H:%M:%S")
        campaign.status = "stopped"
        campaign.agent_log = (campaign.agent_log or "") + f"\n[{ts}] 因新素材上传替换当前工作空间，任务已自动终止"
    db.commit()


def _campaign_job_key(campaign_id: int) -> str:
    return f"social:campaign:{campaign_id}:job_id"


def _store_campaign_job_id(campaign_id: int, job_id: str) -> None:
    r = _redis_client()
    if r:
        try:
            r.setex(_campaign_job_key(campaign_id), 7 * 24 * 3600, job_id)
            return
        except Exception:
            pass
    _CAMPAIGN_TASKS_INMEM.setdefault(job_id, {})["campaign_id"] = campaign_id
    _CAMPAIGN_TASKS_INMEM.setdefault(job_id, {})["updated_at"] = datetime.utcnow().isoformat()


def _load_campaign_job_id(campaign_id: int) -> Optional[str]:
    r = _redis_client()
    if r:
        try:
            job_id = r.get(_campaign_job_key(campaign_id))
            return job_id or None
        except Exception:
            pass
    for job_id, data in _CAMPAIGN_TASKS_INMEM.items():
        if data.get("campaign_id") == campaign_id:
            return job_id
    return None


def _get_campaign_job_status_sync(job_id: str) -> Dict[str, Any]:
    q = _social_agent_queue()
    if q and Job:
        try:
            job = Job.fetch(job_id, connection=q.connection)
            status = job.get_status(refresh=True)
            payload: Dict[str, Any] = {"job_id": job_id, "status": status}
            if job.is_failed:
                payload["error"] = (job.exc_info or "")[-4000:]
            if job.is_finished:
                payload["result"] = job.result
            return payload
        except Exception as exc:
            return {"job_id": job_id, "status": "unknown", "error": str(exc)}
    data = _CAMPAIGN_TASKS_INMEM.get(job_id)
    if not data:
        return {"job_id": job_id, "status": "not_found"}
    return {
        "job_id": job_id,
        "status": data.get("status") or "unknown",
        "error": data.get("error"),
        "result": data.get("result"),
    }


def _get_campaign_job_status_now(campaign_id: int) -> Optional[Dict[str, Any]]:
    job_id = _load_campaign_job_id(campaign_id)
    if not job_id:
        return None
    return _get_campaign_job_status_sync(job_id)


def _cancel_campaign_job_sync(campaign_id: int) -> Dict[str, Any]:
    job_id = _load_campaign_job_id(campaign_id)
    if not job_id:
        return {"job_id": None, "status": "not_found", "action": "none"}

    q = _social_agent_queue()
    if q and Job:
        try:
            job = Job.fetch(job_id, connection=q.connection)
            status = job.get_status(refresh=True)
            if status in {"finished", "failed", "stopped", "canceled", "cancelled"}:
                return {"job_id": job_id, "status": status, "action": "none"}
            if status == "started" and send_stop_job_command:
                send_stop_job_command(q.connection, job_id)
                return {"job_id": job_id, "status": status, "action": "stop_command"}
            job.cancel()
            return {"job_id": job_id, "status": status, "action": "cancel"}
        except Exception as exc:
            return {"job_id": job_id, "status": "unknown", "action": "error", "error": str(exc)}

    data = _CAMPAIGN_TASKS_INMEM.get(job_id)
    task = _CAMPAIGN_RUNNERS_INMEM.get(job_id)
    if task and not task.done():
        task.cancel()
    if data is not None:
        data["status"] = "stopped"
        data["updated_at"] = datetime.utcnow().isoformat()
    return {"job_id": job_id, "status": (data or {}).get("status", "unknown"), "action": "cancel_task"}


def execute_social_campaign_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not anyio:
        return {"ok": False, "error": "anyio_not_available"}
    campaign_id = int(payload.get("campaign_id"))
    archive_path = str(payload.get("archive_path") or "")
    target_platforms = str(payload.get("target_platforms") or "linkedin")
    start_date = payload.get("start_date")
    try:
        anyio.run(
            _run_campaign_agent,
            campaign_id,
            archive_path,
            target_platforms,
            start_date,
        )
        return {"ok": True, "campaign_id": campaign_id}
    except Exception as exc:
        return {"ok": False, "campaign_id": campaign_id, "error": str(exc)}


async def _enqueue_campaign_agent_job(
    campaign_id: int,
    archive_path: str,
    target_platforms: str,
    start_date: Optional[str],
) -> str:
    existing = _load_campaign_job_id(campaign_id)
    if existing:
        return existing

    q = _social_agent_queue()
    payload = {
        "campaign_id": campaign_id,
        "archive_path": archive_path,
        "target_platforms": target_platforms,
        "start_date": start_date,
    }
    if q:
        job = await asyncio.to_thread(
            q.enqueue,
            execute_social_campaign_job,
            payload,
            job_timeout=2 * 3600,
            result_ttl=7 * 24 * 3600,
            failure_ttl=7 * 24 * 3600,
        )
        _store_campaign_job_id(campaign_id, job.id)
        return job.id

    job_id = uuid.uuid4().hex
    _store_campaign_job_id(campaign_id, job_id)
    _CAMPAIGN_TASKS_INMEM[job_id] = {
        "status": "queued",
        "campaign_id": campaign_id,
        "updated_at": datetime.utcnow().isoformat(),
    }

    async def runner() -> None:
        try:
            _CAMPAIGN_TASKS_INMEM[job_id] = {
                "status": "started",
                "campaign_id": campaign_id,
                "updated_at": datetime.utcnow().isoformat(),
            }
            await _run_campaign_agent(
                campaign_id=campaign_id,
                archive_path=archive_path,
                target_platforms=target_platforms,
                start_date=start_date,
            )
            _CAMPAIGN_TASKS_INMEM[job_id] = {
                "status": "finished",
                "campaign_id": campaign_id,
                "result": {"ok": True, "campaign_id": campaign_id},
                "updated_at": datetime.utcnow().isoformat(),
            }
        except asyncio.CancelledError:
            _CAMPAIGN_TASKS_INMEM[job_id] = {
                "status": "stopped",
                "campaign_id": campaign_id,
                "updated_at": datetime.utcnow().isoformat(),
            }
        except Exception as exc:
            _CAMPAIGN_TASKS_INMEM[job_id] = {
                "status": "failed",
                "campaign_id": campaign_id,
                "error": str(exc),
                "updated_at": datetime.utcnow().isoformat(),
            }
        finally:
            _CAMPAIGN_RUNNERS_INMEM.pop(job_id, None)

    _CAMPAIGN_RUNNERS_INMEM[job_id] = asyncio.create_task(runner())
    return job_id


def _trace_file_path(campaign_id: int, user_id: int, organization_id: Optional[int]) -> Path:
    trace_dir = _tenant_trace_dir(user_id=user_id, organization_id=organization_id)
    trace_dir.mkdir(parents=True, exist_ok=True)
    return trace_dir / f"campaign_{campaign_id}.jsonl"


def _reset_trace_file(campaign_id: int, user_id: int, organization_id: Optional[int]) -> Path:
    trace_path = _trace_file_path(campaign_id=campaign_id, user_id=user_id, organization_id=organization_id)
    trace_path.unlink(missing_ok=True)
    return trace_path


def _truncate_text(value: Any, max_chars: int = 1000) -> str:
    text = str(value)
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}... [truncated {len(text) - max_chars} chars]"


def _resolve_start_date_iso(value: Optional[str]) -> str:
    """
    解析用户传入的 start_date。
    若未传，则默认使用今天 10:00（UTC）作为排期起点。
    """
    if value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.replace(tzinfo=None)
            return dt.replace(microsecond=0).isoformat()
        except Exception:
            pass
    today = datetime.utcnow().replace(hour=10, minute=0, second=0, microsecond=0)
    if today <= datetime.utcnow() + timedelta(minutes=5):
        today = today + timedelta(days=1)
    return today.isoformat()


class AgentTraceCallbackHandler(BaseCallbackHandler):
    """记录 Agent 运行事件，支持工具调用行为可视化。"""

    def __init__(self, campaign_id: int, trace_path: Path):
        self.campaign_id = campaign_id
        self.trace_path = trace_path
        self._lock = threading.Lock()

    def log_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        row = {
            "ts": datetime.utcnow().isoformat(),
            "campaign_id": self.campaign_id,
            "event_type": event_type,
            **payload,
        }
        with self._lock:
            with self.trace_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def on_chain_start(self, serialized: Dict[str, Any], inputs: Dict[str, Any], run_id: Any, **kwargs: Any) -> None:
        self.log_event(
            "chain_start",
            {
                "run_id": str(run_id),
                "name": serialized.get("name") if isinstance(serialized, dict) else None,
                "inputs_preview": _truncate_text(inputs, 1200),
            },
        )

    def on_chain_end(self, outputs: Dict[str, Any], run_id: Any, **kwargs: Any) -> None:
        self.log_event(
            "chain_end",
            {
                "run_id": str(run_id),
                "outputs_preview": _truncate_text(outputs, 1200),
            },
        )

    def on_llm_start(self, serialized: Dict[str, Any], prompts: List[str], run_id: Any, **kwargs: Any) -> None:
        self.log_event(
            "llm_start",
            {
                "run_id": str(run_id),
                "prompt_preview": _truncate_text(prompts[0] if prompts else "", 1000),
            },
        )

    def on_llm_end(self, response: Any, run_id: Any, **kwargs: Any) -> None:
        self.log_event(
            "llm_end",
            {
                "run_id": str(run_id),
                "response_preview": _truncate_text(response, 1000),
            },
        )

    def on_tool_start(
        self,
        serialized: Dict[str, Any],
        input_str: str,
        run_id: Any,
        parent_run_id: Any = None,
        **kwargs: Any,
    ) -> None:
        tool_name = serialized.get("name") if isinstance(serialized, dict) else "unknown_tool"
        self.log_event(
            "tool_start",
            {
                "run_id": str(run_id),
                "parent_run_id": str(parent_run_id) if parent_run_id else None,
                "tool_name": tool_name,
                "tool_input_preview": _truncate_text(input_str, 1500),
            },
        )

    def on_tool_end(self, output: Any, run_id: Any, parent_run_id: Any = None, **kwargs: Any) -> None:
        self.log_event(
            "tool_end",
            {
                "run_id": str(run_id),
                "parent_run_id": str(parent_run_id) if parent_run_id else None,
                "tool_output_preview": _truncate_text(output, 1500),
            },
        )

    def on_tool_error(self, error: BaseException, run_id: Any, parent_run_id: Any = None, **kwargs: Any) -> None:
        self.log_event(
            "tool_error",
            {
                "run_id": str(run_id),
                "parent_run_id": str(parent_run_id) if parent_run_id else None,
                "error": _truncate_text(error, 1500),
            },
        )


def _load_trace_events(campaign_id: int, user_id: int, organization_id: Optional[int], limit: int = 500) -> List[Dict[str, Any]]:
    trace_path = _trace_file_path(campaign_id=campaign_id, user_id=user_id, organization_id=organization_id)
    if not trace_path.exists():
        return []
    lines = trace_path.read_text(encoding="utf-8", errors="replace").splitlines()
    tail = lines[-limit:]
    events: List[Dict[str, Any]] = []
    for line in tail:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _build_trace_summary(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    tool_calls = 0
    tool_errors = 0
    tools: Dict[str, int] = {}
    for event in events:
        if event.get("event_type") == "tool_start":
            tool_calls += 1
            tool_name = str(event.get("tool_name") or "unknown_tool")
            tools[tool_name] = tools.get(tool_name, 0) + 1
        elif event.get("event_type") == "tool_error":
            tool_errors += 1
    return {
        "event_count": len(events),
        "tool_call_count": tool_calls,
        "tool_error_count": tool_errors,
        "tools": tools,
        "last_event": events[-1] if events else None,
    }


def _required_skill_tools() -> List[str]:
    return [
        "parse_documents",
        "generate_text_with_llm",
        "save_posts_to_db",
        "get_campaign_posts",
    ]


def _missing_required_tools(events: List[Dict[str, Any]]) -> List[str]:
    called = {
        str(e.get("tool_name"))
        for e in events
        if e.get("event_type") == "tool_start" and e.get("tool_name")
    }
    return [name for name in _required_skill_tools() if name not in called]

# ─────────────────────────── Tools（固定工具集）────────────────────────────────
#
# 这些工具始终绑定给 Agent，不随 Skill 改变。
# Skills 的 allowed-tools frontmatter 只是文档性描述，Agent 会自主决定调用哪些工具。

BASE_TOOLS = [
    parse_documents,         # pandoc 批量解析文档
    generate_text_with_llm,  # 调用 LLM 生成文本（品牌提取、帖子写作等）
    save_posts_to_db,        # 将帖子存入数据库排期队列
    get_campaign_posts,      # 查询 campaign 已生成的帖子
]


# ─────────────────────────── LLM 工厂 ────────────────────────────────────────

def _build_llm() -> ChatOpenAI:
    """构建 LLM 实例，优先使用 OpenRouter，回退 OpenAI。"""
    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    if openrouter_key:
        return ChatOpenAI(
            model=os.getenv("SOCIAL_AGENT_MODEL", "anthropic/claude-4.6-sonnet"),
            openai_api_key=openrouter_key,
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.7,
        )
    return ChatOpenAI(
        model=os.getenv("SOCIAL_AGENT_MODEL", "anthropic/claude-4.6-sonnet"),
        temperature=0.7,
    )


# ─────────────────────────── Backend 工厂 ─────────────────────────────────────

def _build_agent_backend(workspace_root: Path):
    """
    构建 deepagents backend。

    默认优先 sandbox（LocalShellBackend），失败时自动回退 FilesystemBackend，
    保证线上可运行性。
    """
    backend_mode = os.getenv("SOCIAL_AGENT_BACKEND", "sandbox").strip().lower()
    root_dir = str(workspace_root)
    if backend_mode in {"sandbox", "local_shell"}:
        try:
            from deepagents.backends import LocalShellBackend

            return LocalShellBackend(
                root_dir=root_dir,
                env={"PATH": os.getenv("SOCIAL_AGENT_PATH", "/usr/local/bin:/usr/bin:/bin")},
            )
        except Exception:
            pass

    from deepagents.backends import FilesystemBackend

    return FilesystemBackend(root_dir=root_dir, virtual_mode=True)


# ─────────────────────────── create_deep_agent 工厂 ──────────────────────────

def build_deep_agent(workspace_root: Path, thread_id: Optional[str] = None):
    """
    使用 create_deep_agent 创建深度 Agent。

    关键参数：
    - tools       = BASE_TOOLS（固定工具集）
    - backend     = FilesystemBackend(root_dir=workspace_root)
                    让 Agent 仅访问当前用户的工作空间
    - skills      = [PROJECT_ROOT / "skills"]
                    使用项目级技能目录，但不暴露整个项目文件树给 Agent
                    create_deep_agent 自动扫描各子目录的 SKILL.md frontmatter，
                    在收到任务时按需加载完整规范（渐进式披露）
    - checkpointer = MemorySaver()（用于 human-in-the-loop 和状态持久化）

    不需要也不应该手动加载 skills.md 或注入 system_prompt——
    deepagents 的 Skills 机制已全权负责这一过程。
    """
    llm = _build_llm()
    checkpointer = MemorySaver()
    backend = _build_agent_backend(workspace_root=workspace_root)
    skills_dir = PROJECT_ROOT / "skills"

    agent = create_deep_agent(
        model=llm,
        tools=BASE_TOOLS,
        backend=backend,
        skills=[str(skills_dir)],
        checkpointer=checkpointer,
        system_prompt=(
            "你是一个社媒内容自动化 Agent。"
            "你有一套工具集可以解压文件、解析文档、生成文字内容、保存帖子到数据库。"
            "根据用户的任务描述，检查可用的 Skills 规范，按规范指导完成工作。"
        ),
    )
    return agent


def _langsmith_enabled() -> bool:
    """是否启用 LangSmith 追踪。"""
    api_key = (os.getenv("LANGSMITH_API_KEY") or "").strip()
    if not api_key:
        return False

    # 兼容 LangChain 不同版本的 tracing 开关。
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
    os.environ.setdefault("LANGSMITH_ENDPOINT", os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com"))
    os.environ.setdefault("LANGSMITH_PROJECT", os.getenv("LANGSMITH_PROJECT", "seo-workflow-social-agent"))
    return True


def _invoke_config(campaign_id: int, callback: AgentTraceCallbackHandler) -> Dict[str, Any]:
    """构造 agent.invoke 配置，包含本地 trace 与 LangSmith 元数据。"""
    return {
        "configurable": {"thread_id": f"campaign-{campaign_id}"},
        "callbacks": [callback],
        "run_name": "social_campaign_run",
        "tags": ["social-agent", "deepagents", f"campaign:{campaign_id}"],
        "metadata": {
            "campaign_id": campaign_id,
            "component": "social_agent",
            "skills_dir": "skills/social_media_campaign",
        },
    }


# ─────────────────────────── 后台任务 ────────────────────────────────────────

async def _run_campaign_agent(
    campaign_id: int,
    archive_path: str,
    target_platforms: str,
    start_date: str = None,
) -> None:
    """
    在后台线程中运行 Deep Agent，处理素材包并生成/排期帖子。

    Agent 会：
    1. 在 skills/ 中找到匹配的 SKILL.md（social_media_campaign）
    2. 读取 SKILL.md 中的完整指令
    3. 自主调用工具完成：解压 → 解析 → 提取品牌 → 生成帖子 → 存 DB
    """
    db = SessionLocal()
    campaign = db.query(SocialCampaign).filter(SocialCampaign.id == campaign_id).first()
    if not campaign:
        db.close()
        return
    trace_path = _reset_trace_file(
        campaign_id=campaign_id,
        user_id=campaign.user_id,
        organization_id=campaign.organization_id,
    )
    callback = AgentTraceCallbackHandler(campaign_id=campaign_id, trace_path=trace_path)

    def _log(msg: str) -> None:
        _append_campaign_log(db, campaign, msg)

    def _is_stopped() -> bool:
        db.refresh(campaign)
        return campaign.status == "stopped"

    try:
        if _is_stopped():
            callback.log_event("campaign_stopped", {"reason": "stopped_before_start"})
            return
        campaign.status = "running"
        db.commit()
        _log("Deep Agent 启动（skills/social_media_campaign/SKILL.md 将被按需加载）")
        ls_enabled = _langsmith_enabled()
        _log(f"LangSmith tracing: {'enabled' if ls_enabled else 'disabled (missing LANGSMITH_API_KEY)'}")
        effective_start_date = _resolve_start_date_iso(start_date)
        callback.log_event(
            "campaign_start",
            {
                "archive_path": archive_path,
                "target_platforms": target_platforms,
                "start_date": effective_start_date,
                "backend_mode": os.getenv("SOCIAL_AGENT_BACKEND", "sandbox"),
                "langsmith_enabled": ls_enabled,
            },
        )

        workspace_root = _tenant_workspace_root(user_id=campaign.user_id, organization_id=campaign.organization_id)
        workspace_root.mkdir(parents=True, exist_ok=True)
        agent = build_deep_agent(workspace_root=workspace_root, thread_id=f"campaign-{campaign_id}")

        start_date_info = f"\n- 排期起始时间: {effective_start_date}"
        user_message = (
            f"请处理用户上传的素材包并完成社媒内容生成任务。\n\n"
            f"- 素材包路径（绝对路径）: {archive_path}\n"
            f"- campaign_id: {campaign_id}\n"
            f"- 目标平台: {target_platforms}{start_date_info}\n\n"
            f"请参考相关的 skill 规范完成全链路工作：解压素材包、解析文档、提取品牌信息、"
            f"先调用 get_campaign_posts 查看当前已有帖子标题，确保新输出标题不冲突，"
            f"然后生成至少14条帖子并在30天窗口内排期。每条帖子必须包含 title、post_type、platform、content、scheduled_at。"
            f"post_type 只能是 产品、案例、公司文化、公司介绍、展会、其他 之一。"
            f"注意每个平台都要各自相对均匀分布，不要把不同平台串行挤在前几天。最后保存到数据库排期队列。"
        )

        result = await asyncio.to_thread(
            agent.invoke,
            {"messages": [{"role": "user", "content": user_message}]},
            _invoke_config(campaign_id=campaign_id, callback=callback),
        )

        # 提取 Agent 最终输出
        output = ""
        if isinstance(result, dict):
            messages = result.get("messages", [])
            if messages:
                last = messages[-1]
                output = getattr(last, "content", str(last))
            else:
                output = str(result)

        if _is_stopped():
            _log("检测到人工终止，已跳过后续收尾。")
            callback.log_event("campaign_stopped", {"reason": "stopped_after_agent_invoke"})
            return

        _log(f"Agent 完成:\n{output[:2000]}")
        trace_events = _load_trace_events(
            campaign_id=campaign_id,
            user_id=campaign.user_id,
            organization_id=campaign.organization_id,
            limit=1000,
        )
        missing_tools = _missing_required_tools(trace_events)
        if missing_tools:
            _log(f"检测到未覆盖工具: {', '.join(missing_tools)}，启动补齐验证阶段")
            callback.log_event("skill_gap_detected", {"missing_tools": missing_tools})
            remediation_prompt = (
                "你在上一轮执行中未完整遵循 skill 的工具闭环。\n"
                f"缺失工具: {', '.join(missing_tools)}\n"
                "请立即补齐这些工具调用并输出简短验证结论。\n"
                f"campaign_id={campaign_id}。\n"
                "若 save_posts_to_db 已经执行成功，请勿重复写入帖子。"
            )
            await asyncio.to_thread(
                agent.invoke,
                {"messages": [{"role": "user", "content": remediation_prompt}]},
                _invoke_config(campaign_id=campaign_id, callback=callback),
            )

        if _is_stopped():
            _log("检测到人工终止，已停止补齐后的收尾。")
            callback.log_event("campaign_stopped", {"reason": "stopped_after_remediation"})
            return

        latest_posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id == campaign_id).all()
        _log(f"落库帖子数: {len(latest_posts)}")
        callback.log_event(
            "campaign_done",
            {
                "post_count": len(latest_posts),
                "campaign_status": "done",
                "final_output_preview": _truncate_text(output, 2000),
            },
        )
        if _is_stopped():
            callback.log_event("campaign_stopped", {"reason": "stopped_before_finalize"})
            return
        campaign.status = "done"
        db.commit()

    except Exception as exc:
        try:
            db.refresh(campaign)
            if campaign.status == "stopped":
                callback.log_event("campaign_stopped", {"reason": "exception_after_stop", "error": _truncate_text(exc, 1200)})
                return
        except Exception:
            pass
        _log(f"Agent 错误: {exc}")
        callback.log_event("campaign_error", {"error": _truncate_text(exc, 2000)})
        campaign.status = "error"
        db.commit()
        raise
    finally:
        db.close()


# ─────────────────────────── FastAPI 路由 ────────────────────────────────────

@router.post("/campaigns/upload", summary="上传素材包并启动 Deep Agent")
async def upload_and_create_campaign(
    name: str,
    target_platforms: str = "linkedin",
    start_date: Optional[str] = None,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    上传素材压缩包（.zip / .tar.gz），创建 Campaign 并在后台启动 Deep Agent。

    Agent 会自动发现并加载 skills/social_media_campaign/SKILL.md，
    按其中的规范自主调用工具完成全链路工作：
      解压 → 解析文档 → 提取品牌信息 → 生成 7 条帖子 → 保存到数据库排期队列
    """
    await _stop_active_campaigns_for_scope(
        db=db,
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
    )
    shared_material_path, _workspace_root, workspace_material_path = await _prepare_user_workspace_material(
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
        source_filename=file.filename or "upload.zip",
        source_bytes=await file.read(),
    )

    campaign = SocialCampaign(
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
        name=name,
        status="pending",
        target_platforms=target_platforms,
        material_dir=str(shared_material_path),
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)

    job_id = await _enqueue_campaign_agent_job(
        campaign_id=campaign.id,
        archive_path=str(workspace_material_path),
        target_platforms=target_platforms,
        start_date=start_date,
    )

    return {
        "campaign_id": campaign.id,
        "status": "pending",
        "job_id": job_id,
        "message": "素材包已上传，Deep Agent 正在后台处理。通过 GET /campaigns/{id} 查询进度。",
    }


@router.post("/campaigns/meco-demo", summary="使用 meco材料.zip 触发一键闭环测试")
async def create_meco_demo_campaign(
    target_platforms: str = "linkedin,twitter",
    name: str = "MECO Demo Campaign",
    start_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    使用仓库内置的 meco 材料包快速触发一次完整闭环：
    解压与解析 → 分析与写作 → 帖子落库排期。
    """
    meco_archive_path = _resolve_meco_archive_path()
    if not meco_archive_path.exists():
        raise HTTPException(
            status_code=404,
            detail=(
                "测试素材不存在，请设置 SOCIAL_AGENT_MECO_ARCHIVE 或使用 "
                "POST /api/social/campaigns/upload 上传 meco材料.zip。"
            ),
        )

    await _stop_active_campaigns_for_scope(
        db=db,
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
    )
    shared_material_path, _workspace_root, workspace_material_path = await _prepare_user_workspace_material(
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
        source_filename=meco_archive_path.name,
        source_path=meco_archive_path,
    )

    campaign = SocialCampaign(
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
        name=name,
        status="pending",
        target_platforms=target_platforms,
        material_dir=str(shared_material_path),
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)

    job_id = await _enqueue_campaign_agent_job(
        campaign_id=campaign.id,
        archive_path=str(workspace_material_path),
        target_platforms=target_platforms,
        start_date=start_date,
    )

    return {
        "campaign_id": campaign.id,
        "status": "pending",
        "job_id": job_id,
        "material": str(meco_archive_path),
        "message": "MECO 闭环测试已启动，可通过 GET /api/social/campaigns/{id} 追踪进度。",
    }


@router.post("/campaigns/{campaign_id}/stop", summary="手动终止 Campaign")
async def stop_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaign = (
        db.query(SocialCampaign)
        .filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == current_user.id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign 不存在")

    if campaign.status in {"done", "error", "stopped"}:
        return {"campaign_id": campaign.id, "status": campaign.status, "message": "Campaign 当前已处于终态"}

    cancel_result = await asyncio.to_thread(_cancel_campaign_job_sync, campaign.id)
    campaign.status = "stopped"
    db.commit()
    _append_campaign_log(db, campaign, "任务已被手动终止")

    return {
        "campaign_id": campaign.id,
        "status": campaign.status,
        "queue": _get_campaign_job_status_now(campaign.id),
        "cancel_result": cancel_result,
    }


@router.get("/campaigns/{campaign_id}", summary="查询 Campaign 状态和帖子")
def get_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """查询 Campaign 的 Agent 执行状态、日志和生成的帖子。"""
    campaign = (
        db.query(SocialCampaign)
        .filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == current_user.id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign 不存在")
    trace_events = _load_trace_events(
        campaign_id=campaign.id,
        user_id=campaign.user_id,
        organization_id=campaign.organization_id,
        limit=300,
    )
    trace_summary = _build_trace_summary(trace_events)

    queue_status = _get_campaign_job_status_now(campaign_id=campaign.id)
    return {
        "id": campaign.id,
        "name": campaign.name,
        "status": campaign.status,
        "queue": queue_status,
        "target_platforms": campaign.target_platforms,
        "agent_log": campaign.agent_log,
        "trace_summary": trace_summary,
        "posts": [
            {
                "id": p.id,
                "title": p.title,
                "post_type": p.post_type,
                "platform": p.platform,
                "content": p.content,
                "status": p.status,
                "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
            }
            for p in campaign.posts
        ],
        "created_at": campaign.created_at.isoformat(),
    }


@router.get("/campaigns/{campaign_id}/trace", summary="查询 Agent 执行轨迹（工具调用可视化数据）")
def get_campaign_trace(
    campaign_id: int,
    limit: int = 500,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaign = (
        db.query(SocialCampaign)
        .filter(SocialCampaign.id == campaign_id, SocialCampaign.user_id == current_user.id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign 不存在")

    safe_limit = max(1, min(limit, 2000))
    events = _load_trace_events(
        campaign_id=campaign.id,
        user_id=campaign.user_id,
        organization_id=campaign.organization_id,
        limit=safe_limit,
    )
    return {
        "campaign_id": campaign.id,
        "status": campaign.status,
        "trace_path": str(
            _trace_file_path(
                campaign_id=campaign.id,
                user_id=campaign.user_id,
                organization_id=campaign.organization_id,
            )
        ),
        "summary": _build_trace_summary(events),
        "events": events,
    }


@router.get("/campaigns", summary="列出所有 Campaign")
def list_campaigns(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaigns = (
        db.query(SocialCampaign)
        .filter(SocialCampaign.user_id == current_user.id)
        .order_by(SocialCampaign.created_at.desc())
        .all()
    )
    return {
        "campaigns": [
            {
                "id": c.id,
                "name": c.name,
                "status": c.status,
                "queue": _get_campaign_job_status_now(c.id),
                "target_platforms": c.target_platforms,
                "post_count": len(c.posts),
                "created_at": c.created_at.isoformat(),
            }
            for c in campaigns
        ]
    }


# ─────────────────────────── Skills 管理 API ─────────────────────────────────

@router.get("/skills", summary="列出可用的 Skills（Agent 可按需加载的技能规范）")
def list_skills() -> Dict[str, Any]:
    """
    扫描 skills/ 目录，列出所有遵循 Agent Skills 规范的 SKILL.md 包。

    每个 SKILL.md 包含：
    - frontmatter: name / description / allowed-tools 等元数据
    - 正文: Agent 收到匹配任务时会读取的完整执行规范

    这些文件由 create_deep_agent(skills=["./skills/"]) 自动扫描，
    无需手动加载。
    """
    skills_dir = PROJECT_ROOT / "skills"
    if not skills_dir.exists():
        return {"skills": [], "count": 0}

    result = []
    for skill_dir in sorted(skills_dir.iterdir()):
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        frontmatter = _parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        result.append({
            "name": frontmatter.get("name", skill_dir.name),
            "description": frontmatter.get("description", ""),
            "allowed_tools": frontmatter.get("allowed-tools", ""),
            "directory": skill_dir.name,
            "path": str(skill_md.relative_to(PROJECT_ROOT)),
        })

    return {"skills": result, "count": len(result)}


@router.get("/skills/{skill_name}", summary="查看指定 SKILL.md 的完整内容")
def get_skill_detail(skill_name: str) -> Dict[str, Any]:
    """返回指定 skill 的 SKILL.md 全文（frontmatter + 执行规范正文）。"""
    skill_md = PROJECT_ROOT / "skills" / skill_name / "SKILL.md"
    if not skill_md.exists():
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' 不存在")

    content = skill_md.read_text(encoding="utf-8")
    frontmatter = _parse_frontmatter(content)
    return {
        "name": skill_name,
        "frontmatter": frontmatter,
        "content": content,
        "path": str(skill_md.relative_to(PROJECT_ROOT)),
    }


@router.post("/skills/upload", summary="上传新的 Skill 包（zip 内含 SKILL.md）")
async def upload_skill(
    skill_zip: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    上传一个 zip 文件来注册新的 Skill 规范。

    zip 包内必须包含 SKILL.md（遵循 Agent Skills 规范，有 YAML frontmatter）。
    上传后 skill 即刻可用（下一次 build_deep_agent() 会自动扫描到）。

    zip 包结构示例：
        my_skill.zip
        ├── SKILL.md         ← 必须
        └── template.md      ← 可选（SKILL.md 中可引用）
    """
    zip_bytes = await skill_zip.read()
    tmp_zip = Path(tempfile.mktemp(suffix=".zip"))
    tmp_zip.write_bytes(zip_bytes)

    try:
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            names = zf.namelist()
            skill_md_names = [n for n in names if n.endswith("SKILL.md")]
            if not skill_md_names:
                raise HTTPException(status_code=400, detail="zip 包中未找到 SKILL.md 文件")

            # 读取 SKILL.md 中的 name frontmatter 确定目录名
            skill_md_content = zf.read(skill_md_names[0]).decode("utf-8")
            frontmatter = _parse_frontmatter(skill_md_content)
            skill_name = frontmatter.get("name") or Path(skill_zip.filename or "custom").stem

            # 解压到 skills/<skill_name>/
            dest = PROJECT_ROOT / "skills" / skill_name
            dest.mkdir(parents=True, exist_ok=True)
            for name in names:
                if name.startswith("/") or ".." in name:
                    continue
                # 去掉上层目录，直接提取到 dest
                rel = Path(name).name
                if not rel:
                    continue
                zf.extract(name, str(dest))

            # 确保 SKILL.md 在正确位置
            (dest / "SKILL.md").write_text(skill_md_content, encoding="utf-8")

        return {
            "status": "success",
            "skill_name": skill_name,
            "description": frontmatter.get("description", ""),
            "path": f"skills/{skill_name}/SKILL.md",
            "message": f"Skill '{skill_name}' 已成功安装，下次调用 /campaigns/upload 时 Agent 可自动使用。",
        }
    finally:
        tmp_zip.unlink(missing_ok=True)


# ─────────────────────────── 内部工具函数 ─────────────────────────────────────

def _parse_frontmatter(content: str) -> Dict[str, Any]:
    """解析 SKILL.md 的 YAML frontmatter（---...--- 块）。"""
    if not content.startswith("---"):
        return {}
    end = content.find("\n---", 3)
    if end == -1:
        return {}
    yaml_block = content[3:end].strip()
    result: Dict[str, Any] = {}
    for line in yaml_block.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            result[key.strip()] = value.strip()
    return result

from pydantic import BaseModel

class PostUpdateRequest(BaseModel):
    title: Optional[str] = None
    post_type: Optional[str] = None
    content: str
    scheduled_at: str

@router.get("/posts", summary="查询所有的帖子(用于日历视图)")
def list_all_posts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaigns = db.query(SocialCampaign).filter(SocialCampaign.user_id == current_user.id).all()
    campaign_ids = [c.id for c in campaigns]
    
    if not campaign_ids:
        return {"posts": []}
        
    posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id.in_(campaign_ids)).all()
    
    return {
        "posts": [
            {
                "id": p.id,
                "campaign_id": p.campaign_id,
                "campaign_name": next((c.name for c in campaigns if c.id == p.campaign_id), "Unknown"),
                "title": p.title,
                "post_type": p.post_type,
                "platform": p.platform,
                "content": p.content,
                "status": p.status,
                "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
            }
            for p in posts
        ]
    }

@router.put("/posts/{post_id}", summary="修改帖子内容和时间")
def update_post(
    post_id: int,
    req: PostUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    post = db.query(ScheduledPost).filter(ScheduledPost.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")
        
    campaign = db.query(SocialCampaign).filter(SocialCampaign.id == post.campaign_id, SocialCampaign.user_id == current_user.id).first()
    if not campaign:
        raise HTTPException(status_code=403, detail="无权修改该帖子")
        
    if req.title is not None:
        post.title = req.title.strip() or post.title
    if req.post_type is not None:
        allowed_post_types = {"产品", "案例", "公司文化", "公司介绍", "展会", "其他"}
        normalized_post_type = str(req.post_type).strip()
        if normalized_post_type not in allowed_post_types:
            raise HTTPException(status_code=422, detail="post_type 必须是 产品/案例/公司文化/公司介绍/展会/其他")
        post.post_type = normalized_post_type
    post.content = req.content
    try:
        dt = datetime.fromisoformat(req.scheduled_at.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        post.scheduled_at = dt
    except Exception:
        raise HTTPException(status_code=422, detail="scheduled_at 必须是 ISO 8601 时间格式")
        
    db.commit()
    
    return {"status": "success"}


@router.delete("/posts/{post_id}", summary="删除帖子")
def delete_post(
    post_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    post = db.query(ScheduledPost).filter(ScheduledPost.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")

    campaign = db.query(SocialCampaign).filter(SocialCampaign.id == post.campaign_id, SocialCampaign.user_id == current_user.id).first()
    if not campaign:
        raise HTTPException(status_code=403, detail="无权删除该帖子")

    db.delete(post)
    db.commit()
    return {"status": "success", "post_id": post_id}
