"""FastAPI dependency providers backed by app.state."""

from fastapi import Request

from app.cache.manager import CacheManager
from app.queue.generation import GenerationQueue
from app.storage.local import LocalStorageClient


def get_storage(request: Request) -> LocalStorageClient:
    return request.app.state.storage


def get_cache(request: Request) -> CacheManager:
    return request.app.state.cache


def get_generation_queue(request: Request) -> GenerationQueue:
    return request.app.state.generation_queue
