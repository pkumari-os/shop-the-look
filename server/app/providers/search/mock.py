"""Mock product searcher for tests and local development."""

from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.search.base import ProductSearcher

_DEFAULT_PRODUCTS = [
    ProductMatch(
        id="mock_ebay_001",
        title="Red Floral Midi Dress - Cotton",
        retailer="ebay",
        retailer_display="eBay",
        price_cents=3499,
        currency="USD",
        image_url="https://example.com/mock/dress1.jpg",
        product_url="https://example.com/mock/item/1",
        category="midi dress",
        color="red",
        brand=None,
        in_stock=True,
        score=None,
    ),
    ProductMatch(
        id="mock_etsy_002",
        title="Handmade Floral Red Dress Boho Style",
        retailer="etsy",
        retailer_display="Etsy",
        price_cents=5900,
        currency="USD",
        image_url="https://example.com/mock/dress2.jpg",
        product_url="https://example.com/mock/item/2",
        category="midi dress",
        color="red",
        brand=None,
        in_stock=True,
        score=None,
    ),
    ProductMatch(
        id="mock_shopify_003",
        title="Cotton Midi Dress in Crimson Floral",
        retailer="shopify",
        retailer_display="Everlane",
        price_cents=8800,
        currency="USD",
        image_url="https://example.com/mock/dress3.jpg",
        product_url="https://example.com/mock/item/3",
        category="midi dress",
        color="red",
        brand="Everlane",
        in_stock=True,
        score=None,
    ),
    ProductMatch(
        id="mock_ebay_004",
        title="Floral Print Summer Dress Red",
        retailer="ebay",
        retailer_display="eBay",
        price_cents=2499,
        currency="USD",
        image_url="https://example.com/mock/dress4.jpg",
        product_url="https://example.com/mock/item/4",
        category=None,
        color=None,
        brand=None,
        in_stock=True,
        score=None,
    ),
]


class MockProductSearcher(ProductSearcher):
    """Returns stable fixture products. Controllable for tests."""

    def __init__(
        self,
        products: list[ProductMatch] | None = None,
    ) -> None:
        self._products = products if products is not None else list(_DEFAULT_PRODUCTS)
        self.call_count = 0

    @property
    def name(self) -> str:
        return "mock"

    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]:
        self.call_count += 1
        return self._products
