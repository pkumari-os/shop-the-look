# ShopTheLook (E-Commerce Variant) — Standalone Implementation Plan

**Version:** 2.0
**Status:** Authoritative and self-sufficient. This plan contains every task needed to build ShopTheLook from an empty repository. It does **not** depend on `implementation_plan.md`. The Explainer variant will be built later and will consume the shared primitives established here.
**Builder:** Single person. All tasks are sequential or naturally ordered for a solo developer.
**Timeline:** 4 working weeks (20 working days).
**Default runtime target:** Apple M4 Pro, 24 GB unified memory. Stack is portable to CUDA workstations and CPU-only fallbacks.

---

## 0. Document Map

| File | Purpose |
| --- | --- |
| `docs/implementation_plan_shopthelook.md` | **(this file)** Complete standalone plan. |
| `docs/fashion_taxonomy_spec.md` | Closed vocabulary spec used by vision + search + cache. |
| `docs/vision_pipeline_architecture.md` | Data flow for image to identified item. |
| `docs/product_search_architecture.md` | Data flow for identified item to ranked product matches. |
| *(historical)* `docs/implementation_plan.md` | Original plan (Explainer-first, paid APIs). Not committed; superseded by this file. |

---

## 1. Goal and Non-Goals

### 1.1 Goal

Build a web application where a user uploads a fashion photo, clicks a garment, and receives:

1. A structured identification of the garment (category, color, pattern, fabric, brand cues, style).
2. A ranked stream of purchasable product matches from multiple retailers, delivered over SSE.

The entire stack runs locally using open-source models and free APIs. No paid VLM API, no paid shopping API, no scraping.

### 1.2 Non-Goals (explicitly deferred)

- **Explainer variant.** Will be built later using the shared primitives from Phase 0 of this plan. The frontend variant selector will show Explainer as "Coming Soon (disabled)."
- Multi-item detection across a whole photo (`/api/look`). Single-click flow only.
- Drill-into-product details (`/api/drill-product`).
- Fine-tuning Qwen2.5-VL on DeepFashion. Tracked as a v1.2 quality lever.
- User accounts, persistent history, analytics.
- Awin/CJ/ShareASale affiliate-network catalog ingestion (v1.1 add-on; see Section 15).

### 1.3 Why an OSS-Native Stack

- **Cost:** Per-call vision/search API spend is zero. Hardware is the only cost.
- **Privacy:** User-uploaded photos never leave the host machine.
- **Reproducibility:** The demo runs offline after initial model download. No external SLA can break it.
- **Durability:** Bing Visual Search was retired Aug 2025; Amazon PA-API is deprecated May 2026; Google Shopping has no public API. eBay Browse, Etsy v3, and self-hosted catalogs are the durable free surfaces.

---

## 2. Tech Stack

| Layer | Component | Why this choice |
| --- | --- | --- |
| Vision LLM | **Qwen2.5-VL-7B-Instruct** (4-bit quantized) | Only mainstream OSS VLM with stable JSON output as a first-class capability. Strong OCR (864 OCRBench). Apache 2.0. Fits in ~6-8 GB on M4 Pro. |
| Vision serving | **Ollama** | Native Apple Silicon (Metal) support. OpenAI-compatible HTTP on `localhost:11434`. One-line install. vLLM does not support Apple Silicon GPUs — Ollama is the only practical option. |
| Fashion specialist | **Marqo-FashionSigLIP** via `open_clip` | SOTA on every fashion benchmark (DeepFashion, Fashion200k, Polyvore, Atlas, KAGL). Apache 2.0, ~200 MB, CPU-only inference at ~200 ms/image. |
| Vector DB | **Qdrant** (Docker) | Apache 2.0, supports vector + payload filter in one query, simplest Python ergonomics. |
| Live product search | **Google Shopping via SerpApi** + **eBay Browse API** + **Etsy v3 API** | SerpApi free tier: 250 searches/month. eBay: 5,000 calls/day. Etsy: 100,000 calls/day. All ToS-clean. |
| Static catalog seed | **Shopify `/products.json`** crawl | Officially documented public endpoint. No auth. Provides DTC brand coverage beyond eBay/Etsy. |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`, Pillow, `structlog`, `slowapi`, `httpx`, `pytest`, `pytest-asyncio` | — |
| Frontend | React 18 + Vite + TypeScript | — |
| Storage | Local filesystem under `./data/generated/` | No S3, no DB, no Redis in MVP. |
| Runtime | Docker Compose + host Ollama | — |

### 2.1 Hard Constraints

- Ollama runs on the **host machine** (uses Metal GPU), not inside Docker. The Docker FastAPI service connects to `host.docker.internal:11434`.
- Qdrant runs inside Docker on port 6333.
- Marqo-FashionSigLIP loads inside the FastAPI process at startup (~200 MB resident). No separate service.
- All taxonomy strings live in **one** file: `data/taxonomy/fashion_taxonomy.json`. Every component reads it from there.

---

## 3. End-to-End Click Flow (Authoritative)

When the user clicks a garment at normalized coordinates `(x, y)`:

```
[1] Frontend SSE POST /api/identify {imageId, click:{x,y}}
                    |
                    v
[2] Backend reads image bytes from BlobStore
    (path: ecommerce/uploads/{imageId}.{ext})
                    |
                    v
[3] RedRingCompositor draws marker at (x,y)
    -> marked_image (PNG bytes, full resolution)
                    |
                    v
[4] GarmentCropper crops a square ROI around (x,y)
    side = 0.35 * min(W, H), clamped to image bounds
    -> cropped_garment (PNG bytes)
                    |
                    v
[5] FashionSigLIPClassifier.classify(cropped_garment)
    Returns:
    {
      garment_vector: float[768],
      top_k: {
        category: ["midi dress", "sundress", "maxi dress"],
        pattern:  ["floral", "paisley"],
        fabric:   ["cotton", "linen"],
        color:    ["red", "coral"],
        style:    ["boho", "casual"]
      }
    }
                    |
                    v
[6] Cache lookup: vision namespace
    key = sha256(imageId + round(x,4) + round(y,4))[:16]
    if hit: skip steps 7-9, use cached IdentifiedItem
                    |
                    v
[7] PromptBuilder.build_vision_prompt(top_k)
    Injects the FashionSigLIP candidates as constraints.
                    |
                    v
[8] QwenVLAnalyzer.identify(marked_image, prompt)
    HTTP POST to Ollama /v1/chat/completions
    Returns raw text -> JSON parser -> IdentifiedItem
                    |
                    v
[9] Validation:
    - Each field must be in the taxonomy (or null).
    - One retry with stricter prompt if parse fails.
    - If still invalid: emit no_item event, return.
    Cache write: vision namespace, no TTL.
                    |
                    v
[10] SSE emit: event=identified, data=IdentifiedItem
                    |
                    v
[11] Cache lookup: search namespace
     key = sha256(canonical_attrs_json(IdentifiedItem))[:16]
     if hit and not expired (24h TTL): replay cached products
                    |
                    v
[12] SearchFanOut.search(IdentifiedItem, garment_vector) -- parallel:
     +-- EbayBrowseSearcher (text query from attrs)
     +-- EtsySearcher       (text query from attrs)
     +-- LocalCatalogSearcher (vector + filter query via Qdrant)
                    |
                    v
[13] Merge + dedupe by (normalized_title, retailer)
                    |
                    v
[14] Visual re-rank:
     For each product in merged list (up to 60):
       if product.image_vector not cached:
         download thumbnail, FashionSigLIP.encode_image
         store in (URL -> vector) cache
       score = cosine(garment_vector, product.image_vector)
     Sort by score desc, keep top 20.
                    |
                    v
[15] Cache write: search namespace, TTL 24h.
                    |
                    v
[16] SSE emit: event=product (one per match), then event=done.
```

**Why this exact ordering:**

- Steps 3-5 happen **before** the VLM call so FashionSigLIP top-K labels constrain the VLM prompt.
- The vision cache is checked **after** FashionSigLIP because FashionSigLIP is cheap (~200 ms) and produces the embedding needed later for re-ranking even on a cache hit.
- The search cache key uses **canonical attribute JSON**, not raw user text, so logically-identical items hit the same cache entry.
- The visual re-rank happens **after** merging, so eBay/Etsy/local results are ranked on the same axis.

---

## 4. Repository Layout

```
server/app/
  core/        # config, logging, exceptions
  models/      # pydantic models
  providers/
    vision/
      __init__.py
      base.py                  # VisionAnalyzer ABC, IdentifiedItem
      mock.py                  # MockVisionAnalyzer
      qwen_vl.py               # QwenVLAnalyzer (Ollama client)
    fashion_clip/
      __init__.py
      classifier.py            # FashionSigLIPClassifier
      cropper.py               # GarmentCropper
    search/
      __init__.py
      base.py                  # ProductSearcher ABC, ProductMatch
      mock.py                  # MockProductSearcher
      ebay.py                  # EbayBrowseSearcher
      etsy.py                  # EtsySearcher
      google_shopping.py       # GoogleShoppingSearcher (SerpApi)
      local_catalog.py         # LocalCatalogSearcher (Qdrant)
  routers/
    ecommerce.py               # /api/upload, /api/identify
    explainer.py               # PLACEHOLDER: /api/page (Explainer, future)
    health.py                  # /health
  services/
    ecommerce.py               # EcommerceService (vision + search orchestration)
    reranker.py                # VisualReranker
  storage/
    base.py                    # BlobStore ABC
    local.py                   # LocalStorageClient
    qdrant_client.py           # Qdrant wrapper
  cache/
    manager.py                 # CacheManager (LRU + disk sidecars)
  queue/
    generation.py              # GenerationQueue (asyncio.Lock)
  compositor/
    red_ring.py                # RedRingCompositor (Pillow)
  taxonomy/
    loader.py                  # load + validate fashion_taxonomy.json
  main.py

server/tests/
  fixtures/
    fashion/                   # 10 sample fashion images
    explainer_prompts.json     # PLACEHOLDER for future Explainer
  unit/
  integration/
  conftest.py

client/src/
  components/
    shared/                    # SkeletonLoader, RippleEffect, ErrorState, RedRingOverlay
    ecommerce/                 # ImageUploader, SampleGallery, EcomCanvas, ProductPanel, ProductCard, IdentifiedItemCard, Breadcrumb
    explainer/                 # PLACEHOLDER (future)
  hooks/
  services/                    # apiClient.ts, sseClient.ts
  stores/                      # explorationReducer.ts
  styles/
  types.ts

data/
  generated/                   # gitignored; runtime storage
  taxonomy/
    fashion_taxonomy.json      # source of truth for fashion vocabulary
  catalog/
    sources.yaml               # Shopify source list
    raw/                       # downloaded products.json dumps
    normalized/                # JSONL after schema normalization
    embeddings/                # numpy .npy files

scripts/
  validate_taxonomy.py
  ingest_shopify_catalog.py
  smoke_identify.py
  measure_identify.py

