"""
文件操作工具集
==============
Agent 用于处理文件系统的原子工具：解压、列目录、读文件。
"""

import json
import os
import tarfile
import tempfile
import zipfile
from pathlib import Path

from langchain_core.tools import tool


@tool
def extract_archive(file_path: str) -> str:
    """
    解压 .tar / .tar.gz / .tgz / .zip 压缩包到临时目录。
    返回解压后的目录路径和文件列表（JSON 字符串）。

    参数:
      file_path: 压缩包文件的绝对路径
    """
    src = Path(file_path.strip())
    if not src.exists():
        return json.dumps({"error": f"文件不存在: {file_path}"}, ensure_ascii=False)

    safe_stem = src.stem.replace(".", "_")[:32]
    dest = Path(tempfile.gettempdir()) / f"agent_extract_{safe_stem}"
    dest.mkdir(parents=True, exist_ok=True)

    try:
        name_lower = src.name.lower()
        if name_lower.endswith((".tar.gz", ".tgz", ".tar.bz2", ".tar")):
            with tarfile.open(src) as tf:
                safe_members = [
                    m for m in tf.getmembers()
                    if not (m.name.startswith("/") or ".." in m.name)
                ]
                tf.extractall(dest, members=safe_members)
        elif name_lower.endswith(".zip"):
            with zipfile.ZipFile(src, "r") as zf:
                safe_names = [n for n in zf.namelist() if not (n.startswith("/") or ".." in n)]
                for name in safe_names:
                    zf.extract(name, dest)
        else:
            return json.dumps({"error": f"不支持的格式: {src.suffix}"}, ensure_ascii=False)

        all_files = [str(f.relative_to(dest)) for f in dest.rglob("*") if f.is_file()]
        return json.dumps({
            "directory": str(dest),
            "file_count": len(all_files),
            "files": all_files[:30],
        }, ensure_ascii=False)

    except Exception as exc:
        return json.dumps({"error": f"解压失败: {exc}"}, ensure_ascii=False)


@tool
def list_directory(directory: str) -> str:
    """
    列出指定目录下的文件和子目录（最多显示 50 条）。
    返回 JSON 字符串，包含文件名、类型和大小。

    参数:
      directory: 目录路径
    """
    d = Path(directory.strip())
    if not d.exists():
        return json.dumps({"error": f"目录不存在: {directory}"}, ensure_ascii=False)

    items = []
    for p in sorted(d.iterdir())[:50]:
        items.append({
            "name": p.name,
            "type": "dir" if p.is_dir() else "file",
            "size": p.stat().st_size if p.is_file() else None,
        })

    return json.dumps({"directory": str(d), "items": items}, ensure_ascii=False)


@tool
def read_file_content(file_path: str, max_chars: int = 8000) -> str:
    """
    读取指定文件的文本内容（纯文本/markdown/txt 等）。
    返回文件内容字符串，超出 max_chars 时截断并提示。

    参数:
      file_path: 文件路径
      max_chars: 最大读取字符数，默认 8000
    """
    p = Path(file_path.strip())
    if not p.exists():
        return f"[错误] 文件不存在: {file_path}"
    if not p.is_file():
        return f"[错误] 不是文件: {file_path}"

    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"[错误] 读取失败: {exc}"

    if len(content) > max_chars:
        return content[:max_chars] + f"\n\n[...内容已截断，原始长度 {len(content)} 字符...]"
    return content
