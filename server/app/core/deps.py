"""FastAPI dependency providers backed by app.state."""

from fastapi import Request

from app.cache.manager import CacheManager
from app.compositor.red_ring import RedRingCompositor
from app.core.config import Settings
from app.providers.fashion_clip.classifier import FashionSigLIPClassifier
from app.providers.fashion_clip.cropper import GarmentCropper
from app.providers.search.base import ProductSearcher
from app.providers.vision.base import VisionAnalyzer
from app.queue.generation import GenerationQueue
from app.services.ecommerce import EcommerceService
from app.services.fanout import SearchFanOut
from app.services.reranker import VisualReranker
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


def _create_searchers(settings: Settings, qdrant_wrapper, classifier) -> list[ProductSearcher]:
    """Build the list of active search providers from settings."""
    provider_names = [p.strip() for p in settings.search_providers.split(",") if p.strip()]
    searchers: list[ProductSearcher] = []

    for name in provider_names:
        if name == "mock":
            from app.providers.search.mock import MockProductSearcher

            searchers.append(MockProductSearcher())
        elif name == "ebay":
            if settings.ebay_client_id and settings.ebay_client_secret:
                from app.providers.search.ebay import EbayBrowseSearcher

                searchers.append(
                    EbayBrowseSearcher(
                        client_id=settings.ebay_client_id,
                        client_secret=settings.ebay_client_secret,
                        marketplace_id=settings.ebay_marketplace_id,
                        timeout_s=settings.ebay_timeout_s,
                    )
                )
            else:
                import structlog

                structlog.get_logger(__name__).warning("search_provider_unavailable", provider="ebay", reason="missing_credentials")
        elif name == "etsy":
            if settings.etsy_api_key:
                from app.providers.search.etsy import EtsySearcher

                searchers.append(
                    EtsySearcher(
                        api_key=settings.etsy_api_key,
                        timeout_s=settings.etsy_timeout_s,
                    )
                )
            else:
                import structlog

                structlog.get_logger(__name__).warning("search_provider_unavailable", provider="etsy", reason="missing_credentials")
        elif name == "google_shopping":
            if settings.serpapi_api_key:
                from app.providers.search.google_shopping import GoogleShoppingSearcher

                searchers.append(
                    GoogleShoppingSearcher(
                        api_key=settings.serpapi_api_key,
                        timeout_s=settings.serpapi_timeout_s,
                    )
                )
            else:
                import structlog

                structlog.get_logger(__name__).warning("search_provider_unavailable", provider="google_shopping", reason="missing_credentials")
        elif name == "local_catalog":
            if qdrant_wrapper is not None:
                from app.providers.search.local_catalog import LocalCatalogSearcher

                searchers.append(
                    LocalCatalogSearcher(
                        qdrant_wrapper=qdrant_wrapper,
                        classifier=classifier,
                        min_score=settings.local_catalog_min_score,
                    )
                )
            else:
                import structlog

                structlog.get_logger(__name__).warning("search_provider_unavailable", provider="local_catalog", reason="qdrant_unavailable")

    return searchers


def build_ecommerce_service(
    settings: Settings,
    storage: LocalStorageClient,
    cache: CacheManager,
    queue: GenerationQueue,
    *,
    vision_provider: VisionAnalyzer | None = None,
    classifier: FashionSigLIPClassifier | None = None,
    qdrant_wrapper=None,
) -> EcommerceService:
    from app.providers.factory import create_fashion_classifier, create_garment_cropper, create_vision_analyzer

    actual_classifier = classifier or create_fashion_classifier(settings)
    searchers = _create_searchers(settings, qdrant_wrapper, actual_classifier)
    fanout = SearchFanOut(searchers) if searchers else None
    reranker = VisualReranker(
        classifier=actual_classifier,
        qdrant_wrapper=qdrant_wrapper,
        top_k=settings.rerank_top_k,
        min_score=settings.rerank_min_score,
        concurrent_downloads=settings.rerank_concurrent_downloads,
    )

    return EcommerceService(
        storage=storage,
        compositor=RedRingCompositor(),
        cropper=create_garment_cropper(settings),
        classifier=actual_classifier,
        vision_provider=vision_provider or create_vision_analyzer(settings),
        cache=cache,
        queue=queue,
        fashion_clip_top_k=settings.fashion_clip_top_k,
        vlm_timeout_s=settings.vlm_timeout_s,
        fanout=fanout,
        reranker=reranker,
    )
