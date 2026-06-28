# Product Search Architecture

**Version:** 1.0
**Scope:** Live API adapters, fan-out, reranker, Qdrant, and catalog ingestion.
**Status:** Authoritative for the ShopTheLook search pipeline.

> Reference: `docs/implementation_plan_shopthelook.md` tasks S-05 to S-10.

---

## 1. Scope

This document defines how an `IdentifiedItem` plus a `garment_vector` becomes a ranked list of `ProductMatch` objects. It covers:

- The four searchers (Google Shopping via SerpApi, eBay, Etsy, local catalog) and their shared interface.
- Catalog ingestion from Shopify `/products.json`.
- Visual re-ranking using FashionSigLIP image-to-image similarity.
- Caching strategies.

---

## 2. Why This Architecture

| Decision | Why |
| --- | --- |
| Multiple searchers fan-out in parallel | Different sources excel at different segments (Google Shopping = broadest coverage; eBay = breadth + resale; Etsy = handmade/vintage; local catalog = DTC + visual). One source alone leaves gaps. |
| Visual re-rank after merge | eBay/Etsy results are text-matched; without visual re-rank, the top items are whatever the keyword query happened to surface. Re-ranking gives all sources a unified similarity score. |
| Local catalog is just another `ProductSearcher` | Keeps the fan-out generic: every source returns the same `ProductMatch` shape; the orchestrator does not need source-specific code. |
| Qdrant for the catalog and the image-vector cache | Single vector DB serves both needs; payload filters let the catalog combine vector similarity with `category=X` constraints. |
| Image embedding cache | eBay/Etsy results' product image URLs are stable; re-embedding the same product image for every user is wasteful. Caching it cuts re-rank latency for repeat products to ~0. |

---

## 3. Shared `ProductMatch` Schema

```python
class ProductMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str                           # sha256(retailer + canonical_url)[:16]
    title: str                        # trimmed, max 200 chars
    retailer: Literal["ebay", "etsy", "shopify", "google_shopping"]
    retailer_display: str             # e.g. "eBay", "Etsy", "Allbirds"
    price_cents: int                  # always integer minor units
    currency: str                     # ISO 4217, 3 chars
    image_url: HttpUrl                # primary thumbnail
    product_url: HttpUrl              # affiliate-tagged where applicable
    category: str | None              # taxonomy-aligned if known
    color: str | None
    brand: str | None
    in_stock: bool
    score: float | None               # cosine similarity after re-rank; null pre-rank
```

**Invariants:**

- `image_url` must resolve to a publicly accessible image at upsert time (validated by HEAD request during ingest).
- `price_cents` must be > 0.
- Adapters never return raw provider response shapes; they always emit `ProductMatch`.

---

## 4. `ProductSearcher` Interface

```python
class ProductSearcher(ABC):
    @abstractmethod
    async def search(
        self,
        item: IdentifiedItem,
        garment_vector: list[float] | None,
    ) -> list[ProductMatch]: ...

    @property
    @abstractmethod
    def name(self) -> str: ...    # "google_shopping" | "ebay" | "etsy" | "local_catalog" | "mock"
```

`garment_vector` is optional. `LocalCatalogSearcher` requires it; live adapters ignore it.

---

## 5. Shopify Catalog Ingestion (S-06)

### 5.1 Source list

`data/catalog/sources.yaml`:

```yaml
# Seed list. Add more sources as they prove valuable.
# Selection criteria: (a) fashion-focused, (b) Shopify-hosted (products.json accessible),
# (c) reasonable catalog size (≥100 items), (d) returns JSON not HTML on probe.
sources:
  - name: "Allbirds"
    domain: "www.allbirds.com"
    max_pages: 20
    affiliate_param: null
  - name: "Outdoor Voices"
    domain: "www.outdoorvoices.com"
    max_pages: 20
  - name: "Everlane"
    domain: "www.everlane.com"
    max_pages: 40
  - name: "Tentree"
    domain: "www.tentree.com"
    max_pages: 30
  - name: "Naadam"
    domain: "naadam.co"
    max_pages: 15
  # Add more after probing each domain returns valid JSON.
```

Operators are expected to probe each candidate domain with `curl https://<domain>/products.json?limit=1` before adding it. Stores that have disabled the endpoint (some have) return HTML; those are skipped.

### 5.2 Endpoint contract

- `GET https://{domain}/products.json?page={n}&limit=250`.
- Response shape: `{ "products": [ {...}, ... ] }`.
- Each product object includes: `id`, `handle`, `title`, `vendor`, `product_type`, `tags`, `variants[]`, `images[]`.
- Variants include `price` (string, decimal dollars), `available` (bool).

### 5.3 Normalization

For each product:

