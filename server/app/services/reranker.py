"""Visual re-ranker — scores candidates by FashionSigLIP cosine similarity."""

import asyncio

import httpx

from app.core.logging import get_logger
from app.models.domain import ProductMatch

log = get_logger("reranker")

MAX_IMAGE_BYTES = 2_000_000
IMAGE_FETCH_TIMEOUT = 5.0


def cosine(a: list[float], b: list[float]) -> float:
    """Dot product of two L2-normalized vectors equals cosine similarity."""
    return float(sum(x * y for x, y in zip(a, b)))


class VisualReranker:
    """Re-ranks product candidates by visual similarity to the garment vector.

    For each candidate:
      1. Check Qdrant product_image_cache for a cached embedding.
      2. If miss: download product thumbnail, embed via FashionSigLIP, cache.
      3. Score = cosine(garment_vector, product_image_vector).
      4. Sort descending, return top-K above min_score.
    """

    def __init__(
        self,
        classifier,
        qdrant_wrapper=None,
        *,
        top_k: int = 20,
        min_score: float = 0.15,
        concurrent_downloads: int = 8,
    ) -> None:
        self._classifier = classifier
        self._qdrant = qdrant_wrapper
        self._top_k = top_k
        self._min_score = min_score
        self._semaphore = asyncio.Semaphore(concurrent_downloads)

    async def rerank(
        self,
        candidates: list[ProductMatch],
        garment_vector: list[float],
    ) -> list[ProductMatch]:
        if not candidates or not garment_vector:
            return []

        tasks = [self._attach_vector(c) for c in candidates]
        vectors = await asyncio.gather(*tasks)

        scored: list[ProductMatch] = []
        for candidate, vec in zip(candidates, vectors):
            if vec is None:
                continue
            sim = cosine(garment_vector, vec)
            if sim < self._min_score:
                continue
            candidate.score = sim
            scored.append(candidate)

        scored.sort(key=lambda c: c.score or 0.0, reverse=True)
        return scored[: self._top_k]

    async def _attach_vector(self, candidate: ProductMatch) -> list[float] | None:
        async with self._semaphore:
            url = str(candidate.image_url)

            # Check Qdrant image cache
            if self._qdrant is not None:
                try:
                    cached = self._qdrant.get_image_vector(url)
                    if cached is not None:
                        return cached
                except Exception:
                    pass

            # Download and embed
            image_bytes = await self._fetch_image(url)
            if image_bytes is None:
                return None

            try:
                vector = await self._classifier.encode_image_bytes(image_bytes)
            except Exception:
                log.debug("embed_failed", url=url)
                return None

            # Cache in Qdrant
            if self._qdrant is not None:
                try:
                    import time

                    self._qdrant.put_image_vector(url, vector, time.time())
                except Exception:
                    log.debug("image_cache_write_failed", url=url)

            return vector

    @staticmethod
    async def _fetch_image(url: str) -> bytes | None:
        try:
            async with httpx.AsyncClient(timeout=IMAGE_FETCH_TIMEOUT) as client:
                resp = await client.get(url)
                if resp.status_code != 200:
                    return None
                content = resp.content
                if len(content) > MAX_IMAGE_BYTES:
                    return None
                return content
        except Exception:
            return None
