"""Integration tests for POST /api/identify SSE endpoint."""

import io
import json

import pytest
from PIL import Image

from app.cache.manager import CacheManager, search_cache_key
from app.compositor.red_ring import RedRingCompositor
from app.models.domain import IdentifiedItem, ProductMatch
from app.providers.fashion_clip.cropper import GarmentCropper
from app.queue.generation import GenerationQueue
from app.services.ecommerce import EcommerceService
from app.services.fanout import SearchFanOut
from app.services.reranker import VisualReranker
from app.storage.local import LocalStorageClient
from tests.conftest import MockFashionSigLIPClassifier, MockProductSearcher, MockVisionAnalyzer


def _upload_image(storage: LocalStorageClient, image_id: str) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (400, 400), color=(180, 90, 90)).save(buf, format="JPEG")
    storage.write(f"ecommerce/uploads/{image_id}.jpg", buf.getvalue())


class _FakeReranker:
    """Pass-through reranker that just assigns incremental scores."""

    async def rerank(self, candidates, garment_vector):
        for i, c in enumerate(candidates):
            c.score = 0.9 - (i * 0.05)
        return candidates


@pytest.fixture()
def search_service(tmp_storage, cache, mock_vision, mock_fashion_clip):
    mock_search = MockProductSearcher(products=[
        ProductMatch(
            id="test_prod_1",
            title="Test Product One",
            retailer="ebay",
            retailer_display="eBay",
            price_cents=3000,
            currency="USD",
            image_url="https://example.com/img1.jpg",
            product_url="https://example.com/item/1",
            category=None,
            color=None,
            brand=None,
            in_stock=True,
            score=None,
        ),
        ProductMatch(
            id="test_prod_2",
            title="Test Product Two",
            retailer="etsy",
            retailer_display="Etsy",
            price_cents=5000,
            currency="USD",
            image_url="https://example.com/img2.jpg",
            product_url="https://example.com/item/2",
            category=None,
            color=None,
            brand=None,
            in_stock=True,
            score=None,
        ),
    ])
    fanout = SearchFanOut([mock_search])
    reranker = _FakeReranker()

    return EcommerceService(
        storage=tmp_storage,
        compositor=RedRingCompositor(),
        cropper=GarmentCropper(crop_ratio=0.35),
        classifier=mock_fashion_clip,
        vision_provider=mock_vision,
        cache=cache,
        queue=GenerationQueue(),
        fanout=fanout,
        reranker=reranker,
    ), mock_search, mock_vision


def _parse_sse_events(raw: str) -> list[dict]:
    """Parse raw SSE text into list of {event, data} dicts."""
    events = []
    current_event = None
    current_data = None

    for line in raw.split("\n"):
        if line.startswith("event: "):
            current_event = line[7:].strip()
        elif line.startswith("data: "):
            current_data = line[6:].strip()
        elif line == "" and current_event is not None:
            events.append({
                "event": current_event,
                "data": json.loads(current_data) if current_data else {},
            })
            current_event = None
            current_data = None

    return events


@pytest.mark.asyncio
async def test_identify_sse_happy_path(search_service, tmp_storage):
    service, mock_search, mock_vision = search_service
    _upload_image(tmp_storage, "img-sse-001")

    from app.models.requests import ClickCoordinates

    item, vector = await service.identify_step("img-sse-001", ClickCoordinates(x=0.5, y=0.5))
    assert item is not None

    products = await service.search_step(item, vector)
    assert len(products) == 2
    assert mock_search.call_count == 1


@pytest.mark.asyncio
async def test_search_cache_hit_skips_searcher(search_service, tmp_storage):
    service, mock_search, mock_vision = search_service
    _upload_image(tmp_storage, "img-sse-002")

    from app.models.requests import ClickCoordinates

    item, vector = await service.identify_step("img-sse-002", ClickCoordinates(x=0.5, y=0.5))
    assert item is not None

    # First call: searcher is invoked
    products1 = await service.search_step(item, vector)
    assert mock_search.call_count == 1

    # Second call: should hit search cache, zero additional searcher calls
    products2 = await service.search_step(item, vector)
    assert mock_search.call_count == 1  # not incremented
    assert len(products2) == len(products1)


@pytest.mark.asyncio
async def test_no_item_skips_search(tmp_storage, cache, mock_fashion_clip):
    """When VLM returns None, search_step should not be called."""
    mock_vision = MockVisionAnalyzer(default_item=None)
    mock_search = MockProductSearcher(products=[])
    fanout = SearchFanOut([mock_search])

    service = EcommerceService(
        storage=tmp_storage,
        compositor=RedRingCompositor(),
        cropper=GarmentCropper(),
        classifier=mock_fashion_clip,
        vision_provider=mock_vision,
        cache=cache,
        queue=GenerationQueue(),
        fanout=fanout,
        reranker=_FakeReranker(),
    )
    _upload_image(tmp_storage, "img-sse-003")

    from app.models.requests import ClickCoordinates

    item, vector = await service.identify_step("img-sse-003", ClickCoordinates(x=0.5, y=0.5))
    assert item is None
    # search_step should not be called when item is None
    assert mock_search.call_count == 0


@pytest.mark.asyncio
async def test_search_cache_canonical_key_ignores_brand_cues(search_service, tmp_storage):
    """Two items differing only in brand_cues should hit the same search cache."""
    service, mock_search, _ = search_service

    item1 = IdentifiedItem(
        category="midi dress", color="red", pattern="floral",
        fabric="cotton", brand_cues="Zara", style="boho", confidence=0.88,
    )
    item2 = IdentifiedItem(
        category="midi dress", color="red", pattern="floral",
        fabric="cotton", brand_cues=None, style="boho", confidence=0.72,
    )

    vector = [0.01] * 768

    products1 = await service.search_step(item1, vector)
    assert mock_search.call_count == 1

    products2 = await service.search_step(item2, vector)
    assert mock_search.call_count == 1  # cache hit, same canonical key
