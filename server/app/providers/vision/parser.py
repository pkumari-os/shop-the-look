"""Parse and validate VLM JSON output into IdentifiedItem."""

import json

from pydantic import ValidationError as PydanticValidationError

from app.core.logging import get_logger
from app.models.domain import VALID_GENDERS, IdentifiedItem
from app.taxonomy.loader import Taxonomy

log = get_logger("vision_parser")

CONSTRAINED_AXES = ("category", "color", "pattern", "fabric", "style")
DEFAULT_GENDER = "unisex"


def _normalize_gender(raw: object) -> str:
    """Coerce any gender-ish value into the canonical taxonomy."""
    if not isinstance(raw, str):
        return DEFAULT_GENDER
    value = raw.strip().lower()
    aliases = {
        "female": "women",
        "woman": "women",
        "womens": "women",
        "ladies": "women",
        "male": "men",
        "mens": "men",
        "man": "men",
        "kids": "unisex",
        "child": "unisex",
        "children": "unisex",
        "girl": "girls",
        "boy": "boys",
        "neutral": "unisex",
        "any": "unisex",
        "all": "unisex",
        "unknown": "unisex",
        "n/a": "unisex",
        "none": "unisex",
        "": "unisex",
    }
    value = aliases.get(value, value)
    if value not in VALID_GENDERS:
        return DEFAULT_GENDER
    return value


def parse_identified_item(raw: str, taxonomy: Taxonomy) -> IdentifiedItem | None:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    for axis in CONSTRAINED_AXES:
        value = data.get(axis)
        if value is not None and value not in taxonomy.labels_for(axis):
            log.debug("taxonomy_enforcement_null", axis=axis, value=value)
            data[axis] = None

    # Normalize gender — Qwen sometimes returns null, "female", "kids", etc.
    data["gender"] = _normalize_gender(data.get("gender"))

    try:
        item = IdentifiedItem.model_validate(data)
    except PydanticValidationError as exc:
        log.debug("identified_item_validation_failed", error=str(exc))
        return None

    if all(getattr(item, axis) is None for axis in CONSTRAINED_AXES) and item.brand_cues is None:
        return None

    return item
