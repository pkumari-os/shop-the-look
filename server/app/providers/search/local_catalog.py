"""Local catalog searcher — Qdrant vector search with attribute filters."""

from app.core.exceptions import SearchError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

log = get_logger("local_catalog")


class LocalCatalogSearcher(ProductSearcher):
    """Searches the Shopify-ingested product catalog stored in Qdrant.

    Uses garment_vector for vector similarity and IdentifiedItem
    attributes for payload filtering.
    """

    def __init__(
        self,
        qdrant_wrapper,
        classifier=None,
        *,
        min_score: float = 0.20,
    ) -> None:
        self._qdrant = qdrant_wrapper
        self._classifier = classifier
        self._min_score = min_score

    @property
    def name(self) -> str:
        return "local_catalog"

    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]:
        if self._qdrant is None:
            log.warning("qdrant_unavailable", msg="Qdrant not initialized, skipping local catalog")
            return []

        vector = garment_vector
        used_fallback = False
        if vector is None and self._classifier is not None:
            text = " ".join(filter(None, [item.color, item.pattern, item.category]))
            if text.strip():
                try:
                    vector = await self._classifier.encode_text(text)
                    used_fallback = True
                except Exception as exc:
                    log.warning("text_encoding_fallback_failed", error=str(exc))
                    return []
            else:
                log.info("local_catalog_skip", reason="empty_text_for_fallback")
                return []

        if vector is None:
            log.info("local_catalog_skip", reason="no_vector_available")
            return []

        filters: dict = {}
        should_filters: dict = {}
        if item.category:
            filters["category"] = item.category
        if item.color:
            should_filters["color"] = item.color
        filters["in_stock"] = True

        log.info(
            "local_catalog_request",
            filters=filters,
            should_filters=should_filters,
            min_score=self._min_score,
            text_fallback=used_fallback,
        )

        try:
            hits = self._qdrant.search_products(
                vector=vector,
                filters=filters if filters else None,
                should_filters=should_filters if should_filters else None,
                limit=50,
                score_threshold=self._min_score,
            )
        except Exception as exc:
            log.warning("local_catalog_qdrant_error", error=str(exc), error_type=type(exc).__name__)
            raise SearchError(
                "local_catalog_unavailable",
                f"Qdrant search failed: {exc}",
                retryable=True,
            ) from exc

        results: list[ProductMatch] = []
        dropped_below_threshold = 0
        dropped_validation = 0
        for hit in hits:
            score = hit.get("score", 0.0)
            if score < self._min_score:
                dropped_below_threshold += 1
                continue
            payload = hit.get("payload", {})
            try:
                match = ProductMatch(
                    id=str(hit.get("id", "")),
                    title=payload.get("title", "")[:200],
                    retailer=payload.get("retailer", "shopify"),
                    retailer_display=payload.get("retailer_display", "Local"),
                    price_cents=int(payload.get("price_cents", 0)),
                    currency=payload.get("currency", "USD"),
                    image_url=payload.get("image_url", ""),
                    product_url=payload.get("product_url", ""),
                    category=payload.get("category"),
                    color=payload.get("color"),
                    brand=payload.get("brand"),
                    in_stock=payload.get("in_stock", True),
                    score=score,
                )
                results.append(match)
            except Exception as exc:
                dropped_validation += 1
                log.debug("skip_invalid_hit", hit_id=hit.get("id"), error=str(exc))
                continue

        log.info(
            "local_catalog_response",
            raw_hits=len(hits),
            results=len(results),
            dropped_below_threshold=dropped_below_threshold,
            dropped_validation=dropped_validation,
            top_score=results[0].score if results else None,
        )

        return results
