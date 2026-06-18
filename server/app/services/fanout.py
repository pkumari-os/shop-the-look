"""Search fan-out — parallel search across all registered providers."""

import asyncio
import re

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
            return []

        coros = [s.search(item, garment_vector) for s in self._searchers]
        results = await asyncio.gather(*coros, return_exceptions=True)

        merged: list[ProductMatch] = []
        for searcher, result in zip(self._searchers, results):
            if isinstance(result, Exception):
                log.warning(
                    "searcher_failed",
                    searcher=searcher.name,
                    error=str(result),
                )
                continue
            merged.extend(result)

        return dedupe(merged)[:MAX_CANDIDATES]
