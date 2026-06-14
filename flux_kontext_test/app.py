"""
Image-to-image test harness for the DrillDown Explainer.

Two interchangeable providers behind one UI:
  1. Gemini 2.5 Flash Image  (Vertex AI, server-side)
  2. FLUX.1 Kontext [dev]    (self-hosted via diffusers)

Two modes (same for both providers):
  - Text-only       : pure text-to-image
  - Text + image    : instruction-based editing (the actual Kontext / Gemini mode)

Reports wall-clock latency, peak VRAM (FLUX only), and the generated image.
"""

from __future__ import annotations

import gc
import io
import os
import time
from pathlib import Path

# These env vars must be set BEFORE torch is imported.
os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", "0.0")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from dotenv import load_dotenv

# Load /Users/.../drill-down/.env so GOOGLE_CLOUD_PROJECT etc. are available.
ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

import streamlit as st
import torch
from PIL import Image

OUTPUT_DIR = ROOT / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

FLUX_MODEL_ID = "black-forest-labs/FLUX.1-Kontext-dev"
FLUX_QUANT_OPTIONS = {
    "INT4 (~6–8 GB RAM)": "qint4",
    "INT8 (~12–14 GB RAM)": "qint8",
}
GEMINI_MODEL_ID_DEFAULT = "gemini-2.5-flash-image"


# ---------------------------------------------------------------------------
# FLUX provider
# ---------------------------------------------------------------------------

def pick_device_and_dtype(force_cpu: bool) -> tuple[str, torch.dtype]:
    if force_cpu:
        return "cpu", torch.float32
    if torch.cuda.is_available():
        return "cuda", torch.bfloat16
    if torch.backends.mps.is_available():
        # bfloat16 (NOT float16): FLUX's VAE overflows in float16 on MPS,
        # which produces NaNs that clamp to 0 -> all-black output. bfloat16
        # has float32's exponent range so the VAE decodes correctly.
        return "mps", torch.bfloat16
    return "cpu", torch.float32


@st.cache_resource(show_spinner="Loading FLUX.1 Kontext [dev] (one-time, ~24 GB)...")
def load_flux_pipeline(enable_cpu_offload: bool, force_cpu: bool):
    from diffusers import FluxKontextPipeline

    device, dtype = pick_device_and_dtype(force_cpu)
    pipe = FluxKontextPipeline.from_pretrained(FLUX_MODEL_ID, torch_dtype=dtype)

    if device == "cuda" and enable_cpu_offload:
        pipe.enable_model_cpu_offload()
    elif device == "mps":
        if hasattr(pipe.vae, "config"):
            pipe.vae.config.force_upcast = False

        try:
            pipe.enable_sequential_cpu_offload(device="mps")
        except TypeError:
            pipe.enable_sequential_cpu_offload()
        pipe.enable_attention_slicing()
        pipe.enable_vae_slicing()
        pipe.enable_vae_tiling()
    else:
        pipe.to(device)

    return pipe, device, dtype


@st.cache_resource(show_spinner="Loading & quantizing FLUX.1 Kontext (this takes a few minutes)...")
def load_flux_pipeline_quantized(quant_level: str, enable_cpu_offload: bool, force_cpu: bool):
    from diffusers import FluxKontextPipeline
    from optimum.quanto import quantize, freeze, qint4, qint8

    device, dtype = pick_device_and_dtype(force_cpu)

    pipe = FluxKontextPipeline.from_pretrained(FLUX_MODEL_ID, torch_dtype=dtype)

    qtype = qint4 if FLUX_QUANT_OPTIONS[quant_level] == "qint4" else qint8
    quantize(pipe.transformer, weights=qtype)
    freeze(pipe.transformer)
    quantize(pipe.text_encoder_2, weights=qtype)
    freeze(pipe.text_encoder_2)

    if device == "cuda" and enable_cpu_offload:
        pipe.enable_model_cpu_offload()
    elif device == "mps":
        # Sequential CPU offload is incompatible with quanto quantized tensors,
        # so we move the pipeline directly. The quantized model is small enough
        # to fit in unified memory without offloading.
        if hasattr(pipe.vae, "config"):
            pipe.vae.config.force_upcast = False
        pipe.to(device)
        pipe.enable_attention_slicing()
        pipe.enable_vae_slicing()
        pipe.enable_vae_tiling()
    else:
        pipe.to(device)

    return pipe, device, dtype


