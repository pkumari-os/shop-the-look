"""Qdrant client wrapper — collection bootstrap and product/image vector ops."""

import hashlib

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.core.logging import get_logger

log = get_logger("qdrant")

VECTOR_SIZE = 768


class QdrantWrapper:
    def __init__(
        self,
        url: str,
        *,
        products_collection: str = "fashion_products",
        image_cache_collection: str = "product_image_cache",
        client: QdrantClient | None = None,
    ) -> None:
        self._url = url
        self._products_collection = products_collection
        self._image_cache_collection = image_cache_collection
        self._client = client if client is not None else QdrantClient(url=url, timeout=5.0)

    @property
    def client(self) -> QdrantClient:
        return self._client

    def bootstrap_collections(self) -> None:
        self._ensure_collection(
            self._products_collection,
            payload_indexes={
                "category": PayloadSchemaType.KEYWORD,
                "color": PayloadSchemaType.KEYWORD,
                "brand": PayloadSchemaType.KEYWORD,
                "in_stock": PayloadSchemaType.BOOL,
            },
        )
        self._ensure_collection(
            self._image_cache_collection,
            payload_indexes={
                "url": PayloadSchemaType.KEYWORD,
                "fetched_at": PayloadSchemaType.FLOAT,
            },
        )

    def _ensure_collection(
        self,
        name: str,
        *,
        payload_indexes: dict[str, PayloadSchemaType],
    ) -> None:
        existing = {c.name for c in self._client.get_collections().collections}
        if name not in existing:
            self._client.create_collection(
                collection_name=name,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
            log.info("qdrant_collection_created", collection=name)
        else:
            info = self._client.get_collection(name)
            params = info.config.params.vectors
            size = params.size if hasattr(params, "size") else params.get("size")  # type: ignore[union-attr]
            if size != VECTOR_SIZE:
                log.error(
                    "qdrant_collection_size_mismatch",
                    collection=name,
                    expected=VECTOR_SIZE,
                    actual=size,
                )
                return

        for field_name, schema_type in payload_indexes.items():
            try:
                self._client.create_payload_index(
                    collection_name=name,
                    field_name=field_name,
                    field_schema=schema_type,
                )
            except Exception as exc:
                log.debug("qdrant_payload_index_exists", collection=name, field=field_name, error=str(exc))

    def upsert_products(self, items: list[dict[str, Any]]) -> None:
        points = [
            PointStruct(
                id=item["id"],
                vector=item["vector"],
                payload=item.get("payload", {}),
            )
            for item in items
        ]
        if points:
            self._client.upsert(collection_name=self._products_collection, points=points)

    def search_products(
        self,
        vector: list[float],
        filters: dict[str, Any] | None = None,
        should_filters: dict[str, Any] | None = None,
        limit: int = 20,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        qdrant_filter = _build_filter(filters or {}, should_filters or {}) if (filters or should_filters) else None
        response = self._client.query_points(
            collection_name=self._products_collection,
            query=vector,
            query_filter=qdrant_filter,
            limit=limit,
            with_payload=True,
            score_threshold=score_threshold,
        )
        return [
            {"id": point.id, "score": point.score, "payload": point.payload or {}}
            for point in response.points
        ]

    def get_image_vector(self, url: str) -> list[float] | None:
        results, _ = self._client.scroll(
            collection_name=self._image_cache_collection,
            scroll_filter=Filter(
                must=[FieldCondition(key="url", match=MatchValue(value=url))]
            ),
            limit=1,
            with_vectors=True,
        )
        if not results:
            return None
        vector = results[0].vector
        if isinstance(vector, dict):
            vector = next(iter(vector.values()))
        return list(vector) if vector is not None else None

    def put_image_vector(self, url: str, vector: list[float], fetched_at: float) -> None:
        point_id = int(hashlib.sha256(url.encode()).hexdigest()[:16], 16)
        self._client.upsert(
            collection_name=self._image_cache_collection,
            points=[
                PointStruct(
                    id=point_id,
                    vector=vector,
                    payload={"url": url, "fetched_at": fetched_at},
                )
            ],
        )


def _build_filter(filters: dict[str, Any], should_filters: dict[str, Any]) -> Filter:
    must = []
    should = []
    for key, value in filters.items():
        if value is None:
            continue
        must.append(FieldCondition(key=key, match=MatchValue(value=value)))
    for key, value in should_filters.items():
        if value is None:
            continue
        should.append(FieldCondition(key=key, match=MatchValue(value=value)))
    return Filter(must=must, should=should or None)
