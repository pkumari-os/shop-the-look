"""eBay Browse API adapter with OAuth client-credentials flow."""

import hashlib
import random
import time

import httpx

from app.core.exceptions import ProviderError, SearchError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

log = get_logger("ebay")

EBAY_TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
EBAY_SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
EBAY_SCOPE = "https://api.ebay.com/oauth/api_scope"

# eBay category: Clothing, Shoes & Accessories
EBAY_CATEGORY_ID = "11450"


def _hash16(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class EbayTokenManager:
    """Caches eBay OAuth app token in memory; refreshes 60s before expiry."""

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str | None = None
        self._expires_at: float = 0.0

    async def get_token(self, client: httpx.AsyncClient) -> str:
        if self._token and time.time() < self._expires_at:
            return self._token

        try:
            resp = await client.post(
                EBAY_TOKEN_URL,
                data={
                    "grant_type": "client_credentials",
                    "scope": EBAY_SCOPE,
                },
                auth=(self._client_id, self._client_secret),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        except httpx.HTTPError as exc:
            raise ProviderError("auth", f"eBay token request failed: {exc}") from exc

        if resp.status_code != 200:
            raise ProviderError("auth", f"eBay token error: {resp.status_code}")

        data = resp.json()
        self._token = data["access_token"]
        expires_in = data.get("expires_in", 7200)
        self._expires_at = time.time() + expires_in - 60
        return self._token


class EbayBrowseSearcher(ProductSearcher):
    """Live search against eBay Browse API."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        marketplace_id: str = "EBAY_US",
        timeout_s: int = 10,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._token_mgr = EbayTokenManager(client_id, client_secret)
        self._marketplace_id = marketplace_id
        self._timeout_s = timeout_s
        self._client = client
        self._owns_client = client is None

    @property
    def name(self) -> str:
        return "ebay"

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
        token = await self._token_mgr.get_token(client)

        params = {
            "q": q,
            "category_ids": EBAY_CATEGORY_ID,
            "filter": "price:[10..500],deliveryCountry:US,conditionIds:{1000|1500|3000}",
            "limit": "50",
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": self._marketplace_id,
        }

        resp = await self._request_with_retry(client, params, headers)
        summaries = resp.get("itemSummaries", [])

        results: list[ProductMatch] = []
        for s in summaries:
            match = self._map_summary(s)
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
                resp = await client.get(EBAY_SEARCH_URL, params=params, headers=headers)
            except httpx.TimeoutException as exc:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError("ebay_timeout", f"eBay request timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError("ebay_unavailable", f"eBay request failed: {exc}") from exc

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 401:
                raise ProviderError("auth", "eBay token refresh failed")
            if resp.status_code == 429:
                raise ProviderError("rate_limited", "eBay rate limit exceeded", retryable=True)
            if resp.status_code >= 500:
                if attempt == 0:
                    await _jittered_backoff()
                    continue
                raise SearchError("ebay_unavailable", f"eBay server error: {resp.status_code}")
            raise SearchError("ebay_unavailable", f"Unexpected eBay response: {resp.status_code}")

        raise SearchError("ebay_unavailable", "eBay request failed after retry")

    @staticmethod
    def _map_summary(s: dict) -> ProductMatch | None:
        try:
            image_url = s.get("image", {}).get("imageUrl")
            price_val = s.get("price", {}).get("value")
            if not image_url or not price_val:
                return None

            item_id = s.get("itemId", "")
            return ProductMatch(
                id=_hash16(f"ebay:{item_id}"),
                title=s.get("title", "").strip()[:200],
                retailer="ebay",
                retailer_display="eBay",
                price_cents=round(float(price_val) * 100),
                currency=s.get("price", {}).get("currency", "USD"),
                image_url=image_url,
                product_url=s.get("itemWebUrl", f"https://www.ebay.com/itm/{item_id}"),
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
