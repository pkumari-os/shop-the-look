#!/usr/bin/env python3
"""Shopify catalog ingestion pipeline.

Downloads products from Shopify /products.json endpoints, normalizes them,
generates FashionSigLIP embeddings, and upserts into Qdrant.

Usage:
    python scripts/ingest_shopify_catalog.py [--sources data/catalog/sources.yaml]
"""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path

import httpx
import yaml

# Add server to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from app.core.config import get_settings  # noqa: E402
from app.providers.factory import create_fashion_classifier, get_taxonomy  # noqa: E402
from app.storage.qdrant_client import QdrantWrapper  # noqa: E402


def hash16(raw: str) -> int:
    """Produce a deterministic positive integer ID for Qdrant."""
    return int(hashlib.sha256(raw.encode()).hexdigest()[:16], 16)


def infer_category(raw: dict, taxonomy_categories: set[str]) -> str | None:
    """Best-effort category inference from product_type and tags."""
    candidates = []
    product_type = (raw.get("product_type") or "").lower().strip()
    if product_type:
        candidates.append(product_type)
    tags = raw.get("tags", "")
    if isinstance(tags, str):
        candidates.extend(t.strip().lower() for t in tags.split(",") if t.strip())
    elif isinstance(tags, list):
        candidates.extend(t.lower().strip() for t in tags)
    for c in candidates:
        if c in taxonomy_categories:
            return c
    return None


def infer_color(raw: dict, taxonomy_colors: set[str]) -> str | None:
    """Best-effort color inference from tags and variant titles."""
    candidates = []
    tags = raw.get("tags", "")
    if isinstance(tags, str):
        candidates.extend(t.strip().lower() for t in tags.split(",") if t.strip())
    elif isinstance(tags, list):
        candidates.extend(t.lower().strip() for t in tags)
    for variant in raw.get("variants", []):
        title = (variant.get("title") or "").lower()
        candidates.extend(title.split("/"))
    for c in candidates:
        c = c.strip()
        if c in taxonomy_colors:
            return c
    return None


def normalize_product(raw: dict, source: dict, taxonomy) -> dict | None:
    """Normalize a Shopify product into ProductMatch-like dict. Returns None to skip."""
    images = raw.get("images", [])
    if not images:
        return None
    first_variant = next(
        (v for v in raw.get("variants", []) if v.get("price")),
        None,
    )
    if first_variant is None:
        return None

    try:
        price_dollars = float(first_variant["price"])
    except (ValueError, TypeError):
        return None

    price_cents = round(price_dollars * 100)
    if price_cents <= 0:
        return None

    handle = raw.get("handle", "")
    domain = source["domain"]
    name = source["name"]

    taxonomy_categories = set(taxonomy.category) if taxonomy else set()
    taxonomy_colors = set(taxonomy.color) if taxonomy else set()

    return {
        "id": hash16(f"shopify:{name}:{handle}"),
        "title": (raw.get("title", "") or "").strip()[:200],
        "retailer": "shopify",
        "retailer_display": name,
        "price_cents": price_cents,
        "currency": "USD",
        "image_url": images[0].get("src", ""),
        "product_url": f"https://{domain}/products/{handle}",
        "category": infer_category(raw, taxonomy_categories),
        "color": infer_color(raw, taxonomy_colors),
        "brand": raw.get("vendor"),
        "in_stock": any(v.get("available") for v in raw.get("variants", [])),
    }


async def fetch_products(client: httpx.AsyncClient, domain: str, max_pages: int) -> list[dict]:
    """Fetch all products from a Shopify store."""
    all_products = []
    for page in range(1, max_pages + 1):
        url = f"https://{domain}/products.json"
        params = {"page": page, "limit": 250}
        try:
            resp = await client.get(url, params=params, timeout=15.0)
        except Exception as exc:
            print(f"  [WARN] {domain} page {page} failed: {exc}")
            break

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "5"))
            print(f"  [WARN] {domain} rate limited, sleeping {retry_after}s")
            await asyncio.sleep(retry_after)
            continue

        if resp.status_code != 200:
            print(f"  [WARN] {domain} page {page} returned {resp.status_code}")
            break

        try:
            data = resp.json()
        except Exception:
            print(f"  [WARN] {domain} page {page} returned non-JSON")
            break

        products = data.get("products", [])
        if not products:
            break
        all_products.extend(products)
        print(f"  page {page}: {len(products)} products")
        await asyncio.sleep(1.0)  # rate-limit safety

    return all_products


