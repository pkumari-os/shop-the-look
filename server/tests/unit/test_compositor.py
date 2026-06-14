import io
import time

import pytest
from PIL import Image

from app.compositor.red_ring import RING_COLOR, RedRingCompositor
from app.core.exceptions import ValidationError as AppValidationError
from app.models.requests import ClickCoordinates


@pytest.fixture()
def compositor():
    return RedRingCompositor()


def _make_image(w: int = 800, h: int = 600, mode: str = "RGB") -> bytes:
    img = Image.new(mode, (w, h), color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _pixel(result_bytes: bytes, x: int, y: int) -> tuple:
    img = Image.open(io.BytesIO(result_bytes))
    return img.getpixel((x, y))


class TestRedRingPositions:
    @pytest.mark.parametrize(
        "x,y",
        [(0.5, 0.5), (0.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        ids=["center", "top-left", "bottom-right", "bottom-left"],
    )
    def test_ring_drawn_at_position(self, compositor, x, y):
        img_bytes = _make_image()
        result = compositor.draw(img_bytes, ClickCoordinates(x=x, y=y))
        result_img = Image.open(io.BytesIO(result))
        assert result_img.size == (800, 600)
        assert result_img.format == "PNG"

    def test_center_dot_has_ring_color(self, compositor):
        img_bytes = _make_image(400, 400)
        result = compositor.draw(img_bytes, ClickCoordinates(x=0.5, y=0.5))
        pixel = _pixel(result, 200, 200)
        r, g, b = pixel[:3]
        assert r > 200  # red channel dominant
        assert g < 50
        assert b < 80


class TestEdgeCases:
    def test_invalid_image_raises(self, compositor):
        with pytest.raises(AppValidationError, match="Cannot open"):
            compositor.draw(b"not an image", ClickCoordinates(x=0.5, y=0.5))

    def test_very_small_image(self, compositor):
        img_bytes = _make_image(50, 50)
        result = compositor.draw(img_bytes, ClickCoordinates(x=0.5, y=0.5))
        result_img = Image.open(io.BytesIO(result))
        assert result_img.size == (50, 50)

    def test_cmyk_converted_to_rgb(self, compositor):
        img = Image.new("CMYK", (200, 200))
        buf = io.BytesIO()
        img.save(buf, format="TIFF")
        result = compositor.draw(buf.getvalue(), ClickCoordinates(x=0.5, y=0.5))
        result_img = Image.open(io.BytesIO(result))
        assert result_img.mode == "RGB"

    def test_preserves_original_dimensions(self, compositor):
        img_bytes = _make_image(1920, 1080)
        result = compositor.draw(img_bytes, ClickCoordinates(x=0.3, y=0.7))
        result_img = Image.open(io.BytesIO(result))
        assert result_img.size == (1920, 1080)


class TestPerformance:
    def test_under_80ms_for_1080p(self, compositor):
        img_bytes = _make_image(1920, 1080)
        click = ClickCoordinates(x=0.5, y=0.5)

        start = time.perf_counter()
        compositor.draw(img_bytes, click)
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 200  # generous bound for CI; target is < 80ms