def reset_peak_vram(device: str) -> None:
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.empty_cache()
    elif device == "mps" and hasattr(torch.mps, "empty_cache"):
        torch.mps.empty_cache()
    gc.collect()


def peak_vram_gb(device: str) -> float | None:
    if device != "cuda":
        return None
    return torch.cuda.max_memory_allocated() / (1024**3)


def run_flux(
    pipe,
    device: str,
    prompt: str,
    reference_image: Image.Image | None,
    steps: int,
    guidance: float,
    seed: int,
    width: int,
    height: int,
) -> tuple[Image.Image, float, float | None]:
    reset_peak_vram(device)
    gen_device = device if device != "mps" else "cpu"
    generator = torch.Generator(device=gen_device).manual_seed(seed)

    kwargs: dict = dict(
        prompt=prompt,
        num_inference_steps=steps,
        guidance_scale=guidance,
        generator=generator,
        width=width,
        height=height,
    )
    if reference_image is not None:
        kwargs["image"] = reference_image.convert("RGB")

    t0 = time.perf_counter()
    result = pipe(**kwargs)
    elapsed = time.perf_counter() - t0
    return result.images[0], elapsed, peak_vram_gb(device)


# ---------------------------------------------------------------------------
# Gemini (Vertex AI) provider
# ---------------------------------------------------------------------------

@st.cache_resource(show_spinner="Initializing Vertex AI Gemini client...")
def load_gemini_client(project: str, location: str):
    from google import genai  # type: ignore

    return genai.Client(vertexai=True, project=project, location=location)


def run_gemini(
    client,
    model_id: str,
    prompt: str,
    reference_image: Image.Image | None,
) -> tuple[Image.Image, float, str]:
    from google.genai import types  # type: ignore

    parts: list = [prompt]
    if reference_image is not None:
        parts.append(reference_image.convert("RGB"))

    cfg = types.GenerateContentConfig(response_modalities=["IMAGE"])

    t0 = time.perf_counter()
    response = client.models.generate_content(model=model_id, contents=parts, config=cfg)
    elapsed = time.perf_counter() - t0

    text_blobs: list[str] = []
    for cand in response.candidates or []:
        for part in cand.content.parts or []:
            inline = getattr(part, "inline_data", None)
            if inline and inline.data:
                return Image.open(io.BytesIO(inline.data)), elapsed, ""
            txt = getattr(part, "text", None)
            if txt:
                text_blobs.append(txt)

    msg = " | ".join(text_blobs) or "no image part returned"
    raise RuntimeError(f"Gemini returned no image. Response said: {msg}")


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

st.set_page_config(page_title="DrillDown image-model bench", layout="wide")
st.title("DrillDown image-model bench")
st.caption(
    "Compare Gemini 2.5 Flash Image (Vertex) vs FLUX.1 Kontext [dev] on the same "
    "prompt + (optional) reference image. Single input -> single output."
)

