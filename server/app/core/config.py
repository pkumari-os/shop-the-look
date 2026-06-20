from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_file() -> str | None:
    """Look for .env in cwd, then parent dirs up to the repo root."""
    for candidate in (Path.cwd(), Path.cwd().parent, Path(__file__).resolve().parents[3]):
        env = candidate / ".env"
        if env.is_file():
            return str(env)
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_find_env_file() or ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # -- Vision --
    vision_provider: str = "mock"
    vllm_base_url: str = "http://host.docker.internal:11434"
    vlm_model: str = "qwen2.5vl:7b"
    vlm_timeout_s: int = Field(default=60, ge=1)

    # -- FashionSigLIP --
    fashion_clip_model: str = "hf-hub:Marqo/marqo-fashionSigLIP"
    fashion_clip_device: str = "cpu"
    fashion_clip_top_k: int = Field(default=5, ge=1)
    fashion_clip_crop_ratio: float = Field(default=0.35, gt=0.0, le=1.0)

    # -- Taxonomy --
    fashion_taxonomy_path: str = "./data/taxonomy/fashion_taxonomy.json"

    # -- Qdrant --
    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection_products: str = "fashion_products"
    qdrant_collection_image_cache: str = "product_image_cache"

    # -- Search Providers --
    search_providers: str = "mock"
    ebay_client_id: str = ""
    ebay_client_secret: str = ""
    ebay_marketplace_id: str = "EBAY_US"
    ebay_timeout_s: int = Field(default=10, ge=1)
    etsy_api_key: str = ""
    etsy_timeout_s: int = Field(default=10, ge=1)
    serpapi_api_key: str = ""
    serpapi_timeout_s: int = Field(default=10, ge=1)
    local_catalog_min_score: float = Field(default=0.20, ge=0.0, le=1.0)

    # -- Re-ranker --
    rerank_top_k: int = Field(default=20, ge=1)
    rerank_min_score: float = Field(default=0.15, ge=0.0, le=1.0)
    rerank_concurrent_downloads: int = Field(default=8, ge=1)

    # -- Storage / Cache --
    storage_dir: str = "./data/generated"
    cache_max_entries: int = Field(default=500, ge=1)

    # -- Server --
    rate_limit_per_minute: int = Field(default=10, ge=1)
    app_version: str = "1.0.0"
    cors_origins: str = "http://localhost:5173"

    # -- Image Generation (reserved for Explainer, future) --
    # image_gen_provider: str = "mock"
    # image_gen_timeout_s: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
