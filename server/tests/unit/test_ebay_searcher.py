"""Unit tests for eBay Browse API adapter."""

import json

import httpx
import pytest

from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.mock import MockProductSearcher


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
# Mock searcher
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mock_searcher_returns_defaults(identified_item):
    searcher = MockProductSearcher()
    results = await searcher.search(identified_item, None)
    assert len(results) == 4
    assert searcher.call_count == 1
    assert searcher.name == "mock"


@pytest.mark.asyncio
async def test_mock_searcher_custom_products(identified_item):
    custom = [
        ProductMatch(
            id="test1",
            title="Test Product",
            retailer="ebay",
            retailer_display="eBay",
            price_cents=1000,
            currency="USD",
            image_url="https://example.com/img.jpg",
            product_url="https://example.com/item/1",
            category=None,
            color=None,
            brand=None,
            in_stock=True,
            score=None,
        )
    ]
    searcher = MockProductSearcher(products=custom)
    results = await searcher.search(identified_item, None)
    assert len(results) == 1
    assert results[0].id == "test1"


@pytest.mark.asyncio
async def test_mock_searcher_empty(identified_item):
    searcher = MockProductSearcher(products=[])
    results = await searcher.search(identified_item, None)
    assert results == []


# ---------------------------------------------------------------------------
# eBay adapter
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ebay_searcher_happy_path(identified_item):
    from app.providers.search.ebay import EbayBrowseSearcher

    token_response = {"access_token": "test_token", "expires_in": 7200}
    search_response = {
        "itemSummaries": [
            {
                "itemId": "12345",
                "title": "Red Floral Midi Dress",
                "price": {"value": "45.00", "currency": "USD"},
                "image": {"imageUrl": "https://example.com/img.jpg"},
                "itemWebUrl": "https://www.ebay.com/itm/12345",
            },
            {
                "itemId": "12346",
                "title": "Another Red Dress",
                "price": {"value": "55.00", "currency": "USD"},
                "image": {"imageUrl": "https://example.com/img2.jpg"},
                "itemWebUrl": "https://www.ebay.com/itm/12346",
            },
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2/token" in str(request.url):
            return httpx.Response(200, json=token_response)
        return httpx.Response(200, json=search_response)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://api.ebay.com")
    searcher = EbayBrowseSearcher(
        "test_id", "test_secret", timeout_s=10, client=client,
    )

    results = await searcher.search(identified_item, None)
    assert len(results) == 2
    assert results[0].retailer == "ebay"
    assert results[0].price_cents == 4500
    await searcher.aclose()


@pytest.mark.asyncio
async def test_ebay_searcher_empty_query():
    from app.providers.search.ebay import EbayBrowseSearcher

    item = IdentifiedItem(
        category=None, color=None, pattern=None, fabric=None,
        brand_cues=None, style=None, confidence=0.1,
    )

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={}))
    client = httpx.AsyncClient(transport=transport)
    searcher = EbayBrowseSearcher("id", "secret", client=client)

    results = await searcher.search(item, None)
    assert results == []
    await searcher.aclose()


@pytest.mark.asyncio
async def test_ebay_searcher_drops_items_without_image(identified_item):
    from app.providers.search.ebay import EbayBrowseSearcher

    token_response = {"access_token": "test_token", "expires_in": 7200}
    search_response = {
        "itemSummaries": [
            {
                "itemId": "111",
                "title": "No Image Dress",
                "price": {"value": "30.00", "currency": "USD"},
                "image": {},
                "itemWebUrl": "https://www.ebay.com/itm/111",
            },
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2/token" in str(request.url):
            return httpx.Response(200, json=token_response)
        return httpx.Response(200, json=search_response)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://api.ebay.com")
    searcher = EbayBrowseSearcher("id", "secret", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 0
    await searcher.aclose()
