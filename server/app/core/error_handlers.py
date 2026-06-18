import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import (
    DrillDownError,
    FashionClipUnavailableError,
    GenerationTimeoutError,
    SearchError,
    StorageError,
    ValidationError,
    VisionError,
)
from app.core.logging import get_logger

log = get_logger("error_handler")

_STATUS_MAP: dict[type, int] = {
    ValidationError: 400,
    FashionClipUnavailableError: 503,
    VisionError: 503,
    SearchError: 502,
    GenerationTimeoutError: 504,
}


def _get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid.uuid4()))


def _error_response(
    request: Request, status: int, code: str, message: str, retryable: bool
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": code,
            "message": message,
            "retryable": retryable,
            "requestId": _get_request_id(request),
        },
    )


async def drilldown_error_handler(request: Request, exc: DrillDownError) -> JSONResponse:
    if isinstance(exc, StorageError):
        if exc.code in ("not_found", "image_not_found"):
            status = 404
        elif exc.code == "invalid_key":
            status = 400
        else:
            status = _STATUS_MAP.get(type(exc), 500)
    elif exc.code == "upload_too_large":
        status = 413
    else:
        status = _STATUS_MAP.get(type(exc), 500)

    if exc.code in ("vision_unavailable", "model_not_loaded"):
        status = 503

    log.warning("handled_error", code=exc.code, message=exc.message, status=status)
    return _error_response(request, status, exc.code, exc.message, exc.retryable)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    first = errors[0] if errors else {}
    msg = first.get("msg", "Validation error")
    loc = ".".join(str(l) for l in first.get("loc", []))
    code = f"validation_error: {loc}" if loc else "validation_error"
    return _error_response(request, 400, code, msg, retryable=False)


async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled_error", error=str(exc))
    return _error_response(
        request, 500, "internal_error", "An unexpected error occurred", retryable=False
    )
