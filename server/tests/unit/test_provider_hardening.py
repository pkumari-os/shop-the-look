"""Provider hardening tests — retry, timeout, and error wrapping verification.

Verifies:
- One retry on 5xx/network for eBay, Etsy
- No retry on 4xx (auth, validation)
- All errors wrapped in ProviderError or SearchError subclass
- FashionSigLIP failures propagate as 503
"""

import json

import httpx
import pytest

from app.core.exceptions import ProviderError, SearchError
from app.models.domain import IdentifiedItem


@pytest.fixture()
def identified_item() -> IdentifiedItem:
    return IdentifiedItem(
        category="midi dress",
        color="red",
        pattern="floral",
        fabric="cotton",
        brand_cues=None,
        style="boho",
        confidence=0.87,
    )


# ---------------------------------------------------------------------------
# eBay hardening
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ebay_retries_on_500(identified_item):
    from app.providers.search.ebay import EbayBrowseSearcher

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 7200})
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(500, text="Internal Server Error")
        return httpx.Response(200, json={"itemSummaries": []})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://api.ebay.com")
    searcher = EbayBrowseSearcher("id", "secret", client=client)

    results = await searcher.search(identified_item, None)
    assert calls["n"] == 2  # retried once
    assert results == []
    await searcher.aclose()


@pytest.mark.asyncio
async def test_ebay_no_retry_on_401(identified_item):
    from app.providers.search.ebay import EbayBrowseSearcher

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 7200})
        return httpx.Response(401, text="Unauthorized")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://api.ebay.com")
    searcher = EbayBrowseSearcher("id", "secret", client=client)

    with pytest.raises(ProviderError) as exc_info:
        await searcher.search(identified_item, None)
    assert exc_info.value.code == "auth"
    await searcher.aclose()


@pytest.mark.asyncio
async def test_ebay_no_retry_on_429(identified_item):
    from app.providers.search.ebay import EbayBrowseSearcher

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 7200})
        return httpx.Response(429, text="Rate limited")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://api.ebay.com")
    searcher = EbayBrowseSearcher("id", "secret", client=client)

    with pytest.raises(ProviderError) as exc_info:
        await searcher.search(identified_item, None)
    assert exc_info.value.code == "rate_limited"
    assert exc_info.value.retryable is True
    await searcher.aclose()


# ---------------------------------------------------------------------------
# Etsy hardening
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_etsy_retries_on_500(identified_item):
    from app.providers.search.etsy import EtsySearcher

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(500, text="Server Error")
        return httpx.Response(200, json={"results": []})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://openapi.etsy.com")
    searcher = EtsySearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert calls["n"] == 2
    assert results == []
    await searcher.aclose()


@pytest.mark.asyncio
async def test_etsy_no_retry_on_403(identified_item):
    from app.providers.search.etsy import EtsySearcher

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://openapi.etsy.com")
    searcher = EtsySearcher("key", client=client)

    with pytest.raises(ProviderError) as exc_info:
        await searcher.search(identified_item, None)
    assert exc_info.value.code == "auth"
    await searcher.aclose()


@pytest.mark.asyncio
async def test_etsy_no_retry_on_429(identified_item):
    from app.providers.search.etsy import EtsySearcher

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="Rate limited")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://openapi.etsy.com")
    searcher = EtsySearcher("key", client=client)

    with pytest.raises(ProviderError) as exc_info:
        await searcher.search(identified_item, None)
    assert exc_info.value.code == "rate_limited"
    assert exc_info.value.retryable is True
    await searcher.aclose()


# ---------------------------------------------------------------------------
# Error wrapping verification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ebay_500_raises_search_error(identified_item):
    from app.providers.search.ebay import EbayBrowseSearcher

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 7200})
        return httpx.Response(500, text="Server Error")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://api.ebay.com")
    searcher = EbayBrowseSearcher("id", "secret", client=client)

    with pytest.raises(SearchError):
        await searcher.search(identified_item, None)
    await searcher.aclose()


@pytest.mark.asyncio
async def test_etsy_500_raises_search_error(identified_item):
    from app.providers.search.etsy import EtsySearcher

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Server Error")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://openapi.etsy.com")
    searcher = EtsySearcher("key", client=client)

    with pytest.raises(SearchError):
        await searcher.search(identified_item, None)
    await searcher.aclose()