docs/                          # plans, specs, qa, perf, ops
```

---

## 5. Task List

### Phasing

| Phase | Tasks | Days | Exit Milestone |
| --- | --- | --- | --- |
| **Phase 0 - Foundation** | F-01 to F-13 | D1-D6 | Backend boots; frontend serves; `/health` returns 200; upload + storage + cache + compositor all unit-tested. Variant selector shows ShopTheLook active and Explainer disabled. |
| **Phase 1 - Vision Pipeline** | S-01 to S-05 | D7-D10 | Qwen + FashionSigLIP + Qdrant running; `/api/identify` returns identified item with cached embedding; vision cache verified. |
| **Phase 2 - Search Pipeline** | S-06 to S-12 | D11-D16 | Shopify catalog ingested; eBay + Etsy adapters live; fan-out + re-ranker + SSE all working end-to-end; search cache verified. |
| **Phase 3 - UI + Hardening + Release** | S-13 to S-19 | D17-D20 | Ecommerce UI complete; provider hardening; observability baseline; docs; release sign-off. |

### Task ID Convention

- `F-NN` = Foundation (shared primitives that Explainer will reuse later).
- `S-NN` = ShopTheLook-specific.

---

## Phase 0 - Foundation (D1-D6)

These tasks build the shared infrastructure. They are designed to be variant-agnostic: the Explainer variant will consume them as-is without modification.

---

### F-01 Repo Scaffold + Docker Compose

| Field | Value |
| --- | --- |
| Days | D1-D2 |
| Depends on | Nothing |
| Branch | `chore/f01-scaffold` |
| Commit | `chore(scaffold): add server, client, docker-compose, and env template` |

**Why it matters:** Every other task imports from these directories, reads the compose file, or uses the env template. Nothing can start until the project skeleton exists.

**Subtasks**

- [ ] Create the directory structure from Section 4 (all directories, `__init__.py` files, placeholder files for `routers/explainer.py` and `client/src/components/explainer/`).
- [ ] `server/pyproject.toml` pinning Python 3.12 with deps: `fastapi`, `uvicorn[standard]`, `pydantic>=2.0`, `pydantic-settings`, `pillow>=10.0`, `structlog`, `slowapi`, `httpx>=0.27`, `open_clip_torch>=2.24`, `transformers>=4.40`, `torch>=2.2`, `qdrant-client>=1.9`, `cachetools`, `python-multipart`, `pytest`, `pytest-asyncio`.
- [ ] React + Vite + TypeScript app under `client/` (Node 20).
- [ ] `docker-compose.yml`:
  ```yaml
  services:
    server:
      build: ./server
      ports: ["8000:8000"]
      volumes: ["./data:/app/data"]
      environment:
        - VLLM_BASE_URL=http://host.docker.internal:11434
      extra_hosts: ["host.docker.internal:host-gateway"]
    client:
      build: ./client
      ports: ["5173:5173"]
    qdrant:
      image: qdrant/qdrant:v1.17.1
      ports: ["6333:6333"]
      volumes: ["./data/qdrant:/qdrant/storage"]
      restart: unless-stopped
  ```
  Note: Ollama runs on the host, not in Docker. Document this in a comment inside the compose file.
- [ ] `.env.example` with all variables from Section 14.
- [ ] `.gitignore` excluding `.env`, `data/generated/`, `data/qdrant/`, `data/catalog/raw/`, `node_modules/`, `__pycache__/`.
- [ ] Placeholder `GET /health` route returning `{"status":"healthy"}`.

**Edge cases**

- `./data/generated/` does not exist on first run: created lazily by `LocalStorageClient`, not by Docker.
- `.env` accidentally committed: enforced via `.gitignore` plus pre-commit review.
- Ollama not running on host: server boots but vision endpoint returns 503 with actionable error message.

**Acceptance**

- [ ] `docker compose up` starts server (8000), client (5173), and qdrant (6333) without error.
- [ ] `http://localhost:5173` shows the React placeholder.
- [ ] `http://localhost:8000/health` returns 200.
- [ ] `curl http://localhost:6333/collections` returns empty list.
- [ ] `pytest` and `npm run build` succeed.

---

### F-02 Config, Exceptions, Structured Logging

| Field | Value |
| --- | --- |
| Days | D1-D2 |
| Depends on | F-01 (directory structure) |
| Branch | `feat/f02-config-core` |
| Commit | `feat(config): add central settings, exception hierarchy, and structlog json logging` |

**Why it matters:** Every module reads configuration and raises typed exceptions. Without a central `Settings` object, modules will scatter `os.getenv` calls and invent ad-hoc error classes. This must be locked before any feature code.

**Subtasks**

- [ ] `server/app/core/config.py`: `Settings` class using `pydantic-settings` reading from env / `.env`. Include all variables from Section 14, grouped by section with comments.
  - Reserve `IMAGE_GEN_PROVIDER`, `IMAGE_GEN_TIMEOUT_S` slots (commented out, with note "Explainer variant, future") so the Explainer plan does not rename variables later.
- [ ] `server/app/core/exceptions.py`: exception hierarchy:
  ```python
  class DrillDownError(Exception):
      def __init__(self, code: str, message: str, retryable: bool = False): ...
  class ValidationError(DrillDownError): ...
  class ProviderError(DrillDownError): ...
  class ImageGenError(ProviderError): ...       # Future: Explainer
  class VisionError(ProviderError): ...
  class SearchError(ProviderError): ...
  class FashionClipUnavailableError(ProviderError): ...
  class GenerationTimeoutError(DrillDownError): ...
  class StorageError(DrillDownError): ...
  ```
- [ ] `server/app/core/logging.py`: `structlog` JSON setup with timestamp, level, request_id placeholder.
- [ ] Unit tests: default settings load; env overrides work; invalid numeric setting fails fast; logs are valid JSON lines.

**Edge cases**

- Missing API key at startup: server boots; only the affected endpoint returns 503.
- Invalid numeric settings (e.g. `RATE_LIMIT_PER_MINUTE=abc`): fail fast with a clear Pydantic validation error.
- Logs must never include API keys or `.env` contents.

**Acceptance**

- [ ] All config reads go through one `settings` object. Zero `os.getenv` calls elsewhere.
- [ ] Logs are valid JSON lines with timestamp, level, and message.
- [ ] Tests cover defaults, overrides, and the missing-key-returns-503 path.

---

### F-03 Pydantic Models + API Contracts

| Field | Value |
| --- | --- |
| Days | D2 |
| Depends on | F-02 |
| Branch | `feat/f03-api-models` |
| Commit | `feat(models): add request, domain, and response pydantic models` |

**Why it matters:** Stable contracts let backend and frontend work without shape collisions. Models are the single source of truth for every field name, type, and constraint.

**Subtasks**

- [ ] Request models:
  - `ClickCoordinates`: `x: float = Field(ge=0.0, le=1.0)`, `y: float = Field(ge=0.0, le=1.0)`.
  - `IdentifyRequest`: `imageId: str`, `click: ClickCoordinates`.
  - `UploadResponse`: `imageId: str`, `url: str`.
- [ ] Domain models:
  - `IdentifiedItem`: `category: str | None`, `color: str | None`, `pattern: str | None`, `fabric: str | None`, `brand_cues: str | None`, `style: str | None`, `gender: str | None` (one of `women`, `men`, `unisex`, `girls`, `boys`), `confidence: float = Field(ge=0.0, le=1.0)`. `ConfigDict(extra="forbid")`.
  - `ProductMatch`: `id: str`, `title: str`, `retailer: str`, `retailer_display: str`, `price_cents: int`, `currency: str`, `image_url: str`, `product_url: str`, `category: str | None`, `color: str | None`, `brand: str | None`, `in_stock: bool`, `score: float | None`.
  - `FashionSigLIPResult`: `garment_vector: list[float]`, `top_k: dict[str, list[str]]`.
- [ ] Response/event models:
  - `IdentifyEvent`: discriminated union for SSE: `ProgressEvent`, `IdentifiedEvent`, `ProductEvent`, `NoItemEvent`, `DoneEvent`, `ErrorEvent`.
  - `HealthResponse`: `status`, `version`, `cache`, `queue`, `qdrant`.
- [ ] Reject unknown fields (`extra="forbid"`) on all request models.
- [ ] Validate coordinate range `[0.0, 1.0]`.
- [ ] Unit tests for valid and invalid shapes: empty imageId, coordinates outside range, unknown fields rejected.

**Edge cases**

- Coordinates negative, > 1, missing, or non-numeric: rejected with 400.
- ProductMatch with `price_cents = 0`: rejected (must be > 0).
- IdentifiedItem with all fields null plus null brand_cues: valid model, but treated as `no_item` by the service layer (not by the model itself).

**Acceptance**

- [ ] Tests cover all listed edge cases.
- [ ] Field names use camelCase via `alias_generator` or documented mapping for frontend consumption.
- [ ] Unknown fields rejected on request models.

---

### F-04 Local Storage + BlobStore Interface

| Field | Value |
| --- | --- |
| Days | D3 |
| Depends on | F-02 |
| Branch | `feat/f04-local-storage` |
| Commit | `feat(storage): add blobstore interface and local atomic file storage` |

**Why it matters:** A local-first store with a clean interface keeps services storage-agnostic. The future cloud move (S3/GCS) becomes a single adapter swap.

**Subtasks**

- [ ] `server/app/storage/base.py`: `BlobStore` ABC with `read(key) -> bytes`, `write(key, data: bytes)`, `exists(key) -> bool`, `delete(key)`.
- [ ] `server/app/storage/local.py`: `LocalStorageClient` rooted at `STORAGE_DIR`.
  - Atomic write: write to `{path}.tmp` then `os.replace`.
  - Reject keys containing `..`, leading `/`, or null bytes (`StorageError`).
  - Create subdirectories lazily on first write.
- [ ] Unit tests: read, write, exists, delete, atomic-write race, path traversal rejection (100 random unsafe keys).

**Edge cases**

- Missing file: `read` raises `StorageError` with cause `FileNotFoundError`.
- Zero-byte file: treated as missing/corrupt.
- Two concurrent writes to the same key: last-writer-wins via atomic rename.
- Disk-permission error: raise `StorageError` with original errno.
- `STORAGE_DIR` does not exist on first run: created lazily on first write, not recreated on every restart.

**Acceptance**

- [ ] All tests pass.
- [ ] Path-traversal test asserts safe rejection for all 100 inputs.
- [ ] No code outside this module touches the filesystem directly.

---

### F-05 Cache Manager + Deterministic Hashing

| Field | Value |
| --- | --- |
| Days | D3-D4 |
| Depends on | F-04 |
| Branch | `feat/f05-cache-manager` |
| Commit | `feat(cache): add deterministic hashing, lru memory cache, disk sidecars, and namespaced ttl` |

**Why it matters:** Caching is the main cost and latency control. Deterministic keys make every request idempotent. Namespaces with different TTLs let vision results live forever while search results expire daily.

**Subtasks**

- [ ] `server/app/cache/manager.py`:
  - Supported namespaces (extensible by adding strings, no code change needed):
    - `vision`: no TTL. Key = `sha256(image_id + "_" + f"{x:.4f}" + "_" + f"{y:.4f}")[:16]`.
    - `search`: TTL 24h. Key = `sha256(canonical_attrs_json(item))[:16]`.
    - `pages`: reserved for Explainer (future). No TTL. Key = `sha256(normalize(query))[:16]`.
  - `canonical_attrs_json(item)`: strip `brand_cues` and `confidence`; lowercase all values; null treated as empty string; sort keys alphabetically; JSON-encode with no whitespace.
  - In-memory LRU via `cachetools.LRUCache(maxsize=CACHE_MAX_ENTRIES)` for metadata lookups.
  - On miss: look up disk sidecar (`{namespace}/{key}.json`) before declaring miss.
  - TTL check on read: if expired, treat as miss and delete sidecar.
  - Every sidecar stores `taxonomy_hash` (first 16 hex chars of SHA-256 of `fashion_taxonomy.json`). On read, if taxonomy hash mismatches, treat as miss and delete. This auto-invalidates when taxonomy changes.
  - Write metadata sidecar atomically through `BlobStore`.
