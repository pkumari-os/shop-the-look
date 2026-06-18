"""Unit tests for search fan-out and dedup."""

import pytest

from app.models.domain import IdentifiedItem, ProductMatch
from app.services.fanout import SearchFanOut, dedupe, normalize_title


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


def _make_product(id: str, title: str, retailer: str, price_cents: int = 3000) -> ProductMatch:
    return ProductMatch(
        id=id,
        title=title,
        retailer=retailer,
        retailer_display=retailer.title(),
        price_cents=price_cents,
        currency="USD",
        image_url="https://example.com/img.jpg",
        product_url="https://example.com/item/1",
        category=None,
        color=None,
        brand=None,
        in_stock=True,
        score=None,
    )


# ---------------------------------------------------------------------------
# Normalize title
# ---------------------------------------------------------------------------


def test_normalize_title_lowercases():
    assert normalize_title("Red Floral Dress") == "red floral dress"


def test_normalize_title_collapses_whitespace():
    assert normalize_title("Red  Floral   Dress") == "red floral dress"


def test_normalize_title_strips():
    assert normalize_title("  Red Dress  ") == "red dress"


# ---------------------------------------------------------------------------
# Dedupe
# ---------------------------------------------------------------------------


def test_dedupe_removes_duplicates_same_retailer():
    products = [
        _make_product("1", "Red Dress", "ebay"),
        _make_product("2", "red dress", "ebay"),
        _make_product("3", "  Red  Dress  ", "ebay"),
    ]
    result = dedupe(products)
    assert len(result) == 1


def test_dedupe_keeps_same_title_different_retailer():
    products = [
        _make_product("1", "Red Dress", "ebay"),
        _make_product("2", "Red Dress", "etsy"),
    ]
    result = dedupe(products)
    assert len(result) == 2


# ---------------------------------------------------------------------------
# Fan-out
# ---------------------------------------------------------------------------


class _FakeSearcher:
    def __init__(self, name: str, products: list[ProductMatch] | None = None, raises: Exception | None = None):
        self._name = name
        self._products = products or []
        self._raises = raises

    @property
    def name(self) -> str:
        return self._name

    async def search(self, item, garment_vector):
        if self._raises:
            raise self._raises
        return self._products


@pytest.mark.asyncio
async def test_fanout_merges_all_sources(identified_item):
    s1 = _FakeSearcher("ebay", [_make_product("1", "eBay Dress", "ebay")])
    s2 = _FakeSearcher("etsy", [_make_product("2", "Etsy Dress", "etsy")])
    s3 = _FakeSearcher("local", [_make_product("3", "Local Dress", "shopify")])

    fanout = SearchFanOut([s1, s2, s3])
    results = await fanout.search(identified_item, [0.01] * 768)
    assert len(results) == 3


@pytest.mark.asyncio
async def test_fanout_one_fails_others_continue(identified_item):
    s1 = _FakeSearcher("ebay", raises=RuntimeError("eBay down"))
    s2 = _FakeSearcher("etsy", [_make_product("2", "Etsy Dress", "etsy")])
    s3 = _FakeSearcher("local", [_make_product("3", "Local Dress", "shopify")])

    fanout = SearchFanOut([s1, s2, s3])
    results = await fanout.search(identified_item, [0.01] * 768)
    assert len(results) == 2


@pytest.mark.asyncio
async def test_fanout_all_fail_returns_empty(identified_item):
    s1 = _FakeSearcher("ebay", raises=RuntimeError("down"))
    s2 = _FakeSearcher("etsy", raises=RuntimeError("down"))

    fanout = SearchFanOut([s1, s2])
    results = await fanout.search(identified_item, [0.01] * 768)
    assert results == []


@pytest.mark.asyncio
async def test_fanout_caps_at_60(identified_item):
    products = [_make_product(str(i), f"Product {i}", "ebay") for i in range(80)]
    s1 = _FakeSearcher("ebay", products)

    fanout = SearchFanOut([s1])
    results = await fanout.search(identified_item, None)
    assert len(results) <= 60


@pytest.mark.asyncio
async def test_fanout_no_searchers(identified_item):
    fanout = SearchFanOut([])
    results = await fanout.search(identified_item, None)
    assert results == []
