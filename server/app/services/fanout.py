"""Search fan-out — parallel search across all registered providers."""

import asyncio
import re
import time

from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

log = get_logger("fanout")

MAX_CANDIDATES = 60


def normalize_title(title: str) -> str:
    """Lowercase, strip, collapse whitespace for dedup key."""
    return re.sub(r"\s+", " ", title.lower().strip())


def dedupe(matches: list[ProductMatch]) -> list[ProductMatch]:
    """Remove duplicates by (normalized_title, retailer)."""
    seen: set[tuple[str, str]] = set()
    out: list[ProductMatch] = []
    for m in matches:
        key = (normalize_title(m.title), m.retailer)
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
    return out


class SearchFanOut:
    """Runs all registered searchers in parallel, merges and dedupes."""

    def __init__(self, searchers: list[ProductSearcher]) -> None:
        self._searchers = searchers

    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]:
        if not self._searchers:
            log.warning("fanout_no_searchers_registered")
            return []

        names = [s.name for s in self._searchers]
        log.info(
            "fanout_start",
            searchers=names,
            has_garment_vector=garment_vector is not None,
        )

        async def _run_one(searcher: ProductSearcher):
            start = time.perf_counter()
            try:
                items = await searcher.search(item, garment_vector)
                latency_ms = int((time.perf_counter() - start) * 1000)
                log.info(
                    "searcher_success",
                    searcher=searcher.name,
                    result_count=len(items),
                    latency_ms=latency_ms,
                )
                return items
            except Exception as exc:
                latency_ms = int((time.perf_counter() - start) * 1000)
                log.warning(
                    "searcher_failed",
                    searcher=searcher.name,
                    error=str(exc),
                    error_type=type(exc).__name__,
                    latency_ms=latency_ms,
                )
                raise

        coros = [_run_one(s) for s in self._searchers]
        results = await asyncio.gather(*coros, return_exceptions=True)

        per_source: dict[str, int] = {}
        merged: list[ProductMatch] = []
        for searcher, result in zip(self._searchers, results):
            if isinstance(result, Exception):
                per_source[searcher.name] = 0
                continue
            per_source[searcher.name] = len(result)
            merged.extend(result)

        deduped = dedupe(merged)
        capped = deduped[:MAX_CANDIDATES]
        log.info(
            "fanout_done",
            per_source=per_source,
            total_before_dedupe=len(merged),
            after_dedupe=len(deduped),
            returned=len(capped),
        )
        return capped
