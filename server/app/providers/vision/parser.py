"""Parse and validate VLM JSON output into IdentifiedItem."""

import json

from pydantic import ValidationError as PydanticValidationError

from app.core.logging import get_logger
from app.models.domain import IdentifiedItem
from app.taxonomy.loader import Taxonomy

log = get_logger("vision_parser")

CONSTRAINED_AXES = ("category", "color", "pattern", "fabric", "style")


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

    try:
        item = IdentifiedItem.model_validate(data)
    except PydanticValidationError:
        return None

    if all(getattr(item, axis) is None for axis in CONSTRAINED_AXES) and item.brand_cues is None:
        return None

    return item
