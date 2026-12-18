import contextvars
import os
import threading
import requests
from typing import Optional

_EXPRESS_API_URL = os.getenv("EXPRESS_API_URL", "http://localhost:5000")

_token_ctx_var: contextvars.ContextVar[dict] = contextvars.ContextVar(
    "researchergpt_token_context",
    default={"user_id": "mock_user_id", "operation": "AI Operation", "project_id": ""},
)


def set_token_context(
    user_id: Optional[str] = None,
    operation: Optional[str] = None,
    project_id: Optional[str] = None,
):
    """Sets active request/background token tracking context and returns reset token."""
    current = dict(_token_ctx_var.get() or {})
    if user_id:
        current["user_id"] = str(user_id).strip()
    if operation:
        current["operation"] = str(operation).strip()
    if project_id is not None:
        current["project_id"] = str(project_id).strip()
    return _token_ctx_var.set(current)


def reset_token_context(ctx_token) -> None:
    try:
        _token_ctx_var.reset(ctx_token)
    except Exception:
        pass


def get_token_context() -> dict:
    return dict(_token_ctx_var.get() or {"user_id": "mock_user_id", "operation": "AI Operation", "project_id": ""})


def estimate_tokens_from_text(text: Optional[str]) -> int:
    if not text:
        return 0
    return max(1, len(str(text)) // 4)


def report_token_usage(
    provider: str,
    model: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    operation: Optional[str] = None,
    user_id: Optional[str] = None,
    project_id: Optional[str] = None,
    status: str = "completed",
) -> None:
    """Non-blocking background post to Express backend so UI token balances update after each operation."""
    ctx = get_token_context()
    eff_user = (user_id or ctx.get("user_id") or "mock_user_id").strip()
    eff_op = operation or ctx.get("operation") or "AI Operation"
    eff_proj = project_id if project_id is not None else ctx.get("project_id", "")

    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    tot = max(p_tok + c_tok, int(total_tokens or 0))

    payload = {
        "userId": eff_user,
        "provider": (provider or "groq").lower(),
        "model": model or "",
        "operation": eff_op,
        "promptTokens": p_tok,
        "completionTokens": c_tok,
        "totalTokens": tot,
        "status": status,
        "projectId": eff_proj or "",
    }

    def _send():
        try:
            url = f"{_EXPRESS_API_URL.rstrip('/')}/api/user/token-usage/record"
            requests.post(url, json=payload, timeout=5)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()
