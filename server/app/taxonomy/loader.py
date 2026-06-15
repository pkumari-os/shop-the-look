"""Fashion taxonomy loader — single source of truth for label vocabulary."""

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator

AXES = ("category", "pattern", "fabric", "color", "style")
MIN_ENTRIES_PER_AXIS = 5

_cached_taxonomy: "Taxonomy | None" = None
_cached_path: str | None = None
_cached_hash: str | None = None


class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    category: list[str]
    pattern: list[str]
    fabric: list[str]
    color: list[str]
    style: list[str]

    @field_validator("category", "pattern", "fabric", "color", "style")
    @classmethod
    def validate_axis(cls, values: list[str]) -> list[str]:
        if len(values) < MIN_ENTRIES_PER_AXIS:
            raise ValueError(f"axis must have >= {MIN_ENTRIES_PER_AXIS} entries")
        if len(set(values)) != len(values):
            raise ValueError("axis contains duplicate values")
        for v in values:
            if not v or v != v.lower() or v.strip() != v:
                raise ValueError(f"invalid axis value: {v!r}")
        return values

    def labels_for(self, axis: str) -> list[str]:
        return list(getattr(self, axis))


def taxonomy_hash_from_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:16]


def load_taxonomy(path: str | Path) -> Taxonomy:
    """Load and validate taxonomy JSON. Cached at module level per path."""
    global _cached_taxonomy, _cached_path, _cached_hash

    resolved = str(Path(path).resolve())
    if _cached_taxonomy is not None and _cached_path == resolved:
        return _cached_taxonomy

    raw = Path(resolved).read_bytes()
    data = json.loads(raw.decode("utf-8"))

    extra_keys = set(data.keys()) - set(AXES)
    missing_keys = set(AXES) - set(data.keys())
    if missing_keys:
        raise ValueError(f"missing taxonomy axes: {missing_keys}")
    if extra_keys:
        raise ValueError(f"unknown taxonomy axes: {extra_keys}")

    taxonomy = Taxonomy(**{axis: data[axis] for axis in AXES})
    _cached_taxonomy = taxonomy
    _cached_path = resolved
    _cached_hash = taxonomy_hash_from_bytes(raw)
    return taxonomy


def get_taxonomy_hash() -> str:
    if _cached_hash is None:
        raise RuntimeError("load_taxonomy() must be called before get_taxonomy_hash()")
    return _cached_hash


def reset_taxonomy_cache() -> None:
    """For tests only — clears module-level cache."""
    global _cached_taxonomy, _cached_path, _cached_hash
    _cached_taxonomy = None
    _cached_path = None
    _cached_hash = None
