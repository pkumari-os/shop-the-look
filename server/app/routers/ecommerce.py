import hashlib
import io
import json
from contextlib import suppress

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
from app.models.requests import IdentifyRequest, UploadResponse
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


class ClientDisconnected(Exception):
    pass


async def _run_with_disconnect(coro, request: Request, poll_interval_s: float = 0.25):
    import asyncio

    task = asyncio.create_task(coro)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=poll_interval_s)
            if task in done:
                return await task
            if await request.is_disconnected():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                raise ClientDisconnected()
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


@router.post("/identify")
@limiter.limit(UPLOAD_RATE_LIMIT)
async def identify_garment(
    request: Request,
    body: IdentifyRequest,
    service: EcommerceService = Depends(get_ecommerce_service),
):
    """SSE endpoint: identify a garment and stream product matches."""

    # Per contract: image not found must fail before the SSE stream opens.
    service.ensure_upload_exists(body.imageId)

    async def event_generator():
        try:
            # Stage 1: classifying
            yield _sse_event("progress", '{"stage":"classifying"}')

            # Check disconnect
            if await request.is_disconnected():
                return

            vision_cache_hit = service.has_vision_cache(body.imageId, body.click)
            if not vision_cache_hit:
                yield _sse_event("progress", '{"stage":"identifying"}')

            item, garment_vector = await _run_with_disconnect(
                service.identify_step(body.imageId, body.click),
                request,
            )

            if await request.is_disconnected():
                return

            if item is None:
                yield _sse_event("no_item", "{}")
                return

            # Stage 3: emit identified item
            yield _sse_event("identified", item.model_dump_json())

            if await request.is_disconnected():
                return

            # Stage 4: searching
            yield _sse_event("progress", '{"stage":"searching"}')

            products = await _run_with_disconnect(
                service.search_step(item, garment_vector),
                request,
            )

            if await request.is_disconnected():
                return

            # Stage 5: stream products
            for idx, product in enumerate(products):
                if await request.is_disconnected():
                    return
                payload = product.model_dump(mode="json")
                payload["index"] = idx
                yield _sse_event("product", json.dumps(payload))

            # Stage 6: done
            yield _sse_event("done", json.dumps({"count": len(products)}))

        except ClientDisconnected:
            return
        except DrillDownError as exc:
            yield _sse_event("error", json.dumps({
                "error": exc.code,
                "message": exc.message,
                "retryable": exc.retryable,
            }))
        except Exception as exc:
            import structlog
            structlog.get_logger("ecommerce_sse").exception(
                "sse_unhandled_error", error=str(exc), error_type=type(exc).__name__,
            )
            yield _sse_event("error", json.dumps({
                "error": "internal_error",
                "message": "An unexpected error occurred",
                "retryable": False,
            }))

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
