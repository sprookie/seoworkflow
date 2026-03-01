"""
文档解析工具集
==============
使用 pandoc 或内置方案将富文本格式文档转换为纯文本。
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

from langchain_core.tools import tool

SUPPORTED_EXTENSIONS = {
    ".doc",
    ".docx",
    ".epub",
    ".htm",
    ".html",
    ".ipynb",
    ".md",
    ".odt",
    ".pdf",
    ".pptx",
    ".rst",
    ".rtf",
    ".tex",
    ".txt",
    ".csv",
    ".tsv",
}
PANDOC_READABLE_EXTENSIONS = {
    ".docx",
    ".epub",
    ".htm",
    ".html",
    ".ipynb",
    ".md",
    ".odt",
    ".rst",
    ".rtf",
    ".tex",
    ".txt",
}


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

    segments: List[str] = []
    errors: List[str] = []
    parse_details: List[Dict[str, object]] = []

    for f in sorted(doc_files):
        rel = f.relative_to(doc_dir)
        text, parser_name = _parse_single(f)
        if text:
            segments.append(f"=== {rel} ===\n{text}")
            parse_details.append({
                "file": str(rel),
                "parser": parser_name,
                "char_count": len(text),
            })
        else:
            errors.append(str(rel))
            parse_details.append({
                "file": str(rel),
                "parser": "failed",
                "char_count": 0,
            })

    combined = "\n\n".join(segments)

    return json.dumps({
        "file_count": len(doc_files),
        "parsed_count": len(doc_files) - len(errors),
        "content": combined[:40000],
        "content_length": len(combined),
        "parse_errors": errors,
        "parse_details": parse_details,
    }, ensure_ascii=False)


def _parse_single(path: Path) -> Tuple[str, str]:
    ext = path.suffix.lower()

    if ext in {".txt", ".md", ".rst"}:
        return path.read_text(encoding="utf-8", errors="replace"), "text"

    if ext in {".html", ".htm"}:
        return _parse_html(path), "html"

    if ext in {".csv", ".tsv"}:
        return _parse_delimited(path), "tabular"

    if ext == ".pdf":
        pdf_text = _parse_pdf(path)
        if pdf_text:
            return pdf_text, "pdf"

    # 优先用 pandoc 处理复杂格式
    if ext in PANDOC_READABLE_EXTENSIONS:
        result = _try_pandoc(path)
        if result:
            return result, "pandoc"

    # 回退 .docx
    if ext == ".docx":
        fallback = _parse_docx_fallback(path)
        if fallback:
            return fallback, "docx-fallback"

    return "", "unknown"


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


def _parse_pdf(path: Path) -> str:
    pdftotext = _try_pdftotext(path)
    if pdftotext:
        return pdftotext
    return _parse_pdf_with_pypdf(path)


def _try_pdftotext(path: Path) -> str:
    try:
        r = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return ""


def _parse_pdf_with_pypdf(path: Path) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        chunks: List[str] = []
        for page in reader.pages:
            text = page.extract_text() or ""
            if text.strip():
                chunks.append(text)
        return "\n\n".join(chunks)
    except Exception:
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


def _parse_delimited(path: Path) -> str:
    sep = "," if path.suffix.lower() == ".csv" else "\t"
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines()
    if not lines:
        return ""
    header = lines[0]
    body_preview = lines[1:31]
    compact_rows = [re.sub(r"\s+", " ", row).strip() for row in body_preview]
    return f"[HEADER]\n{header}\n\n[ROWS]\n" + "\n".join(compact_rows)


def _parse_docx_fallback(path: Path) -> str:
    try:
        import docx
        doc = docx.Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception:
        return ""
