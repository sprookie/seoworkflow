import asyncio
import hashlib
import hmac
import json
import mimetypes
import os
import shutil
import tempfile
import time
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend import config
from backend.auth import get_current_user, get_current_user_from_cookie_or_header
from backend.config import (
    API_KEY,
    AWS_REGION,
    GENERATED_DIR,
    S3_BUCKET,
    S3_PRESIGN_EXPIRES_SECONDS,
    UPLOAD_DIR,
)
from backend.db.models import Image, User
from backend.db.session import get_db
from seoworkflow.utils.image_gen import generate_image

router = APIRouter()

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(GENERATED_DIR, exist_ok=True)

try:
    import boto3
except Exception:
    boto3 = None

_S3_CLIENT = None
_S3_ETAG_CACHE: dict[str, tuple[float, Optional[str]]] = {}

try:
    from PIL import Image as PILImage
except Exception:
    PILImage = None


def _s3_enabled() -> bool:
    return bool(S3_BUCKET and AWS_REGION and boto3)


def _get_s3_client():
    global _S3_CLIENT
    if _S3_CLIENT is not None:
        return _S3_CLIENT
    if not _s3_enabled():
        return None
    session = boto3.session.Session()
    creds = session.get_credentials()
    if not creds or not creds.access_key:
        raise RuntimeError("AWS credentials not configured for S3")
    _S3_CLIENT = session.client("s3", region_name=AWS_REGION)
    return _S3_CLIENT


def _s3_key_for_upload(user_id: int, filename: str) -> str:
    return f"user/{user_id}/upload/{filename}"


def _s3_key_for_generated(user_id: int, filename: str) -> str:
    return f"user/{user_id}/generated/{filename}"


def _basename(p: Optional[str]) -> str:
    return os.path.basename(p or "")


def _looks_like_s3_key(value: str) -> bool:
    if not value:
        return False
    if value.startswith("/"):
        return False
    if "://" in value:
        return False
    return "/" in value and not value.startswith("\\")


def _guess_content_type(filename: str) -> str:
    ct, _ = mimetypes.guess_type(filename)
    return ct or "application/octet-stream"


async def _download_s3_key_to_tempfile(key: str) -> str:
    client = _get_s3_client()
    if not client:
        raise HTTPException(status_code=500, detail="S3 not configured")
    base = _basename(key) or "image"
    safe_base = base.replace(os.sep, "_").replace("/", "_")
    tmp_dir = os.path.join(tempfile.gettempdir(), "seoworkflow_s3")
    os.makedirs(tmp_dir, exist_ok=True)
    local_path = os.path.join(tmp_dir, f"{uuid.uuid4().hex}_{safe_base}")

    def _do():
        client.download_file(S3_BUCKET, key, local_path)

    await asyncio.to_thread(_do)
    return local_path


def _presign_get_url(key: str) -> str:
    client = _get_s3_client()
    if not client:
        raise HTTPException(status_code=500, detail="S3 not configured")
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": S3_BUCKET, "Key": key},
        ExpiresIn=S3_PRESIGN_EXPIRES_SECONDS,
    )


def _s3_etag(key: str) -> Optional[str]:
    client = _get_s3_client()
    if not client:
        return None
    now = time.time()
    cached = _S3_ETAG_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    try:
        resp = client.head_object(Bucket=S3_BUCKET, Key=key)
        etag = resp.get("ETag")
        if isinstance(etag, str):
            etag = etag.strip().strip('"')
        else:
            etag = None
        _S3_ETAG_CACHE[key] = (now + 600.0, etag)
        return etag
    except Exception:
        _S3_ETAG_CACHE[key] = (now + 60.0, None)
        return None


def _average_hash_file(path: str, size: int = 8) -> Optional[str]:
    if not PILImage:
        return None
    try:
        img = PILImage.open(path)
        img = img.convert("L").resize((size, size))
        pixels = list(img.getdata())
        if not pixels:
            return None
        avg = sum(pixels) / float(len(pixels))
        bits = 0
        for p in pixels:
            bits = (bits << 1) | (1 if p >= avg else 0)
        width = size * size
        hex_len = (width + 3) // 4
        return f"{bits:0{hex_len}x}"
    except Exception:
        return None


