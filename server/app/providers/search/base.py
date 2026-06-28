"""ProductSearcher ABC — shared interface for all search providers."""

from abc import ABC, abstractmethod

from app.models.domain import IdentifiedItem, ProductMatch


class ProductSearcher(ABC):
    @abstractmethod
    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]:
        """Search for products matching the identified item."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name: 'google_shopping' | 'ebay' | 'etsy' | 'local_catalog' | 'mock'."""
