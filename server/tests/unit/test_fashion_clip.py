"""Unit tests for GarmentCropper and FashionSigLIPClassifier."""

import io
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import torch
from PIL import Image

from app.models.requests import ClickCoordinates
from app.providers.fashion_clip.classifier import FashionSigLIPClassifier, VECTOR_DIM
from app.providers.fashion_clip.cropper import GarmentCropper, MIN_CROP_SIDE
from app.taxonomy.loader import Taxonomy


@pytest.fixture()
def taxonomy() -> Taxonomy:
    return Taxonomy(
        category=["dress", "jeans", "jacket", "shirt", "skirt"],
        pattern=["solid", "striped", "floral", "plaid", "polka dot"],
        fabric=["cotton", "linen", "denim", "wool", "silk"],
        color=["red", "blue", "green", "black", "white"],
        style=["casual", "formal", "boho", "vintage", "minimalist"],
    )


def _solid_image(width: int, height: int, color: tuple[int, int, int] = (100, 150, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def test_crop_center_click(taxonomy):
    cropper = GarmentCropper(crop_ratio=0.35)
    image = _solid_image(800, 600)
    cropped = cropper.crop(image, ClickCoordinates(x=0.5, y=0.5))
    img = Image.open(io.BytesIO(cropped))
    side = max(MIN_CROP_SIDE, int(0.35 * min(800, 600)))
    assert img.size == (side, side)


def test_crop_corner_click_clamps():
    cropper = GarmentCropper(crop_ratio=0.35)
    image = _solid_image(400, 400)
    cropped = cropper.crop(image, ClickCoordinates(x=0.0, y=0.0))
    img = Image.open(io.BytesIO(cropped))
    assert img.size[0] == img.size[1]
    assert img.size[0] >= MIN_CROP_SIDE


def test_crop_small_image():
    cropper = GarmentCropper(crop_ratio=0.35)
    image = _solid_image(100, 80)
    cropped = cropper.crop(image, ClickCoordinates(x=0.5, y=0.5))
    img = Image.open(io.BytesIO(cropped))
    assert img.size == (100, 80)


def test_crop_converts_rgba():
    cropper = GarmentCropper()
    buf = io.BytesIO()
    Image.new("RGBA", (300, 300), color=(255, 0, 0, 128)).save(buf, format="PNG")
    cropped = cropper.crop(buf.getvalue(), ClickCoordinates(x=0.5, y=0.5))
    img = Image.open(io.BytesIO(cropped))
    assert img.mode == "RGB"


def test_crop_invalid_bytes():
    from app.core.exceptions import ValidationError as AppValidationError

    cropper = GarmentCropper()
    with pytest.raises(AppValidationError):
        cropper.crop(b"not-an-image", ClickCoordinates(x=0.5, y=0.5))


@pytest.mark.asyncio
async def test_classifier_returns_768_dim_vector(taxonomy):
    mock_model = MagicMock()
    mock_preprocess = MagicMock(return_value=torch.zeros(3, 224, 224))
    garment_vec = torch.randn(768)
    mock_model.encode_image.return_value = garment_vec.unsqueeze(0)
    mock_model.encode_text.return_value = torch.randn(5, 768)

    with patch("open_clip.create_model_and_transforms", return_value=(mock_model, None, mock_preprocess)):
        with patch("open_clip.get_tokenizer", return_value=MagicMock(return_value=torch.zeros(5, 77, dtype=torch.long))):
            classifier = FashionSigLIPClassifier(taxonomy, device="cpu")
            image = _solid_image(224, 224)
            result = await classifier.classify(image, top_k=3)

    assert len(result.garment_vector) == VECTOR_DIM
    for axis, labels in result.top_k.items():
        assert axis in taxonomy.model_dump()
        assert all(label in getattr(taxonomy, axis) for label in labels)


@pytest.mark.asyncio
async def test_classifier_deterministic(taxonomy):
    mock_model = MagicMock()
    mock_preprocess = MagicMock(return_value=torch.zeros(3, 224, 224))
    garment_vec = torch.ones(768)
    mock_model.encode_image.return_value = garment_vec.unsqueeze(0)
    mock_model.encode_text.return_value = torch.ones(5, 768)

    with patch("open_clip.create_model_and_transforms", return_value=(mock_model, None, mock_preprocess)):
        with patch("open_clip.get_tokenizer", return_value=MagicMock(return_value=torch.zeros(5, 77, dtype=torch.long))):
            classifier = FashionSigLIPClassifier(taxonomy, device="cpu")
            image = _solid_image(224, 224)
            r1 = await classifier.classify(image, top_k=2)
            r2 = await classifier.classify(image, top_k=2)

    assert r1.garment_vector == r2.garment_vector
    assert r1.top_k == r2.top_k