with st.sidebar:
    st.header("Provider")
    provider = st.radio(
        "Backend",
        options=["gemini_vertex", "flux_kontext", "flux_kontext_quantized"],
        format_func=lambda x: {
            "gemini_vertex": "Gemini 2.5 Flash Image (Vertex)",
            "flux_kontext": "FLUX.1 Kontext [dev] (full, ~24 GB)",
            "flux_kontext_quantized": "FLUX.1 Kontext [dev] (quantized GGUF)",
        }[x],
        index=2,
    )
    st.divider()

    if provider == "gemini_vertex":
        st.header("Vertex config")
        project = st.text_input(
            "Project",
            value=os.environ.get("GOOGLE_CLOUD_PROJECT", ""),
            help="Loaded from .env (GOOGLE_CLOUD_PROJECT).",
        )
        location = st.text_input(
            "Location",
            value=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
        )
        gemini_model_id = st.text_input(
            "Model id",
            value=GEMINI_MODEL_ID_DEFAULT,
            help="Try 'gemini-2.5-flash-image-preview' if the stable id 404s.",
        )
        if st.button("Reset Gemini client"):
            load_gemini_client.clear()
            st.rerun()

        steps = 28
        guidance = 2.5
        seed = 42
        width = 1024
        height = 576
        enable_cpu_offload = True
        force_cpu = False
        quant_level = list(FLUX_QUANT_OPTIONS.keys())[0]

    elif provider == "flux_kontext":
        st.header("FLUX runtime (full precision)")
        enable_cpu_offload = st.checkbox(
            "Enable CPU offload (for <40 GB VRAM)",
            value=True,
            help="CUDA: model_cpu_offload. MPS: always sequential offload (forced).",
        )
        force_cpu = st.checkbox("Force CPU (last-resort fallback)", value=False)
        if torch.backends.mps.is_available() and not force_cpu:
            st.caption(
                ":information_source: MPS detected. Sequential CPU offload is on; "
                "first generation may take 60–180 s."
            )
        if st.button("Reload FLUX model"):
            load_flux_pipeline.clear()
            st.rerun()

        st.header("Sampling")
        steps = st.slider("Inference steps", 4, 50, 28, help="Kontext default is 28.")
        guidance = st.slider("Guidance scale", 1.0, 7.0, 2.5, 0.1, help="Kontext recommended: 2.5")
        seed = st.number_input("Seed", value=42, step=1)
        width = st.selectbox("Width", [512, 768, 1024, 1280, 1536], index=2)
        height = st.selectbox("Height", [512, 576, 768, 1024], index=1)
        quant_level = list(FLUX_QUANT_OPTIONS.keys())[0]

        st.header("HuggingFace")
        hf_token = st.text_input("HF token (gated repo)", type="password")
        if hf_token:
            os.environ["HUGGING_FACE_HUB_TOKEN"] = hf_token
            os.environ["HF_TOKEN"] = hf_token

    else:  # flux_kontext_quantized
        st.header("FLUX runtime (quantized)")
        st.caption(
            "Loads the full model then quantizes the transformer & text encoder "
            "in-memory via optimum-quanto. Much smaller RAM footprint at runtime."
        )
        quant_level = st.radio(
            "Quantization level",
            options=list(FLUX_QUANT_OPTIONS.keys()),
            index=0,
            help="INT4 = smallest/fastest (~6–8 GB). INT8 = better quality (~12–14 GB).",
        )
        enable_cpu_offload = st.checkbox(
            "Enable CPU offload",
            value=True,
            help="CUDA: model_cpu_offload. MPS: sequential offload (forced).",
        )
        force_cpu = st.checkbox("Force CPU (last-resort fallback)", value=False)
        if torch.backends.mps.is_available() and not force_cpu:
            st.caption(
                ":information_source: MPS detected. Sequential CPU offload is on; "
                "expect ~20–35 min with INT4 + 12 steps."
            )
        if st.button("Reload quantized model"):
            load_flux_pipeline_quantized.clear()
            st.rerun()

        st.header("Sampling")
        steps = st.slider("Inference steps", 4, 50, 12, help="Lower = faster. Try 8–12 for quantized.")
        guidance = st.slider("Guidance scale", 1.0, 7.0, 2.5, 0.1, help="Kontext recommended: 2.5")
        seed = st.number_input("Seed", value=42, step=1)
        width = st.selectbox("Width", [512, 768, 1024, 1280, 1536], index=0)
        height = st.selectbox("Height", [512, 576, 768, 1024], index=0)

        st.header("HuggingFace")
        hf_token = st.text_input("HF token (gated repo)", type="password")
        if hf_token:
            os.environ["HUGGING_FACE_HUB_TOKEN"] = hf_token
            os.environ["HF_TOKEN"] = hf_token

st.subheader("Input")
col_in_l, col_in_r = st.columns([1, 1])
with col_in_l:
    prompt = st.text_area(
        "Prompt",
        value=(
            "A watercolor illustration of a volcanic mountain at sunset, "
            "pale palette, soft washes, serif title 'How Volcanoes Work' "
            "painted into the sky."
        ),
        height=140,
    )
