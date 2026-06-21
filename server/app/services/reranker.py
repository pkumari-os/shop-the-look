"""Visual re-ranker — scores candidates by FashionSigLIP cosine similarity."""

import asyncio
import math
import time

import httpx

from app.core.logging import get_logger
from app.models.domain import ProductMatch

log = get_logger("reranker")

MAX_IMAGE_BYTES = 2_000_000
IMAGE_FETCH_TIMEOUT = 5.0
NORMALIZED_EPS = 1e-3


def _l2_norm(v: list[float]) -> float:
    return math.sqrt(sum(x * x for x in v))


def _normalize(v: list[float]) -> list[float]:
    n = _l2_norm(v)
    if n < NORMALIZED_EPS:
        return v
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two vectors.

    Assumes both are L2-normalized. As a safety net we renormalize if a
    vector arrives from an external source (Qdrant cache, etc.) with a
    different norm. Falls back to true cosine when norms drift.
    """
    if not a or not b or len(a) != len(b):
        return 0.0
    norm_a = _l2_norm(a)
    norm_b = _l2_norm(b)
    if norm_a < NORMALIZED_EPS or norm_b < NORMALIZED_EPS:
        return 0.0
    if abs(norm_a - 1.0) > NORMALIZED_EPS or abs(norm_b - 1.0) > NORMALIZED_EPS:
        # Renormalize on the fly to keep score in [-1, 1].
        return float(sum(x * y for x, y in zip(a, b)) / (norm_a * norm_b))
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
            log.info(
                "rerank_skipped",
                reason="empty_candidates_or_vector",
                candidates=len(candidates),
                vector_len=len(garment_vector) if garment_vector else 0,
            )
            return []

        # Defensively renormalize the query vector in case the upstream
        # accidentally returned an unnormalized one.
        query = _normalize(garment_vector)

        rerank_start = time.perf_counter()
        stats = {"cache_hits": 0, "downloads": 0, "embed_fail": 0, "fetch_fail": 0}

        tasks = [self._attach_vector(c, stats) for c in candidates]
        vectors = await asyncio.gather(*tasks)

        scored: list[ProductMatch] = []
        below_threshold = 0
        no_vector = 0
        all_scores: list[float] = []
        for candidate, vec in zip(candidates, vectors):
            if vec is None:
                no_vector += 1
                continue
            sim = cosine(query, vec)
            all_scores.append(sim)
            if sim < self._min_score:
                below_threshold += 1
                continue
            candidate.score = sim
            scored.append(candidate)

        scored.sort(key=lambda c: c.score or 0.0, reverse=True)
        top = scored[: self._top_k]

        log.info(
            "rerank_stats",
            candidates=len(candidates),
            cache_hits=stats["cache_hits"],
            downloads=stats["downloads"],
            embed_failures=stats["embed_fail"],
            fetch_failures=stats["fetch_fail"],
            no_vector=no_vector,
            below_threshold=below_threshold,
            scored=len(scored),
            returned=len(top),
            min_score=self._min_score,
            score_min=round(min(all_scores), 3) if all_scores else None,
            score_max=round(max(all_scores), 3) if all_scores else None,
            score_avg=round(sum(all_scores) / len(all_scores), 3) if all_scores else None,
            latency_ms=int((time.perf_counter() - rerank_start) * 1000),
        )
        return top

    async def _attach_vector(
        self, candidate: ProductMatch, stats: dict[str, int],
    ) -> list[float] | None:
        async with self._semaphore:
            url = str(candidate.image_url)

            # Check Qdrant image cache
            if self._qdrant is not None:
                try:
                    cached = self._qdrant.get_image_vector(url)
                    if cached is not None:
                        stats["cache_hits"] += 1
                        return _normalize(cached)
                except Exception as exc:
                    log.debug("image_cache_read_failed", url=url, error=str(exc))

            # Download and embed
            image_bytes = await self._fetch_image(url)
            if image_bytes is None:
                stats["fetch_fail"] += 1
                log.debug("rerank_fetch_failed", url=url, retailer=candidate.retailer)
                return None

            try:
                vector = await self._classifier.encode_image_bytes(image_bytes)
                stats["downloads"] += 1
            except Exception as exc:
                stats["embed_fail"] += 1
                log.debug("rerank_embed_failed", url=url, error=str(exc))
                return None

            normalized = _normalize(vector)

            # Cache in Qdrant
            if self._qdrant is not None:
                try:
                    self._qdrant.put_image_vector(url, normalized, time.time())
                except Exception as exc:
                    log.debug("image_cache_write_failed", url=url, error=str(exc))

            return normalized

    @staticmethod
    async def _fetch_image(url: str) -> bytes | None:
        try:
            async with httpx.AsyncClient(
                timeout=IMAGE_FETCH_TIMEOUT,
                follow_redirects=True,
            ) as client:
                resp = await client.get(
                    url,
                    headers={"User-Agent": "Mozilla/5.0 ShopTheLookBot/1.0"},
                )
                if resp.status_code != 200:
                    return None
                content = resp.content
                if len(content) > MAX_IMAGE_BYTES:
                    return None
                return content
        except Exception:
            return None
