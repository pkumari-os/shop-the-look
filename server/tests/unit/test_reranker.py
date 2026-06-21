"""Unit tests for visual re-ranker."""

import pytest

from app.models.domain import ProductMatch
from app.services.reranker import VisualReranker, cosine


def _make_product(id: str, title: str = "Test Product") -> ProductMatch:
    return ProductMatch(
        id=id,
        title=title,
        retailer="ebay",
        retailer_display="eBay",
        price_cents=3000,
        currency="USD",
        image_url=f"https://example.com/img_{id}.jpg",
        product_url=f"https://example.com/item/{id}",
        category=None,
        color=None,
        brand=None,
        in_stock=True,
        score=None,
    )


class _MockClassifier:
    """Returns predictable vectors for testing."""

    def __init__(self, vectors: dict[str, list[float]] | None = None):
        self._vectors = vectors or {}
        self._default = [0.5] * 768

    async def encode_image_bytes(self, image_bytes: bytes) -> list[float]:
        # Return a specific vector if URL-keyed, else default
        return self._default


class _MockQdrant:
    def __init__(self):
        self._cache: dict[str, list[float]] = {}

    def get_image_vector(self, url: str) -> list[float] | None:
        return self._cache.get(url)

    def put_image_vector(self, url: str, vector: list[float], fetched_at: float) -> None:
        self._cache[url] = vector


# ---------------------------------------------------------------------------
# Cosine helper
# ---------------------------------------------------------------------------


def test_cosine_identical_vectors():
    v = [1.0, 0.0, 0.0]
    assert cosine(v, v) == pytest.approx(1.0)


def test_cosine_orthogonal_vectors():
    a = [1.0, 0.0, 0.0]
    b = [0.0, 1.0, 0.0]
    assert cosine(a, b) == pytest.approx(0.0)


def test_cosine_opposite_vectors():
    a = [1.0, 0.0]
    b = [-1.0, 0.0]
    assert cosine(a, b) == pytest.approx(-1.0)


def test_cosine_renormalizes_drifted_vectors():
    """Cosine should still return [-1, 1] when input vectors are not unit length."""
    a = [2.0, 0.0]  # not normalized
    b = [2.0, 0.0]
    assert cosine(a, b) == pytest.approx(1.0)


def test_cosine_handles_zero_vector_safely():
    a = [0.0, 0.0, 0.0]
    b = [1.0, 0.0, 0.0]
    assert cosine(a, b) == 0.0


def test_cosine_handles_mismatched_lengths():
    assert cosine([1.0, 0.0], [1.0]) == 0.0
    assert cosine([], [1.0]) == 0.0


# ---------------------------------------------------------------------------
# Re-ranker
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reranker_sorts_by_score():
    """Use Qdrant cache to avoid real HTTP fetches in tests."""
    qdrant = _MockQdrant()
    # Pre-populate cache with vectors that have different similarities to garment
    qdrant._cache["https://example.com/img_1.jpg"] = [0.9] + [0.0] * 767
    qdrant._cache["https://example.com/img_2.jpg"] = [0.5] + [0.3] * 767
    qdrant._cache["https://example.com/img_3.jpg"] = [0.1] + [0.0] * 767

    classifier = _MockClassifier()
    reranker = VisualReranker(
        classifier=classifier,
        qdrant_wrapper=qdrant,
        top_k=20,
        min_score=0.0,
        concurrent_downloads=4,
    )

    candidates = [_make_product("1"), _make_product("2"), _make_product("3")]
    garment_vector = [0.9] + [0.0] * 767

    results = await reranker.rerank(candidates, garment_vector)
    assert len(results) > 0
    # All should have scores set
    for r in results:
        assert r.score is not None
    # First result should have highest score (most similar to garment)
    assert results[0].score >= results[-1].score


@pytest.mark.asyncio
async def test_reranker_filters_below_min_score():
    # classifier returns zero vector -> cosine with non-zero garment = 0
    class ZeroClassifier:
        async def encode_image_bytes(self, image_bytes: bytes) -> list[float]:
            return [0.0] * 768

    reranker = VisualReranker(
        classifier=ZeroClassifier(),
        qdrant_wrapper=None,
        top_k=20,
        min_score=0.5,
        concurrent_downloads=4,
    )

    candidates = [_make_product("1")]
    garment_vector = [1.0] + [0.0] * 767

    results = await reranker.rerank(candidates, garment_vector)
    assert len(results) == 0


@pytest.mark.asyncio
async def test_reranker_respects_top_k():
    qdrant = _MockQdrant()
    for i in range(10):
        qdrant._cache[f"https://example.com/img_{i}.jpg"] = [0.5] * 768

    classifier = _MockClassifier()
    reranker = VisualReranker(
        classifier=classifier,
        qdrant_wrapper=qdrant,
        top_k=2,
        min_score=0.0,
        concurrent_downloads=4,
    )

    candidates = [_make_product(str(i)) for i in range(10)]
    garment_vector = [0.5] * 768

    results = await reranker.rerank(candidates, garment_vector)
    assert len(results) <= 2


@pytest.mark.asyncio
async def test_reranker_uses_qdrant_cache():
    cached_vector = [0.9] + [0.0] * 767
    qdrant = _MockQdrant()
    qdrant._cache["https://example.com/img_1.jpg"] = cached_vector

    classifier = _MockClassifier()
    reranker = VisualReranker(
        classifier=classifier,
        qdrant_wrapper=qdrant,
        top_k=20,
        min_score=0.0,
        concurrent_downloads=4,
    )

    candidates = [_make_product("1")]
    garment_vector = [0.9] + [0.0] * 767

    results = await reranker.rerank(candidates, garment_vector)
    assert len(results) == 1
    # Should have high score since vectors are nearly identical
    assert results[0].score is not None
    assert results[0].score > 0.5


@pytest.mark.asyncio
async def test_reranker_empty_candidates():
    classifier = _MockClassifier()
    reranker = VisualReranker(classifier=classifier, top_k=20, min_score=0.0)

    results = await reranker.rerank([], [0.5] * 768)
    assert results == []


@pytest.mark.asyncio
async def test_reranker_empty_vector():
    classifier = _MockClassifier()
    reranker = VisualReranker(classifier=classifier, top_k=20, min_score=0.0)

    results = await reranker.rerank([_make_product("1")], [])
    assert results == []
