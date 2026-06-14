"""Red-ring compositor — draws a visible marker at click coordinates.

The marker tells the VLM exactly which region the user clicked.
Both ShopTheLook and Explainer variants use this compositor identically.
"""

import io

from PIL import Image, ImageDraw

from app.core.exceptions import ValidationError as AppValidationError
from app.models.requests import ClickCoordinates

RING_COLOR = "#FF0033"
STROKE_WIDTH = 4
DOT_RADIUS = 3
MIN_RING_RADIUS = 8
RADIUS_RATIO = 0.05


class RedRingCompositor:
    def draw(self, image_bytes: bytes, click: ClickCoordinates) -> bytes:
        try:
            img = Image.open(io.BytesIO(image_bytes))
        except Exception:
            raise AppValidationError("invalid_image", "Cannot open image data")

        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")

        w, h = img.size
        cx = round(click.x * w)
        cy = round(click.y * h)
        radius = max(MIN_RING_RADIUS, int(max(w, h) * RADIUS_RATIO))

        draw = ImageDraw.Draw(img)

        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=RING_COLOR,
            width=STROKE_WIDTH,
        )

        draw.ellipse(
            [cx - DOT_RADIUS, cy - DOT_RADIUS, cx + DOT_RADIUS, cy + DOT_RADIUS],
            fill=RING_COLOR,
        )

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
