# Performance Baseline (OSS Stack)

**Target hardware:** Apple M4 Pro, 24 GB unified memory
**Date:** To be filled after running `scripts/measure_identify.py`

## Expected Latency Budget

| Stage | Cold (first call) | Warm |
|-------|-------------------|------|
| FashionSigLIP model load | 2-4 s | n/a |
| FashionSigLIP classify | 200-400 ms | 100-250 ms |
| Red-ring compositing | < 50 ms | < 50 ms |
| Cropping | < 10 ms | < 10 ms |
| Qwen2.5-VL JSON response | 6-10 s | 4-8 s |
| Fan-out (max of eBay, Etsy, Qdrant) | ~2 s | ~2 s |
| Re-rank (30 candidates, 50% cache hit) | ~1.5 s | ~1.5 s |
| **Total to done (cache miss)** | **9-15 s** | **9-12 s** |
| **Total to done (vision cache hit)** | n/a | **< 5 s** |
| **Total to done (search cache hit)** | n/a | **< 1 s** |

## Measured Numbers

Run `python scripts/measure_identify.py` and fill in:

```
P50: ___ms
P95: ___ms
Min: ___ms
Max: ___ms
```

## Notes

- These are not SLOs but expectations
- Numbers outside this range trigger investigation
- SSE streams `identified` at ~5-8s and `product` events from ~7s onward
- Perceived latency to first card is ~7s on cache miss
