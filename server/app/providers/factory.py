"""Provider factory — construct vision and fashion-clip providers from settings."""

from functools import lru_cache
from pathlib import Path

from app.core.config import Settings, get_settings
from app.providers.fashion_clip.classifier import FashionSigLIPClassifier
from app.providers.fashion_clip.cropper import GarmentCropper
from app.providers.vision.base import VisionAnalyzer
from app.providers.vision.mock import MockVisionAnalyzer
from app.providers.vision.qwen_vl import QwenVLAnalyzer
from app.taxonomy.loader import get_taxonomy_hash, load_taxonomy


REPO_ROOT = Path(__file__).resolve().parents[3]


def _taxonomy_path(settings: Settings) -> Path:
    path = Path(settings.fashion_taxonomy_path)
    if path.is_absolute():
        return path
    for base in (Path.cwd(), REPO_ROOT):
        candidate = base / path
        if candidate.exists():
            return candidate
    return Path.cwd() / path


@lru_cache
def get_taxonomy():
    settings = get_settings()
    return load_taxonomy(_taxonomy_path(settings))


def create_vision_analyzer(settings: Settings) -> VisionAnalyzer:
    taxonomy = get_taxonomy()
    if settings.vision_provider == "qwen_vl":
        return QwenVLAnalyzer(
            taxonomy,
            base_url=settings.vllm_base_url,
            model=settings.vlm_model,
            timeout_s=settings.vlm_timeout_s,
        )
    return MockVisionAnalyzer()


def create_fashion_classifier(settings: Settings) -> FashionSigLIPClassifier:
    return FashionSigLIPClassifier(
        get_taxonomy(),
        model_name=settings.fashion_clip_model,
        device=settings.fashion_clip_device,
    )


def create_garment_cropper(settings: Settings) -> GarmentCropper:
    return GarmentCropper(crop_ratio=settings.fashion_clip_crop_ratio)


def taxonomy_hash_for_settings(settings: Settings) -> str:
    load_taxonomy(_taxonomy_path(settings))
    return get_taxonomy_hash()
