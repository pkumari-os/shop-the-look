"""Unit tests for Google Shopping adapter via SerpApi."""

import httpx
import pytest

from app.core.exceptions import ProviderError, SearchError
from app.models.domain import IdentifiedItem
from app.providers.search.google_shopping import (
    GoogleShoppingSearcher,
    _build_search_query,
    _infer_currency,
    _pick_product_url,
)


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


MOCK_SHOPPING_RESPONSE = {
    "shopping_results": [
        {
            "position": 1,
            "title": "Red Floral Midi Dress - Women's Fashion",
            "product_id": "12345678901234567",
            "link": "https://www.google.com/shopping/product/123",
            "source": "Nordstrom",
            "price": "$89.99",
            "extracted_price": 89.99,
            "rating": 4.5,
            "reviews": 120,
            "thumbnail": "https://encrypted-tbn0.gstatic.com/shopping?q=tbn:dress1",
        },
        {
            "position": 2,
            "title": "Floral Cotton Dress in Red",
            "product_id": "98765432109876543",
            "link": "https://www.google.com/shopping/product/456",
            "source": "Target",
            "price": "$45.00",
            "extracted_price": 45.00,
            "thumbnail": "https://encrypted-tbn0.gstatic.com/shopping?q=tbn:dress2",
        },
    ]
}


@pytest.mark.asyncio
async def test_happy_path(identified_item):
    def handler(request: httpx.Request) -> httpx.Response:
        assert "api_key" in str(request.url)
        assert "engine=google_shopping" in str(request.url)
        assert "red" in str(request.url)
        return httpx.Response(200, json=MOCK_SHOPPING_RESPONSE)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("test_key", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 2
    assert results[0].retailer == "google_shopping"
    assert results[0].retailer_display == "Nordstrom"
    assert results[0].price_cents == 8999
    assert results[1].retailer_display == "Target"
    assert results[1].price_cents == 4500
    assert searcher.name == "google_shopping"
    await searcher.aclose()


@pytest.mark.asyncio
async def test_empty_query_returns_empty():
    item = IdentifiedItem(
        category=None, color=None, pattern=None, fabric=None,
        brand_cues=None, style=None, confidence=0.1,
    )

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={}))
    client = httpx.AsyncClient(transport=transport)
    searcher = GoogleShoppingSearcher("key", client=client)

    results = await searcher.search(item, None)
    assert results == []
    await searcher.aclose()


@pytest.mark.asyncio
async def test_drops_items_without_thumbnail(identified_item):
    response = {
        "shopping_results": [
            {
                "title": "Dress Without Image",
                "extracted_price": 50.00,
                "link": "https://example.com",
                "source": "Some Store",
                # no thumbnail
            },
        ]
    }

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 0
    await searcher.aclose()


@pytest.mark.asyncio
async def test_drops_items_without_price(identified_item):
    response = {
        "shopping_results": [
            {
                "title": "Dress Without Price",
                "thumbnail": "https://example.com/img.jpg",
                "link": "https://example.com",
                "source": "Store",
                # no extracted_price
            },
        ]
    }

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 0
    await searcher.aclose()


@pytest.mark.asyncio
async def test_401_raises_provider_error(identified_item):
    transport = httpx.MockTransport(lambda r: httpx.Response(401, text="Unauthorized"))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("bad_key", client=client)

    with pytest.raises(ProviderError) as exc_info:
        await searcher.search(identified_item, None)
    assert exc_info.value.code == "auth"
    await searcher.aclose()


@pytest.mark.asyncio
async def test_429_raises_rate_limited(identified_item):
    transport = httpx.MockTransport(lambda r: httpx.Response(429, text="Rate limited"))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    with pytest.raises(ProviderError) as exc_info:
        await searcher.search(identified_item, None)
    assert exc_info.value.code == "rate_limited"
    assert exc_info.value.retryable is True
    await searcher.aclose()


@pytest.mark.asyncio
async def test_500_retries_then_raises(identified_item):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, text="Server Error")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    with pytest.raises(SearchError):
        await searcher.search(identified_item, None)
    assert calls["n"] == 2  # retried once
    await searcher.aclose()


@pytest.mark.asyncio
async def test_empty_shopping_results(identified_item):
    response = {"shopping_results": []}

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert results == []
    await searcher.aclose()


@pytest.mark.asyncio
async def test_no_shopping_results_key(identified_item):
    response = {"search_information": {"total_results": 0}}

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert results == []
    await searcher.aclose()


# ---------------------------------------------------------------------------
# Query builder
# ---------------------------------------------------------------------------


def test_query_includes_gender_for_women():
    item = IdentifiedItem(
        category="midi dress", color="red", pattern="floral",
        fabric="cotton", brand_cues=None, style="boho",
        gender="women", confidence=0.9,
    )
    assert _build_search_query(item) == "women's red cotton floral midi dress"


