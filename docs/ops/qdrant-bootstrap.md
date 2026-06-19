# Qdrant Bootstrap and Operations

## Starting Qdrant

Qdrant runs in Docker via the compose file:

```bash
docker compose up qdrant -d
```

Port: `6333` (HTTP API).

## Verifying Collections

```bash
curl http://localhost:6333/collections
```

Expected collections after server boot:
- `fashion_products` — stores Shopify-ingested product vectors + metadata
- `product_image_cache` — caches FashionSigLIP embeddings for product images

## Resetting Collections

If a collection has wrong vector dimensions or corrupt data:

```bash
# Delete and let the server recreate on next boot
curl -X DELETE http://localhost:6333/collections/fashion_products
curl -X DELETE http://localhost:6333/collections/product_image_cache
```

Then restart the server — `bootstrap_collections()` will recreate them.

## Re-ingesting the Catalog

After resetting `fashion_products`, re-run the Shopify ingestion:

```bash
python scripts/ingest_shopify_catalog.py
```

## Data Location

Qdrant data is stored at `./data/qdrant/` (gitignored). Deleting this directory resets all Qdrant state.
