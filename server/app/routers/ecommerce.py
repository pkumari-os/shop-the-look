import hashlib
import io

from fastapi import APIRouter, File, Request, UploadFile
from PIL import Image

from app.core.config import get_settings
from app.core.exceptions import ValidationError as AppValidationError
from app.core.rate_limit import limiter
from app.models.requests import UploadResponse
from app.storage.local import LocalStorageClient

router = APIRouter(prefix="/api", tags=["ecommerce"])

MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB
ALLOWED_MIMES = {"image/jpeg", "image/png"}
MIME_TO_EXT = {"image/jpeg": "jpg", "image/png": "png"}


def _get_store() -> LocalStorageClient:
    settings = get_settings()
    return LocalStorageClient(settings.storage_dir)


@router.post("/upload", response_model=UploadResponse)
@limiter.limit("10/minute")
async def upload_image(request: Request, file: UploadFile = File(...)) -> UploadResponse:
    content_type = file.content_type or ""
    if content_type not in ALLOWED_MIMES:
        raise AppValidationError(
            "unsupported_type",
            f"Only JPEG and PNG accepted, got {content_type}",
        )

    data = await file.read()

    if len(data) > MAX_UPLOAD_SIZE:
        raise AppValidationError("upload_too_large", "File exceeds 5 MB limit")

    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
    except Exception:
        raise AppValidationError("invalid_image", "File is not a valid image")

    image_id = hashlib.sha256(data).hexdigest()[:16]
    ext = MIME_TO_EXT.get(content_type, "png")
    key = f"ecommerce/uploads/{image_id}.{ext}"

    store = _get_store()
    if not store.exists(key):
        store.write(key, data)

    return UploadResponse(
        imageId=image_id,
        url=f"/generated/{key}",
    )
