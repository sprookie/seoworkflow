"""
文档解析工具集
==============
使用 pandoc 或内置方案将富文本格式文档转换为纯文本。
"""

import json
import subprocess
from pathlib import Path

from langchain_core.tools import tool

SUPPORTED_EXTENSIONS = {".docx", ".pdf", ".md", ".txt", ".html", ".htm", ".rst", ".rtf", ".odt"}


@tool
def parse_documents(directory: str) -> str:
    """
    递归扫描目录，将 .docx / .pdf / .md / .txt / .html 等文档解析为纯文本。
    优先使用 pandoc，回退到内置解析器。
    返回 JSON 字符串，包含合并后的文本内容。

    参数:
      directory: 包含文档文件的目录路径
    """
    doc_dir = Path(directory.strip())
    if not doc_dir.exists():
        return json.dumps({"error": f"目录不存在: {directory}"}, ensure_ascii=False)

    doc_files = [
        f for f in doc_dir.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not doc_files:
        return json.dumps({"error": "未找到支持的文档文件"}, ensure_ascii=False)

    segments = []
    errors = []

    for f in sorted(doc_files):
        rel = f.relative_to(doc_dir)
        text = _parse_single(f)
        if text:
            segments.append(f"=== {rel} ===\n{text}")
        else:
            errors.append(str(rel))

    combined = "\n\n".join(segments)

    return json.dumps({
        "file_count": len(doc_files),
        "parsed_count": len(doc_files) - len(errors),
        "content": combined[:40000],
        "content_length": len(combined),
        "parse_errors": errors,
    }, ensure_ascii=False)


def _parse_single(path: Path) -> str:
    ext = path.suffix.lower()

    if ext in {".txt", ".md", ".rst"}:
        return path.read_text(encoding="utf-8", errors="replace")

    if ext in {".html", ".htm"}:
        return _parse_html(path)

    # 优先用 pandoc
    result = _try_pandoc(path)
    if result:
        return result

    # 回退 .docx
    if ext == ".docx":
        return _parse_docx_fallback(path)

    return ""


def _try_pandoc(path: Path) -> str:
    try:
        r = subprocess.run(
            ["pandoc", str(path), "-t", "plain", "--wrap=none"],
            capture_output=True, text=True, timeout=30,
        )
        if r.returncode == 0:
            return r.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return ""


def _parse_html(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        return soup.get_text(separator="\n")
    except ImportError:
        return raw


def _parse_docx_fallback(path: Path) -> str:
    try:
        import docx
        doc = docx.Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception:
        return ""
