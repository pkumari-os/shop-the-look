import time

import pytest

from app.cache.manager import (
    CacheManager,
    canonical_attrs_json,
    make_cache_key,
    search_cache_key,
    vision_cache_key,
)
from app.storage.local import LocalStorageClient


@pytest.fixture()
def store(tmp_path):
    return LocalStorageClient(str(tmp_path))


@pytest.fixture()
def cache(store):
    return CacheManager(store, max_entries=100, taxonomy_hash="abcdef0123456789")


class TestDeterministicHashing:
    def test_same_input_same_key(self):
        k1 = vision_cache_key("img123", 0.5, 0.5)
        k2 = vision_cache_key("img123", 0.5, 0.5)
        assert k1 == k2
        assert len(k1) == 16

    def test_different_input_different_key(self):
        k1 = vision_cache_key("img123", 0.5, 0.5)
        k2 = vision_cache_key("img123", 0.5, 0.6)
        assert k1 != k2

    def test_rounding_precision(self):
        k1 = vision_cache_key("img", 0.50001, 0.50001)
        k2 = vision_cache_key("img", 0.50002, 0.50002)
        assert k1 == k2  # rounded to 4 decimal places


class TestCanonicalAttrs:
    def test_casing_insensitive(self):
        a = canonical_attrs_json({"category": "Midi Dress", "color": "RED"})
        b = canonical_attrs_json({"category": "midi dress", "color": "red"})
        assert a == b

    def test_strips_confidence_only(self):
        with_confidence = {
            "category": "dress",
            "color": "red",
            "confidence": 0.9,
        }
        without_confidence = {"category": "dress", "color": "red"}
        assert canonical_attrs_json(with_confidence) == canonical_attrs_json(without_confidence)

    def test_brand_cues_included_in_key(self):
        with_brand = {"category": "dress", "color": "red", "brand_cues": "Zara"}
        without_brand = {"category": "dress", "color": "red"}
        assert canonical_attrs_json(with_brand) != canonical_attrs_json(without_brand)

    def test_null_treated_as_empty(self):
        a = canonical_attrs_json({"category": None})
        b = canonical_attrs_json({"category": ""})
        assert a == b

    def test_items_differing_only_in_brand_get_different_keys(self):
        item_a = {"category": "dress", "color": "red", "brand_cues": "Zara", "confidence": 0.9}
        item_b = {"category": "dress", "color": "red", "brand_cues": "H&M", "confidence": 0.5}
        assert search_cache_key(item_a) != search_cache_key(item_b)

    def test_items_differing_only_in_confidence_same_key(self):
        item_a = {"category": "dress", "color": "red", "brand_cues": "Zara", "confidence": 0.9}
        item_b = {"category": "dress", "color": "red", "brand_cues": "Zara", "confidence": 0.5}
        assert search_cache_key(item_a) == search_cache_key(item_b)


class TestCacheGetPut:
    def test_memory_hit(self, cache):
        cache.put("vision", "k1", {"foo": "bar"})
        assert cache.get("vision", "k1") == {"foo": "bar"}

    def test_disk_hit_after_eviction(self, store):
        cache = CacheManager(store, max_entries=1, taxonomy_hash="abc123")
        cache.put("vision", "k1", {"a": 1})
        cache.put("vision", "k2", {"b": 2})
        # k1 evicted from memory but still on disk
        assert cache.get("vision", "k1") == {"a": 1}

    def test_miss(self, cache):
        assert cache.get("vision", "nonexistent") is None

    def test_namespace_isolation(self, cache):
        cache.put("vision", "k1", {"v": 1})
        cache.put("search", "k1", {"s": 1})
        assert cache.get("vision", "k1") == {"v": 1}
        assert cache.get("search", "k1") == {"s": 1}

    def test_taxonomy_hash_mismatch_miss(self, store):
        cache_v1 = CacheManager(store, max_entries=100, taxonomy_hash="hash_v1")
        cache_v1.put("vision", "k1", {"old": True})

        cache_v2 = CacheManager(store, max_entries=100, taxonomy_hash="hash_v2")
        assert cache_v2.get("vision", "k1") is None

    def test_corrupt_metadata_treated_as_miss(self, store, cache):
        store.write("ecommerce/cache/vision/corrupt.json", b"not valid json{{{")
        assert cache.get("vision", "corrupt") is None


class TestTTL:
    def test_search_ttl_expired(self, store, monkeypatch):
        cache = CacheManager(store, max_entries=100, taxonomy_hash="abc")
        cache.put("search", "k1", {"data": True})

        # Advance time past 24h
        future = time.time() + 86401
        monkeypatch.setattr(time, "time", lambda: future)

        assert cache.get("search", "k1") is None

    def test_vision_no_ttl(self, store, monkeypatch):
        cache = CacheManager(store, max_entries=100, taxonomy_hash="abc")
        cache.put("vision", "k1", {"data": True})

        future = time.time() + 86400 * 365
        monkeypatch.setattr(time, "time", lambda: future)

        assert cache.get("vision", "k1") == {"data": True}


class TestProperties:
    def test_memory_entries_and_max(self, cache):
        assert cache.memory_entries == 0
        assert cache.max_entries == 100
        cache.put("vision", "k1", {})
        assert cache.memory_entries == 1
