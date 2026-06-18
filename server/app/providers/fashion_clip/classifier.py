"""FashionSigLIP zero-shot classifier — per-axis taxonomy labels + garment embedding."""

import asyncio
import io
from typing import Any

import torch
import torch.nn.functional as F
from PIL import Image

from app.core.exceptions import FashionClipUnavailableError
from app.core.logging import get_logger
from app.models.domain import FashionSigLIPResult
from app.taxonomy.loader import Taxonomy

log = get_logger("fashion_clip")

VECTOR_DIM = 768


class FashionSigLIPClassifier:
    def __init__(
        self,
        taxonomy: Taxonomy,
        *,
        model_name: str = "hf-hub:Marqo/marqo-fashionSigLIP",
        device: str = "cpu",
    ) -> None:
        self._taxonomy = taxonomy
        self._device = device
        self._lock = asyncio.Lock()
        self._model: Any = None
        self._preprocess: Any = None
        self._tokenizer: Any = None
        self._taxonomy_embeddings: dict[str, tuple[list[str], torch.Tensor]] = {}
        self._model_name = model_name
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        try:
            import open_clip
        except ImportError as exc:
            raise FashionClipUnavailableError(
                "fashion_clip_unavailable",
                "open_clip_torch is not installed",
            ) from exc

        try:
            model, _, preprocess = open_clip.create_model_and_transforms(self._model_name)
            tokenizer = open_clip.get_tokenizer(self._model_name)
        except Exception as exc:
            raise FashionClipUnavailableError(
                "fashion_clip_unavailable",
                f"Failed to load FashionSigLIP model: {exc}",
            ) from exc

        model.eval()
        model.to(self._device)

        taxonomy_embeddings: dict[str, tuple[list[str], torch.Tensor]] = {}
        for axis in ("category", "pattern", "fabric", "color", "style"):
            labels = self._taxonomy.labels_for(axis)
            tokens = tokenizer(labels)
            with torch.no_grad():
                embs = model.encode_text(tokens.to(self._device))
                embs = F.normalize(embs, dim=-1)
            taxonomy_embeddings[axis] = (labels, embs)

        self._model = model
        self._preprocess = preprocess
        self._tokenizer = tokenizer
        self._taxonomy_embeddings = taxonomy_embeddings
        self._loaded = True
        log.info("fashion_clip_loaded", model=self._model_name, device=self._device)

    async def classify(self, image_bytes: bytes, top_k: int = 5) -> FashionSigLIPResult:
        async with self._lock:
            return self._classify_sync(image_bytes, top_k)

    def _classify_sync(self, image_bytes: bytes, top_k: int) -> FashionSigLIPResult:
        self._ensure_loaded()
        assert self._model is not None and self._preprocess is not None

        try:
            img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            img_tensor = self._preprocess(img).unsqueeze(0).to(self._device)
        except Exception as exc:
            raise FashionClipUnavailableError(
                "fashion_clip_inference_failed",
                f"Failed to preprocess image: {exc}",
            ) from exc

        try:
            with torch.no_grad():
                garment_vector = self._model.encode_image(img_tensor)
                garment_vector = F.normalize(garment_vector, dim=-1).squeeze(0)

            top_k_labels: dict[str, list[str]] = {}
            for axis, (labels, label_embs) in self._taxonomy_embeddings.items():
                sims = garment_vector @ label_embs.T
                k = min(top_k, len(labels))
                indices = sims.topk(k).indices.tolist()
                top_k_labels[axis] = [labels[i] for i in indices]

            vector_list = garment_vector.cpu().tolist()
        except Exception as exc:
            raise FashionClipUnavailableError(
                "fashion_clip_inference_failed",
                f"FashionSigLIP inference failed: {exc}",
            ) from exc

        if len(vector_list) != VECTOR_DIM:
            raise FashionClipUnavailableError(
                "fashion_clip_inference_failed",
                f"Expected {VECTOR_DIM}-dim vector, got {len(vector_list)}",
            )

        return FashionSigLIPResult(garment_vector=vector_list, top_k=top_k_labels)

    async def encode_image_bytes(self, image_bytes: bytes) -> list[float]:
        result = await self.classify(image_bytes, top_k=1)
        return result.garment_vector

    async def encode_text(self, text: str) -> list[float]:
        async with self._lock:
            return self._encode_text_sync(text)

    def _encode_text_sync(self, text: str) -> list[float]:
        self._ensure_loaded()
        assert self._model is not None and self._tokenizer is not None

        try:
            tokens = self._tokenizer([text]).to(self._device)
            with torch.no_grad():
                text_vector = self._model.encode_text(tokens)
                text_vector = F.normalize(text_vector, dim=-1).squeeze(0)
            vector_list = text_vector.cpu().tolist()
        except Exception as exc:
            raise FashionClipUnavailableError(
                "fashion_clip_inference_failed",
                f"FashionSigLIP text encoding failed: {exc}",
            ) from exc

        if len(vector_list) != VECTOR_DIM:
            raise FashionClipUnavailableError(
                "fashion_clip_inference_failed",
                f"Expected {VECTOR_DIM}-dim vector, got {len(vector_list)}",
            )

        return vector_list
