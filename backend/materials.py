"""素材安全解析与入库：写入用户命名空间 BaseStore，不依赖共享磁盘目录。"""

import io
import re
import tarfile
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from langgraph.store.base import BaseStore
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.db.models import User
from backend.store_provider import get_business_store
from backend.tools.doc_tools import SUPPORTED_EXTENSIONS, _parse_single

MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024
MAX_ARCHIVE_FILES = 200


def _safe_relative_name(raw_name: str) -> str | None:
    name = (raw_name or "").replace("\\", "/").strip()
    if not name or name.endswith("/"):
        return None
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts:
        return None
    # 拒绝 Windows 盘符路径
    if p.parts and re.match(r"^[A-Za-z]:", p.parts[0]):
        return None
    return str(p)


def _extract_archive_to_dir(stream: BinaryIO, suffix_hint: str, dest: Path) -> list[Path]:
    lower = suffix_hint.lower()
    extracted: list[Path] = []
    total_bytes = 0

    if lower.endswith((".tar.gz", ".tgz", ".tar", ".tar.bz2")):
        with tarfile.open(fileobj=stream, mode="r:*") as tf:
            members = tf.getmembers()
            safe_members = []
            for m in members:
                rel = _safe_relative_name(m.name)
                if rel is None:
                    continue
                if m.isdir():
                    continue
                if not (m.isfile() and Path(rel).suffix.lower() in SUPPORTED_EXTENSIONS):
                    continue
                m.name = rel
                total_bytes += m.size
                if total_bytes > MAX_UNCOMPRESSED_BYTES or len(safe_members) >= MAX_ARCHIVE_FILES:
                    raise HTTPException(status_code=413, detail="Archive uncompressed content too large")
                safe_members.append(m)
            tf.extractall(dest, members=safe_members, filter="data")
            extracted = [dest / m.name for m in safe_members]
    else:
        with zipfile.ZipFile(stream, "r") as zf:
            infos = zf.infolist()
            safe_infos = []
            for info in infos:
                rel = _safe_relative_name(info.filename)
                if rel is None:
                    continue
                # 跳过符号链接与不可解析扩展名
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    continue
                if Path(rel).suffix.lower() not in SUPPORTED_EXTENSIONS:
                    continue
                total_bytes += info.file_size
                if total_bytes > MAX_UNCOMPRESSED_BYTES or len(safe_infos) >= MAX_ARCHIVE_FILES:
                    raise HTTPException(status_code=413, detail="Archive uncompressed content too large")
                safe_infos.append((info, rel))
            for info, rel in safe_infos:
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(info))
                extracted.append(target)
    return extracted


def ingest_material_bytes(
    *,
    user_id: int,
    filename: str,
    data: bytes,
    store: BaseStore,
) -> dict[str, Any]:
    """把压缩包或单文档解析为文本并写入 `(str(user_id), "materials")` Store 命名空间。"""
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload")
    if len(data) > MAX_ARCHIVE_BYTES:
        raise HTTPException(status_code=413, detail="Upload exceeds 50MB limit")

    safe_name = PurePosixPath((filename or "upload").replace("\\", "/")).name or "upload"
    batch_id = uuid.uuid4().hex[:12]
    docs: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix=f"mat_{user_id}_") as tmpdir:
        tmp_path = Path(tmpdir)
        lower = safe_name.lower()
        if lower.endswith((".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2")):
            files = _extract_archive_to_dir(io.BytesIO(data), safe_name, tmp_path)
        else:
            ext = Path(safe_name).suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")
            p = tmp_path / safe_name
            p.write_bytes(data)
            files = [p]

        for f in sorted(files):
            text, parser_name = _parse_single(f)
            if not text.strip():
                continue
            rel = f.relative_to(tmp_path).as_posix()
            key = f"{batch_id}/{rel}"
            store.put(
                (str(user_id), "materials"),
                key=key,
                value={
                    "filename": f.name,
                    "relpath": rel,
                    "content": text,
                    "char_count": len(text),
                    "parser": parser_name,
                    "batch_id": batch_id,
                },
            )
            docs.append({"doc_key": key, "filename": f.name, "char_count": len(text), "parser": parser_name})

    return {"batch_id": batch_id, "parsed_count": len(docs), "documents": docs}


router = APIRouter(prefix="/api/materials", tags=["materials"])


@router.post("/upload")
async def upload_materials(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    store: BaseStore = Depends(get_business_store),
):
    data = await file.read()
    return ingest_material_bytes(
        user_id=current_user.id,
        filename=file.filename or "upload.zip",
        data=data,
        store=store,
    )


@router.get("")
def list_materials_endpoint(
    current_user: User = Depends(get_current_user),
    store: BaseStore = Depends(get_business_store),
):
    items = store.search((str(current_user.id), "materials"), limit=200)
    return {
        "materials": [
            {
                "doc_key": it.key,
                "filename": (it.value or {}).get("filename"),
                "char_count": (it.value or {}).get("char_count"),
                "batch_id": (it.value or {}).get("batch_id"),
            }
            for it in items
        ]
    }
