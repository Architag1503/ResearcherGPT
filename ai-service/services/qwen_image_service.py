import os
import time
import requests
import uuid
from typing import Optional
from services.token_tracker import report_token_usage, estimate_tokens_from_text

DEFAULT_BASE_URL = "https://dashscope-intl.aliyuncs.com/api/v1"
CANDIDATE_MODELS = ["qwen-image", "qwen-image-2.0", "wan2.6-t2i", "wanx-v1"]


def _build_academic_prompt(prompt: str, visual_type: str = "diagram") -> str:
    vtype = (visual_type or "diagram").lower()
    if "table" in vtype:
        return (
            f"Publication-grade scientific experimental comparison table:\n{prompt}\n\n"
            "Format Guidelines: Clean horizontal table layout, IEEE booktabs style, solid black headers, "
            "sharp typography, high contrast, clean white background, perfectly legible data cells, no blur."
        )
    if "formula" in vtype or "math" in vtype:
        return (
            f"High-resolution academic mathematical formulation figure:\n{prompt}\n\n"
            "Format Guidelines: Crisp publication-grade LaTeX mathematical notation, centered equation plate, "
            "pure white background, sharp black typography, formal journal layout, high contrast, perfectly clear symbols."
        )
    return (
        f"Publication-grade academic system architecture diagram:\n{prompt}\n\n"
        "Format Guidelines: Minimalist academic schematic flowchart, clean modular blocks, directional arrows, "
        "clear labels, neutral monochrome or muted blue/slate tones, pure white background, publication vector style."
    )


def generate_qwen_image(
    prompt: str,
    visual_type: str = "diagram",
    size: str = "1024*1024",
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Optional[str]:
    """
    Calls Qwen / DashScope Text-to-Image API strictly with a user-supplied key.
    Never reads personal environment keys or hardcoded credentials.
    """
    qwen_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
    if not qwen_key:
        return None

    full_prompt = _build_academic_prompt(prompt, visual_type)
    headers = {
        "Authorization": f"Bearer {qwen_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",
    }

    base = (base_url or DEFAULT_BASE_URL).rstrip("/")

    for model_name in CANDIDATE_MODELS:
        payload = {
            "model": model_name,
            "input": {"prompt": full_prompt},
            "parameters": {"size": size, "n": 1},
        }

        try:
            endpoint = f"{base}/services/aigc/text2image/image-synthesis"
            res = requests.post(endpoint, headers=headers, json=payload, timeout=20)
            if res.status_code not in (200, 201):
                continue

            resp_json = res.json()
            output = resp_json.get("output", {})
            results = output.get("results", [])
            if results and results[0].get("url"):
                saved = _download_and_save(results[0].get("url"), visual_type)
                if saved:
                    img_count = (resp_json.get("usage") or {}).get("image_count", 1)
                    p_tok = estimate_tokens_from_text(full_prompt)
                    report_token_usage("qwen", model=model_name, prompt_tokens=p_tok, completion_tokens=int(img_count) * 1500, total_tokens=p_tok + int(img_count) * 1500, operation="Qwen Image Generation")
                return saved

            task_id = output.get("task_id")
            if not task_id:
                continue

            poll_endpoint = f"{base}/tasks/{task_id}"
            file_url = None
            task_usage = {}
            for _ in range(18):
                time.sleep(2)
                status_res = requests.get(poll_endpoint, headers=headers, timeout=15)
                if status_res.status_code != 200:
                    continue

                status_json = status_res.json()
                task_output = status_json.get("output", {})
                task_status = task_output.get("task_status", "").upper()
                if task_status == "SUCCEEDED":
                    res_list = task_output.get("results", [])
                    task_usage = status_json.get("usage") or {}
                    if res_list and res_list[0].get("url"):
                        file_url = res_list[0].get("url")
                    break
                elif task_status in ("FAILED", "CANCELED"):
                    break

            if file_url:
                saved_path = _download_and_save(file_url, visual_type)
                if saved_path:
                    img_count = task_usage.get("image_count", 1)
                    p_tok = estimate_tokens_from_text(full_prompt)
                    report_token_usage("qwen", model=model_name, prompt_tokens=p_tok, completion_tokens=int(img_count) * 1500, total_tokens=p_tok + int(img_count) * 1500, operation="Qwen Image Generation")
                    return saved_path
        except Exception as e:
            print(f"[QwenImageService] Exception with model '{model_name}': {e}")
            continue

    return None


def _download_and_save(file_url: str, visual_type: str) -> Optional[str]:
    try:
        img_res = requests.get(file_url, timeout=30)
        if img_res.status_code != 200:
            return None

        uploads_dir = "/usr/src/app/uploads"
        if not os.path.exists(uploads_dir):
            uploads_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "server", "uploads"))
            if not os.path.exists(uploads_dir):
                uploads_dir = "uploads"
                os.makedirs(uploads_dir, exist_ok=True)

        prefix = "qwen_" + visual_type.lower()[:4]
        filename = f"{prefix}_{uuid.uuid4().hex[:12]}.png"
        file_path = os.path.join(uploads_dir, filename)

        with open(file_path, "wb") as f:
            f.write(img_res.content)

        return f"uploads/{filename}"
    except Exception as e:
        print(f"[QwenImageService] Error saving visual file: {e}")
        return None
