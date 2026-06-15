"""Integration tests for EcommerceService.identify_step."""

import io

import pytest
from PIL import Image

from app.cache.manager import CacheManager, vision_cache_key
from app.compositor.red_ring import RedRingCompositor
from app.models.domain import IdentifiedItem
from app.models.requests import ClickCoordinates
from app.providers.fashion_clip.cropper import GarmentCropper
from app.queue.generation import GenerationQueue
from app.services.ecommerce import EcommerceService
from app.storage.local import LocalStorageClient
from tests.conftest import MockFashionSigLIPClassifier, MockVisionAnalyzer


@pytest.fixture()
def ecommerce_service(tmp_storage, cache, mock_vision, mock_fashion_clip) -> EcommerceService:
    return EcommerceService(
        storage=tmp_storage,
        compositor=RedRingCompositor(),
        cropper=GarmentCropper(crop_ratio=0.35),
        classifier=mock_fashion_clip,
        vision_provider=mock_vision,
        cache=cache,
        queue=GenerationQueue(),
        fashion_clip_top_k=5,
        vlm_timeout_s=30,
    )


def _upload_image(storage: LocalStorageClient, image_id: str, width: int = 400, height: int = 400) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(180, 90, 90)).save(buf, format="JPEG")
    storage.write(f"ecommerce/uploads/{image_id}.jpg", buf.getvalue())


@pytest.mark.asyncio
async def test_identify_step_returns_item_and_vector(ecommerce_service, tmp_storage):
    _upload_image(tmp_storage, "img-001")
    click = ClickCoordinates(x=0.5, y=0.5)

    item, vector = await ecommerce_service.identify_step("img-001", click)

    assert isinstance(item, IdentifiedItem)
    assert len(vector) == 768


@pytest.mark.asyncio
async def test_identify_step_vision_cache_skips_vlm_on_second_call(
    ecommerce_service, tmp_storage, mock_vision, mock_fashion_clip
):
    _upload_image(tmp_storage, "img-002")
    click = ClickCoordinates(x=0.4, y=0.6)

    await ecommerce_service.identify_step("img-002", click)
    assert mock_vision.call_count == 1
    assert mock_fashion_clip.call_count == 1

    item2, vector2 = await ecommerce_service.identify_step("img-002", click)
    assert mock_vision.call_count == 1
    assert mock_fashion_clip.call_count == 2
    assert item2 is not None
    assert len(vector2) == 768


@pytest.mark.asyncio
async def test_identify_step_image_not_found(ecommerce_service):
    from app.core.exceptions import StorageError

    with pytest.raises(StorageError) as exc_info:
        await ecommerce_service.identify_step("missing", ClickCoordinates(x=0.5, y=0.5))
    assert exc_info.value.code == "image_not_found"


@pytest.mark.asyncio
async def test_identify_step_corrupt_image_raises_validation_error(ecommerce_service, tmp_storage):
    from app.core.exceptions import ValidationError as AppValidationError

    tmp_storage.write("ecommerce/uploads/bad.jpg", b"not-a-valid-image")
    with pytest.raises(AppValidationError) as exc_info:
        await ecommerce_service.identify_step("bad", ClickCoordinates(x=0.5, y=0.5))
    assert exc_info.value.code == "invalid_image"


@pytest.mark.asyncio
async def test_identify_step_no_item_still_returns_vector(tmp_storage, cache, mock_fashion_clip):
    mock_vision = MockVisionAnalyzer(default_item=None)
    service = EcommerceService(
        storage=tmp_storage,
        compositor=RedRingCompositor(),
        cropper=GarmentCropper(),
        classifier=mock_fashion_clip,
        vision_provider=mock_vision,
        cache=cache,
        queue=GenerationQueue(),
    )
    _upload_image(tmp_storage, "img-003")

    item, vector = await service.identify_step("img-003", ClickCoordinates(x=0.5, y=0.5))
    assert item is None
    assert len(vector) == 768


@pytest.mark.asyncio
async def test_vision_cache_key_matches_manager():
    key = vision_cache_key("abc", 0.5123, 0.7890)
    assert len(key) == 16
