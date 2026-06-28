# Vision Pipeline Architecture

**Version:** 1.0
**Scope:** FashionSigLIP classifier, Qwen VL adapter, and service wiring.
**Status:** Authoritative for the ShopTheLook vision pipeline. Code must conform; deviations require updating this document first.

> Reference: `docs/implementation_plan_shopthelook.md` tasks S-02, S-03, S-04.

---

## 1. Scope

This document defines how a clicked fashion image becomes an `IdentifiedItem` and a `GarmentEmbedding`. It covers:

- Module responsibilities and call ordering.
- Inputs/outputs of each step.
- Exact prompts and parsing rules.
- Failure paths.

Anything not in this document is implementation freedom for the owner. Anything in this document is a contract.

---

## 2. Component Map

```
[Image bytes from BlobStore]
    │
    ▼
RedRingCompositor.draw(image, click) ─► marked_image (bytes, PNG)
    │
    ▼
GarmentCropper.crop(image, click)    ─► cropped_garment (bytes, PNG, 224×224 after transform)
    │
    ▼
FashionSigLIPClassifier.classify(cropped_garment)
    │                                ─► garment_vector (list[float], length 768, L2-normalized)
    │                                ─► top_k (dict[axis, list[str]], strings from taxonomy)
    │
    ▼
PromptBuilder.build_vision_prompt(top_k, taxonomy)
    │                                ─► system_prompt (str)
    │
    ▼
QwenVLAnalyzer.identify(marked_image, system_prompt)
    │                                ─► raw_text (str)
    │
    ▼
JsonParser + TaxonomyValidator       ─► IdentifiedItem | None
    │
    ▼
EcommerceService.identify_step       ─► (IdentifiedItem | None, garment_vector)
```

Each arrow is a synchronous function or `await`. There is no implicit fan-out at this stage.

---

## 3. Step-by-Step Contract

### 3.1 Step 1 — Read image bytes

- **Input:** `image_id: str`.
- **Source:** `BlobStore.read(f"ecommerce/uploads/{image_id}.{ext}")`.
- **Failure:** `FileNotFoundError` → 404 `image_not_found` before any SSE response.

### 3.2 Step 2 — Red-ring compositing