class GenerateRequest(BaseModel):
    prompt: str
    model_name: Optional[str] = "google/gemini-3.1-flash-image-preview"
    input_images: Optional[List[str]] = []
    aspect_ratio: Optional[str] = None
    # 仅 /generate-internal 服务间调用允许指定 user_id；用户侧 /generate 强制忽略此字段
    user_id: Optional[int] = None


def _if_none_match_matches(if_none_match_value: Optional[str], etag: str) -> bool:
    if not if_none_match_value:
        return False
    if if_none_match_value.strip() == "*":
        return True
    parts = [p.strip() for p in if_none_match_value.split(",") if p.strip()]
    return etag in parts or f"W/{etag}" in parts


def _cache_headers(etag: str) -> dict:
    return {
        "ETag": etag,
        "Cache-Control": "private, max-age=0, must-revalidate",
        "Vary": "Authorization",
    }


@router.post("/upload")
async def upload_image(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ext = os.path.splitext(file.filename or "")[1].lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}:
            raise HTTPException(status_code=400, detail="Unsupported image extension")

        safe_filename = f"user_{current_user.id}_{uuid.uuid4().hex}{ext}"
        abs_path = None
        filepath_value = None

        client = _get_s3_client()
        if client:
            key = _s3_key_for_upload(current_user.id, safe_filename)
            content_type = file.content_type or _guess_content_type(safe_filename)

            def _do():
                try:
                    file.file.seek(0)
                except Exception:
                    pass
                client.upload_fileobj(file.file, S3_BUCKET, key, ExtraArgs={"ContentType": content_type})

            await asyncio.to_thread(_do)
            filepath_value = key
        else:
            file_path = os.path.join(UPLOAD_DIR, safe_filename)
            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
            abs_path = os.path.abspath(file_path)
            filepath_value = abs_path

        db_img = Image(
            filepath=filepath_value,
            prompt="User Upload",
            user_id=current_user.id,
        )
        db.add(db_img)
        db.commit()
        db.refresh(db_img)

        return {"filename": safe_filename, "filepath": filepath_value, "id": db_img.id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/generate")
async def generate(
    request: GenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not API_KEY:
        raise HTTPException(status_code=500, detail="API Key not configured on server")
    request.user_id = None  # 忽略任何客户端伪造的 user_id
    return await _generate_image_core(request, db, current_user)


@router.post("/generate-internal")
async def generate_internal(
    request: GenerateRequest,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Internal endpoint for service-to-service image generation. Uses dedicated INTERNAL_SERVICE_TOKEN."""
    internal_key = config.INTERNAL_SERVICE_TOKEN
    if not internal_key:
        raise HTTPException(status_code=503, detail="Internal service token is not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization.split(" ", 1)[1]
    if not hmac.compare_digest(token.encode("utf-8"), internal_key.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Invalid API key")
    if not API_KEY:
        raise HTTPException(status_code=500, detail="API Key not configured on server")

    # 内部调用仅根据 user_id 定位用户，user_id 本身已由 INTERNAL_SERVICE_TOKEN 保护的网关传入
    if not request.user_id:
        raise HTTPException(status_code=400, detail="user_id is required for internal image generation")
    real_user = db.query(User).filter(User.id == request.user_id).first()
    if not real_user:
        raise HTTPException(status_code=404, detail="Target user not found")

    request.user_id = real_user.id
    return await _generate_image_core(request, db, real_user)


async def _generate_image_core(
    request: GenerateRequest,
    db: Session,
    current_user: User,
):
    """Shared image generation logic for both user-facing and internal endpoints."""
    try:
        temp_inputs: list[str] = []
        valid_images: list[str] = []
        allowed_local_roots = [os.path.abspath(UPLOAD_DIR), os.path.abspath(GENERATED_DIR)]
        for raw in (request.input_images or []):
            if not raw:
                continue
            key = None
            if _looks_like_s3_key(raw) and raw.startswith(f"user/{current_user.id}/"):
                key = raw
            else:
                filename = _basename(raw)
                if filename and filename == os.path.basename(raw.replace("\\", "/")):
                    # 仅允许当前用户 DB 中拥有的图片作为参考图
                    owned_q = db.query(Image).filter(Image.user_id == current_user.id)
                    row = next(
                        (r for r in owned_q.order_by(Image.created_at.desc()).all()
                         if _basename(r.filepath) == filename),
                        None,
                    )
                    if row and row.filepath:
                        if _looks_like_s3_key(row.filepath):
                            key = row.filepath
                        else:
                            abs_row = os.path.abspath(row.filepath)
                            if any(os.path.commonpath([r, abs_row]) == r for r in allowed_local_roots) and os.path.isfile(abs_row):
                                valid_images.append(abs_row)
                                continue
            if key and _get_s3_client():
                local_path = await _download_s3_key_to_tempfile(key)
                temp_inputs.append(local_path)
                valid_images.append(local_path)
        allowed_aspect_ratios = {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"}
        if request.aspect_ratio and request.aspect_ratio not in allowed_aspect_ratios:
            raise HTTPException(status_code=400, detail=f"Invalid aspect_ratio: {request.aspect_ratio}")

        allowed_models = {"google/gemini-3.1-flash-image-preview"}
        model_name = request.model_name or "google/gemini-3.1-flash-image-preview"
        if model_name not in allowed_models:
            raise HTTPException(status_code=400, detail=f"Invalid model_name: {model_name}")

        request_prefix = os.path.join(GENERATED_DIR, f"user_{current_user.id}_gen_{uuid.uuid4().hex}")
        generated_files = await asyncio.to_thread(
            generate_image,
            prompt=request.prompt,
            api_key=API_KEY,
            image_paths=valid_images,
            model_name=model_name,
            aspect_ratio=request.aspect_ratio,
            output_prefix=request_prefix,
        )

        if not generated_files:
            raise HTTPException(status_code=500, detail="Failed to generate images")

        def _sha256_file(p: str) -> str:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            return h.hexdigest()

        generated_root = os.path.abspath(GENERATED_DIR)
        seen_hashes: set[str] = set()
        seen_ahashes: set[str] = set()
        unique_paths: list[str] = []
        for p in generated_files:
            if not p:
                continue
            abs_path = os.path.abspath(p)
            if not os.path.exists(abs_path):
                continue
            digest = None
            ahash = None
            try:
                digest = _sha256_file(abs_path)
            except Exception:
                digest = None
            try:
                ahash = _average_hash_file(abs_path)
            except Exception:
                ahash = None
            if (digest and digest in seen_hashes) or (ahash and ahash in seen_ahashes):
                try:
                    if os.path.commonpath([generated_root, abs_path]) == generated_root:
                        os.remove(abs_path)
                except Exception:
                    pass
                continue
            if digest:
                seen_hashes.add(digest)
            if ahash:
                seen_ahashes.add(ahash)
            unique_paths.append(abs_path)

        if not unique_paths:
            raise HTTPException(status_code=500, detail="Failed to generate images")

        out_images: list[str] = []
        client = _get_s3_client()
        for abs_path in unique_paths:
            stored_path = abs_path
            if client:
                filename = _basename(abs_path)
                key = _s3_key_for_generated(current_user.id, filename)
                content_type = _guess_content_type(filename)

                def _do_upload():
                    with open(abs_path, "rb") as f:
                        client.upload_fileobj(f, S3_BUCKET, key, ExtraArgs={"ContentType": content_type})

                await asyncio.to_thread(_do_upload)
                stored_path = key
                try:
                    if os.path.commonpath([os.path.abspath(GENERATED_DIR), abs_path]) == os.path.abspath(GENERATED_DIR):
                        os.remove(abs_path)
                except Exception:
                    pass

            db_img = Image(
                filepath=stored_path,
                prompt=request.prompt,
                user_id=current_user.id,
            )
            db.add(db_img)
            out_images.append(stored_path)
        db.commit()

        return {"images": out_images}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        for p in temp_inputs if "temp_inputs" in locals() else []:
            try:
                os.remove(p)
            except Exception:
                pass


@router.get("/api/gallery")
def get_user_gallery(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Image).filter(Image.user_id == current_user.id)

    count_val, max_created = q.with_entities(
        func.count(Image.id),
        func.max(Image.created_at),
    ).one()
    etag_seed = json.dumps(
        {
            "scope": "gallery",
            "v": 3,
            "user_id": current_user.id,
            "count": int(count_val or 0),
            "max_created_at": (max_created.isoformat() if max_created else None),
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    etag = f"\"{hashlib.sha1(etag_seed.encode('utf-8')).hexdigest()}\""

    if _if_none_match_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=_cache_headers(etag))

    images = q.order_by(Image.created_at.desc()).all()
    response.headers.update(_cache_headers(etag))
    local_roots = [os.path.abspath(UPLOAD_DIR), os.path.abspath(GENERATED_DIR)]

    seen: set[str] = set()
    out: List[str] = []
    # 只返回当前用户 DB 记录拥有的图片，绝不回退扫描本地目录
    for img in images:
        raw_path = img.filepath or ""
        name = _basename(raw_path)
        if not name or name in seen:
            continue
        if _looks_like_s3_key(raw_path):
            out.append(raw_path)
            seen.add(name)
            continue
        abs_p = os.path.abspath(raw_path)
        if any(os.path.commonpath([root, abs_p]) == root for root in local_roots) and os.path.isfile(abs_p):
            out.append(abs_p)
            seen.add(name)
    return out


def _owned_image_rows_by_basename(db: Session, user_id: int, filename: str) -> list[Image]:
    candidates = db.query(Image).filter(Image.user_id == user_id, Image.filepath.like(f"%{filename}")).all()
    return [r for r in candidates if _basename(r.filepath) == filename]


def _safe_local_image_path(path: str) -> Optional[str]:
    abs_p = os.path.abspath(path)
    for root in (os.path.abspath(UPLOAD_DIR), os.path.abspath(GENERATED_DIR)):
        if os.path.commonpath([root, abs_p]) == root and os.path.isfile(abs_p):
            return abs_p
    return None


@router.delete("/delete")
def delete_image(
    filename: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not filename or ".." in filename or "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")

    rows = _owned_image_rows_by_basename(db, current_user.id, filename)
    if not rows:
        raise HTTPException(status_code=404, detail="Image not found")

    deleted_files = 0
    client = _get_s3_client()
    keys: set[str] = set()
    local_paths: set[str] = set()
    for r in rows:
        fp = r.filepath or ""
        if _looks_like_s3_key(fp):
            keys.add(fp)
        else:
            lp = _safe_local_image_path(fp)
            if lp:
                local_paths.add(lp)

    for lp in local_paths:
        try:
            os.remove(lp)
            deleted_files += 1
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"Failed to delete file: {e}")

    deleted_s3 = 0
    if client:
        for key in keys:
            try:
                client.delete_object(Bucket=S3_BUCKET, Key=key)
                deleted_s3 += 1
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to delete S3 object: {e}")

    for r in rows:
        db.delete(r)
    db.commit()

    return {
        "status": "deleted",
        "deleted_files": deleted_files,
        "deleted_s3": deleted_s3,
        "deleted_records": len(rows),
    }


@router.get("/image/{filename}")
async def get_image(
    filename: str,
    request: Request,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    current_user = await get_current_user_from_cookie_or_header(request=request, authorization=authorization, db=db)

    if not filename or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    rows = _owned_image_rows_by_basename(db, current_user.id, filename)
    for user_image in rows:
        fp = user_image.filepath
        if fp and _looks_like_s3_key(fp):
            return RedirectResponse(url=_presign_get_url(fp), status_code=302)
        safe_p = _safe_local_image_path(fp or "")
        if safe_p:
            return FileResponse(safe_p)

    raise HTTPException(status_code=404, detail="Image not found")
