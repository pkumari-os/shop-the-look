"""Ecommerce service — orchestrates the vision identify + search pipeline."""

import time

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


def _ms(seconds: float) -> int:
    return int(round(seconds * 1000))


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
        pipeline_start = time.perf_counter()
        log.info(
            "identify_step_start",
            image_id=image_id,
            click_x=round(click.x, 4),
            click_y=round(click.y, 4),
        )

        # Stage 1: read image
        t0 = time.perf_counter()
        image_bytes = self._read_upload_image(image_id)
        log.info(
            "stage_image_read",
            image_id=image_id,
            bytes=len(image_bytes),
            latency_ms=_ms(time.perf_counter() - t0),
        )

        # Stage 2: composite + crop
        t0 = time.perf_counter()
        marked_image = self._compositor.draw(image_bytes, click)
        cropped_garment = self._cropper.crop(image_bytes, click)
        log.info(
            "stage_image_prep",
            marked_bytes=len(marked_image),
            cropped_bytes=len(cropped_garment),
            latency_ms=_ms(time.perf_counter() - t0),
        )

        # Stage 3: FashionSigLIP classify
        t0 = time.perf_counter()
        clip_result = await self._classifier.classify(cropped_garment, top_k=self._fashion_clip_top_k)
        garment_vector = clip_result.garment_vector
        top_k = clip_result.top_k
        log.info(
            "stage_fashion_clip",
            latency_ms=_ms(time.perf_counter() - t0),
            vector_dim=len(garment_vector),
            top_k_category=top_k.get("category", [])[:3],
            top_k_color=top_k.get("color", [])[:3],
            top_k_pattern=top_k.get("pattern", [])[:3],
            top_k_fabric=top_k.get("fabric", [])[:3],
            top_k_style=top_k.get("style", [])[:3],
        )

        # Stage 4: vision cache lookup
        cache_key = vision_cache_key(image_id, click.x, click.y)
        cached = self._cache.get("vision", cache_key)
        if cached is not None:
            item = _item_from_cache(cached)
            log.info(
                "stage_vlm_skipped_cache_hit",
                cache_key=cache_key,
                total_latency_ms=_ms(time.perf_counter() - pipeline_start),
                identified=item.model_dump() if item else None,
            )
            return item, garment_vector

        # Stage 5: Qwen VLM call (serialized through queue)
        log.info("stage_vlm_start", cache_key=cache_key, queue_pending=self._queue.pending_count)
        t0 = time.perf_counter()
        item = await self._queue.submit(
            self._vision.identify(marked_image, top_k),
            timeout_s=float(self._vlm_timeout_s),
        )
        vlm_latency = time.perf_counter() - t0

        if item is None:
            log.warning(
                "stage_vlm_no_item",
                vlm_latency_ms=_ms(vlm_latency),
                total_latency_ms=_ms(time.perf_counter() - pipeline_start),
            )
            return None, garment_vector

        log.info(
            "stage_vlm_identified",
            vlm_latency_ms=_ms(vlm_latency),
            total_latency_ms=_ms(time.perf_counter() - pipeline_start),
            identified=item.model_dump(),
        )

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
        pipeline_start = time.perf_counter()
        cache_key = search_cache_key(item.model_dump())
        log.info(
            "search_step_start",
            cache_key=cache_key,
            identified=item.model_dump(),
        )

        cached = self._cache.get("search", cache_key)
        if cached is not None:
            products = _products_from_cache(cached)
            log.info(
                "search_cache_hit",
                cache_key=cache_key,
                product_count=len(products),
                total_latency_ms=_ms(time.perf_counter() - pipeline_start),
            )
            return products

        if self._fanout is None:
            log.warning("no_fanout_configured")
            return []

        # Stage 6: fan-out across searchers (parallel)
        t0 = time.perf_counter()
        merged = await self._fanout.search(item, garment_vector)
        log.info(
            "stage_fanout_done",
            candidate_count=len(merged),
            latency_ms=_ms(time.perf_counter() - t0),
            sample_titles=[m.title[:60] for m in merged[:3]],
            sample_retailers=[m.retailer_display for m in merged[:5]],
        )

        # Stage 7: visual re-rank
        if self._reranker is not None and merged:
            t0 = time.perf_counter()
            ranked = await self._reranker.rerank(merged, garment_vector)
            log.info(
                "stage_rerank_done",
                input_count=len(merged),
                output_count=len(ranked),
                latency_ms=_ms(time.perf_counter() - t0),
                top_scores=[round(p.score or 0, 3) for p in ranked[:5]],
                top_titles=[p.title[:60] for p in ranked[:3]],
            )
        else:
            ranked = merged
            log.info("stage_rerank_skipped", reason="no_reranker_or_empty")

        self._cache.put(
            "search",
            cache_key,
            {"products": [p.model_dump(mode="json") for p in ranked]},
        )

        log.info(
            "search_step_done",
            cache_key=cache_key,
            product_count=len(ranked),
            total_latency_ms=_ms(time.perf_counter() - pipeline_start),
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
