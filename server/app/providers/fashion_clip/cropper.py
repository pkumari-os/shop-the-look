"""Garment cropper — square ROI around click for FashionSigLIP."""

import io

from PIL import Image

from app.core.exceptions import ValidationError as AppValidationError
from app.models.requests import ClickCoordinates

MIN_CROP_SIDE = 128


class GarmentCropper:
    def __init__(self, crop_ratio: float = 0.35) -> None:
        self._crop_ratio = crop_ratio

    def crop(self, image_bytes: bytes, click: ClickCoordinates) -> bytes:
        try:
            img = Image.open(io.BytesIO(image_bytes))
        except Exception:
            raise AppValidationError("invalid_image", "Cannot open image data")

        if img.mode != "RGB":
            img = img.convert("RGB")

        w, h = img.size
        cx = round(click.x * w)
        cy = round(click.y * h)
        side = max(MIN_CROP_SIDE, int(self._crop_ratio * min(w, h)))
        half = side // 2

        left = max(0, cx - half)
        top = max(0, cy - half)
        right = min(w, left + side)
        bottom = min(h, top + side)

        if right - left < side:
            left = max(0, right - side)
        if bottom - top < side:
            top = max(0, bottom - side)
        right = min(w, left + side)
        bottom = min(h, top + side)

        cropped = img.crop((left, top, right, bottom))
        buf = io.BytesIO()
        cropped.save(buf, format="PNG")
        return buf.getvalue()
