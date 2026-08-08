"""Reachability check for a local/remote Ollama server, shared by the
Settings tab's "Test Ollama Connection" button and the Stagehand engine's
pre-flight check in naukri_bot.py (see the plan: "before enabling
Stagehand, verify the Ollama server is reachable")."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request

DEFAULT_TIMEOUT_SECONDS = 5


def check_ollama_reachable(host: str, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> tuple[bool, str]:
    """Synchronous check - safe to call from a background GUI thread.
    Hits Ollama's `/api/tags` endpoint (lists installed models), which
    exists on every Ollama version and requires no auth."""
    url = host.rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [m.get("name", "?") for m in (data.get("models") or [])]
        return True, f"Reachable ({len(models)} model(s) installed)"
    except urllib.error.URLError as exc:
        return False, f"Could not reach Ollama at {host}: {exc.reason}"
    except Exception as exc:
        return False, f"Could not reach Ollama at {host}: {exc}"


async def check_ollama_reachable_async(host: str, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> tuple[bool, str]:
    return await asyncio.to_thread(check_ollama_reachable, host, timeout_seconds)
