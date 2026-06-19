# Catalog Refresh

## When to Refresh

Run the Shopify catalog ingestion weekly to keep product data fresh.

## Running the Ingestion

```bash
python scripts/ingest_shopify_catalog.py --sources data/catalog/sources.yaml
```

## What It Does

1. Reads `data/catalog/sources.yaml` for the list of Shopify stores
2. Fetches products from each store's `/products.json` endpoint
3. Normalizes products to the `ProductMatch` schema
4. Downloads product images and embeds them via FashionSigLIP
5. Upserts into Qdrant `fashion_products` collection

## Requirements

- Qdrant must be running (`docker compose up qdrant`)
- FashionSigLIP model will be downloaded on first run (~200 MB)
- Internet access for Shopify stores and product images

## Logs

Each run appends to `data/catalog/ingest.log.jsonl`.

## Adding New Sources

1. Probe the domain: `curl https://<domain>/products.json?limit=1`
2. If it returns JSON (not HTML), add to `data/catalog/sources.yaml`
3. Re-run the ingestion script

## Idempotency

Re-running with no changes produces zero net inserts. Product IDs are deterministic based on `sha256(shopify:source_name:handle)`.
