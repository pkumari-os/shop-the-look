import pytest

from app.models.domain import IdentifiedItem
from app.providers.search.local_catalog import LocalCatalogSearcher


class _ClassifierUsesText:
    def __init__(self) -> None:
        self.encoded_text: str | None = None

    async def encode_text(self, text: str) -> list[float]:
        self.encoded_text = text
        return [0.01] * 768

    async def encode_image_bytes(self, image_bytes: bytes) -> list[float]:
        raise AssertionError("encode_image_bytes should not be used for text fallback")


class _QdrantStub:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def search_products(
        self,
        vector: list[float],
        filters: dict | None = None,
        should_filters: dict | None = None,
        limit: int = 20,
        score_threshold: float | None = None,
    ) -> list[dict]:
        self.calls.append(
            {
                "vector": vector,
                "filters": filters,
                "should_filters": should_filters,
                "limit": limit,
                "score_threshold": score_threshold,
            }
        )
        return []


@pytest.fixture()
def identified_item() -> IdentifiedItem:
    return IdentifiedItem(
        category="midi dress",
        color="red",
        pattern="floral",
        fabric="cotton",
        brand_cues=None,
        style="boho",
        confidence=0.87,
    )


@pytest.mark.asyncio
async def test_local_catalog_fallback_uses_text_encoder(identified_item):
    classifier = _ClassifierUsesText()
    qdrant = _QdrantStub()
    searcher = LocalCatalogSearcher(qdrant_wrapper=qdrant, classifier=classifier)

    results = await searcher.search(identified_item, garment_vector=None)

    assert results == []
    assert classifier.encoded_text == "red floral midi dress"
    assert len(qdrant.calls) == 1


@pytest.mark.asyncio
async def test_local_catalog_passes_category_and_color_filters(identified_item):
    classifier = _ClassifierUsesText()
    qdrant = _QdrantStub()
    searcher = LocalCatalogSearcher(qdrant_wrapper=qdrant, classifier=classifier, min_score=0.2)

    await searcher.search(identified_item, garment_vector=[0.01] * 768)

    assert qdrant.calls[0]["filters"] == {"category": "midi dress", "in_stock": True}
    assert qdrant.calls[0]["should_filters"] == {"color": "red"}
    assert qdrant.calls[0]["score_threshold"] == 0.2
