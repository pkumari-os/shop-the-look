"""Etsy v3 listings API adapter."""

import hashlib
import random

import httpx

from app.core.exceptions import ProviderError, SearchError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

log = get_logger("etsy")

ETSY_SEARCH_URL = "https://openapi.etsy.com/v3/application/listings/active"

# Etsy taxonomy ID for Clothing — looked up 2025-06-01 from Etsy docs.
ETSY_CLOTHING_TAXONOMY_ID = 1


def _hash16(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class EtsySearcher(ProductSearcher):
    """Live search against Etsy v3 active listings API."""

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
        return "etsy"

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=float(self._timeout_s))
        return self._client

    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]:
        keywords = " ".join(filter(None, [item.color, item.pattern, item.category]))
        if not keywords.strip():
            return []

        client = self._get_client()
        params = {
            "keywords": keywords,
            "taxonomy_id": str(ETSY_CLOTHING_TAXONOMY_ID),
            "limit": "50",
            "sort_on": "score",
        }
        headers = {
            "x-api-key": self._api_key,
        }

        data = await self._request_with_retry(client, params, headers)
        listings = data.get("results", [])

        results: list[ProductMatch] = []
        for listing in listings:
            match = self._map_listing(listing)
            if match is not None:
                results.append(match)
        return results

    async def _request_with_retry(
        self,
        client: httpx.AsyncClient,
        params: dict,
        headers: dict,
    ) -> dict:
        for attempt in range(2):
            try:
                resp = await client.get(ETSY_SEARCH_URL, params=params, headers=headers)
            except httpx.TimeoutException as exc:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError("etsy_timeout", f"Etsy request timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError("etsy_unavailable", f"Etsy request failed: {exc}") from exc

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 403:
                raise ProviderError("auth", "Etsy API key rejected")
            if resp.status_code == 429:
                raise ProviderError("rate_limited", "Etsy rate limit exceeded", retryable=True)
            if resp.status_code >= 500:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError("etsy_unavailable", f"Etsy server error: {resp.status_code}")
            raise SearchError("etsy_unavailable", f"Unexpected Etsy response: {resp.status_code}")

        raise SearchError("etsy_unavailable", "Etsy request failed after retry")

    @staticmethod
    def _map_listing(listing: dict) -> ProductMatch | None:
        try:
            listing_id = listing.get("listing_id", "")
            title = listing.get("title", "").strip()[:200]
            if not title:
                return None

            images = listing.get("images", [])
            if not images:
                return None
            image_url = images[0].get("url_570xN") or images[0].get("url_fullxfull")
            if not image_url:
                return None

            price_data = listing.get("price", {})
            amount = price_data.get("amount")
            if amount is None:
                return None

            currency = price_data.get("currency_code", "USD")
            url = listing.get("url", f"https://www.etsy.com/listing/{listing_id}")
            shop_id = listing.get("shop_id")

            return ProductMatch(
                id=_hash16(f"etsy:{listing_id}"),
                title=title,
                retailer="etsy",
                retailer_display="Etsy",
                price_cents=int(amount),
                currency=currency,
                image_url=image_url,
                product_url=url,
                category=None,
                color=None,
                brand=str(shop_id) if shop_id else None,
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
