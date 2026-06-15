"""Vision analyzer ABC."""

from abc import ABC, abstractmethod

from app.models.domain import IdentifiedItem


class VisionAnalyzer(ABC):
    @abstractmethod
    async def identify(
        self,
        marked_image: bytes,
        top_k: dict[str, list[str]],
    ) -> IdentifiedItem | None:
        """Identify garment in marked image using FashionSigLIP top-K candidates."""
