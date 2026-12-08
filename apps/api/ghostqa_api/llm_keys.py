"""Whose OpenRouter key pays for a scan.

Each user can save their own OpenRouter key (stored encrypted). A scan with an AI model uses:

  1. the user's own key, if they saved one;
  2. otherwise the server's key (OPENROUTER_API_KEY), but only where the server shares it:
     on by default when self-hosted, off on the hosted service (GHOSTQA_HOSTED=1), where
     every user brings their own key. GHOSTQA_SHARE_SERVER_KEY=1/0 overrides the default.
     The public demo always uses the server's key.

The free crawler explorer ("crawler") needs no key.
"""

from __future__ import annotations

import os

import httpx

from ghostqa_api.security import decrypt_secret
from worker.config import OPENROUTER_BASE_URL
from worker.security.targets import hosted

NO_KEY = (
    "AI scans need an OpenRouter key. Add yours in Settings (free at https://openrouter.ai/keys), "
    'or choose the "crawler" explorer, which is free and needs no key.'
)


def server_key() -> str | None:
    return os.environ.get("OPENROUTER_API_KEY") or None


def server_key_shared() -> bool:
    value = os.environ.get("GHOSTQA_SHARE_SERVER_KEY")
    if value in ("0", "1"):
        return value == "1"
    return not hosted()


def key_hint(key: str) -> str:
    return f"{key[:9]}…{key[-4:]}" if len(key) > 16 else "…" + key[-4:]


def key_for(user, project=None) -> tuple[str | None, str]:
    """(api key or None, where it came from: "user", "server" or "none")."""
    if user is not None and user.openrouter_key_encrypted:
        return decrypt_secret(user.openrouter_key_encrypted), "user"
    if (project is not None and project.is_demo) or server_key_shared():
        key = server_key()
        return key, ("server" if key else "none")
    return None, "none"


def can_run_ai_scan(user, project) -> bool:
    """Checked when a scan starts. Self-hosted without any key still starts (and fails with a clear error)."""
    if user.openrouter_key_encrypted or project.is_demo:
        return True
    return server_key_shared()


# --- checking a key with OpenRouter -----------------------------------------------------------


class KeyCheckError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def llm_base_url() -> str:
    return os.environ.get("GHOSTQA_LLM_BASE_URL", OPENROUTER_BASE_URL).rstrip("/")


def openrouter_client() -> httpx.Client:
    """Overridden in tests."""
    return httpx.Client(timeout=15)


def check_key(client: httpx.Client, key: str) -> dict:
    """Ask OpenRouter about the key (GET /key). Returns its label, limit and free-tier flag."""
    base = llm_base_url()
    if "openrouter.ai" not in base:
        return {}  # another OpenAI-compatible endpoint: nothing standard to check against
    try:
        r = client.get(f"{base}/key", headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as e:
        reason = type(e).__name__
        raise KeyCheckError(502, f"Could not reach OpenRouter to check the key ({reason}). Try again.") from None
    if r.status_code in (401, 403):
        raise KeyCheckError(400, "OpenRouter rejected this key. Copy it again from https://openrouter.ai/keys.")
    if r.status_code != 200:
        raise KeyCheckError(502, f"OpenRouter answered {r.status_code} while checking the key. Try again.")
    data = (r.json() or {}).get("data") or {}
    return {
        "label": data.get("label"),
        "limit": data.get("limit"),
        "usage": data.get("usage"),
        "is_free_tier": data.get("is_free_tier"),
    }
