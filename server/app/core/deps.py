"""FastAPI dependency providers backed by app.state."""

from fastapi import Request

from app.cache.manager import CacheManager
from app.compositor.red_ring import RedRingCompositor
from app.core.config import Settings
from app.providers.fashion_clip.classifier import FashionSigLIPClassifier
from app.providers.fashion_clip.cropper import GarmentCropper
from app.providers.vision.base import VisionAnalyzer
from app.queue.generation import GenerationQueue
from app.services.ecommerce import EcommerceService
from app.storage.local import LocalStorageClient


def get_storage(request: Request) -> LocalStorageClient:
    return request.app.state.storage


def get_cache(request: Request) -> CacheManager:
    return request.app.state.cache


def get_generation_queue(request: Request) -> GenerationQueue:
    return request.app.state.generation_queue


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_ecommerce_service(request: Request) -> EcommerceService:
    return request.app.state.ecommerce_service


def build_ecommerce_service(
    settings: Settings,
    storage: LocalStorageClient,
    cache: CacheManager,
    queue: GenerationQueue,
    *,
    vision_provider: VisionAnalyzer | None = None,
    classifier: FashionSigLIPClassifier | None = None,
) -> EcommerceService:
    from app.providers.factory import create_fashion_classifier, create_garment_cropper, create_vision_analyzer

    return EcommerceService(
        storage=storage,
        compositor=RedRingCompositor(),
        cropper=create_garment_cropper(settings),
        classifier=classifier or create_fashion_classifier(settings),
        vision_provider=vision_provider or create_vision_analyzer(settings),
        cache=cache,
        queue=queue,
        fashion_clip_top_k=settings.fashion_clip_top_k,
        vlm_timeout_s=settings.vlm_timeout_s,
    )
