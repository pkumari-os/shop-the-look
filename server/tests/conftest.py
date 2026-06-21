"""Shared pytest fixtures for all tests.

Every fixture is function-scoped by default (or explicitly declared)
to prevent state leakage between tests.
"""

import io

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.cache.manager import CacheManager
from app.core.config import Settings, get_settings
from app.core.lifecycle import init_app_state
from app.compositor.red_ring import RedRingCompositor
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.fashion_clip.cropper import GarmentCropper
from app.providers.search.mock import MockProductSearcher as _SearchMockProductSearcher
from app.providers.vision.mock import MockVisionAnalyzer
from app.queue.generation import GenerationQueue
from app.services.ecommerce import EcommerceService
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
        gender="women",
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


class MockFashionSigLIPClassifier:
    """Fake classifier returning a deterministic vector and top-K from the taxonomy."""

    def __init__(self) -> None:
        self.call_count = 0

    async def classify(self, image_bytes: bytes, top_k: int = 5) -> "FashionSigLIPResult":
        from app.models.domain import FashionSigLIPResult

        self.call_count += 1
        vector = [0.01] * 768
        return FashionSigLIPResult(
            garment_vector=vector,
            top_k={
                "category": ["midi dress", "sundress", "maxi dress", "mini dress", "wrap dress"],
                "pattern": ["floral", "solid", "striped", "paisley", "geometric"],
                "fabric": ["cotton", "linen", "silk", "jersey", "chiffon"],
                "color": ["red", "coral", "rose", "crimson", "pink"],
                "style": ["boho", "casual", "romantic", "cottagecore", "vintage"],
            },
        )

    async def encode_image_bytes(self, image_bytes: bytes) -> list[float]:
        return [0.01] * 768

    async def encode_text(self, text: str) -> list[float]:
        return [0.01] * 768


class MockProductSearcher:
    """Controllable mock for any ProductSearcher."""

    def __init__(self, products: list[ProductMatch] | None = None) -> None:
        self._products = products or []
        self.call_count = 0
        self.name = "mock"

    async def search(
        self, item: IdentifiedItem, garment_vector: list[float] | None
    ) -> list[ProductMatch]:
        self.call_count += 1
        return self._products

    def reset(self) -> None:
        self.call_count = 0


@pytest.fixture()
def mock_vision(identified_item_fixture) -> MockVisionAnalyzer:
    return MockVisionAnalyzer(default_item=identified_item_fixture)


@pytest.fixture()
def mock_vision_no_item() -> MockVisionAnalyzer:
    return MockVisionAnalyzer(default_item=None)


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
# Test client with DI overrides on app.state
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(
    tmp_path,
    test_settings,
    mock_vision,
    mock_search,
    mock_fashion_clip,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    """TestClient with isolated storage and mock providers on app.state."""
    from app.main import app

    storage = LocalStorageClient(str(tmp_path))
    cache = CacheManager(storage, max_entries=200, taxonomy_hash="test_taxonomy_hash")
    queue = GenerationQueue()

    test_settings.storage_dir = str(tmp_path)
    init_app_state(app, test_settings)
    app.state.storage = storage
    app.state.cache = cache
    app.state.generation_queue = queue
    app.state.settings = test_settings
    app.state.mock_vision = mock_vision
    app.state.mock_search = mock_search
    app.state.mock_fashion_clip = mock_fashion_clip
    app.state.ecommerce_service = EcommerceService(
        storage=storage,
        compositor=RedRingCompositor(),
        cropper=GarmentCropper(crop_ratio=0.35),
        classifier=mock_fashion_clip,
        vision_provider=mock_vision,
        cache=cache,
        queue=queue,
        fashion_clip_top_k=test_settings.fashion_clip_top_k,
        vlm_timeout_s=test_settings.vlm_timeout_s,
    )

    # Point /generated static mount at the isolated tmp storage
    for route in app.routes:
        if getattr(route, "name", None) == "generated":
            route.directory = str(tmp_path)  # type: ignore[attr-defined]

    # Guard: real httpx calls outside localhost fail in tests
    original_request = httpx.Client.request
    original_async_request = httpx.AsyncClient.request

    def _guard_request(self, method, url, *args, **kwargs):
        url_str = str(url)
        if not any(h in url_str for h in ("localhost", "127.0.0.1", "testserver")):
            raise RuntimeError(f"Unexpected network call in test: {method} {url_str}")
        return original_request(self, method, url, *args, **kwargs)

    async def _guard_async_request(self, method, url, *args, **kwargs):
        url_str = str(url)
        if not any(h in url_str for h in ("localhost", "127.0.0.1", "testserver", "qdrant")):
            raise RuntimeError(f"Unexpected network call in test: {method} {url_str}")
        return await original_async_request(self, method, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "request", _guard_request)
    monkeypatch.setattr(httpx.AsyncClient, "request", _guard_async_request)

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
    from PIL import ImageDraw

    img = Image.new("RGB", (width, height), color=color)
    draw = ImageDraw.Draw(img)
    draw.text((10, 10), label, fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()