- [ ] Disk paths:
  - `data/generated/ecommerce/cache/vision/{key}.json`
  - `data/generated/ecommerce/cache/search/{key}.json`
  - `data/generated/pages/{key}.json` (future, unused now)
- [ ] Unit tests: same-input-same-key, casing/whitespace insensitivity, memory hit, disk hit, miss, eviction, TTL expiry, corrupt-metadata-treated-as-miss, taxonomy-hash-mismatch-treated-as-miss, namespace isolation (two namespaces with same key never collide).

**Edge cases**

- Corrupt metadata JSON: log warning, treat as miss.
- Cache evicts entry while disk file still exists: next request rebuilds from disk.
- Canonical attrs equality: two `IdentifiedItem`s differing only in `brand_cues` and `confidence` must produce the same search cache key.

**Acceptance**

- [ ] All tests pass.
- [ ] No two distinct inputs produce the same key in a 10k-input fuzz test.
- [ ] Cache hit path does not invoke any provider (verified by mock-call-count assertion).
- [ ] Canonical-attrs test verifies two items differing only in `brand_cues`/`confidence` produce the same key.

---

### F-06 Generation Queue

| Field | Value |
| --- | --- |
| Days | D3-D4 |
| Depends on | F-02 |
| Branch | `feat/f06-generation-queue` |
| Commit | `feat(queue): add serialized asyncio generation queue with timeout` |

**Why it matters:** On the M4 Pro with a single GPU, only one VLM call can run at a time. The queue serializes AI calls and applies timeouts. The Explainer variant will later submit DALL-E calls through this same queue.

**Subtasks**

- [ ] `server/app/queue/generation.py`:
  - `GenerationQueue` wrapping `asyncio.Lock`.
  - `async submit(coro, timeout_s) -> result`: acquires the lock, applies `asyncio.wait_for`, returns the result.
  - `pending_count: int` and `is_processing: bool` properties for `/health`.
- [ ] Tests:
  - Two concurrent submissions run serially (verified by timestamps).
  - Timeout raises `GenerationTimeoutError`; underlying coroutine is cancelled.
  - Exception in coroutine: lock released, exception propagates.

**Edge cases**

- Coroutine raises: lock is always released (use `try/finally`).
- Timeout fires: raise `GenerationTimeoutError`; underlying coroutine is cancelled via `asyncio.CancelledError`.
- Two callers wait simultaneously: second waits behind first, no deadlock.

**Acceptance**

- [ ] Serial-execution test passes with two concurrent submissions.
- [ ] Timeout test passes.
- [ ] `pending_count`/`is_processing` reflect reality during a 1-second mock task.

---

### F-07 Red-Ring Compositor

| Field | Value |
| --- | --- |
| Days | D4-D5 |
| Depends on | F-04 |
| Branch | `feat/f07-red-ring-compositor` |
| Commit | `feat(compositor): add pillow red ring overlay at normalized click coordinates` |

**Why it matters:** VLMs cannot reliably consume raw click coordinates. A visible red ring marker tells the model exactly which region the user clicked. Both ShopTheLook (garment identification) and Explainer (drill-down) will use this compositor identically.

**Subtasks**

- [ ] `server/app/compositor/red_ring.py`:
  - `RedRingCompositor.draw(image_bytes: bytes, click: ClickCoordinates) -> bytes`:
    - Ring radius = `max(image.width, image.height) * 0.05`.
    - Stroke width = 4 px.
    - Color = `#FF0033`.
    - 3 px center dot at the click point.
    - Preserve original dimensions; output PNG.
  - Convert non-RGB images (CMYK, palette) to RGB before drawing.
  - Minimum radius = 8 px (for very small images).
- [ ] Unit tests:
  - Pixel-sample test at 4 click positions (center, top-left corner, bottom-right corner, edge).
  - Performance test: < 80 ms for a 1920x1080 image.
  - Non-image / corrupt bytes: raises `ValidationError("invalid_image")`.
  - Very small image (< 200 px): ring still visible (min radius 8 px).

**Edge cases**

- Click at corners `(0,0)` or `(1,1)`: ring is clipped but partial ring is still visible.
- Very small images (< 200 px): ring scales down but stays visible (min radius 8 px).
- Non-image / corrupt bytes: raise `ValidationError("invalid_image")`.

**Acceptance**

- [ ] Pixel-sample test passes for all 4 positions.
- [ ] Performance test passes locally.
- [ ] Invalid input test asserts a clear error.

---

### F-08 Health, Middleware, CORS, Rate Limit

| Field | Value |
| --- | --- |
| Days | D5 |
| Depends on | F-02 |
| Branch | `feat/f08-health-middleware` |
| Commit | `feat(api): add health endpoint, request id middleware, cors, rate limit, and exception handlers` |

**Why it matters:** Operational basics must exist before any feature endpoint so the frontend can rely on consistent error contracts from day one.

**Subtasks**

- [ ] `GET /health` returning:
  ```json
  {
    "status": "healthy",
    "version": "1.0.0",
    "cache": {"memoryEntries": 0, "maxEntries": 500},
    "queue": {"pending": 0, "processing": false},
    "qdrant": {"reachable": true, "collections": ["fashion_products", "product_image_cache"]}
  }
  ```
  If Qdrant unreachable: `qdrant.reachable = false`; status is still `healthy` (degraded but functional).
- [ ] Request-ID middleware: UUID per request, attached to structlog context and `X-Request-Id` response header.
- [ ] CORS middleware reading `CORS_ORIGINS` setting.
- [ ] `slowapi` rate limit on AI endpoints (`POST /api/identify`, `POST /api/upload`). `/generated/*` and `/health` excluded.
- [ ] Exception handlers mapping every `DrillDownError` subclass to the standard JSON error body:
  ```json
  {"error": "<code>", "message": "<human readable>", "retryable": <bool>, "requestId": "<uuid>"}
  ```
  Mapping:
  - `ValidationError` -> 400
  - `StorageError("not_found")` -> 404
  - Pydantic `RequestValidationError` -> 400 (first violation in `error` field)
  - Upload too large -> 413
  - Rate limit -> 429 with `Retry-After` header
  - `FashionClipUnavailableError` -> 503
  - `VisionError("vision_unavailable")` -> 503
  - `VisionError("model_not_loaded")` -> 503 with actionable message
  - `SearchError` -> 502
  - `GenerationTimeoutError` -> 504
  - Unexpected exception -> 500 with generic message (full stack in logs only)
- [ ] `/generated/*` static mount serving files from `STORAGE_DIR`.

**Edge cases**

- Rate limit exceeded: 429 with `Retry-After` header.
- Unexpected exception: 500 with generic message; full stack only in logs.
- Frontend origin mismatch: preflight fails with clear message.
- Static image request: never rate-limited and never logged at INFO (DEBUG only).
- Non-JSON request body: 400 with the standard error shape.

**Acceptance**

- [ ] `/health` returns documented shape.
- [ ] All error responses share the standard schema.
- [ ] Logs include request_id, endpoint, latency.
- [ ] Rate-limit test triggers 429 deterministically.

---

### F-09 Image Upload API

| Field | Value |
| --- | --- |
| Days | D6 |
| Depends on | F-04, F-08 |
| Branch | `feat/f09-upload-api` |
| Commit | `feat(upload): add ecommerce image upload endpoint with type and size validation` |

**Why it matters:** ShopTheLook needs a stable, hashable local reference to the user's image before any click can be processed. The upload also serves as the entry point for the entire ecommerce flow.

**Subtasks**

- [ ] `POST /api/upload` accepting `multipart/form-data`.
- [ ] Validate: MIME type (JPEG/PNG only), size <= 5 MB, Pillow can open it.
- [ ] Hash bytes -> `imageId = sha256(bytes)[:16]`; store under `ecommerce/uploads/{imageId}.{ext}` via `BlobStore`.
- [ ] Response: `{"imageId": "...", "url": "/generated/ecommerce/uploads/..."}`.
- [ ] Integration test: upload, fetch via `/generated/*`, re-upload same bytes returns same `imageId`.

**Edge cases**

- Unsupported file type: 400.
- Oversize: 413.
- Corrupt image (Pillow fails to open): 400.
- Duplicate upload: idempotent (same `imageId`, no re-write if file exists).
- Path traversal via filename: ignored; the on-disk name is `{imageId}.{ext}` only.

**Acceptance**

- [ ] Tests cover all five edge cases.
- [ ] Same bytes -> same ID across two requests.
- [ ] Endpoint is rate-limited.

---

### F-10 Frontend Scaffold + Variant Selector

| Field | Value |
| --- | --- |
| Days | D4-D6 |
| Depends on | F-01, F-03 |
| Branch | `feat/f10-frontend-shell` |
| Commit | `feat(frontend): add app shell, variant selector, api client, shared types, and reducer` |

**Why it matters:** Frontend needs a single API layer and a single state model before UI components are written. The variant selector, error boundary, and shared types are the foundation everything else mounts on.

**Subtasks**

- [ ] `client/src/types.ts` mirroring backend response/event models.
- [ ] `client/src/services/apiClient.ts` with typed `postUpload`, `postIdentify` (SSE wrapper added in S-15).
- [ ] `client/src/stores/explorationReducer.ts`:
  - State type: discriminated union on `variant: "shopthelook" | "explainer"`.
  - ShopTheLook actions: `ecomStart`, `ecomIdentified`, `ecomProduct`, `ecomDone`, `ecomNoItem`, `ecomError`, `ecomProgress`, `ecomReset`.
  - Explainer actions: reserved (`explainerStart`, `explainerSuccess`, etc.) but not implemented. Import types defined, reducer arms throw `"not implemented"`.
  - Common actions: `setVariant`.
- [ ] App shell:
  - **Variant selector** at top: two buttons/tabs, "ShopTheLook" (active, clickable) and "Explainer" (disabled, grayed out, shows tooltip "Coming Soon").
  - Error boundary at app root.
  - Only ShopTheLook route is wired. Explainer route renders a centered "Coming Soon" message.
- [ ] Unit tests for the reducer: all ShopTheLook actions, variant switch, explainer actions throw.

**Edge cases**

- Server unavailable: API client throws typed `NetworkError`; reducer transitions to `error` state.
- Slow request and user clicks repeatedly: reducer ignores actions while `loading === true`.
- Retry after failure: reducer supports `retry()` re-dispatching the last request.

**Acceptance**

- [ ] Reducer tests cover all ShopTheLook actions.
- [ ] API client centralizes base URL, timeouts, and error mapping.
- [ ] Variant selector renders both variants; Explainer is visibly disabled.
- [ ] Clicking Explainer tab shows "Coming Soon" and does not crash.

---

### F-11 Shared UI Primitives

| Field | Value |
| --- | --- |
| Days | D5-D6 |
| Depends on | F-10 |
| Branch | `feat/f11-shared-ui-primitives` |
| Commit | `feat(ui): add skeleton loader, ripple effect, red ring overlay, error state, and breadcrumb` |

**Why it matters:** These components provide immediate visual feedback on click (< 50 ms) and are shared between ShopTheLook and (future) Explainer. Building them as shared primitives avoids duplication later.

**Subtasks**

- [ ] `client/src/components/shared/SkeletonLoader.tsx`: shimmer animation for loading states.
- [ ] `client/src/components/shared/RippleEffect.tsx`: instant ripple at click point (CSS animation, < 16 ms to first frame).
- [ ] `client/src/components/shared/RedRingOverlay.tsx`: client-side red ring drawn at click point immediately (before backend response). Pure CSS/SVG, not a canvas operation.
- [ ] `client/src/components/shared/ErrorState.tsx`: error message + retry button. Props: `message: string`, `retryable: boolean`, `onRetry: () => void`.
- [ ] `client/src/components/shared/Breadcrumb.tsx`: generic breadcrumb trail. Items: `{label, onClick?}[]`.

