"""SSE event models for the identify endpoint."""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from app.models.domain import IdentifiedItem, ProductMatch


class ProgressEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["progress"] = "progress"
    stage: str


class IdentifiedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["identified"] = "identified"
    item: IdentifiedItem


class ProductEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["product"] = "product"
    product: ProductMatch
    index: int


class NoItemEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["no_item"] = "no_item"


class DoneEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["done"] = "done"
    count: int


class ErrorEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["error"] = "error"
    error: str
    message: str
    retryable: bool


IdentifyEvent = Annotated[
    Union[ProgressEvent, IdentifiedEvent, ProductEvent, NoItemEvent, DoneEvent, ErrorEvent],
    Field(discriminator="type"),
]


class CacheHealth(BaseModel):
    memoryEntries: int
    maxEntries: int


class QueueHealth(BaseModel):
    pending: int
    processing: bool


class QdrantHealth(BaseModel):
    reachable: bool
    collections: list[str]


class HealthResponse(BaseModel):
    status: str
    version: str
    cache: CacheHealth
    queue: QueueHealth
    qdrant: QdrantHealth
