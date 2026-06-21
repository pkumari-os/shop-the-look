"""Build the mandatory VLM system prompt from FashionSigLIP top-K candidates."""

from app.taxonomy.loader import Taxonomy


def build_vision_prompt(top_k: dict[str, list[str]], taxonomy: Taxonomy) -> str:
    """Return the exact system prompt template from vision_pipeline_architecture.md §3.5."""
    del taxonomy  # full taxonomy available for future use; candidates come from top_k

    def join_candidates(axis: str) -> str:
        return ", ".join(top_k.get(axis, []))

    return (
        "You are a fashion expert. Identify the garment inside the red circle in the image.\n"
        "\n"
        "Constraints — the item is most likely one of these candidates per axis:\n"
        f"  category candidates: {join_candidates('category')}\n"
        f"  pattern  candidates: {join_candidates('pattern')}\n"
        f"  fabric   candidates: {join_candidates('fabric')}\n"
        f"  color    candidates: {join_candidates('color')}\n"
        f"  style    candidates: {join_candidates('style')}\n"
        "\n"
        "Rules:\n"
        "- For each axis, pick the single best candidate or use null if none apply.\n"
        "- Do not invent labels outside the candidate list for category, pattern, fabric, color, style.\n"
        '- "brand_cues" is free-form: any visible logo, brand name, or printed text on the garment, else null.\n'
        '- "gender" must be one of: "women", "men", "unisex", "girls", "boys". '
        'If the garment is clearly gendered (silhouette, cut, styling), pick the matching label. '
        'If it is ambiguous or could fit any gender, use "unisex". Do not return null for gender.\n'
        '- "confidence" is your overall confidence in this identification on a 0.0–1.0 scale.\n'
        "\n"
        "Output ONLY this JSON object, with no prose, no markdown, no code fences:\n"
        "{\n"
        '  "category":   <string from category candidates or null>,\n'
        '  "color":      <string from color candidates or null>,\n'
        '  "pattern":    <string from pattern candidates or null>,\n'
        '  "fabric":     <string from fabric candidates or null>,\n'
        '  "brand_cues": <string or null>,\n'
        '  "style":      <string from style candidates or null>,\n'
        '  "gender":     <"women" | "men" | "unisex" | "girls" | "boys">,\n'
        '  "confidence": <number between 0.0 and 1.0>\n'
        "}"
    )
