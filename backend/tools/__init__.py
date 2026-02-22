"""
backend/tools — Agent 基础工具集
==================================

这里是 Agent 能调用的全部"能力"（Tools），与 Skills 完全不同：

  Tools  = Agent 的手（能做什么）
  Skills = Agent 的脑（怎么做、按什么规范做）

每个 @tool 函数是独立、可复用的原子能力，Agent 在运行时自主决定调用顺序。
"""

from backend.tools.file_tools import (
    extract_archive,
    list_directory,
    read_file_content,
)
from backend.tools.doc_tools import parse_documents
from backend.tools.content_tools import generate_text_with_llm
from backend.tools.publish_tools import save_posts_to_db, get_campaign_posts

__all__ = [
    "extract_archive",
    "list_directory",
    "read_file_content",
    "parse_documents",
    "generate_text_with_llm",
    "save_posts_to_db",
    "get_campaign_posts",
]
