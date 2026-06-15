"""Verify the test fixtures and conftest mocks are sane."""

import io
from pathlib import Path

import pytest
from PIL import Image

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "fashion"
EXPECTED_FIXTURES = [
    "01_red_dress.jpg",
    "02_denim_jacket.jpg",
    "03_white_sneakers.jpg",
    "04_chinos.jpg",
    "05_houndstooth_blazer.jpg",
    "06_paisley_scarf.jpg",
    "07_leather_boots.jpg",
    "08_background.jpg",
    "09_logo_tee.jpg",
    "10_corner_click.jpg",
]
MAX_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB


class TestFashionFixtures:
    def test_all_files_exist(self):
        for name in EXPECTED_FIXTURES:
            assert (FIXTURE_DIR / name).exists(), f"Missing: {name}"

    @pytest.mark.parametrize("name", EXPECTED_FIXTURES)
    def test_file_under_2mb(self, name):
        size = (FIXTURE_DIR / name).stat().st_size
        assert size < MAX_SIZE_BYTES, f"{name} exceeds 2 MB ({size} bytes)"

    @pytest.mark.parametrize("name", EXPECTED_FIXTURES)
    def test_file_is_valid_image(self, name):
        data = (FIXTURE_DIR / name).read_bytes()
        img = Image.open(io.BytesIO(data))
        assert img.size[0] > 0
        assert img.size[1] > 0


class TestMockProviders:
    async def test_mock_vision_returns_item(self, mock_vision, identified_item_fixture):
        result = await mock_vision.identify(b"fake", {})
        assert result is not None
        assert result.category == "midi dress"
        assert mock_vision.call_count == 1

    async def test_mock_vision_no_item(self, mock_vision_no_item):
        result = await mock_vision_no_item.identify(b"fake", {})
        assert result is None

    async def test_mock_search_returns_products(self, mock_search):
        from app.models.domain import IdentifiedItem
        item = IdentifiedItem(confidence=0.8)
        results = await mock_search.search(item, None)
        assert len(results) == 1
        assert results[0].retailer == "ebay"

    @pytest.mark.asyncio
    async def test_mock_fashion_clip_vector_length(self, mock_fashion_clip):
        data = (FIXTURE_DIR / "01_red_dress.jpg").read_bytes()
        result = await mock_fashion_clip.classify(data)
        assert len(result.garment_vector) == 768
        for axis in ("category", "pattern", "fabric", "color", "style"):
            assert axis in result.top_k
            assert len(result.top_k[axis]) == 5

    def test_tmp_storage_isolation(self, tmp_storage, tmp_path):
        tmp_storage.write("test.txt", b"hello")
        assert tmp_storage.exists("test.txt")
        # Different test — fresh tmp_path
        other = type(tmp_storage)(str(tmp_path / "other"))
        assert not other.exists("test.txt")
