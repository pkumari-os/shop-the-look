import hashlib
from pathlib import Path

import httpx
import structlog

from app.cache.manager import CacheManager
from app.core.config import Settings
from app.queue.generation import GenerationQueue
from app.storage.local import LocalStorageClient

log = structlog.get_logger(__name__)


def _taxonomy_hash(settings: Settings) -> str:
    path = Path(settings.fashion_taxonomy_path)
    if path.exists():
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return "0000000000000000"


def init_app_state(app, settings: Settings) -> None:
    """Initialize shared singletons on app.state (idempotent)."""
    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)

    if not hasattr(app.state, "storage"):
        app.state.storage = LocalStorageClient(str(storage_dir))
    if not hasattr(app.state, "cache"):
        app.state.cache = CacheManager(
            app.state.storage,
            max_entries=settings.cache_max_entries,
            taxonomy_hash=_taxonomy_hash(settings),
        )
    if not hasattr(app.state, "generation_queue"):
        app.state.generation_queue = GenerationQueue()
    app.state.settings = settings


async def probe_qdrant(settings: Settings) -> dict:
    """Best-effort Qdrant health probe."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{settings.qdrant_url.rstrip('/')}/collections")
            if resp.status_code == 200:
                data = resp.json()
                names = [
                    c.get("name", c) if isinstance(c, dict) else str(c)
                    for c in data.get("result", {}).get("collections", [])
                ]
                return {"reachable": True, "collections": names}
    except Exception as exc:
        log.debug("qdrant_probe_failed", error=str(exc))
    return {"reachable": False, "collections": []}
