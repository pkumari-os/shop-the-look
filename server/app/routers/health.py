from fastapi import APIRouter, Request

from app.core.lifecycle import probe_qdrant
from app.core.rate_limit import limiter

router = APIRouter(tags=["health"])


@router.get("/health")
@limiter.exempt
async def health(request: Request) -> dict:
    settings = request.app.state.settings
    cache = request.app.state.cache
    queue = request.app.state.generation_queue
    qdrant = await probe_qdrant(settings)

    return {
        "status": "healthy",
        "version": settings.app_version,
        "cache": {
            "memoryEntries": cache.memory_entries,
            "maxEntries": cache.max_entries,
        },
        "queue": {
            "pending": queue.pending_count,
            "processing": queue.is_processing,
        },
        "qdrant": qdrant,
    }
