from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    settings = get_settings()
    return {
        "status": "healthy",
        "version": settings.app_version,
        "cache": {"memoryEntries": 0, "maxEntries": settings.cache_max_entries},
        "queue": {"pending": 0, "processing": False},
        "qdrant": {"reachable": False, "collections": []},
    }
