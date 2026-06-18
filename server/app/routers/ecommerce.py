import asyncio
import hashlib
import io
import json

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import StreamingResponse
from PIL import Image

from app.core.config import get_settings
from app.core.deps import get_ecommerce_service, get_storage
from app.core.exceptions import (
    DrillDownError,
    ValidationError as AppValidationError,
)
from app.core.rate_limit import limiter
from app.models.domain import IdentifiedItem, ProductMatch
from app.models.events import (
    DoneEvent,
    ErrorEvent,
    IdentifiedEvent,
    NoItemEvent,
    ProductEvent,
    ProgressEvent,
)
from app.models.requests import ClickCoordinates, IdentifyRequest, UploadResponse
from app.services.ecommerce import EcommerceService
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


def _sse_event(event_type: str, data: str) -> str:
    """Format a single SSE event."""
    return f"event: {event_type}\ndata: {data}\n\n"


@router.post("/identify")
@limiter.limit(UPLOAD_RATE_LIMIT)
async def identify_garment(
    request: Request,
    body: IdentifyRequest,
    service: EcommerceService = Depends(get_ecommerce_service),
):
    """SSE endpoint: identify a garment and stream product matches."""

    async def event_generator():
        try:
            # Stage 1: classifying
            yield _sse_event("progress", ProgressEvent(stage="classifying").model_dump_json())

            # Check disconnect
            if await request.is_disconnected():
                return

            # Stage 2: identifying
            yield _sse_event("progress", ProgressEvent(stage="identifying").model_dump_json())

            item, garment_vector = await service.identify_step(
                body.imageId, body.click,
            )

            if await request.is_disconnected():
                return

            if item is None:
                yield _sse_event("no_item", NoItemEvent().model_dump_json())
                return

            # Stage 3: emit identified item
            yield _sse_event(
                "identified",
                IdentifiedEvent(item=item).model_dump_json(),
            )

            if await request.is_disconnected():
                return

            # Stage 4: searching
            yield _sse_event("progress", ProgressEvent(stage="searching").model_dump_json())

            products = await service.search_step(item, garment_vector)

            if await request.is_disconnected():
                return

            # Stage 5: stream products
            for idx, product in enumerate(products):
                if await request.is_disconnected():
                    return
                yield _sse_event(
                    "product",
                    ProductEvent(product=product, index=idx).model_dump_json(),
                )

            # Stage 6: done
            yield _sse_event(
                "done",
                DoneEvent(count=len(products)).model_dump_json(),
            )

        except DrillDownError as exc:
            yield _sse_event(
                "error",
                ErrorEvent(
                    error=exc.code,
                    message=exc.message,
                    retryable=exc.retryable,
                ).model_dump_json(),
            )
        except Exception as exc:
            yield _sse_event(
                "error",
                ErrorEvent(
                    error="internal_error",
                    message="An unexpected error occurred",
                    retryable=False,
                ).model_dump_json(),
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
