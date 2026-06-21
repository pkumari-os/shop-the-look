"""Qwen2.5-VL vision adapter via Ollama OpenAI-compatible API."""

import base64
import io
import json

import httpx
from PIL import Image

from app.core.exceptions import VisionError
from app.core.logging import get_logger
from app.models.domain import IdentifiedItem
from app.providers.vision.base import VisionAnalyzer
from app.providers.vision.parser import parse_identified_item
from app.providers.vision.prompt_builder import build_vision_prompt
from app.taxonomy.loader import Taxonomy

log = get_logger("qwen_vl")

MAX_SIDE = 1568
MAX_BYTES = 4 * 1024 * 1024
JSON_RETRY_USER_MESSAGE = (
    "The previous response was not valid JSON. "
    "Return ONLY the JSON object, no prose, no code fences."
)


class QwenVLAnalyzer(VisionAnalyzer):
    def __init__(
        self,
        taxonomy: Taxonomy,
        *,
        base_url: str,
        model: str,
        timeout_s: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._taxonomy = taxonomy
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_s = timeout_s
        self._client = client
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=float(self._timeout_s))
        return self._client

    async def identify(
        self,
        marked_image: bytes,
        top_k: dict[str, list[str]],
    ) -> IdentifiedItem | None:
        system_prompt = build_vision_prompt(top_k, self._taxonomy)
        image_b64, mime = _prepare_image(marked_image)
        payload = _build_payload(self._model, system_prompt, image_b64, mime)

        log.info(
            "qwen_request_start",
            model=self._model,
            mime=mime,
            image_b64_chars=len(image_b64),
            top_k_category=top_k.get("category", [])[:3],
        )

        try:
            raw = await self._chat(payload)
        except VisionError:
            raise
        except httpx.HTTPError as exc:
            raise VisionError("vision_unavailable", f"Ollama unreachable: {exc}") from exc

        log.info("qwen_raw_response", chars=len(raw), preview=raw[:200])

        item = parse_identified_item(raw, self._taxonomy)
        if item is not None:
            log.info("qwen_parse_success", identified=item.model_dump())
            return item

        log.warning("qwen_parse_failed_retrying", raw_preview=raw[:200])
        retry_payload = _build_payload(
            self._model,
            system_prompt,
            image_b64,
            mime,
            user_text=JSON_RETRY_USER_MESSAGE,
        )
        try:
            raw = await self._chat(retry_payload)
        except VisionError:
            return None
        except httpx.HTTPError:
            return None

        log.info("qwen_retry_raw_response", chars=len(raw), preview=raw[:200])
        item = parse_identified_item(raw, self._taxonomy)
        if item is None:
            log.warning("qwen_retry_failed_returning_none", raw_preview=raw[:200])
        return item

    async def _chat(self, payload: dict) -> str:
        client = self._get_client()
        url = f"{self._base_url}/v1/chat/completions"
        try:
            resp = await client.post(url, json=payload)
        except httpx.ConnectError as exc:
            raise VisionError("vision_unavailable", f"Ollama unreachable: {exc}") from exc

        if resp.status_code == 404:
            raise VisionError(
                "model_not_loaded",
                f"Model {self._model!r} not found. Run: ollama pull {self._model}",
            )
        if resp.status_code >= 500:
            raise VisionError("vision_unavailable", f"Ollama server error: {resp.status_code}")
        if resp.status_code != 200:
            raise VisionError("vision_unavailable", f"Unexpected Ollama response: {resp.status_code}")

        try:
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise VisionError("vision_unavailable", "Malformed Ollama response") from exc


def _prepare_image(image_bytes: bytes) -> tuple[str, str]:
    img = Image.open(io.BytesIO(image_bytes))

    # Preserve alpha for PNG output; flatten to RGB for JPEG output.
    has_alpha = img.mode in ("RGBA", "LA", "P")
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if has_alpha else "RGB")

    w, h = img.size
    max_dim = max(w, h)
    if max_dim > MAX_SIDE:
        scale = MAX_SIDE / max_dim
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    # JPEG cannot encode alpha. Flatten to RGB for JPEG; keep alpha for PNG.
    if img.mode == "RGBA":
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        encoded = buf.getvalue()
        mime = "image/png"
        if len(encoded) > MAX_BYTES:
            # Fall back to JPEG by flattening onto white background.
            rgb = Image.new("RGB", img.size, (255, 255, 255))
            rgb.paste(img, mask=img.split()[3])
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=95)
            encoded = buf.getvalue()
            mime = "image/jpeg"
    else:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=95)
        encoded = buf.getvalue()
        mime = "image/jpeg"
        if len(encoded) > MAX_BYTES:
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            encoded = buf.getvalue()
            mime = "image/png"

    return base64.b64encode(encoded).decode("ascii"), mime


def _build_payload(
    model: str,
    system_prompt: str,
    image_b64: str,
    mime: str,
    *,
    user_text: str = "Identify the garment inside the red circle.",
) -> dict:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}},
                    {"type": "text", "text": user_text},
                ],
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 400,
        "stream": False,
    }
