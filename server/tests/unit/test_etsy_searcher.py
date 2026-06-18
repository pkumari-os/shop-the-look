"""Unit tests for Etsy v3 listings adapter."""

import httpx
import pytest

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


@pytest.mark.asyncio
async def test_etsy_searcher_happy_path(identified_item):
    from app.providers.search.etsy import EtsySearcher

    search_response = {
        "results": [
            {
                "listing_id": 98765,
                "title": "Handmade Red Floral Dress",
                "price": {"amount": 5500, "currency_code": "USD"},
                "images": [{"url_570xN": "https://example.com/etsy1.jpg"}],
                "url": "https://www.etsy.com/listing/98765",
                "shop_id": 12345,
            },
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert "x-api-key" in request.headers
        return httpx.Response(200, json=search_response)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://openapi.etsy.com")
    searcher = EtsySearcher("test_key", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 1
    assert results[0].retailer == "etsy"
    assert results[0].price_cents == 5500
    await searcher.aclose()


@pytest.mark.asyncio
async def test_etsy_searcher_empty_query():
    from app.providers.search.etsy import EtsySearcher

    item = IdentifiedItem(
        category=None, color=None, pattern=None, fabric=None,
        brand_cues=None, style=None, confidence=0.1,
    )

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={}))
    client = httpx.AsyncClient(transport=transport)
    searcher = EtsySearcher("key", client=client)

    results = await searcher.search(item, None)
    assert results == []
    await searcher.aclose()


@pytest.mark.asyncio
async def test_etsy_drops_imageless_listings(identified_item):
    from app.providers.search.etsy import EtsySearcher

    search_response = {
        "results": [
            {
                "listing_id": 11111,
                "title": "No Image Listing",
                "price": {"amount": 3000, "currency_code": "USD"},
                "images": [],
                "url": "https://www.etsy.com/listing/11111",
            },
        ]
    }

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=search_response))
    client = httpx.AsyncClient(transport=transport)
    searcher = EtsySearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 0
    await searcher.aclose()
