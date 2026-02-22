"""
Social Media Campaign — Deep Agent
=====================================

架构说明
--------
本模块使用 LangChain deepagents 的 create_deep_agent 构建社媒内容自动化 Agent。

  Tools（工具）= Agent 能调用的原子函数，定义在 backend/tools/，绑定到 Agent。
                 功能：解压文件 / 列目录 / 读文件 / 解析文档 / LLM 生成 / 存帖子 / 查帖子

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
import os
import tempfile
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import Organization, ScheduledPost, SocialCampaign, User
from backend.db.session import get_db
from backend.org import get_current_org
from backend.tools import (
    extract_archive,
    generate_text_with_llm,
    get_campaign_posts,
    list_directory,
    parse_documents,
    read_file_content,
    save_posts_to_db,
)

router = APIRouter(prefix="/api/social", tags=["social_agent"])

# 项目根目录（deepagents FilesystemBackend 的 root_dir）
PROJECT_ROOT = Path(__file__).parent.parent.resolve()

# ─────────────────────────── Tools（固定工具集）────────────────────────────────
#
# 这些工具始终绑定给 Agent，不随 Skill 改变。
# Skills 的 allowed-tools frontmatter 只是文档性描述，Agent 会自主决定调用哪些工具。

BASE_TOOLS = [
    extract_archive,         # 解压 .zip / .tar.gz 素材包
    list_directory,          # 列出目录内容（了解素材结构）
    read_file_content,       # 读取单个文件文本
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
            model=os.getenv("SOCIAL_AGENT_MODEL", "openai/gpt-4o-mini"),
            openai_api_key=openrouter_key,
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.7,
        )
    return ChatOpenAI(
        model=os.getenv("SOCIAL_AGENT_MODEL", "gpt-4o-mini"),
        temperature=0.7,
    )


# ─────────────────────────── create_deep_agent 工厂 ──────────────────────────

def build_deep_agent(thread_id: Optional[str] = None):
    """
    使用 create_deep_agent 创建深度 Agent。

    关键参数：
    - tools       = BASE_TOOLS（固定工具集）
    - backend     = FilesystemBackend(root_dir=PROJECT_ROOT)
                    让 Agent 访问本地磁盘，读取解压后的素材文件
    - skills      = ["./skills/"]
                    相对于 root_dir 的 Skills 目录；
                    create_deep_agent 自动扫描各子目录的 SKILL.md frontmatter，
                    在收到任务时按需加载完整规范（渐进式披露）
    - checkpointer = MemorySaver()（用于 human-in-the-loop 和状态持久化）

    不需要也不应该手动加载 skills.md 或注入 system_prompt——
    deepagents 的 Skills 机制已全权负责这一过程。
    """
    llm = _build_llm()
    checkpointer = MemorySaver()

    agent = create_deep_agent(
        model=llm,
        tools=BASE_TOOLS,
        backend=FilesystemBackend(root_dir=str(PROJECT_ROOT), virtual_mode=True),
        skills=["./skills/"],       # 相对于 root_dir；deepagents 扫描 SKILL.md frontmatter
        checkpointer=checkpointer,
        system_prompt=(
            "你是一个社媒内容自动化 Agent。"
            "你有一套工具集可以解压文件、解析文档、生成文字内容、保存帖子到数据库。"
            "根据用户的任务描述，检查可用的 Skills 规范，按规范指导完成工作。"
        ),
    )
    return agent


# ─────────────────────────── 后台任务 ────────────────────────────────────────

async def _run_campaign_agent(
    campaign_id: int,
    archive_path: str,
    target_platforms: str,
    db: Session,
) -> None:
    """
    在后台线程中运行 Deep Agent，处理素材包并生成/排期帖子。

    Agent 会：
    1. 在 skills/ 中找到匹配的 SKILL.md（social_media_campaign）
    2. 读取 SKILL.md 中的完整指令
    3. 自主调用工具完成：解压 → 解析 → 提取品牌 → 生成帖子 → 存 DB
    """
    campaign = db.query(SocialCampaign).filter(SocialCampaign.id == campaign_id).first()
    if not campaign:
        return

    def _log(msg: str) -> None:
        ts = datetime.utcnow().strftime("%H:%M:%S")
        campaign.agent_log = (campaign.agent_log or "") + f"\n[{ts}] {msg}"
        db.commit()

    try:
        campaign.status = "running"
        db.commit()
        _log("Deep Agent 启动（skills/social_media_campaign/SKILL.md 将被按需加载）")

        agent = build_deep_agent(thread_id=f"campaign-{campaign_id}")

        user_message = (
            f"请处理用户上传的素材包并完成社媒内容生成任务。\n\n"
            f"- 素材包路径（绝对路径）: {archive_path}\n"
            f"- campaign_id: {campaign_id}\n"
            f"- 目标平台: {target_platforms}\n\n"
            f"请参考相关的 skill 规范完成全链路工作：解压素材包、解析文档、提取品牌信息、"
            f"生成一周帖子计划、保存到数据库排期队列。"
        )

        result = await asyncio.to_thread(
            agent.invoke,
            {"messages": [{"role": "user", "content": user_message}]},
            {"configurable": {"thread_id": f"campaign-{campaign_id}"}},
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

        _log(f"Agent 完成:\n{output[:2000]}")
        campaign.status = "done"
        db.commit()

    except Exception as exc:
        _log(f"Agent 错误: {exc}")
        campaign.status = "error"
        db.commit()
        raise


# ─────────────────────────── FastAPI 路由 ────────────────────────────────────

@router.post("/campaigns/upload", summary="上传素材包并启动 Deep Agent")
async def upload_and_create_campaign(
    name: str,
    target_platforms: str = "linkedin",
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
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
    upload_dir = Path(tempfile.gettempdir()) / "social_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "upload").suffix or ".zip"
    archive_path = upload_dir / f"{uuid.uuid4().hex}{suffix}"
    archive_path.write_bytes(await file.read())

    campaign = SocialCampaign(
        user_id=current_user.id,
        organization_id=current_org.id if current_org else None,
        name=name,
        status="pending",
        target_platforms=target_platforms,
        material_dir=str(archive_path),
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)

    background_tasks.add_task(
        _run_campaign_agent,
        campaign_id=campaign.id,
        archive_path=str(archive_path),
        target_platforms=target_platforms,
        db=db,
    )

    return {
        "campaign_id": campaign.id,
        "status": "pending",
        "message": "素材包已上传，Deep Agent 正在后台处理。通过 GET /campaigns/{id} 查询进度。",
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

    return {
        "id": campaign.id,
        "name": campaign.name,
        "status": campaign.status,
        "target_platforms": campaign.target_platforms,
        "agent_log": campaign.agent_log,
        "posts": [
            {
                "id": p.id,
                "platform": p.platform,
                "content": p.content,
                "status": p.status,
                "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
            }
            for p in campaign.posts
        ],
        "created_at": campaign.created_at.isoformat(),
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
