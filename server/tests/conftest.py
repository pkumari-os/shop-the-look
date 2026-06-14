"""Shared pytest fixtures for all tests.

Every fixture is function-scoped by default (or explicitly declared)
to prevent state leakage between tests.
"""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.cache.manager import CacheManager
from app.core.config import Settings
from app.models.domain import IdentifiedItem, ProductMatch
from app.storage.local import LocalStorageClient


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


@pytest.fixture()
def tmp_storage(tmp_path) -> LocalStorageClient:
    """LocalStorageClient rooted at a fresh tmp directory."""
    return LocalStorageClient(str(tmp_path))


# ---------------------------------------------------------------------------
# Settings override helper
# ---------------------------------------------------------------------------


@pytest.fixture()
def test_settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        storage_dir=str(tmp_path),
        vision_provider="mock",
        search_providers="mock",
    )


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


@pytest.fixture()
def cache(tmp_storage) -> CacheManager:
    return CacheManager(tmp_storage, max_entries=200, taxonomy_hash="test_taxonomy_hash")


# ---------------------------------------------------------------------------
# Domain model fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def identified_item_fixture() -> IdentifiedItem:
    return IdentifiedItem(
        category="midi dress",
        color="red",
        pattern="floral",
        fabric="cotton",
        brand_cues=None,
        style="boho",
        confidence=0.87,
    )


@pytest.fixture()
def product_match_fixture() -> ProductMatch:
    return ProductMatch(
        id="abc123456789",
        title="Red Floral Midi Dress",
        retailer="ebay",
        retailer_display="eBay",
        price_cents=2999,
        currency="USD",
        image_url="https://example.com/dress.jpg",  # type: ignore[arg-type]
        product_url="https://example.com/item/123",  # type: ignore[arg-type]
        category="midi dress",
        color="red",
        brand=None,
        in_stock=True,
        score=0.82,
    )


# ---------------------------------------------------------------------------
# Mock providers
# ---------------------------------------------------------------------------


class MockVisionAnalyzer:
    """Controllable mock for QwenVLAnalyzer."""

    def __init__(self, result: IdentifiedItem | None = None) -> None:
        self._result = result
        self.call_count = 0

    async def identify(self, marked_image: bytes, top_k: dict) -> IdentifiedItem | None:
        self.call_count += 1
        return self._result

    def reset(self) -> None:
        self.call_count = 0


class MockProductSearcher:
    """Controllable mock for any ProductSearcher."""

    def __init__(self, products: list[ProductMatch] | None = None) -> None:
        self._products = products or []
        self.call_count = 0
        self.name = "mock"

    async def search(self, item: IdentifiedItem, garment_vector: list[float] | None) -> list[ProductMatch]:
        self.call_count += 1
        return self._products

    def reset(self) -> None:
        self.call_count = 0


class MockFashionSigLIPClassifier:
    """Fake classifier returning a deterministic vector and top-K from the taxonomy."""

    def __init__(self) -> None:
        self.call_count = 0

    def classify(self, image_bytes: bytes, top_k: int = 5) -> dict:
        self.call_count += 1
        vector = [0.01] * 768
        return {
            "garment_vector": vector,
            "top_k": {
                "category": ["midi dress", "sundress", "maxi dress", "mini dress", "wrap dress"],
                "pattern": ["floral", "solid", "striped", "paisley", "geometric"],
                "fabric": ["cotton", "linen", "silk", "jersey", "chiffon"],
                "color": ["red", "coral", "rose", "crimson", "pink"],
                "style": ["boho", "casual", "romantic", "cottagecore", "vintage"],
            },
        }

    def encode_image_bytes(self, image_bytes: bytes) -> list[float]:
        return [0.01] * 768


@pytest.fixture()
def mock_vision(identified_item_fixture) -> MockVisionAnalyzer:
    return MockVisionAnalyzer(result=identified_item_fixture)


@pytest.fixture()
def mock_vision_no_item() -> MockVisionAnalyzer:
    return MockVisionAnalyzer(result=None)


@pytest.fixture()
def mock_search(product_match_fixture) -> MockProductSearcher:
    return MockProductSearcher(products=[product_match_fixture])


@pytest.fixture()
def mock_search_empty() -> MockProductSearcher:
    return MockProductSearcher(products=[])


@pytest.fixture()
def mock_fashion_clip() -> MockFashionSigLIPClassifier:
    return MockFashionSigLIPClassifier()


# ---------------------------------------------------------------------------
# Test client
# ---------------------------------------------------------------------------


@pytest.fixture()
def client() -> TestClient:
    from app.main import app
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Fashion image helpers
# ---------------------------------------------------------------------------


def make_fashion_image(
    width: int,
    height: int,
    color: tuple[int, int, int],
    label: str,
    fmt: str = "JPEG",
) -> bytes:
    """Create a solid-colour test image with a label printed on it."""
    from PIL import ImageDraw, ImageFont

    img = Image.new("RGB", (width, height), color=color)
    draw = ImageDraw.Draw(img)
    draw.text((10, 10), label, fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()