```python
def normalize(raw, source):
    if not raw.get("images"):
        return None  # drop
    first_variant = next((v for v in raw.get("variants", []) if v.get("price")), None)
    if first_variant is None:
        return None
    price_dollars = float(first_variant["price"])
    return ProductMatch(
        id=hash16(f"shopify:{source.name}:{raw['handle']}"),
        title=raw["title"].strip()[:200],
        retailer="shopify",
        retailer_display=source.name,
        price_cents=round(price_dollars * 100),
        currency="USD",  # Shopify products.json doesn't include currency; default and document the assumption
        image_url=raw["images"][0]["src"],
        product_url=f"https://{source.domain}/products/{raw['handle']}",
        category=infer_category(raw),  # see §5.4
        color=infer_color(raw),        # see §5.4
        brand=raw.get("vendor"),
        in_stock=any(v.get("available") for v in raw.get("variants", [])),
        score=None,
    )
```

### 5.4 Inferring taxonomy attributes from raw Shopify data

- **`category`:** look at `product_type` and `tags`. Lowercase, then test set-membership against each taxonomy category. First match wins. None → `null`.
- **`color`:** look at `tags`, `variant title`. Test against `taxonomy.color`. First match wins. None → `null`.
- These are **best-effort**. Missing values become `null` and the searcher relies on vector similarity instead.

### 5.5 Embedding

Per product:

```python
img_bytes = httpx.get(product.image_url, timeout=5).content
vector = FashionSigLIPClassifier.encode_image_bytes(img_bytes)  # uses the same model
```

**Concurrency:** 8 parallel downloads (`asyncio.Semaphore(8)`). Each embed call is serialized through the model's `asyncio.Lock`.

**Rate-limit safety:** sleep 1 s between consecutive HTTP requests to the same Shopify domain.

### 5.6 Qdrant upsert

```python
qdrant.upsert(
    collection_name="fashion_products",
    points=[
        PointStruct(
            id=product.id,
            vector=vector.tolist(),
            payload={
                "retailer": product.retailer,
                "retailer_display": product.retailer_display,
                "title": product.title,
                "price_cents": product.price_cents,
                "currency": product.currency,
                "image_url": str(product.image_url),
                "product_url": str(product.product_url),
                "category": product.category,
                "color": product.color,
                "brand": product.brand,
                "in_stock": product.in_stock,
            },
        )
        for product in batch
    ],
)
```

