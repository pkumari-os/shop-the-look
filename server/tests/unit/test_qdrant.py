"""Unit tests for QdrantWrapper."""

import time

import pytest
from qdrant_client import QdrantClient

from app.storage.qdrant_client import QdrantWrapper, VECTOR_SIZE


@pytest.fixture()
def qdrant_wrapper() -> QdrantWrapper:
    client = QdrantClient(":memory:")
    wrapper = QdrantWrapper(
        ":memory:",
        products_collection="test_products",
        image_cache_collection="test_image_cache",
        client=client,
    )
    wrapper.bootstrap_collections()
    return wrapper


def test_bootstrap_idempotent(qdrant_wrapper: QdrantWrapper):
    qdrant_wrapper.bootstrap_collections()
    names = {c.name for c in qdrant_wrapper.client.get_collections().collections}
    assert "test_products" in names
    assert "test_image_cache" in names


def test_upsert_and_search_products(qdrant_wrapper: QdrantWrapper):
    vector = [0.1] * VECTOR_SIZE
    qdrant_wrapper.upsert_products(
        [
            {
                "id": 1,
                "vector": vector,
                "payload": {
                    "category": "midi dress",
                    "color": "red",
                    "brand": "Acme",
                    "in_stock": True,
                },
            }
        ]
    )
    results = qdrant_wrapper.search_products(vector, filters={"category": "midi dress"}, limit=5)
    assert len(results) >= 1
    assert results[0]["payload"]["category"] == "midi dress"


def test_image_vector_cache(qdrant_wrapper: QdrantWrapper):
    url = "https://example.com/dress.jpg"
    vector = [0.2] * VECTOR_SIZE
    fetched_at = time.time()

    assert qdrant_wrapper.get_image_vector(url) is None
    qdrant_wrapper.put_image_vector(url, vector, fetched_at)
    cached = qdrant_wrapper.get_image_vector(url)
    assert cached is not None
    assert len(cached) == VECTOR_SIZE
