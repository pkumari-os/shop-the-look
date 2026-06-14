# Test Fixtures

## Fashion Images

10 fashion images for vision pipeline and compositor testing.
All are JPEG, < 2 MB each. Generated programmatically with Pillow (solid-colour placeholders).

| File | Garment | Click target | Expected category | Notes |
|------|---------|--------------|-------------------|-------|
| `01_red_dress.jpg` | Red floral midi dress | center body | `midi dress` | Happy path |
| `02_denim_jacket.jpg` | Distressed denim jacket | center torso | `denim jacket` | Tests fabric=denim |
| `03_white_sneakers.jpg` | White sneakers | feet | `sneakers` | Small region; crop math |
| `04_chinos.jpg` | Beige chinos | thigh | `chinos` | Tests color=beige |
| `05_houndstooth_blazer.jpg` | Houndstooth blazer | chest | `blazer` | Pattern=houndstooth |
| `06_paisley_scarf.jpg` | Paisley scarf | neck | `scarf` | Pattern=paisley |
| `07_leather_boots.jpg` | Black leather boots | ankle | `ankle boots` | Fabric=leather |
| `08_background.jpg` | Empty room corner | wall area | `null` (no_item) | Negative case |
| `09_logo_tee.jpg` | Brand logo t-shirt | chest | `t-shirt`; brand_cues set | OCR path |
| `10_corner_click.jpg` | Sundress at extreme edge | top-left | `sundress` | Crop clamp test |

## Mock Response Shapes

### MockVisionAnalyzer (happy path)
```json
{
  "category": "midi dress",
  "color": "red",
  "pattern": "floral",
  "fabric": "cotton",
  "brand_cues": null,
  "style": "boho",
  "confidence": 0.87
}
```

### MockVisionAnalyzer (no_item — fixture 08)
Returns `None` → SSE emits `no_item` event.

### MockFashionSigLIPClassifier
Returns a deterministic 768-dim vector of `0.01` values with taxonomy-aligned top-K labels.

### MockProductSearcher (happy path)
Returns one `ProductMatch` with `retailer=ebay`, `price_cents=2999`.

### MockProductSearcher (empty)
Returns `[]` → SSE emits `done` with `count: 0`.
