"""Application lifecycle — startup initialization and health probes."""

import structlog

from app.cache.manager import CacheManager
from app.core.config import Settings
from app.core.deps import build_ecommerce_service
from app.providers.factory import taxonomy_hash_for_settings
from app.queue.generation import GenerationQueue
from app.storage.local import LocalStorageClient
from app.storage.qdrant_client import QdrantWrapper

log = structlog.get_logger(__name__)


def init_app_state(app, settings: Settings) -> None:
    """Initialize shared singletons on app.state (idempotent)."""
    from pathlib import Path

    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)

    if not hasattr(app.state, "storage"):
        app.state.storage = LocalStorageClient(str(storage_dir))
    if not hasattr(app.state, "cache"):
        try:
            taxonomy_hash = taxonomy_hash_for_settings(settings)
        except Exception:
            taxonomy_hash = "0000000000000000"
        app.state.cache = CacheManager(
            app.state.storage,
            max_entries=settings.cache_max_entries,
            taxonomy_hash=taxonomy_hash,
        )
    if not hasattr(app.state, "generation_queue"):
        app.state.generation_queue = GenerationQueue()
    if not hasattr(app.state, "qdrant"):
        app.state.qdrant = None
    if not hasattr(app.state, "ecommerce_service"):
        app.state.ecommerce_service = build_ecommerce_service(
            settings,
            app.state.storage,
            app.state.cache,
            app.state.generation_queue,
            qdrant_wrapper=getattr(app.state, "qdrant", None),
        )
    app.state.settings = settings


def bootstrap_qdrant(app, settings: Settings) -> None:
    """Create Qdrant collections on startup. Non-fatal if unreachable."""
    try:
        wrapper = QdrantWrapper(
            settings.qdrant_url,
            products_collection=settings.qdrant_collection_products,
            image_cache_collection=settings.qdrant_collection_image_cache,
        )
        wrapper.bootstrap_collections()
        app.state.qdrant = wrapper
        app.state.ecommerce_service = build_ecommerce_service(
            settings,
            app.state.storage,
            app.state.cache,
            app.state.generation_queue,
            qdrant_wrapper=app.state.qdrant,
        )
        log.info("qdrant_bootstrapped", url=settings.qdrant_url)
    except Exception as exc:
        log.warning("qdrant_bootstrap_failed", error=str(exc))
        app.state.qdrant = None
        app.state.ecommerce_service = build_ecommerce_service(
            settings,
            app.state.storage,
            app.state.cache,
            app.state.generation_queue,
            qdrant_wrapper=None,
        )


async def probe_qdrant(settings: Settings) -> dict:
    """Best-effort Qdrant health probe."""
    try:
        wrapper = QdrantWrapper(settings.qdrant_url)
        names = [c.name for c in wrapper.client.get_collections().collections]
        return {"reachable": True, "collections": names}
    except Exception as exc:
        log.debug("qdrant_probe_failed", error=str(exc))
    return {"reachable": False, "collections": []}
