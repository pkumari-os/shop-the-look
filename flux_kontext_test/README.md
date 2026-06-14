# FLUX.1 Kontext [dev] — Quick efficiency test

Single-input / single-output Streamlit harness to evaluate FLUX.1 Kontext on
your own hardware. **No drill-down logic** — the goal is only to measure
quality and latency for two modes:

1. **Text-only** — pure text-to-image
2. **Text + Image** — instruction-based image editing (Kontext's actual mode)

## 1. Setup

```bash
cd flux_kontext_test
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Install the right PyTorch build for your hardware first if needed:
<https://pytorch.org/get-started/locally/>

## 2. Hugging Face access

`black-forest-labs/FLUX.1-Kontext-dev` is a **gated** repo.

1. Create an account at <https://huggingface.co>.
2. Open <https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev>
   and click *Agree and access repository*.
3. Create a read token at <https://huggingface.co/settings/tokens>.
4. Paste the token in the sidebar of the app (or `huggingface-cli login`).

> License note: FLUX.1 Kontext [dev] is released under the FLUX.1 [dev]
> Non-Commercial License. Fine for testing/MVP; needs a commercial licence
> from Black Forest Labs for revenue use.

## 3. Run

```bash
streamlit run app.py
```

Browser opens at <http://localhost:8501>.

## 4. What the sidebar controls do

| Control            | Notes                                                                 |
| ------------------ | --------------------------------------------------------------------- |
| CPU offload        | Turn ON for any GPU under ~40 GB VRAM. Slower but works on 16–24 GB.  |
| Inference steps    | Default 28. Try 8–12 to see the speed/quality trade-off.              |
| Guidance scale     | Kontext sweet spot is **2.5**. Higher = more literal, often worse.    |
| Seed               | Fix for reproducible comparisons.                                     |
| Width / Height     | 1024×576 ≈ 16:9 (matches the DrillDown spec aspect ratio).            |

## 5. Hardware reality check

| GPU                  | Expected time @ 28 steps, 1024² |
| -------------------- | ------------------------------- |
| H100 / A100 80 GB    | ~3–4 s                          |
| L40S / A100 40 GB    | ~5–7 s                          |
| RTX 4090 (24 GB)     | ~8–12 s with CPU offload        |
| Apple Silicon (MPS)  | ~60–120 s — feasible only for spot-checks |
| CPU only             | Don't.                          |

## 6. Output

Every run writes a PNG to `flux_kontext_test/outputs/` named
`flux_kontext_<unix-timestamp>_seed<n>.png`.

## 7. What to measure

For an honest read on whether FLUX.1 Kontext fits the DrillDown 3-second
P95 budget on your hardware:

1. Run 10 generations with the same prompt + different seeds → record latency.
2. Repeat with `steps = 12` and `steps = 8` → see how much quality drops.
3. Upload a reference image with a red ring drawn at a clear object and
   prompt *"Generate the next page going deeper into whatever the red
   circle is on; do not include the red circle in the output. Watercolor
   washes, pale palette, serif title."* — this is the real DrillDown
   child-page prompt and is the most relevant single test you can run.