with col_in_r:
    uploaded = st.file_uploader(
        "Reference image (optional — leave empty for text-only mode)",
        type=["png", "jpg", "jpeg", "webp"],
    )
    reference_image: Image.Image | None = None
    if uploaded is not None:
        reference_image = Image.open(io.BytesIO(uploaded.read()))
        st.image(reference_image, caption="Reference", use_container_width=True)

mode = "text + image (editing)" if reference_image is not None else "text-only (T2I)"
st.info(f"Provider: **{provider}** | Mode: **{mode}**")

# Disable button when required inputs are missing.
disabled = not prompt.strip()
if provider == "gemini_vertex" and not (
    os.environ.get("GOOGLE_CLOUD_PROJECT") or st.session_state.get("project")
):
    disabled = disabled or not project  # type: ignore[name-defined]
if provider in ("flux_kontext", "flux_kontext_quantized"):
    disabled = disabled or not os.environ.get("HF_TOKEN")

if st.button("Generate", type="primary", disabled=disabled):
    try:
        if provider == "gemini_vertex":
            if not project:
                st.error("Set GOOGLE_CLOUD_PROJECT in .env or fill it in the sidebar.")
                st.stop()
            client = load_gemini_client(project, location)
            with st.spinner(f"Calling {gemini_model_id} on Vertex..."):
                out_image, elapsed, _ = run_gemini(
                    client=client,
                    model_id=gemini_model_id,
                    prompt=prompt.strip(),
                    reference_image=reference_image,
                )
            peak_gb = None
            backend_label = f"vertex / {gemini_model_id}"
            steps_label = "n/a"
        elif provider == "flux_kontext":
            pipe, device, dtype = load_flux_pipeline(enable_cpu_offload, force_cpu)
            backend_label = f"flux-full / {device} / {dtype}"
            steps_label = str(steps)
            with st.spinner("Generating with FLUX (full precision)..."):
                out_image, elapsed, peak_gb = run_flux(
                    pipe=pipe,
                    device=device,
                    prompt=prompt.strip(),
                    reference_image=reference_image,
                    steps=int(steps),
                    guidance=float(guidance),
                    seed=int(seed),
                    width=int(width),
                    height=int(height),
                )
        else:  # flux_kontext_quantized
            pipe, device, dtype = load_flux_pipeline_quantized(
                quant_level, enable_cpu_offload, force_cpu
            )
            backend_label = f"flux-{FLUX_QUANT_OPTIONS[quant_level]} / {device} / {dtype}"
            steps_label = str(steps)
            with st.spinner(f"Generating with FLUX (quantized {quant_level})..."):
                out_image, elapsed, peak_gb = run_flux(
                    pipe=pipe,
                    device=device,
                    prompt=prompt.strip(),
                    reference_image=reference_image,
                    steps=int(steps),
                    guidance=float(guidance),
                    seed=int(seed),
                    width=int(width),
                    height=int(height),
                )

        st.subheader("Output")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Latency (s)", f"{elapsed:.2f}")
        m2.metric("Peak VRAM (GB)", f"{peak_gb:.2f}" if peak_gb is not None else "n/a")
        m3.metric("Steps", steps_label)
        m4.metric("Backend", backend_label)

        if reference_image is not None:
            c1, c2 = st.columns(2)
            c1.image(reference_image, caption="Input", use_container_width=True)
            c2.image(out_image, caption="Generated", use_container_width=True)
        else:
            st.image(out_image, caption="Generated", use_container_width=True)

        ts = int(time.time())
        prefix = "gemini" if provider == "gemini_vertex" else "flux"
        out_path = OUTPUT_DIR / f"{prefix}_{ts}.png"
        out_image.save(out_path)
        st.success(f"Saved to `{out_path.relative_to(ROOT)}`")

    except Exception as e:
        st.error(f"Generation failed: {type(e).__name__}: {e}")
        st.exception(e)
elif disabled:
    if provider in ("flux_kontext", "flux_kontext_quantized") and not os.environ.get("HF_TOKEN"):
        st.warning("Paste a Hugging Face token in the sidebar to use FLUX.")
    elif provider == "gemini_vertex":
        st.warning("Confirm project/location in the sidebar.")
