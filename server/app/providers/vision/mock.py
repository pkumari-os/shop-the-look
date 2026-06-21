"""Mock vision analyzer for tests and local development."""

import hashlib
from collections.abc import Callable

from app.models.domain import IdentifiedItem
from app.providers.vision.base import VisionAnalyzer

_DEFAULT_ITEM = IdentifiedItem(
    category="midi dress",
    color="red",
    pattern="floral",
    fabric="cotton",
    brand_cues=None,
    style="boho",
    gender="women",
    confidence=0.87,
)


class MockVisionAnalyzer(VisionAnalyzer):
    """Deterministic mock — register marked-image hashes that should return None."""

    def __init__(
        self,
        default_item: IdentifiedItem | None = _DEFAULT_ITEM,
        no_item_hashes: set[str] | None = None,
        identify_fn: Callable[[bytes, dict[str, list[str]]], IdentifiedItem | None] | None = None,
    ) -> None:
        self._default_item = default_item
        self._no_item_hashes = no_item_hashes or set()
        self._identify_fn = identify_fn
        self.call_count = 0

    @staticmethod
    def image_hash(image_bytes: bytes) -> str:
        return hashlib.sha256(image_bytes).hexdigest()[:16]

    def register_no_item_image(self, marked_image: bytes) -> None:
        self._no_item_hashes.add(self.image_hash(marked_image))

    async def identify(
        self,
        marked_image: bytes,
        top_k: dict[str, list[str]],
    ) -> IdentifiedItem | None:
        self.call_count += 1
        if self._identify_fn is not None:
            return self._identify_fn(marked_image, top_k)
        if self.image_hash(marked_image) in self._no_item_hashes:
            return None
        return self._default_item
