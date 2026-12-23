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
from backend.db.models import Image, Organization, User
from backend.db.session import get_db
from backend.org import get_current_org, resolve_current_org_for_user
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


def _s3_key_for_upload(org_id: int, filename: str) -> str:
    return f"org/{org_id}/upload/{filename}"


def _s3_key_for_generated(org_id: int, filename: str) -> str:
    return f"org/{org_id}/generated/{filename}"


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
    user_id: Optional[int] = None
    organization_id: Optional[int] = None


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
        "Vary": "Authorization, X-Org-ID",
    }


@router.post("/upload")
async def upload_image(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    try:
        ext = os.path.splitext(file.filename)[1]
        if not ext:
            ext = ".jpg"

        safe_filename = f"org_{current_org.id}_{uuid.uuid4().hex}{ext}"
        abs_path = None
        filepath_value = None

        client = _get_s3_client()
        if client:
            key = _s3_key_for_upload(current_org.id, safe_filename)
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
            organization_id=current_org.id,
        )
        db.add(db_img)
        db.commit()
        db.refresh(db_img)

        return {"filename": safe_filename, "filepath": filepath_value, "id": db_img.id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/generate")
async def generate(
    request: GenerateRequest,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    if not API_KEY:
        raise HTTPException(status_code=500, detail="API Key not configured on server")
    return await _generate_image_core(request, db, current_user, current_org)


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

    # Resolve real user/org from request (passed from LangGraph state)
    if request.user_id and request.organization_id:
        real_user = db.query(User).filter(User.id == request.user_id).first()
        real_org = db.query(Organization).filter(Organization.id == request.organization_id).first()
    else:
        real_user = None
        real_org = None

    if not real_user or not real_org:
        raise HTTPException(status_code=400, detail="user_id and organization_id are required for internal image generation")

    return await _generate_image_core(request, db, real_user, real_org)


async def _generate_image_core(
    request: GenerateRequest,
    db: Session,
    current_user: User,
    current_org: Organization,
):
    """Shared image generation logic for both user-facing and internal endpoints."""
    try:
        temp_inputs: list[str] = []
        valid_images: list[str] = []
        for raw in (request.input_images or []):
            if not raw:
                continue
            if os.path.exists(raw):
                valid_images.append(raw)
                continue
            key = None
            if _looks_like_s3_key(raw):
                key = raw
            else:
                filename = _basename(raw)
                if filename:
                    owned_q = db.query(Image).filter(
                        Image.filepath.like(f"%{filename}"),
                        (Image.organization_id == current_org.id)
                        | ((Image.organization_id == None) & (Image.user_id == current_user.id)),
                    )
                    row = owned_q.order_by(Image.created_at.desc()).first()
                    if row and row.filepath:
                        if _looks_like_s3_key(row.filepath):
                            key = row.filepath
                        elif os.path.exists(row.filepath):
                            valid_images.append(row.filepath)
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

        request_prefix = os.path.join(GENERATED_DIR, f"org{current_org.id}_gen_{uuid.uuid4().hex}")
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
                key = _s3_key_for_generated(current_org.id, filename)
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
                organization_id=current_org.id,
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
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    q = db.query(Image).filter(
        (Image.organization_id == current_org.id) | ((Image.organization_id == None) & (Image.user_id == current_user.id))
    )

    stats = q.with_entities(
        func.count(Image.id),
        func.max(Image.created_at),
    ).one()
    count_val, max_created = stats
    etag_seed = json.dumps(
        {
            "scope": "gallery",
            "v": 2,
            "org_id": current_org.id,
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

    def _fn(p: Optional[str]) -> str:
        return os.path.basename(p or "")

    def _abs(p: Optional[str]) -> Optional[str]:
        if p and os.path.exists(p):
            return os.path.abspath(p)
        name = _fn(p)
        if not name:
            return None
        for c in (os.path.join(UPLOAD_DIR, name), os.path.join(GENERATED_DIR, name)):
            if os.path.exists(c):
                return os.path.abspath(c)
        return None

    def _sha256_file(p: str) -> Optional[str]:
        try:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            return h.hexdigest()
        except Exception:
            return None

    seen = set()
    seen_hashes: set[str] = set()
    seen_s3_etags: set[str] = set()
    out: List[str] = []
    for idx, img in enumerate(images):
        raw_path = getattr(img, "filepath", None)
        name = _fn(raw_path)
        if not name or name in seen:
            continue
        resolved = None
        if raw_path and _looks_like_s3_key(raw_path):
            resolved = raw_path
        elif raw_path and os.path.exists(raw_path):
            resolved = os.path.abspath(raw_path)
        else:
            resolved = _abs(raw_path)
        if not resolved:
            continue
        if _looks_like_s3_key(resolved):
            if idx < 200:
                etag = _s3_etag(resolved)
                if etag and etag in seen_s3_etags:
                    continue
                if etag:
                    seen_s3_etags.add(etag)
        else:
            digest = _sha256_file(resolved)
            if digest and digest in seen_hashes:
                continue
            if digest:
                seen_hashes.add(digest)
        out.append(resolved)
        seen.add(name)
    if out:
        return out

    fs: List[tuple[float, str]] = []
    for d in (UPLOAD_DIR, GENERATED_DIR):
        if not os.path.isdir(d):
            continue
        for e in os.scandir(d):
            if not e.is_file():
                continue
            try:
                m = e.stat().st_mtime
            except Exception:
                m = 0.0
            fs.append((m, os.path.abspath(e.path)))
    fs.sort(key=lambda x: x[0], reverse=True)
    seen2 = set()
    seen2_hashes: set[str] = set()
    out2: List[str] = []
    for _, p in fs:
        n = _fn(p)
        if n and n not in seen2:
            digest = _sha256_file(p)
            if digest and digest in seen2_hashes:
                continue
            out2.append(p)
            seen2.add(n)
            if digest:
                seen2_hashes.add(digest)
    return out2


@router.delete("/delete")
def delete_image(
    filename: str,
    current_user: User = Depends(get_current_user),
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    if not filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    if ".." in filename or "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")

    owned_q = db.query(Image).filter(
        Image.filepath.like(f"%{filename}"),
        (Image.organization_id == current_org.id) | ((Image.organization_id == None) & (Image.user_id == current_user.id)),
    )
    rows = owned_q.all()

    allowed_paths = [
        os.path.abspath(os.path.join(UPLOAD_DIR, filename)),
        os.path.abspath(os.path.join(GENERATED_DIR, filename)),
    ]
    file_exists = any(os.path.exists(p) for p in allowed_paths)

    if not rows and not file_exists:
        raise HTTPException(status_code=404, detail="Image not found")

    if not rows:
        legacy_ok = (
            filename.startswith(f"org_{current_org.id}_")
            or filename.startswith(f"org{current_org.id}_gen")
            or filename.startswith(f"user_{current_user.id}_")
            or filename.startswith(f"u{current_user.id}_")
            or filename.startswith("generated_img_")
        )
        if not legacy_ok:
            raise HTTPException(status_code=403, detail="Not authorized to delete this image")

    deleted_files = 0
    for p in allowed_paths:
        if os.path.exists(p):
            try:
                os.remove(p)
                deleted_files += 1
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to delete file: {e}")

    deleted_s3 = 0
    client = _get_s3_client()
    if client and rows:
        keys: set[str] = set()
        for r in rows:
            fp = getattr(r, "filepath", None) or ""
            if fp and _looks_like_s3_key(fp) and _basename(fp) == filename:
                keys.add(fp)

        for key in keys:
            try:
                client.delete_object(Bucket=S3_BUCKET, Key=key)
                deleted_s3 += 1
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to delete S3 object: {e}")

    deleted_records = 0
    for r in rows:
        db.delete(r)
        deleted_records += 1
    if deleted_records:
        db.commit()

    return {
        "status": "deleted",
        "deleted_files": deleted_files,
        "deleted_s3": deleted_s3,
        "deleted_records": deleted_records,
    }


@router.get("/image/{filename}")
async def get_image(
    filename: str,
    request: Request,
    authorization: Optional[str] = Header(None),
    x_org_id: Optional[str] = Header(None, alias="X-Org-ID"),
    db: Session = Depends(get_db),
):
    current_user = await get_current_user_from_cookie_or_header(request=request, authorization=authorization, db=db)
    current_org = resolve_current_org_for_user(db, current_user, x_org_id)

    if ".." in filename or filename.startswith("/") or filename.startswith("\\"):
        raise HTTPException(status_code=400, detail="Invalid filename")

    user_image = (
        db.query(Image)
        .filter(
            Image.filepath.like(f"%{filename}"),
            (Image.organization_id == current_org.id) | ((Image.organization_id == None) & (Image.user_id == current_user.id)),
        )
        .first()
    )

    is_owner = False
    if user_image:
        is_owner = True
    else:
        if filename.startswith(f"org_{current_org.id}_") or filename.startswith(f"org{current_org.id}_gen"):
            is_owner = True
        if filename.startswith(f"user_{current_user.id}_") or filename.startswith(f"u{current_user.id}_"):
            is_owner = True
        elif filename.startswith("generated_img_"):
            is_owner = True

    if not is_owner:
        raise HTTPException(status_code=403, detail="Access denied: You do not own this image")

    if user_image and getattr(user_image, "filepath", None):
        fp = getattr(user_image, "filepath")
        if fp and _looks_like_s3_key(fp) and _basename(fp) == filename:
            url = _presign_get_url(fp)
            return RedirectResponse(url=url, status_code=302)
        if fp and os.path.exists(fp):
            return FileResponse(fp)

    possible_paths = [
        os.path.join(UPLOAD_DIR, filename),
        os.path.join(GENERATED_DIR, filename),
    ]

    final_path = None
    for p in possible_paths:
        if os.path.exists(p):
            final_path = p
            break

    if not final_path:
        raise HTTPException(status_code=404, detail="Image not found")

    return FileResponse(final_path)