- **Input:** raw image bytes, `click: {x, y}`.
- **Output:** PNG bytes with the red ring drawn (radius = 5% of max dimension; #FF0033; stroke 4 px; 3 px center dot).
- **Used by:** VLM only. Not used by FashionSigLIP.
- **Reason:** The VLM needs the marker so it knows which item the user clicked. FashionSigLIP must not see the ring (the red would dominate the color embedding).

### 3.3 Step 3 — Garment cropping

- **Input:** **original** image bytes (no ring), `click: {x, y}`.
- **Output:** square PNG bytes around the click.
- **Math:**
  ```
  W, H = image.size
  cx, cy = round(x * W), round(y * H)
  side = int(0.35 * min(W, H))                       # FASHION_CLIP_CROP_RATIO
  half = side // 2
  left   = max(0, cx - half)
  top    = max(0, cy - half)
  right  = min(W, left + side)
  bottom = min(H, top + side)
  cropped = image.crop((left, top, right, bottom))
  ```
- **Edge cases:**
  - Click at corner → crop is still `side × side`, shifted to stay inside the image.
  - Image smaller than `side` on either dimension → crop returns the full image.
  - Non-RGB image → convert to RGB before cropping.

### 3.4 Step 4 — FashionSigLIP zero-shot classification

- **Input:** cropped image bytes.
- **Output:**
  - `garment_vector`: list[float] length 768, L2-normalized.
  - `top_k`: dict with five keys (`category`, `pattern`, `fabric`, `color`, `style`), each mapping to a list of `FASHION_CLIP_TOP_K` (default 5) label strings drawn from the taxonomy.
- **Algorithm:**
  ```
  img_tensor = transform(cropped)               # provided by open_clip
  with torch.no_grad():
      garment_vector = model.encode_image(img_tensor)
      garment_vector = F.normalize(garment_vector, dim=-1).squeeze(0)
  for axis_name, (labels, label_embs) in taxonomy_embeddings.items():
      sims = (garment_vector @ label_embs.T)
      top_k[axis_name] = [labels[i] for i in sims.topk(K).indices]
  ```
- **Pre-computed at startup:**
  ```
  for axis_name, labels in taxonomy.dict().items():
      tokens = tokenizer(labels)
      embs = model.encode_text(tokens)
      embs = F.normalize(embs, dim=-1)
      taxonomy_embeddings[axis_name] = (labels, embs)
  ```
  This runs once. Subsequent classify calls are image-only.
- **Threading:** protected by an `asyncio.Lock` because PyTorch CPU inference is not safe to invoke concurrently from multiple coroutines.

### 3.5 Step 5 — Prompt assembly

- **Input:** `top_k` from Step 4, full `Taxonomy` object.
- **Output:** a single system-prompt string.
- **Template (mandatory exact wording):**
  ```
  You are a fashion expert. Identify the garment inside the red circle in the image.

  Constraints — the item is most likely one of these candidates per axis:
    category candidates: {top_k.category joined by ", "}
    pattern  candidates: {top_k.pattern  joined by ", "}
    fabric   candidates: {top_k.fabric   joined by ", "}
    color    candidates: {top_k.color    joined by ", "}
    style    candidates: {top_k.style    joined by ", "}

  Rules:
  - For each axis, pick the single best candidate or use null if none apply.
  - Do not invent labels outside the candidate list for category, pattern, fabric, color, style.
  - "brand_cues" is free-form: any visible logo, brand name, or printed text on the garment, else null.
  - "gender" must be one of: "women", "men", "unisex", "girls", "boys". If the garment is clearly gendered (silhouette, cut, styling), pick the matching label. If it is ambiguous or could fit any gender, use "unisex". Do not return null for gender.
  - "confidence" is your overall confidence in this identification on a 0.0–1.0 scale.

  Output ONLY this JSON object, with no prose, no markdown, no code fences:
  {
    "category":   <string from category candidates or null>,
    "color":      <string from color candidates or null>,
    "pattern":    <string from pattern candidates or null>,
    "fabric":     <string from fabric candidates or null>,
    "brand_cues": <string or null>,
    "style":      <string from style candidates or null>,
    "gender":     <"women" | "men" | "unisex" | "girls" | "boys">,
    "confidence": <number between 0.0 and 1.0>
  }
  ```
- **Reason for this exact template:** It (a) limits the VLM's search space per axis, (b) explicitly opens an escape hatch (`null`) when no candidate is right (prevents wrong forced answers), (c) preserves `brand_cues` as free-form so OCR-style observations are not lost, (d) adds `gender` to improve search query specificity (constrained to a fixed set, never null — defaults to `"unisex"`), (e) requests `confidence` so the UI can render a badge and QA can filter.

### 3.6 Step 6 — Qwen2.5-VL invocation

- **Endpoint:** `POST {VLLM_BASE_URL}/v1/chat/completions`.
- **Body:**
  ```json
  {
    "model": "qwen2.5vl:7b",
    "messages": [
      {"role": "system", "content": "<system_prompt from Step 5>"},
      {"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,<marked_image base64>"}},
        {"type": "text", "text": "Identify the garment inside the red circle."}
      ]}
    ],
    "response_format": {"type": "json_object"},
    "temperature": 0.1,
    "max_tokens": 400,
    "stream": false
  }
  ```
- **Image preprocessing before sending:** resize so max side ≤ 1568 px (Qwen2.5-VL's preferred), JPEG quality 95 if it brings size under 4 MB; PNG otherwise.
- **Why `temperature=0.1`:** low temperature stabilizes JSON output and label selection; not 0.0 because Ollama treats 0.0 specially in some builds.
- **Why `stream=false`:** the JSON is short; streaming complicates parsing and offers no UX benefit when SSE already streams at the service layer.

### 3.7 Step 7 — Parsing and validation

- **Parse:** `json.loads(response.choices[0].message.content)`.
- **On JSONDecodeError:** issue **one retry** to the VLM with this stricter user message:
  > "The previous response was not valid JSON. Return ONLY the JSON object, no prose, no code fences."
- **On second JSONDecodeError:** return `None`.
- **Validate against `IdentifiedItem`:**
  ```python
  class IdentifiedItem(BaseModel):
      model_config = ConfigDict(extra="forbid")
      category: str | None
      color: str | None
      pattern: str | None
      fabric: str | None
      brand_cues: str | None
      style: str | None
      gender: str | None       # women | men | unisex | girls | boys
      confidence: float = Field(ge=0.0, le=1.0)
  ```
- **Taxonomy enforcement:** for each axis in `{category, color, pattern, fabric, style}`, if the VLM-returned value is not in `Taxonomy.<axis>`, **silently set it to `None`** (log a debug record). Do not error.
  - Reason: the VLM occasionally hallucinates a synonym ("crimson" when only "red" is in the taxonomy). Failing the whole call would be too aggressive; nulling preserves the rest of the identification and lets re-rank still work.
- **All-null guard:** if all five constrained fields end up null **and** `brand_cues` is null, treat as `no_item` and return `None`.

### 3.8 Step 8 — Vision cache

- **Key:** `sha256(image_id + "_" + f"{x:.4f}" + "_" + f"{y:.4f}")[:16]`.
- **Read order:** lookup before Step 6 (VLM). FashionSigLIP (Step 4) always runs even on cache hit because the `garment_vector` is needed for re-ranking and is cheap.
- **Write:** on first successful identification. No TTL.
- **Schema-version field:** every cache entry stores `taxonomy_hash` (first 16 hex chars of the SHA-256 of the taxonomy file). On read, mismatch → treat as miss and delete sidecar.

---

## 4. Failure Modes (Authoritative)

| Failure | Behavior | HTTP | SSE event |
| --- | --- | --- | --- |
| `image_id` not in storage | 404 before SSE opens | 404 | (none) |
| Cropped image too small to embed | Resize to 224×224 (transform does this) | n/a | n/a |
| FashionSigLIP model not loaded | 503 | 503 | (none) |
| FashionSigLIP inference crashes | 503 | 503 | (none) |
| Ollama unreachable | 503 with `vision_unavailable` | 503 | (none) |
| Qwen model not pulled | 503 with `model_not_loaded` and actionable message | 503 | (none) |
| VLM returns malformed JSON | One retry, then None | n/a | `no_item` |
| VLM returns all-null constrained fields | Treat as no item | n/a | `no_item` |
| VLM returns valid `IdentifiedItem` | Continue to search step | n/a | `identified` |
| Cache hit | Skip VLM, emit `identified` directly | n/a | `identified` |

---

## 5. Performance Targets (M4 Pro 24 GB)

Measured under `scripts/measure_identify.py`:

| Stage | Cold (first call) | Warm |
| --- | --- | --- |
| FashionSigLIP model load | 2–4 s | n/a |
| FashionSigLIP classify | 200–400 ms | 100–250 ms |
| Red-ring compositing | < 50 ms | < 50 ms |
| Cropping | < 10 ms | < 10 ms |
| Qwen2.5-VL JSON response | 6–10 s | 4–8 s |
| Total time-to-`identified` (cache miss) | 9–15 s | 5–10 s |
| Total time-to-`identified` (cache hit) | n/a | < 300 ms |

These are not SLOs but expectations. Numbers outside this range trigger investigation.

---

## 6. Why FashionSigLIP Runs Even on Cache Hit

The vision cache stores `IdentifiedItem` (the VLM output). It does **not** store `garment_vector` for three reasons:

1. The vector is 768 × 4 bytes = ~3 KB per click. Across many clicks across many images, this would balloon `data/generated/ecommerce/cache/` quickly with little benefit.
2. FashionSigLIP on the cropped image is fast (~200 ms cached load). Recomputing is acceptable.
3. The garment_vector must be available for the re-ranking step (S-10) on every call; making the cache return it would require always recomputing on misses anyway.

Conclusion: always recompute the garment_vector; only cache the VLM output.

---

## 7. Why the Original (Unmarked) Image Goes to FashionSigLIP

FashionSigLIP's strength is fine color/texture recognition. The red ring is high-contrast and large enough that the SigLIP embedding shifts noticeably toward "red" and "circle-like" features, polluting the embedding for any non-red garment.

The VLM is robust enough to ignore the marker and to use it as a localizer, exactly as designed.

---

## 8. Test Fixtures (used in S-02 and S-16)

| Fixture | Garment | Click | Expected category | Notes |
| --- | --- | --- | --- | --- |
| `fixtures/fashion/01_red_dress.jpg` | red floral midi dress | center body | `midi dress` | Easy case. |
| `fixtures/fashion/02_denim_jacket.jpg` | distressed denim jacket | center torso | `denim jacket` | Tests fabric=denim. |
| `fixtures/fashion/03_white_sneakers.jpg` | white sneakers | feet | `sneakers` | Small region; tests crop math. |
| `fixtures/fashion/04_chinos.jpg` | beige chinos | thigh | `chinos` | Tests color=beige, fabric=cotton. |
| `fixtures/fashion/05_houndstooth_blazer.jpg` | houndstooth blazer | chest | `blazer` | Pattern=houndstooth fine-grain. |
| `fixtures/fashion/06_paisley_scarf.jpg` | paisley scarf | neck | `scarf` | Pattern=paisley. |
| `fixtures/fashion/07_leather_boots.jpg` | black leather boots | ankle | `ankle boots` | Fabric=leather. |
| `fixtures/fashion/08_background.jpg` | empty room corner | wall area | `null` (no_item) | Negative case. |
| `fixtures/fashion/09_logo_tee.jpg` | brand logo t-shirt | chest | `t-shirt`; brand_cues populated | Tests OCR / brand_cues path. |
| `fixtures/fashion/10_corner_click.jpg` | sundress | extreme top-left | `sundress` | Tests crop clamping. |

These exist in `server/tests/fixtures/fashion/` per T-01.

---

## 9. Open Questions (Tracked for v1.1)

- Use Qwen2.5-VL's native `<box>` grounding instead of a drawn red ring? **Decision criterion:** only if S-16 QA reveals consistent ring-bleed into outputs.
- Run FashionSigLIP on Apple Neural Engine via `coreml-tools`? **Decision criterion:** only if CPU latency exceeds 400 ms on the production target.
- Add a second pass with a heavier model (Qwen2.5-VL-32B) when confidence < 0.5? **Decision criterion:** only if the 32B fits on the production hardware and confidence-low rate exceeds 15% in QA.
