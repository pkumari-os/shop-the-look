"""SSE event models for the identify endpoint."""

from typing import Literal

from pydantic import BaseModel

from app.models.domain import IdentifiedItem, ProductMatch


class ProgressEvent(BaseModel):
    type: Literal["progress"] = "progress"
    stage: str


class IdentifiedEvent(BaseModel):
    type: Literal["identified"] = "identified"
    item: IdentifiedItem


class ProductEvent(BaseModel):
    type: Literal["product"] = "product"
    product: ProductMatch
    index: int


class NoItemEvent(BaseModel):
    type: Literal["no_item"] = "no_item"


class DoneEvent(BaseModel):
    type: Literal["done"] = "done"
    count: int


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    error: str
    message: str
    retryable: bool


class HealthResponse(BaseModel):
    status: str
    version: str
    cache: dict
    queue: dict
    qdrant: dict
