"""Unit tests for vision providers."""

import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app.compositor.red_ring import RedRingCompositor
from app.models.domain import IdentifiedItem
from app.models.requests import ClickCoordinates
from app.providers.vision.mock import MockVisionAnalyzer
from app.providers.vision.parser import parse_identified_item
from app.providers.vision.prompt_builder import build_vision_prompt
from app.providers.vision.qwen_vl import QwenVLAnalyzer
from app.taxonomy.loader import Taxonomy, load_taxonomy


@pytest.fixture()
def taxonomy() -> Taxonomy:
    repo_root = Path(__file__).resolve().parents[3]
    return load_taxonomy(repo_root / "data" / "taxonomy" / "fashion_taxonomy.json")


def test_build_vision_prompt_contains_candidates(taxonomy):
    top_k = {
        "category": ["midi dress", "sundress"],
        "pattern": ["floral", "solid"],
        "fabric": ["cotton", "linen"],
        "color": ["red", "blue"],
        "style": ["boho", "casual"],
    }
    prompt = build_vision_prompt(top_k, taxonomy)
    assert "category candidates: midi dress, sundress" in prompt
    assert "You are a fashion expert" in prompt
    assert '"confidence": <number between 0.0 and 1.0>' in prompt


def test_parser_enforces_taxonomy(taxonomy):
    raw = json.dumps(
        {
            "category": "crimson dress",
            "color": "red",
            "pattern": "floral",
            "fabric": "cotton",
            "brand_cues": None,
            "style": "boho",
            "confidence": 0.9,
        }
    )
    item = parse_identified_item(raw, taxonomy)
    assert item is not None
    assert item.category is None
    assert item.color == "red"


def test_parser_all_null_returns_none(taxonomy):
    raw = json.dumps(
        {
            "category": None,
            "color": None,
            "pattern": None,
            "fabric": None,
            "brand_cues": None,
            "style": None,
            "confidence": 0.1,
        }
    )
    assert parse_identified_item(raw, taxonomy) is None


def test_parser_brand_cues_only_allowed(taxonomy):
    raw = json.dumps(
        {
            "category": None,
            "color": None,
            "pattern": None,
            "fabric": None,
            "brand_cues": "Nike swoosh",
            "style": None,
            "confidence": 0.5,
        }
    )
    item = parse_identified_item(raw, taxonomy)
    assert item is not None
    assert item.brand_cues == "Nike swoosh"


def test_parser_assigns_gender(taxonomy):
    raw = json.dumps(
        {
            "category": "midi dress",
            "color": "red",
            "pattern": "floral",
            "fabric": "cotton",
            "brand_cues": None,
            "style": "boho",
            "gender": "women",
            "confidence": 0.88,
        }
    )
    item = parse_identified_item(raw, taxonomy)
    assert item is not None
    assert item.gender == "women"


def test_parser_normalizes_gender_aliases(taxonomy):
    raw = json.dumps(
        {
            "category": "midi dress",
            "color": "red",
            "pattern": None,
            "fabric": None,
            "brand_cues": None,
            "style": None,
            "gender": "female",
            "confidence": 0.88,
        }
    )
    item = parse_identified_item(raw, taxonomy)
    assert item is not None
    assert item.gender == "women"


def test_parser_defaults_gender_to_unisex_when_missing(taxonomy):
    raw = json.dumps(
        {
            "category": "t-shirt",
            "color": "black",
            "pattern": None,
            "fabric": None,
            "brand_cues": None,
            "style": None,
            "confidence": 0.7,
        }
    )
    item = parse_identified_item(raw, taxonomy)
    assert item is not None
    assert item.gender == "unisex"


def test_parser_defaults_gender_to_unisex_for_invalid_value(taxonomy):
    raw = json.dumps(
        {
            "category": "t-shirt",
            "color": "black",
            "pattern": None,
            "fabric": None,
            "brand_cues": None,
            "style": None,
            "gender": "bogus",
            "confidence": 0.7,
        }
    )
    item = parse_identified_item(raw, taxonomy)
    assert item is not None
    assert item.gender == "unisex"


@pytest.mark.asyncio
async def test_mock_returns_none_for_registered_background(taxonomy):
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "fashion" / "08_background.jpg"
    if not fixture.exists():
        pytest.skip("background fixture not present")

    original = fixture.read_bytes()
    marked = RedRingCompositor().draw(original, ClickCoordinates(x=0.8, y=0.3))
    mock = MockVisionAnalyzer()
    mock.register_no_item_image(marked)
    assert await mock.identify(marked, {}) is None


@pytest.mark.asyncio
async def test_qwen_vl_parses_valid_response(taxonomy):
    response_body = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "category": "midi dress",
                            "color": "red",
                            "pattern": "floral",
                            "fabric": "cotton",
                            "brand_cues": None,
                            "style": "boho",
                            "confidence": 0.88,
                        }
                    )
                }
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response_body)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://localhost:11434")
    analyzer = QwenVLAnalyzer(
        taxonomy,
        base_url="http://localhost:11434",
        model="qwen2.5vl:7b",
        timeout_s=30,
        client=client,
    )

    img_bytes = _tiny_png()
    item = await analyzer.identify(img_bytes, {"category": ["midi dress"], "pattern": [], "fabric": [], "color": [], "style": []})
    assert isinstance(item, IdentifiedItem)
    assert item.category == "midi dress"
    await analyzer.aclose()


@pytest.mark.asyncio
async def test_qwen_vl_retries_on_invalid_json(taxonomy):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "category": "jeans",
                                    "color": "blue",
                                    "pattern": "solid",
                                    "fabric": "denim",
                                    "brand_cues": None,
                                    "style": "casual",
                                    "confidence": 0.7,
                                }
                            )
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://localhost:11434")
    analyzer = QwenVLAnalyzer(
        taxonomy,
        base_url="http://localhost:11434",
        model="qwen2.5vl:7b",
        timeout_s=30,
        client=client,
    )

    item = await analyzer.identify(_tiny_png(), {})
    assert item is not None
    assert item.category == "jeans"
    assert calls["n"] == 2
    await analyzer.aclose()


@pytest.mark.asyncio
async def test_qwen_vl_model_not_loaded(taxonomy):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://localhost:11434")
    analyzer = QwenVLAnalyzer(
        taxonomy,
        base_url="http://localhost:11434",
        model="qwen2.5vl:7b",
        timeout_s=30,
        client=client,
    )

    from app.core.exceptions import VisionError

    with pytest.raises(VisionError) as exc_info:
        await analyzer.identify(_tiny_png(), {})
    assert exc_info.value.code == "model_not_loaded"
    await analyzer.aclose()


def _tiny_png() -> bytes:
    from io import BytesIO

    buf = BytesIO()
    Image.new("RGB", (64, 64), color=(200, 100, 50)).save(buf, format="PNG")
    return buf.getvalue()