ID is a sha256 hex truncated to 16 chars (fits Qdrant's accepted ID format) and is deterministic across runs (`hash16("shopify:Allbirds:tree-runner")`). Re-running ingest is idempotent.

### 5.7 Operational

- Run `python scripts/ingest_shopify_catalog.py` weekly.
- The script writes `data/catalog/ingest.log.jsonl` (one line per source per run).
- A separate `scripts/refresh_catalog.sh` is a thin wrapper meant for cron.

---

## 6. `GoogleShoppingSearcher` (SerpApi)

### 6.1 Auth

API key passed as a query parameter:

```
GET https://serpapi.com/search?api_key=<SERPAPI_API_KEY>&engine=google_shopping&q=...
```

Settings: `SERPAPI_API_KEY`, `SERPAPI_TIMEOUT_S` (default 10).

### 6.2 Search

- Query built from `IdentifiedItem`: `brand_cues` (if present) → `gender` modifier → `color` → `fabric` → `pattern` → `category`.
- Gender modifier: `women` → `women's`, `men` → `men's`; `unisex` omitted.
- Params: `engine=google_shopping`, `gl=in`, `hl=en`, `location=India`.
- Combines both `shopping_results` and `inline_shopping_results` from the response.

### 6.3 Result mapping

```python
ProductMatch(
    id=hash16(f"google_shopping:{product_id or title}"),
    title=title.strip()[:200],
    retailer="google_shopping",
    retailer_display=source,           # e.g. "Amazon", "Myntra" — from SerpApi "source" field
    price_cents=round(extracted_price * 100),
    currency=infer_currency(result),   # from "currency" field or price symbol prefix
    image_url=result["thumbnail"],
    product_url=pick_product_url(result),  # prefers direct links, falls back to Google Shopping page
    category=None,
    color=None,
    brand=result.get("brand"),
    in_stock=True,
    score=None,
)
```

Drop items without `title`, `thumbnail`, or valid `extracted_price`.

### 6.4 Errors

| HTTP | Behavior |
| --- | --- |
| 401 | Raise `ProviderError("auth")`. No retry. |
| 429 | Raise `ProviderError("rate_limited", retryable=True)`. No retry. |
| 5xx | One retry with jittered 250–500 ms backoff. |
| Timeout | One retry, then raise `SearchError("google_shopping_timeout")`. |

---

## 7. `EbayBrowseSearcher` (S-08)

### 6.1 Auth

Client-credentials OAuth flow:

- `POST https://api.ebay.com/identity/v1/oauth2/token` with `grant_type=client_credentials&scope=https://api.ebay.com/oauth/api_scope`.
- HTTP Basic auth using `EBAY_CLIENT_ID:EBAY_CLIENT_SECRET`.
- Response: `{access_token, expires_in}`.
- Cache token in memory; refresh 60 s before expiry.

### 6.2 Search

- `GET https://api.ebay.com/buy/browse/v1/item_summary/search`.
- Query string built from `IdentifiedItem`:
  ```python
  q = " ".join(filter(None, [item.color, item.pattern, item.category]))
  if not q.strip():
      return []          # don't issue degenerate queries
  ```
- Filters:
  ```
  category_ids=11450                  (Clothing, Shoes & Accessories)
  filter=price:[10..500],deliveryCountry:US,conditionIds:{1000|1500|3000}
  limit=50
  ```
- Headers:
  ```
  Authorization: Bearer <token>
  X-EBAY-C-MARKETPLACE-ID: EBAY_US
  ```

### 6.3 Result mapping

For each `itemSummary` in the response:

```python
ProductMatch(
    id=hash16(f"ebay:{item.itemId}"),
    title=item.title.strip()[:200],
    retailer="ebay",
    retailer_display="eBay",
    price_cents=round(float(item.price.value) * 100),
    currency=item.price.currency,
    image_url=item.image.imageUrl,
    product_url=item.itemWebUrl,
    category=None,                   # eBay's category strings don't align with our taxonomy
    color=None,
    brand=item.seller.username if hasattr(item, "seller") else None,
    in_stock=True,                   # eBay listings imply availability
    score=None,
)
```

Drop items with missing `image.imageUrl` or `price.value`.

### 6.4 Errors

| HTTP | Behavior |
| --- | --- |
| 401 | Token refresh failed; raise `ProviderError("auth")`. No retry. |
| 429 | Raise `ProviderError("rate_limited", retryable=True)`. No retry. |
| 5xx | One retry with jittered 250–500 ms backoff (S-17). |
| Timeout | One retry, then raise `SearchError("ebay_timeout")`. |

---

## 8. `EtsySearcher` (S-09)

### 7.1 Auth

API key (no OAuth needed for public listing search):

```
Header: x-api-key: <ETSY_API_KEY>
```

### 7.2 Search

- `GET https://openapi.etsy.com/v3/application/listings/active`.
- Query string:
  ```
  keywords=<built from item.color + item.pattern + item.category>
  taxonomy_id=<clothing taxonomy id; look up once and document inline>
  limit=50
  sort_on=score
  ```
- The Etsy taxonomy ID for clothing is documented at `https://www.etsy.com/developers/documentation/getting_started/api_basics`. Look up the right ID for "Clothing" (currently `1`) and document the lookup date in a code comment.

### 7.3 Result mapping

```python
ProductMatch(
    id=hash16(f"etsy:{listing.listing_id}"),
    title=listing.title.strip()[:200],
    retailer="etsy",
    retailer_display="Etsy",
    price_cents=int(listing.price.amount),  # Etsy already gives minor units
    currency=listing.price.currency_code,
    image_url=listing.images[0].url_570xN,
    product_url=listing.url,
    category=None,
    color=None,
    brand=listing.shop_id,
    in_stock=True,
    score=None,
)
```

### 7.4 Errors

| HTTP | Behavior |
| --- | --- |
| 403 | Raise `ProviderError("auth")`. No retry. |
| 429 | Raise `ProviderError("rate_limited", retryable=True)`. No retry. |
| 5xx | One retry. |
| Timeout | One retry, then raise `SearchError("etsy_timeout")`. |

---

## 9. `LocalCatalogSearcher` (S-07)

### 8.1 Query construction

```python
must_filters = []
should_filters = []
if item.category:
    must_filters.append(FieldCondition(key="category", match=MatchValue(value=item.category)))
if item.color:
    should_filters.append(FieldCondition(key="color", match=MatchValue(value=item.color)))
must_filters.append(FieldCondition(key="in_stock", match=MatchValue(value=True)))

qdrant_filter = Filter(must=must_filters, should=should_filters)
```

### 8.2 Vector

If `garment_vector is None`, encode `f"{item.color} {item.pattern} {item.category}"` with FashionSigLIP's text encoder. Otherwise use `garment_vector` directly.

### 8.3 Call

```python
hits = qdrant.search(
    collection_name="fashion_products",
    query_vector=vector,
    query_filter=qdrant_filter,
    limit=50,
    score_threshold=LOCAL_CATALOG_MIN_SCORE,  # 0.20 default
)
```

### 8.4 Map

Each hit's payload is already in `ProductMatch` shape (S-06.6 wrote it). Wrap into `ProductMatch` (Pydantic re-validates) and set `score = hit.score`.

### 8.5 Errors

- Qdrant unreachable → `SearchError("local_catalog_unavailable", retryable=True)`. Fan-out catches and skips.
- Empty collection → return `[]`.

---

## 10. Fan-Out (S-10)

```python
async def search_all(item, garment_vector):
    coros = [s.search(item, garment_vector) for s in registered_searchers]
    results = await asyncio.gather(*coros, return_exceptions=True)
    merged: list[ProductMatch] = []
    for searcher, result in zip(registered_searchers, results):
        if isinstance(result, Exception):
            log.warning("searcher_failed", searcher=searcher.name, error=str(result))
            continue
        merged.extend(result)
    return dedupe(merged)[:60]  # cap before re-rank

def dedupe(matches):
    seen = set()
    out = []
    for m in matches:
        key = (normalize_title(m.title), m.retailer)
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
    return out

def normalize_title(t):
    return re.sub(r"\s+", " ", t.lower().strip())
```

The cap of 60 keeps re-ranking bounded (60 cosine sims + at most 60 image fetches).

---

## 11. Visual Re-Ranker (S-10 continued)

### 10.1 Goal

Score each candidate against the garment_vector and return the top K.

### 10.2 Algorithm

```python
async def rerank(candidates, garment_vector, top_k):
    sem = asyncio.Semaphore(RERANK_CONCURRENT_DOWNLOADS)

    async def attach_vector(c):
        async with sem:
            v = await image_vector_cache.get(str(c.image_url))
            if v is None:
                img = await fetch_with_limits(c.image_url, max_bytes=2_000_000, timeout_s=5)
                if img is None:
                    return None
                v = fashion_clip.encode_image_bytes(img).tolist()
                await image_vector_cache.put(str(c.image_url), v)
            return v

    vectors = await asyncio.gather(*(attach_vector(c) for c in candidates))
    scored = []
    for c, v in zip(candidates, vectors):
        if v is None:
            continue
        sim = cosine(garment_vector, v)
        if sim < RERANK_MIN_SCORE:
            continue
        c.score = sim
        scored.append(c)
    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:top_k]
```

### 10.3 `image_vector_cache`

Stored in Qdrant collection `product_image_cache`:

- ID: `hash16(url)`.
- Vector: 768 dim FashionSigLIP image embedding.
- Payload: `{url, fetched_at}`.

Reads and writes are dirt-cheap (single point operations) and survive process restarts. No TTL — image content rarely changes per URL.

### 10.4 Cosine helper

```python
def cosine(a, b):
    return float(sum(x * y for x, y in zip(a, b)))   # a and b are L2-normalized → dot = cosine
```

L2 normalization is guaranteed by FashionSigLIP (we normalize after encoding).

---

## 12. End-to-End Latency Budget

For a typical request with all three searchers configured and a fresh (uncached) garment_vector:

| Stage | Budget |
| --- | --- |
| FashionSigLIP classify | 250 ms |
| Qwen2.5-VL identify (Mac M4 Pro) | 5–8 s |
| Fan-out (max of SerpApi 1–3 s, eBay 1–2 s, Etsy 1–2 s, Qdrant 50 ms) | 3 s |
| Re-rank with 30 candidates (avg 50% cache hit) | 1.5 s |
| **Total to `done`** | **9–12 s** |

SSE streams `identified` at ~5–8 s and `product` events from ~7 s onward, so perceived latency to the first card is ~7 s.

---

## 13. Cache Behavior Summary

| Cache | Where | What | TTL |
| --- | --- | --- | --- |
| `vision` | filesystem sidecar | `IdentifiedItem` per (image_id, click) | None |
| `search` | filesystem sidecar | Final ranked `ProductMatch[]` per canonical_attrs_json | 24 h |
| `product_image_cache` | Qdrant | per (product image URL) embedding | None |
| OAuth tokens | in-memory | eBay app token | per expires_in |
| FashionSigLIP text embeddings | in-memory | per-axis label vectors | until restart |

---

## 14. Test Plan

Per S-16, integration coverage includes:

- Three searchers configured, all return results → merged list contains items from each retailer.
- One searcher raises → others still return; final list has items from the other two.
- All searchers return empty → `done` with `count: 0`.
- Re-rank with seeded vectors → expected ordering.
- Repeat request → second call hits the search cache; zero searcher calls observed (verified via mock counters).
- Disconnect mid-stream → all searcher tasks cancelled.

---

## 15. Open Questions (v1.1+)

- Add Walmart Open API if their fashion catalog becomes accessible without Impact mediation.
- Add Awin/CJ affiliate-feed ingestion (deferred per main plan Section 12).
- Replace cosine with a learned re-ranker (BGE-reranker or similar) if FashionSigLIP cosine plateaus during QA.
- Hybrid keyword + vector retrieval inside Qdrant (BM25 sparse vectors) — Qdrant 1.10+ supports it natively.
