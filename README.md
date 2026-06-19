# ShopTheLook

Upload a fashion photo, click a garment, and find similar products for sale.

Runs entirely locally using open-source models and free APIs.

## Prerequisites

- **Docker** and **Docker Compose**
- **Ollama** (host-side, for Apple Silicon GPU): `brew install ollama`
- **Python 3.12+** (for the server and scripts)
- **Node 20+** (for the frontend)

## Quick Start

### 1. Clone and configure

```bash
git clone <repo-url>
cd drill-down
cp .env.example .env
# Edit .env with your API keys (optional for mock mode)
```

### 2. Pull the vision model

```bash
ollama pull qwen2.5vl:7b
ollama serve
```

See [docs/ops/ollama-setup.md](docs/ops/ollama-setup.md) for details.

### 3. Start services with Docker

```bash
docker compose up
```

This starts:
- **Server** on port 8000
- **Client** on port 5173
- **Qdrant** on port 6333

Ollama runs on the host (not in Docker) and the server connects via `host.docker.internal:11434`.

### 4. Run without Docker

```bash
# Terminal 1: Server
cd server
pip install -e .
uvicorn app.main:app --reload --port 8000

# Terminal 2: Client
cd client
npm install
npm run dev

# Terminal 3: Qdrant
docker compose up qdrant
```

### 5. Seed the product catalog (optional)

```bash
python scripts/ingest_shopify_catalog.py
```

See [docs/ops/catalog-refresh.md](docs/ops/catalog-refresh.md).

## Environment Variables

See [.env.example](.env.example) for the full list. Key variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `VISION_PROVIDER` | `mock` | `mock` or `qwen_vl` |
| `SEARCH_PROVIDERS` | `mock` | Comma-separated: `mock`, `ebay`, `etsy`, `local_catalog` |
| `VLLM_BASE_URL` | `http://host.docker.internal:11434` | Ollama endpoint |
| `EBAY_CLIENT_ID` | (empty) | eBay developer credentials |
| `EBAY_CLIENT_SECRET` | (empty) | eBay developer credentials |
| `ETSY_API_KEY` | (empty) | Etsy developer API key |
| `QDRANT_URL` | `http://qdrant:6333` | Qdrant endpoint |

## Scripts

| Script | Purpose |
|--------|---------|
| `scripts/validate_taxonomy.py` | Validate fashion taxonomy JSON |
| `scripts/ingest_shopify_catalog.py` | Ingest Shopify catalog into Qdrant |
| `scripts/smoke_identify.py` | Smoke test the identify endpoint |
| `scripts/measure_identify.py` | Measure identify latency (P50/P95) |

## Running Tests

```bash
# Backend
cd server
pytest tests/

# Frontend
cd client
npm test
```

## Architecture

See the architecture documents:
- [Implementation Plan](docs/implementation_plan_shopthelook.md)
- [Vision Pipeline](docs/vision_pipeline_architecture.md)
- [Product Search](docs/product_search_architecture.md)
- [Fashion Taxonomy](docs/fashion_taxonomy_spec.md)

## Common Errors

| Error | Fix |
|-------|-----|
| `vision_unavailable` (503) | Start Ollama: `ollama serve` |
| `model_not_loaded` (503) | Pull model: `ollama pull qwen2.5vl:7b` |
| `fashion_clip_unavailable` (503) | Install: `pip install open_clip_torch` |
| Qdrant unreachable | Start Qdrant: `docker compose up qdrant` |
| eBay/Etsy 403/401 | Check API credentials in `.env` |
