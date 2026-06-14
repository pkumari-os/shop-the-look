import hashlib
import io

from fastapi import APIRouter, Depends, File, Request, UploadFile
from PIL import Image

from app.core.config import get_settings
from app.core.deps import get_storage
from app.core.exceptions import ValidationError as AppValidationError
from app.core.rate_limit import limiter
from app.models.requests import UploadResponse
from app.storage.base import BlobStore
from app.storage.local import LocalStorageClient

router = APIRouter(prefix="/api", tags=["ecommerce"])

MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB
ALLOWED_MIMES = {"image/jpeg", "image/png"}
FORMAT_TO_EXT = {"JPEG": "jpg", "PNG": "png"}
CHUNK_SIZE = 64 * 1024


UPLOAD_RATE_LIMIT = f"{get_settings().rate_limit_per_minute}/minute"


async def _read_upload_with_cap(file: UploadFile, content_length: int | None) -> bytes:
    if content_length is not None and content_length > MAX_UPLOAD_SIZE:
        raise AppValidationError("upload_too_large", "File exceeds 5 MB limit")

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_SIZE:
            raise AppValidationError("upload_too_large", "File exceeds 5 MB limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _validate_image(data: bytes) -> str:
    """Open image, verify, and return Pillow format ('JPEG' or 'PNG')."""
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        fmt = img.format
        if fmt not in FORMAT_TO_EXT:
            raise AppValidationError("unsupported_type", f"Unsupported image format: {fmt}")
        return fmt
    except AppValidationError:
        raise
    except Exception:
        raise AppValidationError("invalid_image", "File is not a valid image")


def _find_existing_key(store: BlobStore, image_id: str) -> str | None:
    for ext in ("jpg", "png"):
        key = f"ecommerce/uploads/{image_id}.{ext}"
        if store.exists(key):
            return key
    return None


@router.post("/upload", response_model=UploadResponse)
@limiter.limit(UPLOAD_RATE_LIMIT)
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    store: LocalStorageClient = Depends(get_storage),
) -> UploadResponse:
    content_type = file.content_type or ""
    if content_type not in ALLOWED_MIMES:
        raise AppValidationError(
            "unsupported_type",
            f"Only JPEG and PNG accepted, got {content_type}",
        )

    content_length: int | None = None
    raw_cl = request.headers.get("content-length")
    if raw_cl:
        try:
            content_length = int(raw_cl)
        except ValueError:
            content_length = None

    data = await _read_upload_with_cap(file, content_length)
    img_format = _validate_image(data)

    image_id = hashlib.sha256(data).hexdigest()[:16]
    ext = FORMAT_TO_EXT[img_format]
    key = _find_existing_key(store, image_id) or f"ecommerce/uploads/{image_id}.{ext}"

    if not store.exists(key):
        store.write(key, data)

    return UploadResponse(
        imageId=image_id,
        url=f"/generated/{key}",
    )
