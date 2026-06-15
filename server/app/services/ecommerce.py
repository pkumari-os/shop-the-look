"""Ecommerce service — orchestrates the vision identify pipeline."""

from app.cache.manager import CacheManager, vision_cache_key
from app.compositor.red_ring import RedRingCompositor
from app.core.exceptions import StorageError, ValidationError as AppValidationError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem
from app.models.requests import ClickCoordinates
from app.providers.fashion_clip.classifier import FashionSigLIPClassifier
from app.providers.fashion_clip.cropper import GarmentCropper
from app.providers.vision.base import VisionAnalyzer
from app.queue.generation import GenerationQueue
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
