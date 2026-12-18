import os
import re
import uuid
from typing import Any, Dict, Optional
from services.qwen_image_service import generate_qwen_image
from services.napkin_service import generate_diagram as generate_napkin_diagram


def _extract_key(user_api_keys: Optional[Dict[str, Any]], *names: str) -> Optional[str]:
    if not user_api_keys or not isinstance(user_api_keys, dict):
        return None
    for name in names:
        val = user_api_keys.get(name)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _sanitize_svg(raw_text: str) -> Optional[str]:
    if not raw_text:
        return None
    match = re.search(r"<svg\b[\s\S]*?</svg>", raw_text, re.IGNORECASE)
    if not match:
        return None
    svg = match.group(0)
    # Strip any inline scripts or event handlers for safe rendering
    svg = re.sub(r"<script\b[^>]*>[\s\S]*?</script>", "", svg, flags=re.IGNORECASE)
    svg = re.sub(r"\son[a-z]+\s*=\s*(['\"])[\s\S]*?\1", "", svg, flags=re.IGNORECASE)
    if 'xmlns=' not in svg:
        svg = re.sub(r"<svg\b", '<svg xmlns="http://www.w3.org/2000/svg"', svg, count=1, flags=re.IGNORECASE)
    return svg


def _save_svg_upload(svg_markup: str, visual_type: str = "diagram") -> Optional[str]:
    uploads_dir = "/usr/src/app/uploads"
    if not os.path.exists(uploads_dir):
        uploads_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "server", "uploads"))
        if not os.path.exists(uploads_dir):
            uploads_dir = "uploads"
        os.makedirs(uploads_dir, exist_ok=True)

    prefix = "ai_" + (visual_type or "diag").lower()[:4]
    filename = f"{prefix}_{uuid.uuid4().hex[:12]}.svg"
    file_path = os.path.join(uploads_dir, filename)
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(svg_markup)
    return f"uploads/{filename}"


def generate_visual(
    prompt: str,
    visual_type: str = "diagram",
    size: str = "1024*1024",
    user_api_keys: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """
    Generates academic visuals strictly using the user's supplied API keys:
    1. Uses Qwen/Napkin only if the user explicitly provided a Qwen or Napkin key.
    2. Otherwise generates a crisp publication-grade vector SVG figure via the user's own LLM keys (Groq/Gemini/OpenAI/Anthropic).
    Never uses server environment or hardcoded credentials.
    """
    user_qwen = _extract_key(user_api_keys, "qwen", "qwenApiKey", "dashscope", "dashscopeApiKey", "QWEN_API_KEY", "DASHSCOPE_API_KEY")
    if user_qwen:
        try:
            qwen_img = generate_qwen_image(prompt, visual_type=visual_type, size=size, api_key=user_qwen)
            if qwen_img:
                return qwen_img
        except Exception as e:
            print(f"[VisualGenerator] User Qwen attempt failed: {e}")

    user_napkin = _extract_key(user_api_keys, "napkin", "napkinApiKey", "NAPKIN_API_KEY")
    if user_napkin:
        try:
            napkin_img = generate_napkin_diagram(prompt, api_key=user_napkin)
            if napkin_img:
                return napkin_img
        except Exception as e:
            print(f"[VisualGenerator] User Napkin attempt failed: {e}")

    has_llm_key = any(
        _extract_key(user_api_keys, k)
        for k in (
            "groq", "groqApiKey", "GROQ_API_KEY",
            "gemini", "geminiApiKey", "GEMINI_API_KEY",
            "openai", "openaiApiKey", "OPENAI_API_KEY",
            "anthropic", "anthropicApiKey", "ANTHROPIC_API_KEY",
        )
    )
    if not has_llm_key:
        return None

    try:
        from agents.router import call_model

        system = (
            "You are an academic figure illustrator. Generate a single self-contained, clean publication-grade SVG diagram "
            "(viewBox=\"0 0 960 540\", crisp #ffffff background, readable slate/indigo/cyan vector boxes, directional arrow markers, "
            "and clear short text labels without overlapping). Output ONLY raw <svg ...>...</svg> markup with no markdown fences."
        )
        user_msg = f"Create a clean {visual_type} SVG schematic for:\n{prompt[:2500]}"
        svg_raw = call_model("writer", system, user_msg, user_api_keys=user_api_keys)
        sanitized = _sanitize_svg(svg_raw)
        if sanitized:
            return _save_svg_upload(sanitized, visual_type=visual_type)
    except Exception as e:
        print(f"[VisualGenerator] User LLM SVG synthesis failed: {e}")

    return None