**Edge cases**

- Ripple on a non-image area: ignored (click handler gates on image bounds).
- ErrorState with `retryable=false`: retry button is hidden.
- Breadcrumb overflow (> 5 items): horizontal scroll with fade.

**Acceptance**

- [ ] Each component renders without props errors.
- [ ] Ripple + RedRing appear in < 50 ms after click (measured manually with DevTools Performance tab).

---

### F-12 Backend Test Fixtures

| Field | Value |
| --- | --- |
| Days | D3-D5 |
| Depends on | F-02, F-03 |
| Branch | `test/f12-fixtures` |
| Commit | `test(fixtures): add pytest fixtures for storage, cache, mock providers, and test client` |

**Why it matters:** Reusable fixtures keep every later test fast, deterministic, and consistent. Without them, each test file will reinvent mock setup.

**Subtasks**

- [ ] `server/tests/conftest.py`:
  - `tmp_storage`: points `STORAGE_DIR` at a `tmp_path`.
  - `mock_vision`: controllable `MockVisionAnalyzer` returning fixture `IdentifiedItem` or `None`.
  - `mock_search`: controllable `MockProductSearcher` returning fixture products or `[]`.
  - `mock_fashion_clip`: fake `FashionSigLIPClassifier` returning a deterministic vector and top-K from taxonomy.
  - `client`: `TestClient(app)` with DI overrides for all mocks above.
- [ ] 10 fashion fixture images (JPEG/PNG, <= 2 MB each) in `server/tests/fixtures/fashion/`:
  - `01_red_dress.jpg` through `10_corner_click.jpg` (as defined in `vision_pipeline_architecture.md` Section 8).
- [ ] Mock spec doc: `server/tests/fixtures/README.md` listing each fixture, its purpose, and the expected mock response.

**Edge cases**

- Fixture leakage between tests: each fixture is function-scoped or explicitly reset.
- Mocks accidentally hit network: mocks raise if real `httpx` is invoked.

**Acceptance**

- [ ] All fixtures importable from `server/tests/conftest.py`.
- [ ] Sample test demonstrates each fixture.
- [ ] No fixture exceeds 2 MB.

---

### F-13 Sample Data + Fashion Fixtures

| Field | Value |
| --- | --- |
| Days | D1-D2 |
| Depends on | Nothing |
| Branch | `chore/f13-sample-data` |
| Commit | `chore(fixtures): add sample fashion images and mock response shapes` |

**Why it matters:** The team (or a solo developer) must not be blocked by API access or model downloads during the first days. Stable mock outputs also make CI deterministic.

**Subtasks**

- [ ] Add 10 sample fashion images (<= 2 MB each) to `client/public/samples/` and `server/tests/fixtures/fashion/`.
- [ ] Document mock response shapes for vision, search, and FashionSigLIP providers in `server/tests/fixtures/README.md`.
- [ ] Cover cases: happy path, no-item (background click), low-confidence, empty search results.
- [ ] Add `data/taxonomy/fashion_taxonomy.json` with the seed vocabulary from `docs/fashion_taxonomy_spec.md` Section 3.

**Edge cases**

- Sample images larger than 2 MB: resize before committing.
- Fashion images with unclear garments: keep a deliberate mix of easy and hard.
- Sensitive imagery: exclude entirely; only royalty-free samples.

**Acceptance**

- [ ] Sample files exist at the listed paths.
- [ ] `python scripts/validate_taxonomy.py` exits 0.
- [ ] No file exceeds 2 MB.

---

## Phase 1 - Vision Pipeline (D7-D10)

These tasks build the garment identification system.

---

### S-01 Fashion Taxonomy Loader + Validator

| Field | Value |
| --- | --- |
| Days | D7 |
| Depends on | F-13 (taxonomy file exists), F-02 |
| Branch | `feat/s01-taxonomy` |
| Commit | `feat(taxonomy): add taxonomy loader, pydantic model, and validator script` |

**Why it matters:** Every downstream component (FashionSigLIP, VLM prompt, search query, Qdrant filter, cache key) must agree on label strings. The loader enforces this programmatically.

**Subtasks**

- [ ] `server/app/taxonomy/loader.py`:
  - `Taxonomy` Pydantic model with `ConfigDict(extra="forbid", frozen=True)`.
  - Fields: `category: list[str]`, `pattern: list[str]`, `fabric: list[str]`, `color: list[str]`, `style: list[str]`.
  - Validator: each axis >= 5 entries, no intra-axis duplicates, all lowercase, no leading/trailing whitespace, no empty strings.
  - `load_taxonomy(path: str) -> Taxonomy`: reads once, caches at module level.
  - `TAXONOMY_HASH`: first 16 hex chars of SHA-256 of the raw file bytes.
- [ ] `scripts/validate_taxonomy.py`: CLI that loads the taxonomy and exits non-zero on any violation.
- [ ] Unit test: loader rejects malformed taxonomy files (duplicates, uppercase, missing axis, fewer than 5 entries).

**Edge cases**

- Multi-word labels use spaces ("midi dress"), not underscores. FashionSigLIP was trained on natural English.
- Loader caches in process; reload requires restart.
- Two axes may share a label (axes are independent namespaces); validator must NOT reject this.

**Acceptance**

- [ ] `load_taxonomy()` returns the same object across two calls (module-level cache).
- [ ] `validate_taxonomy.py` exits 0 on the committed file and non-zero on a deliberately broken one.
- [ ] No code outside `app/taxonomy/` reads the JSON directly.

---

### S-02 FashionSigLIP Classifier Module

| Field | Value |
| --- | --- |
| Days | D7-D8 |
| Depends on | S-01, F-04 |
| Branch | `feat/s02-fashion-clip` |
| Commit | `feat(vision): add fashion-siglip classifier with garment cropper and per-axis zero-shot labels` |

**Why it matters:** General VLMs lack fashion-fine-grained accuracy (confuse chinos vs slacks, herringbone vs houndstooth). FashionSigLIP is SOTA on every fashion benchmark and recovers this accuracy. It also produces the garment embedding used later for product re-ranking.

**Subtasks**

- [ ] `server/app/providers/fashion_clip/cropper.py`:
  - `GarmentCropper.crop(image_bytes: bytes, click: ClickCoordinates) -> bytes`:
    - Square ROI centered on click. `side = int(FASHION_CLIP_CROP_RATIO * min(W, H))`. Minimum side = 128 px.
    - Clamp to image bounds (shift the crop box, never shrink it).
    - Convert non-RGB to RGB.
    - Output PNG bytes.
  - Important: takes the **original image** (no red ring). The ring would pollute the embedding.
- [ ] `server/app/providers/fashion_clip/classifier.py`:
  - `FashionSigLIPClassifier.__init__(taxonomy: Taxonomy, device: str)`:
    - Load model: `open_clip.create_model_and_transforms('hf-hub:Marqo/marqo-fashionSigLIP')`.
    - Pre-compute text embeddings for every label in the taxonomy per axis. Store as `dict[axis_name, (labels, embeddings_tensor)]`.
  - `classify(image_bytes: bytes, top_k: int = 5) -> FashionSigLIPResult`:
    - Encode image -> L2-normalize -> `garment_vector` (list[float], length 768).
    - Cosine similarity against pre-computed axis embeddings -> `top_k` per axis.
    - Protected by `asyncio.Lock` (torch CPU inference is not concurrent-safe).
  - `encode_image_bytes(image_bytes: bytes) -> list[float]`: public method for the re-ranker (encodes product thumbnails).
- [ ] Settings: `FASHION_CLIP_MODEL` (default `hf-hub:Marqo/marqo-fashionSigLIP`), `FASHION_CLIP_DEVICE` (default `cpu`), `FASHION_CLIP_TOP_K` (default 5), `FASHION_CLIP_CROP_RATIO` (default 0.35).
- [ ] Unit tests:
  - Crop math: corner clicks, center clicks, tall vs wide images, image smaller than 128 px.
  - Classifier returns vectors of length 768 and labels strictly from the taxonomy.
  - Same image -> same vector (deterministic in eval mode).
  - DI-overridable mock for tests that do not need the real model.

**Edge cases**

- Model load fails (no internet, bad cache): `FashionClipUnavailableError` -> 503.
- Image smaller than 128 px on short side: crop returns the original (transform resizes to 224x224 anyway).
- Top-K larger than axis size: silently capped at axis size.

**Acceptance**

- [ ] `classify(img).top_k['category']` contains only strings from `fashion_taxonomy.json["category"]`.
- [ ] First call takes < 3 s on M4 Pro CPU (model load). Subsequent calls < 250 ms.
- [ ] Vector L2 norm is `1.0 +/- 1e-3`.

---

### S-03 Qwen2.5-VL Vision Adapter (Ollama)

| Field | Value |
| --- | --- |
| Days | D8-D9 |
| Depends on | S-01, F-02 |
| Branch | `feat/s03-qwen-vl-adapter` |
| Commit | `feat(vision): add qwen2.5-vl adapter via ollama with taxonomy-constrained json prompt` |

**Why it matters:** This is the structured-output engine. It produces the `IdentifiedItem` JSON that drives every downstream step (search queries, SSE events, cache keys, UI display).

**Subtasks**

- [ ] Host-side setup doc `docs/ops/ollama-setup.md`:
  - `brew install ollama` (Mac) or per-distro instructions.
  - `ollama pull qwen2.5vl:7b` (~5 GB download).
  - `ollama serve` (binds to `127.0.0.1:11434`).
  - Verify: `curl http://localhost:11434/api/tags` lists `qwen2.5vl:7b`.
- [ ] `server/app/providers/vision/base.py`:
  - `VisionAnalyzer` ABC: `async identify(marked_image: bytes, top_k: dict[str, list[str]]) -> IdentifiedItem | None`.
- [ ] `server/app/providers/vision/mock.py`:
  - `MockVisionAnalyzer`: returns deterministic `IdentifiedItem` per fixture. Returns `None` for the background fixture (`08_background.jpg`).
