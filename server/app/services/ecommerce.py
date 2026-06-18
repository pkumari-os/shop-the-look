"""Ecommerce service — orchestrates the vision identify + search pipeline."""

from app.cache.manager import CacheManager, search_cache_key, vision_cache_key
from app.compositor.red_ring import RedRingCompositor
from app.core.exceptions import StorageError, ValidationError as AppValidationError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.models.requests import ClickCoordinates
from app.providers.fashion_clip.classifier import FashionSigLIPClassifier
from app.providers.fashion_clip.cropper import GarmentCropper
from app.providers.vision.base import VisionAnalyzer
from app.queue.generation import GenerationQueue
from app.services.fanout import SearchFanOut
from app.services.reranker import VisualReranker
from app.storage.base import BlobStore

log = get_logger("ecommerce_service")

IDENTIFIED_ITEM_SCHEMA_VERSION = 1


class EcommerceService:
    def __init__(
        self,
        storage: BlobStore,
        compositor: RedRingCompositor,
        cropper: GarmentCropper,
        classifier: FashionSigLIPClassifier,
        vision_provider: VisionAnalyzer,
        cache: CacheManager,
        queue: GenerationQueue,
        *,
        fashion_clip_top_k: int = 5,
        vlm_timeout_s: int = 60,
        fanout: SearchFanOut | None = None,
        reranker: VisualReranker | None = None,
    ) -> None:
        self._storage = storage
        self._compositor = compositor
        self._cropper = cropper
        self._classifier = classifier
        self._vision = vision_provider
        self._cache = cache
        self._queue = queue
        self._fashion_clip_top_k = fashion_clip_top_k
        self._vlm_timeout_s = vlm_timeout_s
        self._fanout = fanout
        self._reranker = reranker

    async def identify_step(
        self,
        image_id: str,
        click: ClickCoordinates,
    ) -> tuple[IdentifiedItem | None, list[float]]:
        image_bytes = self._read_upload_image(image_id)

        marked_image = self._compositor.draw(image_bytes, click)
        cropped_garment = self._cropper.crop(image_bytes, click)

        clip_result = await self._classifier.classify(cropped_garment, top_k=self._fashion_clip_top_k)
        garment_vector = clip_result.garment_vector
        top_k = clip_result.top_k

        cache_key = vision_cache_key(image_id, click.x, click.y)
        cached = self._cache.get("vision", cache_key)
        if cached is not None:
            item = _item_from_cache(cached)
            log.debug("vision_cache_hit", image_id=image_id, cache_key=cache_key)
            return item, garment_vector

        item = await self._queue.submit(
            self._vision.identify(marked_image, top_k),
            timeout_s=float(self._vlm_timeout_s),
        )

        if item is None:
            return None, garment_vector

        self._cache.put(
            "vision",
            cache_key,
            {
                "item": item.model_dump(),
                "identified_item_schema_version": IDENTIFIED_ITEM_SCHEMA_VERSION,
            },
        )
        return item, garment_vector

    async def search_step(
        self,
        item: IdentifiedItem,
        garment_vector: list[float],
    ) -> list[ProductMatch]:
        """Search for products matching the identified item.

        Checks search cache first. On miss, runs fan-out + re-rank pipeline
        and caches the result for 24h.
        """
        cache_key = search_cache_key(item.model_dump())
        cached = self._cache.get("search", cache_key)
        if cached is not None:
            log.debug("search_cache_hit", cache_key=cache_key)
            return _products_from_cache(cached)

        if self._fanout is None:
            log.warning("no_fanout_configured")
            return []

        merged = await self._fanout.search(item, garment_vector)

        if self._reranker is not None and merged:
            ranked = await self._reranker.rerank(merged, garment_vector)
        else:
            ranked = merged

        self._cache.put(
            "search",
            cache_key,
            {"products": [p.model_dump(mode="json") for p in ranked]},
        )

        return ranked

    def ensure_upload_exists(self, image_id: str) -> None:
        self._read_upload_image(image_id)

    def has_vision_cache(self, image_id: str, click: ClickCoordinates) -> bool:
        cache_key = vision_cache_key(image_id, click.x, click.y)
        return self._cache.get("vision", cache_key) is not None

    def _read_upload_image(self, image_id: str) -> bytes:
        for ext in ("jpg", "jpeg", "png"):
            key = f"ecommerce/uploads/{image_id}.{ext}"
            try:
                if self._storage.exists(key):
                    return self._storage.read(key)
            except Exception:
                continue

        raise StorageError("image_not_found", f"Upload not found for image_id={image_id!r}")


def _item_from_cache(cached: dict) -> IdentifiedItem | None:
    raw = cached.get("item")
    if raw is None:
        return None
    if isinstance(raw, IdentifiedItem):
        return raw
    return IdentifiedItem.model_validate(raw)


def _products_from_cache(cached: dict) -> list[ProductMatch]:
    raw_list = cached.get("products", [])
    results: list[ProductMatch] = []
    for raw in raw_list:
        try:
            results.append(ProductMatch.model_validate(raw))
        except Exception:
            continue
    return results