def test_query_includes_gender_for_men():
    item = IdentifiedItem(
        category="chinos", color="beige", pattern="solid",
        fabric="cotton", brand_cues=None, style="casual",
        gender="men", confidence=0.9,
    )
    assert _build_search_query(item) == "men's beige cotton solid chinos"


def test_query_omits_gender_for_unisex():
    item = IdentifiedItem(
        category="t-shirt", color="black", pattern="solid",
        fabric="cotton", brand_cues=None, style="casual",
        gender="unisex", confidence=0.9,
    )
    assert _build_search_query(item) == "black cotton solid t-shirt"


def test_query_omits_gender_when_none():
    item = IdentifiedItem(
        category="hoodie", color="navy", pattern=None,
        fabric=None, brand_cues=None, style=None,
        gender=None, confidence=0.6,
    )
    assert _build_search_query(item) == "navy hoodie"


def test_query_empty_when_all_attrs_null():
    item = IdentifiedItem(
        category=None, color=None, pattern=None,
        fabric=None, brand_cues=None, style=None,
        gender="unisex", confidence=0.1,
    )
    assert _build_search_query(item) == ""


def test_query_includes_brand_cues_first():
    item = IdentifiedItem(
        category="hiking boots", color="brown", pattern=None,
        fabric="leather", brand_cues="Timberland", style="casual",
        gender="men", confidence=0.95,
    )
    assert _build_search_query(item) == "Timberland men's brown leather hiking boots"


def test_query_includes_fabric_without_brand():
    item = IdentifiedItem(
        category="midi dress", color="red", pattern="floral",
        fabric="silk", brand_cues=None, style="elegant",
        gender="women", confidence=0.9,
    )
    assert _build_search_query(item) == "women's red silk floral midi dress"


# ---------------------------------------------------------------------------
# URL picker
# ---------------------------------------------------------------------------


def test_url_picker_prefers_direct_link():
    r = {
        "link": "https://www.nordstrom.com/s/red-dress/123",
        "product_link": "https://www.google.com/shopping/product/456",
    }
    assert _pick_product_url(r) == "https://www.nordstrom.com/s/red-dress/123"


def test_url_picker_falls_back_to_product_link():
    r = {"product_link": "https://www.google.com/shopping/product/456"}
    assert _pick_product_url(r) == "https://www.google.com/shopping/product/456"


def test_url_picker_constructs_google_product_url():
    r = {"product_id": "999"}
    assert _pick_product_url(r) == "https://www.google.com/shopping/product/999"


def test_url_picker_falls_back_to_search_url():
    r = {"title": "Red Floral Midi Dress"}
    assert "tbm=shop" in (_pick_product_url(r) or "")
    assert "Red+Floral+Midi+Dress" in (_pick_product_url(r) or "")


def test_url_picker_returns_none_when_nothing_usable():
    assert _pick_product_url({}) is None


@pytest.mark.asyncio
async def test_search_uses_direct_link_not_google_redirect(identified_item):
    response = {
        "shopping_results": [
            {
                "title": "Red Dress",
                "extracted_price": 50.0,
                "thumbnail": "https://example.com/img.jpg",
                "link": "https://www.realretailer.com/products/red-dress",
                "product_link": "https://www.google.com/shopping/product/123",
                "source": "RealRetailer",
            },
        ]
    }

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    client = httpx.AsyncClient(transport=transport, base_url="https://serpapi.com")
    searcher = GoogleShoppingSearcher("key", client=client)

    results = await searcher.search(identified_item, None)
    assert len(results) == 1
    assert str(results[0].product_url) == "https://www.realretailer.com/products/red-dress"
    await searcher.aclose()


# ---------------------------------------------------------------------------
# Currency inference
# ---------------------------------------------------------------------------


def test_infer_currency_explicit_field():
    assert _infer_currency({"currency": "INR", "price": "₹1,299"}) == "INR"


def test_infer_currency_falls_back_to_price_symbol_inr():
    assert _infer_currency({"price": "₹1,299"}) == "INR"


def test_infer_currency_falls_back_to_price_symbol_usd():
    assert _infer_currency({"price": "$89.99"}) == "USD"


def test_infer_currency_falls_back_to_price_symbol_gbp():
    assert _infer_currency({"price": "£49.99"}) == "GBP"


def test_infer_currency_falls_back_to_price_symbol_eur():
    assert _infer_currency({"price": "€39.00"}) == "EUR"


def test_infer_currency_no_fields_defaults_usd():
    assert _infer_currency({}) == "USD"


def test_infer_currency_malformed_explicit_field_falls_back_to_price():
    assert _infer_currency({"currency": "XX", "price": "₹500"}) == "INR"
