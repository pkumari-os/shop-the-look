"""Cache manager with deterministic hashing, LRU memory, and disk sidecars.

Namespaces:
  - vision: no TTL. Key = sha256(image_id + "_" + x + "_" + y)[:16]
  - search: TTL 24h. Key = sha256(canonical_attrs_json(item))[:16]
  - pages:  reserved for Explainer (future). No TTL.
"""

import hashlib
import json
import time

from cachetools import LRUCache

from app.core.logging import get_logger
from app.storage.base import BlobStore

log = get_logger("cache")

_NAMESPACE_TTL: dict[str, float | None] = {
    "vision": None,
    "search": 86400.0,  # 24 hours
    "pages": None,
}


def canonical_attrs_json(item_dict: dict) -> str:
    """Produce a canonical JSON string for cache key generation.

    Strips only confidence (a float that does not affect search results).
    brand_cues is included so that a branded item gets its own cache entry
    distinct from the same item without a brand — preventing cross-brand
    cache pollution when brand_cues influences the SerpApi query.
    Lowercases all string values and sorts keys for determinism.
    Null values become empty strings.
    """
    filtered = {}
    for k in sorted(item_dict.keys()):
        if k == "confidence":
            continue
        v = item_dict[k]
        if v is None:
            filtered[k] = ""
        elif isinstance(v, str):
            filtered[k] = v.lower()
        else:
            filtered[k] = v
    return json.dumps(filtered, sort_keys=True, separators=(",", ":"))


def make_cache_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def vision_cache_key(image_id: str, x: float, y: float) -> str:
    raw = f"{image_id}_{x:.4f}_{y:.4f}"
    return make_cache_key(raw)


def search_cache_key(item_dict: dict) -> str:
    return make_cache_key(canonical_attrs_json(item_dict))


class CacheManager:
    def __init__(self, store: BlobStore, max_entries: int, taxonomy_hash: str) -> None:
        self._store = store
        self._taxonomy_hash = taxonomy_hash
        self._mem: LRUCache = LRUCache(maxsize=max_entries)

    @property
    def memory_entries(self) -> int:
        return len(self._mem)

    @property
    def max_entries(self) -> int:
        return self._mem.maxsize

    def _sidecar_key(self, namespace: str, key: str) -> str:
        if namespace == "pages":
            return f"pages/{key}.json"
        return f"ecommerce/cache/{namespace}/{key}.json"

    def get(self, namespace: str, key: str) -> dict | None:
        mem_key = f"{namespace}:{key}"
        if mem_key in self._mem:
            entry = self._mem[mem_key]
            if self._is_valid(namespace, entry):
                return entry.get("data")
            del self._mem[mem_key]

        sidecar = self._sidecar_key(namespace, key)
        try:
            raw = self._store.read(sidecar)
        except Exception:
            return None

        try:
            entry = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("corrupt_cache_sidecar", key=sidecar)
            self._store.delete(sidecar)
            return None

        if not self._is_valid(namespace, entry):
            self._store.delete(sidecar)
            return None

        self._mem[mem_key] = entry
        return entry.get("data")

    def put(self, namespace: str, key: str, data: dict) -> None:
        entry = {
            "data": data,
            "taxonomy_hash": self._taxonomy_hash,
            "written_at": time.time(),
            "schema_version": 1,
        }
        mem_key = f"{namespace}:{key}"
        self._mem[mem_key] = entry

        sidecar = self._sidecar_key(namespace, key)
        self._store.write(sidecar, json.dumps(entry).encode())

    def _is_valid(self, namespace: str, entry: dict) -> bool:
        if entry.get("taxonomy_hash") != self._taxonomy_hash:
            log.debug("taxonomy_hash_mismatch", namespace=namespace)
            return False

        ttl = _NAMESPACE_TTL.get(namespace)
        if ttl is not None:
            written = entry.get("written_at", 0)
            if time.time() - written > ttl:
                return False

        return True
