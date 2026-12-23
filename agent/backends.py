"""原生 DeepAgents Backend 与文件权限配置。

- `/user/`      -> StoreBackend（按 rt.context['user_id'] 隔离的长期文件，存 PostgresStore）
- `/drafts/`    -> StateBackend（会话级临时草稿，随 checkpointer 持久化）
- `/skills/...` -> 镜像内只读 FilesystemBackend 挂载两个版本化 Skill
- 其余默认      -> StateBackend，但 permissions 禁止写入 /skills 与除 /user、/drafts 外的任意路径
"""

import os
from pathlib import Path
from typing import Optional

from deepagents import FilesystemPermission
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend, StoreBackend
from langgraph.store.base import BaseStore

from agent.context import context_user_id

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILLS_ROOT = Path(os.getenv("AGENT_SKILLS_DIR", str(PROJECT_ROOT / "skills")))

FILESYSTEM_PERMISSIONS = [
    # 首条命中生效：先禁 skills 写，再放开 /user 与 /drafts 写，最后兜底禁掉其余一切写路径
    FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny"),
    FilesystemPermission(operations=["write"], paths=["/user/**", "/drafts/**"], mode="allow"),
    FilesystemPermission(operations=["write"], paths=["/**"], mode="deny"),
]


def build_backend(
    *,
    skills_root: Optional[Path] = None,
    store: Optional[BaseStore] = None,
) -> CompositeBackend:
    root = Path(skills_root or DEFAULT_SKILLS_ROOT)
    seo_dir = root / "seo_writing"
    social_dir = root / "social_media"
    if not (seo_dir / "SKILL.md").is_file():
        raise FileNotFoundError(f"Missing seo_writing SKILL.md under {seo_dir}")
    if not (social_dir / "SKILL.md").is_file():
        raise FileNotFoundError(f"Missing social_media SKILL.md under {social_dir}")

    store_kwargs = {"store": store} if store is not None else {}
    return CompositeBackend(
        default=StateBackend(),
        routes={
            "/user/": StoreBackend(
                namespace=lambda rt: (str(context_user_id(rt)), "files"),
                **store_kwargs,
            ),
            "/skills/seo-writing/": FilesystemBackend(root_dir=str(seo_dir), virtual_mode=True),
            "/skills/social-media/": FilesystemBackend(root_dir=str(social_dir), virtual_mode=True),
        },
    )
