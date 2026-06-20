"""Google Shopping adapter via SerpApi.

Uses the SerpApi Google Shopping engine to search for fashion products.
Free tier: 250 searches/month. Sign up at https://serpapi.com
"""

import hashlib
import random

import httpx

from app.core.exceptions import ProviderError, SearchError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

log = get_logger("google_shopping")

SERPAPI_URL = "https://serpapi.com/search"


def _hash16(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class GoogleShoppingSearcher(ProductSearcher):
    """Search Google Shopping via SerpApi for fashion products."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_s: int = 10,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._client = client
        self._owns_client = client is None

    @property
    def name(self) -> str:
        return "google_shopping"

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=float(self._timeout_s))
        return self._client

    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]:
        q = " ".join(filter(None, [item.color, item.pattern, item.category]))
        if not q.strip():
            return []

        client = self._get_client()
        params = {
            "engine": "google_shopping",
            "q": q,
            "gl": "us",
            "hl": "en",
            "api_key": self._api_key,
        }

        data = await self._request_with_retry(client, params)
        shopping_results = data.get("shopping_results", [])

        results: list[ProductMatch] = []
        for item_data in shopping_results:
            match = self._map_result(item_data)
            if match is not None:
                results.append(match)
        return results

    async def _request_with_retry(
        self,
        client: httpx.AsyncClient,
        params: dict,
    ) -> dict:
        for attempt in range(2):
            try:
                resp = await client.get(SERPAPI_URL, params=params)
            except httpx.TimeoutException as exc:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError(
                    "google_shopping_timeout",
                    f"SerpApi request timed out: {exc}",
                ) from exc
            except httpx.HTTPError as exc:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError(
                    "google_shopping_unavailable",
                    f"SerpApi request failed: {exc}",
                ) from exc

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 401:
                raise ProviderError("auth", "SerpApi API key invalid")
            if resp.status_code == 429:
                raise ProviderError(
                    "rate_limited",
                    "SerpApi rate limit exceeded",
                    retryable=True,
                )
            if resp.status_code >= 500:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError(
                    "google_shopping_unavailable",
                    f"SerpApi server error: {resp.status_code}",
                )
            raise SearchError(
                "google_shopping_unavailable",
                f"Unexpected SerpApi response: {resp.status_code}",
            )

        raise SearchError(
            "google_shopping_unavailable",
            "SerpApi request failed after retry",
        )

    @staticmethod
    def _map_result(r: dict) -> ProductMatch | None:
        try:
            title = (r.get("title") or "").strip()[:200]
            if not title:
                return None

            thumbnail = r.get("thumbnail")
            if not thumbnail:
                return None

            extracted_price = r.get("extracted_price")
            if extracted_price is None or extracted_price <= 0:
                return None

            product_id = r.get("product_id", "")
            link = r.get("link", "")
            source = r.get("source", "Google Shopping")

            return ProductMatch(
                id=_hash16(f"google_shopping:{product_id or title}"),
                title=title,
                retailer="google_shopping",
                retailer_display=source,
                price_cents=round(float(extracted_price) * 100),
                currency="USD",
                image_url=thumbnail,
                product_url=link or f"https://www.google.com/shopping",
                category=None,
                color=None,
                brand=None,
                in_stock=True,
                score=None,
            )
        except (ValueError, KeyError, TypeError):
            return None

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None


async def _jittered_backoff() -> None:
    """250-500ms jittered backoff."""
    import asyncio

    await asyncio.sleep(random.uniform(0.25, 0.5))
