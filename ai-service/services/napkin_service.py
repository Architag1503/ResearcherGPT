import os
import time
import requests
import uuid
from typing import Optional

BASE_URL = "https://api.napkin.ai"


def generate_diagram(
    content: str,
    format_type: str = "png",
    api_key: Optional[str] = None,
) -> Optional[str]:
    """
    Calls Napkin AI API strictly with a user-supplied Napkin API key.
    Never reads server environment variables or hardcoded credentials.
    Returns the relative uploads path (uploads/...) or None if no user key is supplied.
    """
    token = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
    if not token:
        return None

    optimized_content = (
        f"{content}\n\n"
        "Style Guidelines: Generate as a clean, publication-grade academic diagram. "
        "Use a professional schematic style, minimalist structure, clear labels, and logical flow. "
        "Do not use casual hand-drawn, sketch, colorful, or comic layouts. Use neutral, monochrome tones."
    )

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    payload = {
        "format": format_type,
        "content": optimized_content,
        "transparent_background": True,
        "width": 1000,
        "orientation": "auto",
    }

    try:
        res = requests.post(f"{BASE_URL}/v1/visual", headers=headers, json=payload, timeout=25)
        if res.status_code not in (200, 201):
            print(f"[NapkinService] POST /v1/visual failed: {res.status_code}")
            return None

        request_id = res.json().get("id")
        if not request_id:
            return None

        file_url = None
        for _ in range(25):
            time.sleep(2)
            status_res = requests.get(f"{BASE_URL}/v1/visual/{request_id}/status", headers=headers, timeout=15)
            if status_res.status_code != 200:
                continue

            status_data = status_res.json()
            status = status_data.get("status")
            if status == "completed":
                files = status_data.get("generated_files", [])
                if files:
                    file_url = files[0].get("url")
                break
            elif status == "failed":
                return None

        if not file_url:
            return None

        file_res = requests.get(file_url, headers=headers, timeout=30)
        if file_res.status_code != 200:
            return None

        uploads_dir = "/usr/src/app/uploads"
        if not os.path.exists(uploads_dir):
            uploads_dir = "uploads"
            os.makedirs(uploads_dir, exist_ok=True)

        filename = f"napkin_{uuid.uuid4().hex}.{format_type}"
        file_path = os.path.join(uploads_dir, filename)

        with open(file_path, "wb") as f:
            f.write(file_res.content)

        return f"uploads/{filename}"
    except Exception as e:
        print(f"[NapkinService] Error: {e}")
        return None
