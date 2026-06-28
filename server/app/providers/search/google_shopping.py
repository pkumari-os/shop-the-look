"""Google Shopping adapter via SerpApi.

Uses the SerpApi Google Shopping engine to search for fashion products.
Free tier: 250 searches/month. Sign up at https://serpapi.com
"""

import hashlib
import random
from urllib.parse import quote_plus

import httpx

from app.core.exceptions import ProviderError, SearchError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

log = get_logger("google_shopping")

SERPAPI_URL = "https://serpapi.com/search"


def _hash16(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _build_search_query(item: IdentifiedItem) -> str:
    """Construct a Google Shopping query string from identified attributes.

    Order: brand_cues (if present) → gender modifier → color → fabric →
    pattern → category. Brand cue goes first for highest precision.
    Fabric is retail-native vocabulary that narrows material-specific results.
    """
    parts: list[str] = []
    if item.brand_cues:
        parts.append(item.brand_cues)
    gender = getattr(item, "gender", None)
    if gender and gender.lower() not in ("unisex", "unknown", "none"):
        parts.append(f"{gender}'s" if gender.lower() in ("women", "men") else gender)
    for value in (item.color, item.fabric, item.pattern, item.category):
        if value:
            parts.append(value)
    return " ".join(parts).strip()


_SYMBOL_TO_CURRENCY: dict[str, str] = {
    "₹": "INR",
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
    "A$": "AUD",
    "C$": "CAD",
    "S$": "SGD",
    "$": "USD",  # plain $ checked last so multi-char prefixes match first
}


def _infer_currency(r: dict) -> str:
    """Infer ISO 4217 currency from a SerpApi shopping result.

    Prefers the explicit ``currency`` field when SerpApi includes it.
    Falls back to parsing the leading symbol of the ``price`` string
    (e.g. "₹1,299" → "INR") because SerpApi does not populate ``currency``
    for all locales (e.g. gl=in returns Indian prices without the field).
    """
    raw = (r.get("currency") or "").strip().upper()
    if len(raw) == 3:
        return raw
    price_str = (r.get("price") or "").strip()
    for symbol, code in _SYMBOL_TO_CURRENCY.items():
        if price_str.startswith(symbol):
            return code
    return "USD"


def _pick_product_url(r: dict) -> str | None:
    """Return the best available product URL from a SerpApi result.

    Prefer direct retailer links, fall back to Google Shopping product page,
    and finally a Google Shopping search URL keyed to the product title.
    """
    # SerpApi sometimes exposes a direct outbound 'link' (eBay, retailer site).
    for key in ("link", "product_link", "merchant_link", "serpapi_product_api"):
        url = r.get(key)
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            return url

    product_id = r.get("product_id")
    if product_id:
        return f"https://www.google.com/shopping/product/{product_id}"

    title = r.get("title")
    if title:
        return f"https://www.google.com/search?tbm=shop&q={quote_plus(title)}"
    return None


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
        q = _build_search_query(item)
        if not q:
            log.info("google_shopping_skip", reason="empty_query")
            return []

        client = self._get_client()
        params = {
            "engine": "google_shopping",
            "location": "India",
            "q": q,
            "gl": "in",
            "hl": "en",
            "api_key": self._api_key,
        }

        log.info("google_shopping_request", query=q)
        data = await self._request_with_retry(client, params)

        # SerpApi exposes both 'shopping_results' (main grid) and
        # 'inline_shopping_results' (carousel). Combine when present.
        raw_results: list[dict] = []
        for key in ("shopping_results", "inline_shopping_results"):
            value = data.get(key)
            if isinstance(value, list):
                raw_results.extend(value)

        results: list[ProductMatch] = []
        dropped = {"no_title": 0, "no_image": 0, "no_price": 0, "validation": 0}
        for item_data in raw_results:
            match = self._map_result(item_data, dropped)
            if match is not None:
                results.append(match)

        log.info(
            "google_shopping_response",
            query=q,
            raw_count=len(raw_results),
            mapped_count=len(results),
            dropped=dropped,
        )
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
    def _map_result(r: dict, dropped: dict[str, int] | None = None) -> ProductMatch | None:
        if dropped is None:
            dropped = {"no_title": 0, "no_image": 0, "no_price": 0, "validation": 0}
        try:
            title = (r.get("title") or "").strip()[:200]
            if not title:
                dropped["no_title"] += 1
                return None

            thumbnail = r.get("thumbnail")
            if not thumbnail:
                dropped["no_image"] += 1
                return None

            extracted_price = r.get("extracted_price")
            if extracted_price is None or extracted_price <= 0:
                dropped["no_price"] += 1
                return None

            product_url = _pick_product_url(r)
            if not product_url:
                dropped["validation"] += 1
                return None

            product_id = r.get("product_id", "")
            source = r.get("source") or "Google Shopping"

            return ProductMatch(
                id=_hash16(f"google_shopping:{product_id or title}"),
                title=title,
                retailer="google_shopping",
                retailer_display=source,
                price_cents=round(float(extracted_price) * 100),
                currency=_infer_currency(r),
                image_url=thumbnail,
                product_url=product_url,
                category=None,
                color=None,
                brand=r.get("brand"),
                in_stock=True,
                score=None,
            )
        except (ValueError, KeyError, TypeError):
            dropped["validation"] += 1
            return None

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None


async def _jittered_backoff() -> None:
    """250-500ms jittered backoff."""
    import asyncio

    await asyncio.sleep(random.uniform(0.25, 0.5))
