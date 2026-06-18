import io
import json

from PIL import Image

from app.compositor.red_ring import RedRingCompositor
from app.models.domain import ProductMatch
from app.providers.fashion_clip.cropper import GarmentCropper
from app.queue.generation import GenerationQueue
from app.services.ecommerce import EcommerceService
from app.services.fanout import SearchFanOut
from tests.conftest import MockProductSearcher


class _FakeReranker:
    async def rerank(self, candidates, garment_vector):
        for idx, candidate in enumerate(candidates):
            candidate.score = 0.9 - (idx * 0.05)
        return candidates


def _upload_image(storage, image_id: str) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (400, 400), color=(180, 90, 90)).save(buf, format="JPEG")
    storage.write(f"ecommerce/uploads/{image_id}.jpg", buf.getvalue())


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    event = None
    data = None
    for line in raw.splitlines():
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            data = line[6:]
        elif not line and event is not None:
            out.append((event, json.loads(data or "{}")))
            event = None
            data = None
    return out


def test_identify_sse_happy_path(client):
    _upload_image(client.app.state.storage, "img-sse-endpoint")

    products = [
        ProductMatch(
            id="prod1",
            title="Red Floral Midi Dress",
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
        )
    ]
    mock_search = MockProductSearcher(products=products)
    client.app.state.ecommerce_service = EcommerceService(
        storage=client.app.state.storage,
        compositor=RedRingCompositor(),
        cropper=GarmentCropper(crop_ratio=0.35),
        classifier=client.app.state.mock_fashion_clip,
        vision_provider=client.app.state.mock_vision,
        cache=client.app.state.cache,
        queue=GenerationQueue(),
        fanout=SearchFanOut([mock_search]),
        reranker=_FakeReranker(),
    )

    response = client.post(
        "/api/identify",
        json={"imageId": "img-sse-endpoint", "click": {"x": 0.5, "y": 0.5}},
        headers={"accept": "text/event-stream"},
    )

    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert [event for event, _ in events] == [
        "progress",
        "progress",
        "identified",
        "progress",
        "product",
        "done",
    ]
    assert events[0][1] == {"stage": "classifying"}
    assert events[1][1] == {"stage": "identifying"}
    assert events[2][1]["category"] == "midi dress"
    assert "item" not in events[2][1]
    assert events[4][1]["index"] == 0
    assert events[4][1]["title"] == "Red Floral Midi Dress"
    assert events[5][1] == {"count": 1}


def test_identify_image_not_found_returns_404_before_sse(client):
    response = client.post(
        "/api/identify",
        json={"imageId": "missing-image", "click": {"x": 0.5, "y": 0.5}},
        headers={"accept": "text/event-stream"},
    )

    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "image_not_found"