async def embed_and_upsert(
    normalized: list[dict],
    classifier,
    qdrant: QdrantWrapper,
    source_name: str,
) -> int:
    """Download images, embed with FashionSigLIP, upsert into Qdrant."""
    sem = asyncio.Semaphore(8)
    upserted = 0

    async def process_one(product: dict) -> dict | None:
        async with sem:
            image_url = product.get("image_url", "")
            if not image_url:
                return None
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(image_url)
                    if resp.status_code != 200:
                        return None
                    img_bytes = resp.content
                    if len(img_bytes) > 2_000_000:
                        return None
            except Exception:
                return None

            try:
                vector = await classifier.encode_image_bytes(img_bytes)
            except Exception as exc:
                print(f"    [WARN] embed failed for {product['id']}: {exc}")
                return None

            return {
                "id": product["id"],
                "vector": vector,
                "payload": {k: v for k, v in product.items() if k not in ("id",)},
            }

    tasks = [process_one(p) for p in normalized]
    results = await asyncio.gather(*tasks)

    batch = [r for r in results if r is not None]
    if batch:
        qdrant.upsert_products(batch)
        upserted = len(batch)

    return upserted


async def main(sources_path: str) -> None:
    sources_file = Path(sources_path)
    if not sources_file.exists():
        print(f"ERROR: sources file not found: {sources_path}")
        sys.exit(1)

    with open(sources_file) as f:
        config = yaml.safe_load(f)

    sources = config.get("sources", [])
    if not sources:
        print("No sources configured.")
        sys.exit(0)

    settings = get_settings()

    # Load taxonomy
    taxonomy = get_taxonomy()

    # Initialize FashionSigLIP classifier
    print("Loading FashionSigLIP model...")
    classifier = create_fashion_classifier(settings)

    # Initialize Qdrant
    qdrant_url = settings.qdrant_url
    # For local script, use localhost instead of Docker service name
    if "qdrant:" in qdrant_url:
        qdrant_url = qdrant_url.replace("qdrant:", "localhost:")
    qdrant = QdrantWrapper(
        qdrant_url,
        products_collection=settings.qdrant_collection_products,
        image_cache_collection=settings.qdrant_collection_image_cache,
    )
    qdrant.bootstrap_collections()

    log_entries = []

    async with httpx.AsyncClient() as client:
        for source in sources:
            name = source["name"]
            domain = source["domain"]
            max_pages = source.get("max_pages", 20)
            print(f"\n--- {name} ({domain}) ---")

            products = await fetch_products(client, domain, max_pages)
            print(f"  fetched: {len(products)} raw products")

            normalized = []
            for raw in products:
                norm = normalize_product(raw, source, taxonomy)
                if norm:
                    normalized.append(norm)
            print(f"  normalized: {len(normalized)} products")

            if normalized:
                upserted = await embed_and_upsert(normalized, classifier, qdrant, name)
                print(f"  upserted: {upserted} products into Qdrant")
            else:
                upserted = 0

            log_entries.append({
                "source": name,
                "domain": domain,
                "raw_count": len(products),
                "normalized_count": len(normalized),
                "upserted_count": upserted,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            })

    # Write ingest log
    log_path = Path("data/catalog/ingest.log.jsonl")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a") as f:
        for entry in log_entries:
            f.write(json.dumps(entry) + "\n")

    print(f"\nDone. Log written to {log_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest Shopify catalog into Qdrant")
    parser.add_argument(
        "--sources",
        default="data/catalog/sources.yaml",
        help="Path to sources.yaml",
    )
    args = parser.parse_args()
    asyncio.run(main(args.sources))