- [ ] `server/app/providers/vision/qwen_vl.py`:
  - `QwenVLAnalyzer.__init__(base_url, model, timeout_s, taxonomy)`.
  - `async identify(marked_image, top_k)`:
    - Build system prompt (exact template defined in `vision_pipeline_architecture.md` Section 3.5).
    - Resize image so max side <= 1568 px (Qwen2.5-VL's preferred resolution).
    - Base64-encode image.
    - HTTP `POST {base_url}/v1/chat/completions` with `response_format={"type": "json_object"}`, `temperature=0.1`, `max_tokens=400`, `stream=false`.
    - Parse response: `json.loads(response.choices[0].message.content)`.
    - On `JSONDecodeError`: **one retry** with stricter user message ("Return ONLY valid JSON, no prose, no code fences.").
    - On second `JSONDecodeError`: return `None`.
    - Validate via `IdentifiedItem` Pydantic model.
    - Taxonomy enforcement: for each axis in `{category, color, pattern, fabric, style}`, if value not in `Taxonomy.<axis>`, silently set to `None` and log at debug level.
    - All-null guard: if all five constrained fields are null AND `brand_cues` is null, return `None`.
  - Provider selection via `VISION_PROVIDER` setting in DI factory: `mock` or `qwen_vl`.
- [ ] Settings: `VLLM_BASE_URL` (default `http://host.docker.internal:11434`), `VLM_MODEL` (default `qwen2.5vl:7b`), `VLM_TIMEOUT_S` (default 60).
- [ ] Unit tests with `httpx.MockTransport`:
  - Happy path returns valid `IdentifiedItem`.
  - Malformed JSON triggers one retry, then `None`.
  - Field not in taxonomy -> set to `None`, do not error.
  - Timeout -> `GenerationTimeoutError`.
  - Ollama not running -> `ProviderError("vision_unavailable")` -> 503.
  - Model not pulled -> Ollama returns 404 -> `ProviderError("model_not_loaded")` -> 503 with actionable message.

**Edge cases**

- Ollama not running: `ProviderError("vision_unavailable")` -> 503.
- Model not pulled: Ollama returns 404; map to `ProviderError("model_not_loaded")` -> 503 with message "run: ollama pull qwen2.5vl:7b".
- Image too large: resize to max 1568 px on long side before sending.
- Network blip Docker<->host Ollama: one transport-level retry with 1 s backoff (separate from JSON-level retry).

**Acceptance**

- [ ] Smoke test: 3 known-good fixture images -> 3 valid `IdentifiedItem` objects.
- [ ] Forced bad-JSON fixture -> exactly one retry observed; then `None` returned.
- [ ] No taxonomy violations in 10 consecutive runs over 10 fixtures.

---

### S-04 Vision Service Wiring

| Field | Value |
| --- | --- |
| Days | D9-D10 |
| Depends on | S-02, S-03, F-05, F-06, F-07 |
| Branch | `feat/s04-vision-service` |
| Commit | `feat(ecom): wire fashion-clip + qwen vl through ecommerce service with vision cache` |

**Why it matters:** This is the orchestrator that combines the compositor, cropper, classifier, and VLM into the single `identify_step` function. Without it, FashionSigLIP and Qwen are isolated boxes with no data path between them.

**Subtasks**

- [ ] `server/app/services/ecommerce.py`:
  - `EcommerceService.__init__(storage, compositor, cropper, classifier, vision_provider, cache, queue)`: all injected via FastAPI DI.
  - `async identify_step(image_id, click) -> tuple[IdentifiedItem | None, list[float]]`:
    1. Read image bytes from `BlobStore` (`ecommerce/uploads/{image_id}.{ext}`).
    2. Run `RedRingCompositor.draw(image, click)` -> marked_image (for VLM).
    3. Run `GarmentCropper.crop(image, click)` -> cropped_garment (for FashionSigLIP). **Uses the original image, not marked.** Reason: red ring pollutes the embedding.
    4. Run `FashionSigLIPClassifier.classify(cropped)` -> `(garment_vector, top_k)`.
    5. Compute vision cache key: `sha256(image_id + "_" + f"{x:.4f}" + "_" + f"{y:.4f}")[:16]`.
    6. Cache lookup (vision namespace): if hit AND taxonomy hash matches, return `(cached_item, garment_vector)`. Note: garment_vector is always recomputed (FashionSigLIP is fast, ~200 ms; storing vectors per cache entry is wasteful).
    7. On miss: submit `vision_provider.identify(marked_image, top_k)` through `GenerationQueue`.
    8. If VLM returns `None`: return `(None, garment_vector)`.
    9. Cache write: vision namespace, no TTL, include `taxonomy_hash`.
    10. Return `(item, garment_vector)`.
  - Add `IDENTIFIED_ITEM_SCHEMA_VERSION = 1` to cache entries for forward compatibility.
- [ ] Integration test using mock providers: image -> identify -> same image -> identify; second call invokes `QwenVLAnalyzer.identify` zero times (verified via mock counter); `FashionSigLIPClassifier.classify` runs both times.

**Edge cases**

- `image_id` not in storage: `StorageError("not_found")` -> 404 before any SSE response.
- Cropper fails (corrupt image bytes): `ValidationError("invalid_image")` -> 400.
- Classifier fails (model unloaded, OOM): `FashionClipUnavailableError` -> 503. Search step is skipped entirely.
- Vision provider returns `None`: return `(None, garment_vector)`; SSE layer emits `no_item` and stops.
- Cache metadata exists but taxonomy hash mismatches: treat as miss, regenerate, log warning.

**Acceptance**

- [ ] Integration test: cache hit on second call -> zero VLM invocations.
- [ ] Integration test: corrupt image -> 400 with `error: "invalid_image"`.
- [ ] Integration test: VLM returns None -> `(None, vector)` returned.

---

### S-05 Qdrant Vector DB Service

| Field | Value |
| --- | --- |
| Days | D10 |
| Depends on | F-01 (docker-compose already has qdrant), F-02 |
| Branch | `feat/s05-qdrant-service` |
| Commit | `feat(infra): add qdrant collection bootstrap and python client wrapper` |

**Why it matters:** Local catalog search and product-image-vector caching both need Qdrant. This task makes it operational and wraps the raw client.

**Subtasks**

- [ ] `server/app/storage/qdrant_client.py`:
  - `QdrantWrapper.__init__(url)`.
  - `bootstrap_collections()`: creates two collections on startup if missing:
    - `fashion_products`: vector size 768, distance Cosine, payload index on `category`, `color`, `brand`, `in_stock`.
    - `product_image_cache`: vector size 768, distance Cosine, payload `url`, `fetched_at`.
  - Methods: `upsert_products(items)`, `search_products(vector, filters, limit)`, `get_image_vector(url)`, `put_image_vector(url, vector)`.
- [ ] Settings: `QDRANT_URL` (default `http://qdrant:6333`), `QDRANT_COLLECTION_PRODUCTS` (default `fashion_products`), `QDRANT_COLLECTION_IMAGE_CACHE` (default `product_image_cache`).
- [ ] Health endpoint extension: include `qdrant.reachable` and `qdrant.collections` in `/health`.
- [ ] Unit tests use `QdrantClient(":memory:")`.

**Edge cases**

- Qdrant unreachable at startup: log warning, mark `LocalCatalogSearcher` as unavailable; rest of system continues.
- Collection exists with wrong vector size: log error, do NOT auto-recreate (data loss). Operator runs `scripts/reset_qdrant.py` manually.
- Bootstrap is idempotent (run twice -> no errors, no data loss).

**Acceptance**

- [ ] `docker compose up qdrant` succeeds; after server startup, `curl :6333/collections` lists both collections.
- [ ] Bootstrap called twice -> no errors.
- [ ] Unit tests pass with in-memory Qdrant.

---

## Phase 2 - Search Pipeline (D11-D16)

These tasks build the product search, fan-out, and re-ranking system.

---

### S-06 Shopify Catalog Ingestion Pipeline

| Field | Value |
| --- | --- |
| Days | D11-D12 |
| Depends on | S-05, S-02 (FashionSigLIP for embedding) |
| Branch | `feat/s06-shopify-ingest` |
| Commit | `feat(catalog): add shopify products.json crawler, normalizer, embedder, and qdrant upserter` |

**Why it matters:** Live eBay/Etsy alone give narrow brand coverage. Shopify `/products.json` is a public, ToS-clean endpoint that lets us seed the catalog with ~20 DTC fashion brands. Without it, the local catalog is empty and visual re-ranking has nothing to compare against locally.

**Subtasks**

- [ ] `data/catalog/sources.yaml`: curated list of ~20 Shopify-hosted fashion brand domains. See `product_search_architecture.md` Section 5.1 for seed list.
- [ ] `scripts/ingest_shopify_catalog.py`:
  - For each source: `GET https://{domain}/products.json?page={n}&limit=250`.
  - Sleep 1 s between pages. Respect `Retry-After` and 429s.
  - Stop when page returns 0 products or `max_pages` reached.
  - Normalize each product to `ProductMatch` schema (see `product_search_architecture.md` Section 5.3).
  - Skip products without image URL or price.
  - Download first image, embed with `FashionSigLIPClassifier.encode_image_bytes`.
  - Upsert into `fashion_products` collection. ID = `sha256("shopify:" + source_name + ":" + handle)[:16]` (deterministic, idempotent).
  - Write run log to `data/catalog/ingest.log.jsonl`.
- [ ] Concurrency: 8 parallel image downloads (`asyncio.Semaphore(8)`). Embeds serialized through the classifier's lock.

**Edge cases**

- Source returns HTML instead of JSON (cloud blocker): log and skip; do not crash.
- Source's `/products.json` returns handles but no images: skip those items.
- Image URL 404 at embed time: drop the product, log it.
- Re-running with no source changes: 0 net inserts, 0 errors.

**Acceptance**

- [ ] Running against 3 known Shopify stores yields >= 500 products in Qdrant.
- [ ] Re-running is idempotent.
- [ ] Ingest log is valid JSONL.

---

### S-07 eBay Browse Adapter

| Field | Value |
| --- | --- |
| Days | D11-D12 |
| Depends on | F-02, F-03 |
| Branch | `feat/s07-ebay-searcher` |
| Commit | `feat(search): add ebay browse api adapter with oauth and fashion category filter` |

**Why it matters:** Largest free fashion data source. 5,000 calls/day free. ToS-clean, durable through 2026+.

**Subtasks**

- [ ] `server/app/providers/search/base.py`:
  - `ProductSearcher` ABC: `async search(item: IdentifiedItem, garment_vector: list[float] | None) -> list[ProductMatch]`. Property: `name: str`.
- [ ] `server/app/providers/search/mock.py`:
  - `MockProductSearcher`: returns 4-8 stable products per item; one fixture returns `[]`.
- [ ] `server/app/providers/search/ebay.py`:
  - `EbayTokenManager`: OAuth client-credentials flow. `POST https://api.ebay.com/identity/v1/oauth2/token`. Cache token in memory; refresh 60 s before expiry.
  - `EbayBrowseSearcher.search(item, _vector)`:
    - Build query: `f"{item.color} {item.pattern} {item.category}".strip()` (skip nulls). If empty after stripping: return `[]`.
    - `GET https://api.ebay.com/buy/browse/v1/item_summary/search` with `category_ids=11450`, `filter=price:[10..500],deliveryCountry:US,conditionIds:{1000|1500|3000}`, `limit=50`.
    - Headers: `Authorization: Bearer <token>`, `X-EBAY-C-MARKETPLACE-ID: EBAY_US`.
    - Map each `itemSummary` to `ProductMatch`. Drop items without image or price.
- [ ] Settings: `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET`, `EBAY_MARKETPLACE_ID` (default `EBAY_US`), `EBAY_TIMEOUT_S` (default 10).
- [ ] Missing credentials at startup: log once, register adapter as unavailable; fan-out skips it.

**Edge cases**

- 429 from eBay: `ProviderError("rate_limited", retryable=True)`. No retry.
- 401: token refresh failed; `ProviderError("auth")`. No retry.
- 5xx: one retry with jittered 250-500 ms backoff.
- Timeout: one retry, then `SearchError("ebay_timeout")`.
- Empty results: return `[]`.

**Acceptance**

- [ ] Integration test with `httpx.MockTransport` for auth + search round-trip.
- [ ] Manual smoke against real API returns >= 10 results for "red dress".

---

### S-08 Etsy v3 Adapter

| Field | Value |
| --- | --- |
| Days | D13 |
| Depends on | F-02, F-03 |
| Branch | `feat/s08-etsy-searcher` |
| Commit | `feat(search): add etsy v3 listings adapter` |

**Why it matters:** Adds handmade/vintage/indie coverage. Strong for "boho", "vintage", and unique fashion items that eBay underweights.

**Subtasks**

- [ ] `server/app/providers/search/etsy.py`:
  - `EtsySearcher.search(item, _vector)`:
    - `GET https://openapi.etsy.com/v3/application/listings/active`.
    - Headers: `x-api-key: <ETSY_API_KEY>`.
    - Params: `keywords` from item attrs, `taxonomy_id` for clothing, `limit=50`, `sort_on=score`.
    - Map each listing to `ProductMatch`. Drop listings without images.
- [ ] Settings: `ETSY_API_KEY`, `ETSY_TIMEOUT_S` (default 10).
- [ ] Same error handling pattern as S-07: 403 -> `ProviderError("auth")`, 429 -> `ProviderError("rate_limited")`, 5xx -> one retry, timeout -> one retry then raise.

**Edge cases**

- Etsy per-second limit (10 QPS): one call per `search()` invocation is well under.
- Image-less listing: drop.
- Missing credentials: adapter unavailable; fan-out skips.

**Acceptance**

- [ ] Integration test with mock transport.
- [ ] Manual smoke against real API returns results.

---

### S-09 Local Catalog Searcher (Qdrant)

| Field | Value |
| --- | --- |
| Days | D13-D14 |
| Depends on | S-05, S-06 |
| Branch | `feat/s09-local-catalog-searcher` |
| Commit | `feat(search): add local catalog searcher backed by qdrant with attribute filters` |

**Why it matters:** Implements `ProductSearcher` over the ingested Shopify catalog. Lets the fan-out treat the local catalog identically to eBay/Etsy.

**Subtasks**

- [ ] `server/app/providers/search/local_catalog.py`:
  - `LocalCatalogSearcher.__init__(qdrant_wrapper, classifier)`.
  - `search(item, garment_vector)`:
    - Build Qdrant filter: MUST `category == item.category` (if non-null), MUST `in_stock == True`, SHOULD `color == item.color`.
    - If `garment_vector` is None: encode `f"{item.color} {item.pattern} {item.category}"` with FashionSigLIP text encoder as fallback.
    - `qdrant.search_products(vector, filters, limit=50, score_threshold=LOCAL_CATALOG_MIN_SCORE)`.
    - Convert Qdrant points to `ProductMatch`.
- [ ] Settings: `LOCAL_CATALOG_MIN_SCORE` (default 0.20).
- [ ] Update `ProductSearcher` ABC to accept `garment_vector: list[float] | None`. `MockProductSearcher` and live adapters accept-but-ignore it.

**Edge cases**

- Empty Qdrant collection: return `[]`. Not an error.
- `garment_vector` is None: fall back to text-encoded vector.
- Qdrant timeout: `SearchError("local_catalog_timeout", retryable=True)`. Fan-out catches and skips.
- Qdrant unreachable: `SearchError("local_catalog_unavailable")`. Fan-out skips.

**Acceptance**

- [ ] Integration test: seed 100 products, search with known vector -> known top-1 result.
- [ ] Filter test: mixed categories -> only requested category returned.
- [ ] Empty collection -> `[]`.

---

### S-10 Search Fan-Out + Visual Re-Ranker

| Field | Value |
| --- | --- |
| Days | D14-D15 |
| Depends on | S-07, S-08, S-09, S-02 |
| Branch | `feat/s10-fanout-reranker` |
| Commit | `feat(ecom): fan-out across searchers and rerank by fashion-clip visual similarity` |

**Why it matters:** Without fan-out, only one source is queried. Without re-ranking, eBay/Etsy text-matched results sit alongside catalog vector results with no common ranking signal.

**Subtasks**

- [ ] `server/app/services/ecommerce.py` (extend `EcommerceService`):
  - `async search_step(item, garment_vector) -> list[ProductMatch]`:
    1. `SearchFanOut.search(item, garment_vector)` -> merged, deduped list (cap at 60).
    2. `VisualReranker.rerank(candidates, garment_vector, RERANK_TOP_K)` -> sorted, scored top-K.
    3. Return the ranked list.
- [ ] `SearchFanOut`:
  - Collect registered searchers from `SEARCH_PROVIDERS` (comma-separated).
  - `asyncio.gather(*[s.search(item, garment_vector) for s in searchers], return_exceptions=True)`.
  - Log and skip exceptions; continue with the rest.
  - Concatenate results.
  - Dedupe by `(normalize_title(title), retailer)`. `normalize_title`: lowercase, strip, collapse whitespace.
  - Cap at 60 candidates.
- [ ] `server/app/services/reranker.py`:
  - `VisualReranker.__init__(classifier, qdrant_wrapper)`.
  - `async rerank(candidates, garment_vector, top_k)`:
    - For each candidate: look up image vector in `product_image_cache` (Qdrant). On miss: download image (httpx, timeout 5 s, max 2 MB), embed with `classifier.encode_image_bytes`, cache in Qdrant.
    - Concurrency: `asyncio.Semaphore(RERANK_CONCURRENT_DOWNLOADS)` (default 8).
    - Score = cosine(garment_vector, product_image_vector). Both are L2-normalized so dot product = cosine.
    - Drop candidates with score < `RERANK_MIN_SCORE` (default 0.15).
    - Sort by score desc. Return top-K.
- [ ] Settings: `SEARCH_PROVIDERS` (default `mock`), `RERANK_TOP_K` (default 20), `RERANK_MIN_SCORE` (default 0.15), `RERANK_CONCURRENT_DOWNLOADS` (default 8).

**Edge cases**

- All searchers fail: return `[]`. Fan-out succeeds with empty list; SSE layer emits `done` with count 0.
- Image download fails for a candidate: drop the candidate (do not emit a product card without visual score).
- Two candidates with identical title from different retailers: both kept.
- Cached image vector: second call for same product URL -> 0 downloads.

**Acceptance**

- [ ] Unit test: 3 providers, 1 throws -> final list = union of other two, deduped.
- [ ] Unit test: re-rank correctly orders 5 fixtures by known similarity.
- [ ] Integration test: cached image vector path verified (second call -> 0 downloads).

---

### S-11 Identify SSE Router

| Field | Value |
| --- | --- |
| Days | D15-D16 |
| Depends on | S-04, S-10, F-08 |
| Branch | `feat/s11-identify-sse` |
| Commit | `feat(ecom-api): wire identify sse to vision + search + reranker with progress events` |

**Why it matters:** SSE turns the ~10 second pipeline into perceived speed by streaming products as they arrive. The progress events let the UI show staged loading messages.

**Subtasks**

- [ ] `POST /api/identify` body: `{imageId: str, click: {x: float, y: float}}`.
- [ ] Response: `text/event-stream`. Event sequence:
  1. `event: progress` `data: {"stage": "classifying"}` (after FashionSigLIP starts).
  2. `event: progress` `data: {"stage": "identifying"}` (before VLM call on cache miss).
  3. `event: identified` `data: <IdentifiedItem json>` OR `event: no_item` `data: {}`.
  4. `event: progress` `data: {"stage": "searching"}` (before fan-out).
  5. `event: product` `data: <ProductMatch json>` for each top-K product (with `index` field 0..K-1).
  6. `event: done` `data: {"count": K}`.
  - On error: `event: error` `data: {"error": "<code>", "message": "...", "retryable": bool}` then close.
- [ ] Cancel underlying tasks on `request.is_disconnected()` (poll every 250 ms).
- [ ] Apply rate limit from F-08.
- [ ] `imageId` not in storage: 404 before any SSE response (not an SSE error event).
- [ ] Integration tests with `httpx.AsyncClient`:
  - Assert event order: progress -> progress -> identified -> progress -> product x K -> done.
  - Assert no_item path: progress -> progress -> no_item (no search events).
  - Disconnect test: spawn request, abort after identified -> no product events, searchers cancelled.

**Edge cases**

- Client disconnects mid-stream: cancel all in-flight tasks within 1 s via `asyncio.CancelledError`.
- Event payload with special characters: JSON-encoded, never raw.
- Vision returns `no_item`: stream emits `no_item` then closes (no search step).
- Service raises mid-stream: emit `error` event, close.

**Acceptance**

- [ ] SSE happy-path test passes with correct event order.
- [ ] Disconnect test asserts task cancellation via mock probe.
- [ ] Error event shape matches the standard error schema.

---

### S-12 Search Cache Wiring

| Field | Value |
| --- | --- |
| Days | D16 |
| Depends on | F-05, S-10 |
| Branch | `feat/s12-search-cache` |
| Commit | `feat(cache): wire search results cache with 24h ttl and canonical attribute keys` |

**Why it matters:** Without caching, every click triggers full fan-out + re-rank even for identical items. Search results are the most expensive step after the VLM.

**Subtasks**

- [ ] Wire `CacheManager` search namespace into `EcommerceService.search_step`:
  - Before fan-out: check cache with key `sha256(canonical_attrs_json(item))[:16]`.
  - If hit and not expired (24h TTL) and taxonomy hash matches: return cached `list[ProductMatch]` directly.
  - After fan-out + re-rank: write results to cache with TTL 24h and taxonomy hash.
- [ ] `canonical_attrs_json`: lowercase all values, strip brand_cues and confidence, sort keys, JSON with no whitespace.
- [ ] Integration test: same item twice -> second call invokes zero searchers.
- [ ] Integration test: expire cache (advance time) -> second call re-runs fan-out.

**Edge cases**

- Taxonomy hash mismatch on read: treat as miss, delete sidecar.
- Corrupt sidecar: log, treat as miss.
- Two logically identical items differing only in brand_cues/confidence: must hit same cache entry.

**Acceptance**

- [ ] Cache hit test: zero searcher calls on second request.
- [ ] TTL test: expired entry triggers re-search.
- [ ] Canonical-attrs test: items differing only in brand_cues produce same key.

---

## Phase 3 - UI + Hardening + Release (D17-D20)

---

### S-13 Ecommerce UI Components

| Field | Value |
| --- | --- |
| Days | D17-D18 |
| Depends on | F-10, F-11, S-11 |
| Branch | `feat/s13-ecom-ui` |
| Commit | `feat(ecom-ui): add uploader, gallery, canvas, product panel with progressive stages and confidence badge` |

**Why it matters:** This is the customer-facing surface. The progress events and staged rendering convert a ~10 second pipeline into perceived interactivity.

**Subtasks**

- [ ] `client/src/components/ecommerce/ImageUploader.tsx`: drag-and-drop + file picker; preview before submit; inline error for unsupported types.
- [ ] `client/src/components/ecommerce/SampleGallery.tsx`: renders `client/public/samples/` images as clickable cards.
- [ ] `client/src/components/ecommerce/EcomCanvas.tsx`: displays the uploaded image. Click handler emits normalized `[0..1]` coords. Shows client-side `RedRingOverlay` immediately on click. Gated on `!loading`.
- [ ] `client/src/components/ecommerce/ProductPanel.tsx`: states driven by reducer:
  - `idle`, `classifying` ("Looking at the garment..."), `identifying` ("Identifying the item..."), `identified` (renders `IdentifiedItemCard`), `searching` ("Finding matches..."), `streaming` (product cards animate in), `done`, `no_item`, `error`.
- [ ] `client/src/components/ecommerce/IdentifiedItemCard.tsx`: shows category, color, pattern, fabric, style, brand_cues. Confidence badge: green >= 0.75, amber 0.4-0.75, red < 0.4.
- [ ] `client/src/components/ecommerce/ProductCard.tsx`: thumbnail, title (line-clamp 2), price, retailer chip, "View" link opens product_url in new tab with `rel="noopener noreferrer"`.
- [ ] `client/src/components/ecommerce/Breadcrumb.tsx`: upload -> click marker -> identified item.
- [ ] Keyboard: Esc closes panel; arrow keys move focus among product cards.
- [ ] Mobile: panel becomes bottom sheet at viewport width < 768 px.

**Edge cases**

- `done` with count 0: show "No matches found" UI, not empty grid.
- New click while previous SSE still open: abort previous via `AbortController`, reset panel, start new.
- Cache hit means events arrive within ~100 ms: debounce skeleton render with 80 ms grace to avoid flash.

**Acceptance**

- [ ] Manual flow: upload -> click -> progress messages in order -> identified card -> products stream -> done.
- [ ] No-item path renders empty state with retry call-to-action.
- [ ] Esc closes panel and restores focus to canvas.

---

### S-14 Frontend SSE Client

| Field | Value |
| --- | --- |
| Days | D17 |
| Depends on | F-10 |
| Branch | `feat/s14-sse-client` |
| Commit | `feat(frontend): add sse client with progress, identified, product, done, noitem, error handlers` |

**Why it matters:** SSE parsing must be centralized so cancellation, event typing, and error handling are consistent. Scattered `fetch` calls with ad-hoc SSE parsing across components will cause subtle bugs.

**Subtasks**

- [ ] `client/src/services/sseClient.ts`:
  - `openIdentifyStream(req, handlers)` using `fetch` + `ReadableStream` (not `EventSource`, to allow POST body).
  - Parse `event:` and `data:` lines into typed callbacks: `onProgress`, `onIdentified`, `onProduct`, `onDone`, `onNoItem`, `onError`.
  - All callbacks optional; missing ones are no-ops with `console.debug`.
  - Cancel via `AbortController` returned by the function.
- [ ] Reducer extension in `explorationReducer.ts`: handle all ShopTheLook events (`ecomProgress`, `ecomIdentified`, `ecomProduct`, `ecomDone`, `ecomNoItem`, `ecomError`).
- [ ] Unit tests with a mocked stream: feed a fixture event sequence, assert final reducer state.

**Edge cases**

- Stream closed by server before `done`: emit `onError`.
- User triggers new identify before previous finishes: previous is aborted via AbortController.
- Network drop mid-stream: emit `onError` after timeout; no auto-reconnect for MVP.

**Acceptance**

- [ ] Reducer test with simulated event sequence passes.
- [ ] Manual abort test does not leak fetch handles.

---

### S-15 Backend + Frontend Tests and QA

| Field | Value |
| --- | --- |
| Days | D18-D19 |
| Depends on | S-11, S-13, S-14 |
| Branch | `test/s15-ecom-qa` |
| Commit | `test(ecommerce): add integration tests, smoke script, and manual qa for shopthelook` |

**Why it matters:** End-to-end coverage must include failure modes, not just the happy path. Without a QA pass, demo-day failures are unpredictable.

**Subtasks**

- [ ] Backend integration tests for `/api/identify` over fully mocked stack:
  - Happy path with all event types in correct order.
  - `no_item` path.
  - Partial searcher failure (one raises, two succeed).
  - All-fail (empty products + done).
  - Disconnect.
  - Cache hit (zero VLM calls on second request).
- [ ] Backend integration tests for `/api/upload`:
  - Accept/reject/oversize/corrupt/duplicate.
- [ ] `scripts/smoke_identify.py`:
  - Posts `/api/upload` with each of 10 fashion fixtures.
  - For each: clicks the center of the dominant garment.
  - Records: identified attributes, top-5 product titles + retailers + similarity scores, time-to-first-product, total time.
  - Output: `docs/qa/phase2_oss.md`.
- [ ] Manual checklist (filled in `docs/qa/phase2_oss.md`):
  - Upload accepted.
  - Click triggers progress events in order.
  - Identified card matches human-eye assessment.
  - At least 3 product cards stream in.
  - At least one product image looks visually similar.
  - Esc closes panel.
  - Mobile layout renders without horizontal scroll.

**Acceptance**

- [ ] All integration tests green in CI with mocks.
- [ ] Real-stack smoke covers 10 fixtures with documented results.
- [ ] Manual checklist filled in docs/qa/phase2_oss.md.

---

### S-16 Provider Hardening

| Field | Value |
| --- | --- |
| Days | D19 |
| Depends on | S-15 |
| Branch | `feat/s16-provider-hardening` |
| Commit | `feat(providers): retry, timeout, and bad-payload handling for vlm, ebay, etsy, qdrant` |

**Why it matters:** External APIs and local models misbehave. A single retry plus consistent error mapping prevents demo-day failure.

**Subtasks**

- [ ] One retry on 5xx / network errors for eBay, Etsy, Qdrant; jittered 250-500 ms backoff.
- [ ] No retry on 4xx (auth, validation).
- [ ] VLM: one JSON-level retry inside the adapter (already in S-03). No additional transport-level retry beyond the 1 s retry from S-03.
- [ ] FashionSigLIP failures: propagate as 503; no retry.
- [ ] Verify all errors wrapped in `ProviderError` subclass.

**Acceptance**

- [ ] Retry test for each adapter.
- [ ] No-retry-on-4xx test for each.

---

### S-17 Observability + Performance Baseline

| Field | Value |
| --- | --- |
| Days | D19-D20 |
| Depends on | S-15 |
| Branch | `feat/s17-observability` |
| Commit | `feat(obs): add ecom-specific metrics, latency breakdown, and baseline doc` |

**Why it matters:** Without numbers we cannot tell whether the MVP meets perceived-speed goals or where to optimize next.

**Subtasks**

- [ ] Log fields per identify request: `request_id`, `image_id`, `vision_cache_hit`, `vlm_latency_ms`, `fashion_clip_latency_ms`, `searcher_latencies` (per provider), `rerank_latency_ms`, `total_latency_ms`, `product_count`, `error_type`.
- [ ] `scripts/measure_identify.py`: runs 10 identify flows, prints P50/P95 for each stage and total.
- [ ] `docs/perf/baseline_oss.md`: measured numbers on M4 Pro 24 GB (not expectations).
- [ ] Audit logs: assert no API keys, no raw image bytes, no full prompts.

**Acceptance**

- [ ] Baseline file committed with measured numbers.
- [ ] Secrets scan on log file passes.

---

### S-18 Documentation + README

| Field | Value |
| --- | --- |
| Days | D20 |
| Depends on | S-15, S-16, S-17 |
| Branch | `docs/s18-readme` |
| Commit | `docs(readme): add complete local setup, env reference, run, and troubleshooting guide` |

**Why it matters:** A new engineer or agent must be able to clone and run the app from the README only.

**Subtasks**

- [ ] Top-level `README.md` with sections: prerequisites (Ollama, Docker, Node 20, Python 3.12), setup, env vars, run with Docker, run without Docker, common errors, scripts.
- [ ] `docs/ops/ollama-setup.md`: host-side Ollama install + model pull.
- [ ] `docs/ops/qdrant-bootstrap.md`: how to reset/inspect Qdrant.
- [ ] `docs/ops/catalog-refresh.md`: how to re-run Shopify ingestion.
- [ ] Update `.env.example` to match Section 14.

**Acceptance**

- [ ] Following the README on a clean clone produces a working ShopTheLook flow within 30 minutes (excluding model download time).

---

### S-19 Release Readiness Sign-Off

| Field | Value |
| --- | --- |
| Days | D20 |
| Depends on | S-15, S-16, S-17, S-18 |
| Branch | `test/s19-release-readiness` |
| Commit | `test(release): final qa checklist and sign-off note for local mvp` |

**Why it matters:** This is the contract that the MVP is done.

**Subtasks**

- [ ] Run the full QA checklist (S-15 results + observability + performance baseline + real-provider smoke).
- [ ] Verify Definition of Done (Section 16) for every merged task.
- [ ] Verify on a clean clone that `docker compose up` + `ollama serve` + `ollama pull qwen2.5vl:7b` reaches the ShopTheLook flow.
- [ ] Verify Explainer variant selector shows "Coming Soon" and does not crash.
- [ ] Capture sign-off note in `docs/release/v1.0.md`.

**Edge cases**

- Hidden assumption (requires a non-default env var): blocker; fix and re-run.
- Ollama model download slow: document the expected download time in README.

**Acceptance**

- [ ] All tasks F-01 to S-19 merged and green.
- [ ] Release note merged.
- [ ] A fresh `git clone` produces a working demo.

---

## 6. Day-Level Schedule

Single developer. Tasks are sequenced to respect dependencies. Parallel work is avoided since there is one builder.

| Day | Tasks | Exit |
| --- | --- | --- |
| D1 | F-01 scaffold, F-13 sample data, F-02 config start | Directory structure exists, Docker Compose runs |
| D2 | F-02 config finish, F-03 models | Settings, exceptions, models locked |
| D3 | F-04 storage, F-12 test fixtures start, F-05 cache start | BlobStore working with tests |
| D4 | F-05 cache finish, F-06 queue, F-07 compositor start, F-10 frontend start | Cache + queue tested |
| D5 | F-07 compositor finish, F-08 health/middleware, F-11 shared UI start | /health returns 200; compositor tested |
| D6 | F-09 upload API, F-10 frontend finish, F-11 shared UI finish, F-12 fixtures finish | **Phase 0 complete.** Upload works. Frontend shows variant selector. |
| D7 | S-01 taxonomy loader, S-02 FashionSigLIP start | Taxonomy validated and loaded |
| D8 | S-02 FashionSigLIP finish, S-03 Qwen VL start | Classifier returns embeddings and top-K |
| D9 | S-03 Qwen VL finish, S-04 vision service start | VLM returns IdentifiedItem via Ollama |
| D10 | S-04 vision service finish, S-05 Qdrant | **Phase 1 complete.** /api/identify returns identified item. Vision cache works. Qdrant boots. |
| D11 | S-06 Shopify ingest start, S-07 eBay adapter start | Catalog ingestion running |
| D12 | S-06 finish, S-07 eBay finish | >= 500 products in Qdrant; eBay returns results |
| D13 | S-08 Etsy adapter, S-09 local catalog searcher start | Etsy returns results |
| D14 | S-09 finish, S-10 fan-out + reranker start | Local catalog search works |
| D15 | S-10 finish, S-11 SSE router start | Fan-out + reranker tested |
| D16 | S-11 finish, S-12 search cache | **Phase 2 complete.** Full SSE stream works end-to-end. |
| D17 | S-13 ecom UI start, S-14 SSE client | Product panel renders; SSE client typed |
| D18 | S-13 ecom UI finish, S-15 QA start | Manual flow works in browser |
| D19 | S-15 QA finish, S-16 hardening, S-17 observability start | Integration tests green; providers hardened |
| D20 | S-17 finish, S-18 docs, S-19 release sign-off | **Release-ready.** |

---

## 7. Dependency Graph

```mermaid
graph TD
    F01[F-01 Scaffold] --> F02[F-02 Config]
    F01 --> F10[F-10 Frontend Shell]
    F01 --> F13[F-13 Sample Data]
    F02 --> F03[F-03 Models]
    F02 --> F04[F-04 Storage]
    F02 --> F06[F-06 Queue]
    F02 --> F08[F-08 Health/Middleware]
    F03 --> F12[F-12 Test Fixtures]
    F04 --> F05[F-05 Cache]
    F04 --> F07[F-07 Compositor]
    F04 --> F09[F-09 Upload API]
    F08 --> F09
    F10 --> F11[F-11 Shared UI]
    F13 --> S01[S-01 Taxonomy]
    S01 --> S02[S-02 FashionSigLIP]
    S01 --> S03[S-03 Qwen VL]
    S02 --> S04[S-04 Vision Service]
    S03 --> S04
    F04 --> S04
    F05 --> S04
    F06 --> S04
    F07 --> S04
    F01 --> S05[S-05 Qdrant]
    S05 --> S06[S-06 Shopify Ingest]
    S02 --> S06
    S05 --> S09[S-09 Local Catalog]
    S06 --> S09
    F02 --> S07[S-07 eBay]
    F02 --> S08[S-08 Etsy]
    S04 --> S10[S-10 Fan-Out + Reranker]
    S07 --> S10
    S08 --> S10
    S09 --> S10
    S02 --> S10
    S10 --> S11[S-11 Identify SSE]
    F08 --> S11
    S11 --> S12[S-12 Search Cache]
    F05 --> S12
    S11 --> S13[S-13 Ecom UI]
    F10 --> S13
    F11 --> S13
    S11 --> S14[S-14 SSE Client]
    F10 --> S14
    S13 --> S15[S-15 QA]
    S14 --> S15
    S15 --> S16[S-16 Hardening]
    S15 --> S17[S-17 Observability]
    S16 --> S18[S-18 Docs]
    S17 --> S18
    S18 --> S19[S-19 Release]
```

---

## 8. Provider-Agnostic Design

| Interface | Module | Implementations |
| --- | --- | --- |
| `BlobStore` | `storage/base.py` | `LocalStorageClient` (future: S3/GCS) |
| `VisionAnalyzer` | `providers/vision/base.py` | `MockVisionAnalyzer`, `QwenVLAnalyzer` (future: InternVL, Gemma) |
| `FashionClassifier` | `providers/fashion_clip/classifier.py` | `FashionSigLIPClassifier` (DI-overrideable in tests) |
| `ProductSearcher` | `providers/search/base.py` | `MockProductSearcher`, `GoogleShoppingSearcher`, `EbayBrowseSearcher`, `EtsySearcher`, `LocalCatalogSearcher` |
| `Reranker` | `services/reranker.py` | `VisualReranker` (DI-overrideable in tests) |

**Rules (non-negotiable):**

- Services depend only on interfaces, never on SDK classes.
- Provider SDK / httpx calls live only inside adapter files.
- Adapters convert all external errors into `ProviderError` subclasses.
- Adapters never return raw provider response objects to routers.
- Provider selection happens in one DI factory, driven by env settings.
- Adding a new VLM = adding one file in `providers/vision/` and one line in the DI factory. No other code changes.

---

## 9. Error Schema

Every endpoint, every error:

```json
{
  "error": "<code>",
  "message": "<human readable>",
  "retryable": true,
  "requestId": "<uuid>"
}
```

### Status Code Mapping

| Condition | Status | Code |
| --- | --- | --- |
| Validation failure | 400 | `validation_error` |
| Image not found | 404 | `image_not_found` |
| Upload too large | 413 | `upload_too_large` |
| Rate limit exceeded | 429 | `rate_limited` |
| Unexpected bug | 500 | `internal_error` |
| Provider unavailable | 502 | `provider_unavailable` |
| VLM / FashionSigLIP not configured | 503 | `vision_unavailable` / `fashion_clip_unavailable` / `model_not_loaded` |
| Provider / generation timeout | 504 | `generation_timeout` |

### SSE-only events (not HTTP errors)

| Event | Meaning |
| --- | --- |
| `no_item` | VLM returned None after retry. Not an error status. |
| `error` | Mid-stream failure. Contains error body, then stream closes. |

---

## 10. Cache Keys

| Cache | Key formula | TTL | Purpose |
| --- | --- | --- | --- |
| `vision` | `sha256(image_id + "_" + f"{x:.4f}" + "_" + f"{y:.4f}")[:16]` | None | Same image + same rounded click = same identified item |
| `search` | `sha256(canonical_attrs_json(item))[:16]` | 24h | Identical attribute sets reuse search results |
| `product_image_cache` (Qdrant) | `sha256(image_url)[:16]` | None | Avoid re-embedding the same product thumbnail |
| `pages` | `sha256(normalize(query))[:16]` | None | Reserved for Explainer (future, unused now) |

---

## 11. Logging Rules

Every request log must include:

- `request_id`
- `endpoint`
- `cache_hit` (bool)
- `provider` (if applicable)
- `provider_latency_ms` (if applicable)
- `total_latency_ms`
- `error_type` (when applicable)

Logs must **never** contain: API keys, raw uploaded image bytes, full VLM prompts, or `.env` contents.

---

## 12. Git Branching and Merge Strategy

Trunk-based with short-lived feature branches off `main`.

### Branch Naming

```
feat/<task-id>-<short-name>
fix/<task-id>-<short-name>
test/<task-id>-<short-name>
docs/<task-id>-<short-name>
chore/<task-id>-<short-name>
```

### Commit Convention

Conventional Commits: `type(scope): short description`.

Types: `feat`, `fix`, `test`, `docs`, `chore`, `refactor`.

### Rules

- Squash merge into `main`.
- One squash commit per PR.
- Implementation and its tests in the same PR when <= 400 lines.
- Never combine unrelated modules in one PR.

---

## 13. Statelessness and Idempotency

- Backend keeps no per-user session state in process memory.
- Frontend stores state in local React state only.
- Durable content is files on disk under `data/generated/`.
- The in-memory cache is an optimization layer and is fully rebuildable from disk.
- Same `(image_id, rounded_click)` = same vision cache key.
- Same canonical item attributes = same search cache key (within 24h TTL).
- Same image bytes uploaded = same `imageId`.

---

## 14. Environment Variables

```bash
# -- Vision --
VISION_PROVIDER=mock                                 # mock | qwen_vl
VLLM_BASE_URL=http://host.docker.internal:11434      # Ollama host endpoint
VLM_MODEL=qwen2.5vl:7b
VLM_TIMEOUT_S=60

# -- FashionSigLIP --
FASHION_CLIP_MODEL=hf-hub:Marqo/marqo-fashionSigLIP
FASHION_CLIP_DEVICE=cpu                              # cpu | mps | cuda
FASHION_CLIP_TOP_K=5
FASHION_CLIP_CROP_RATIO=0.35

# -- Taxonomy --
FASHION_TAXONOMY_PATH=./data/taxonomy/fashion_taxonomy.json

# -- Qdrant --
QDRANT_URL=http://qdrant:6333
QDRANT_COLLECTION_PRODUCTS=fashion_products
QDRANT_COLLECTION_IMAGE_CACHE=product_image_cache

# -- Search Providers --
SEARCH_PROVIDERS=mock                                # comma list: mock | ebay | etsy | google_shopping | local_catalog
EBAY_CLIENT_ID=
EBAY_CLIENT_SECRET=
EBAY_MARKETPLACE_ID=EBAY_US
EBAY_TIMEOUT_S=10
ETSY_API_KEY=
ETSY_TIMEOUT_S=10
SERPAPI_API_KEY=                                     # serpapi.com — free tier: 250 searches/month
SERPAPI_TIMEOUT_S=10
LOCAL_CATALOG_MIN_SCORE=0.20

# -- Re-ranker --
RERANK_TOP_K=20
RERANK_MIN_SCORE=0.15
RERANK_CONCURRENT_DOWNLOADS=8

# -- Storage / Cache --
STORAGE_DIR=./data/generated
CACHE_MAX_ENTRIES=500

# -- Server --
RATE_LIMIT_PER_MINUTE=10
APP_VERSION=1.0.0
CORS_ORIGINS=http://localhost:5173

# -- Image Generation (reserved for Explainer, future) --
# IMAGE_GEN_PROVIDER=mock
# IMAGE_GEN_TIMEOUT_S=30
```

---

## 15. Out-of-MVP Roadmap (v1.1 / v1.2)

| Item | Why deferred | Hook for future work |
| --- | --- | --- |
| Explainer variant | Built later as separate plan | Variant selector, router placeholder, reducer arms, cache namespace, queue all ready |
| Awin/CJ/ShareASale affiliate feeds | 1-14 day approval delay | Same Qdrant upsert path as Shopify ingest |
| Constrained JSON decoding (Outlines) | Ollama lacks guided_json; JSON-level retry is sufficient | Switch to vLLM on Linux GPU host -> enable guided_json |
| Qwen2.5-VL LoRA fine-tuned on DeepFashion2 | Out of MVP budget | Load via Ollama custom Modelfile; no code change |
| Multi-item detection (/api/look) | Out of MVP | Reuse FashionSigLIP + Qwen2.5-VL box grounding |
| User accounts / favorites | Out of MVP | Add DB layer only when funded |

---

## 16. Definition of Done

The ShopTheLook MVP is shipped only when all of the following are true:

- [ ] F-01 through S-19 merged and green.
- [ ] `docker compose up` on a clean clone plus `ollama serve` + `ollama pull qwen2.5vl:7b` on the host yield a working ShopTheLook flow.
- [ ] Variant selector shows "ShopTheLook" (active) and "Explainer" (disabled, "Coming Soon").
- [ ] `data/taxonomy/fashion_taxonomy.json` is the only place fashion vocabulary lives.
- [ ] `scripts/ingest_shopify_catalog.py` populates Qdrant with at least 500 products from at least 3 sources.
- [ ] `scripts/smoke_identify.py` succeeds against the live stack with no errors.
- [ ] `docs/qa/phase2_oss.md` records human-eye assessments for at least 10 fixtures.
- [ ] `docs/perf/baseline_oss.md` records measured latencies (not expected ones).
- [ ] All edge cases in each task are either handled or explicitly documented as deferred.
- [ ] No secrets, no `.env`, no `data/generated/`, no `data/qdrant/` committed.
- [ ] A fresh `git clone` by a new person produces a working demo following only the README.

---

## 17. Explainer-Ready Hooks (Phase 2 - Documentation Only)

These are the seams the future Explainer plan will plug into. They exist today and must not be removed or renamed:

| Hook | Location | What Explainer will add |
| --- | --- | --- |
| Router placeholder | `server/app/routers/explainer.py` | `POST /api/page` endpoint |
| Variant selector | `client/src/` App shell | Wire the "Explainer" button to a real route |
| Reducer arms | `explorationReducer.ts` | Implement `explainerStart`, `explainerSuccess`, etc. |
| Cache namespace | `CacheManager` supports arbitrary namespace strings | Add `pages` namespace |
| Generation queue | `GenerationQueue` | Submit DALL-E / image-gen calls |
| Env var slots | `.env.example` | Uncomment `IMAGE_GEN_PROVIDER`, `IMAGE_GEN_TIMEOUT_S` |
| Exception hierarchy | `ImageGenError` already defined | Used by image-gen provider adapters |
| Storage paths | `data/generated/pages/` | Created lazily on first write |
| Red-ring compositor | `RedRingCompositor` | Shared identically for drill-down marking |
| Shared UI | SkeletonLoader, RippleEffect, RedRingOverlay, ErrorState | Reused for drill interaction |

---

## 18. Reading Order for a New Engineer / Agent

1. **This file**, Sections 1-3 (goal, stack, click flow).
2. `docs/fashion_taxonomy_spec.md` (vocabulary).
3. `docs/vision_pipeline_architecture.md` (vision details).
4. `docs/product_search_architecture.md` (search details).
5. **This file**, Section 5 (task list) - pick up the first unstarted task.

Every task in Section 5 is self-contained: branch, commit, subtasks, edge cases, acceptance. Execute them in dependency order (Section 7). No other document needs to be consulted for code-level decisions.
