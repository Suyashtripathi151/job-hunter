"""
Python-side client for the Stagehand Node.js sidecar
(automation/stagehand_sidecar/). The sidecar runs the real Stagehand
JS/TS library, CDP-attached to the same local Chromium instance
BrowserManager already launched (see browser_manager.py's `enable_cdp`),
so Stagehand observes/reasons about the actual page the app is
automating rather than a separate cloud browser.

Protocol: newline-delimited JSON over the subprocess's stdio - one
request per line in, one response per line out, correlated by `id`.
Chosen over an HTTP/WebSocket server for simplicity (no port/firewall
management, no orphaned listeners if the app crashes - the pipe just
closes with the process).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
import urllib.request
import uuid
from pathlib import Path

from playwright.async_api import Page

from utils.logger import get_logger

logger = get_logger(__name__)


def _resolve_ws_endpoint(cdp_http_endpoint: str) -> str:
    """BrowserManager exposes the CDP endpoint as a plain http:// URL
    (the one thing Chromium's --remote-debugging-port actually prints).
    Playwright's own connectOverCDP() auto-discovers the real
    `ws://.../devtools/browser/<id>` URL from `/json/version` when given
    that http endpoint, but Stagehand's `localBrowserLaunchOptions.cdpUrl`
    does NOT do that discovery - passing it the bare http endpoint fails
    with "Unexpected server response: 404" (confirmed live). Do the same
    discovery Playwright does ourselves before handing it to the sidecar."""
    with urllib.request.urlopen(cdp_http_endpoint.rstrip("/") + "/json/version", timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    ws_url = data.get("webSocketDebuggerUrl")
    if not ws_url:
        raise StagehandSidecarError(f"CDP endpoint {cdp_http_endpoint} did not report a webSocketDebuggerUrl")
    return ws_url

SIDECAR_DIR = Path(__file__).resolve().parent / "stagehand_sidecar"
SIDECAR_ENTRY = SIDECAR_DIR / "sidecar.mjs"


def _node_executable() -> str:
    """System `node` when running from source; a bundled portable binary
    when frozen (see the plan's "out of scope for this pass" note -
    packaging that bundle is a follow-up, this just documents where it
    would be looked up)."""
    if getattr(sys, "frozen", False):
        bundled = Path(sys.executable).resolve().parent / "node" / (
            "node.exe" if sys.platform == "win32" else "node"
        )
        if bundled.exists():
            return str(bundled)
    found = shutil.which("node")
    if not found:
        raise RuntimeError(
            "Node.js was not found on PATH. The Stagehand engine requires Node.js "
            "(https://nodejs.org) to run its automation sidecar; install it or "
            "switch Settings > Automation Engine back to Playwright."
        )
    return found


class StagehandSidecarError(RuntimeError):
    pass


class StagehandSidecarClient:
    def __init__(self, stagehand_cfg: dict):
        self.cfg = stagehand_cfg
        self._proc: asyncio.subprocess.Process | None = None
        self._pending: dict[str, asyncio.Future] = {}
        self._reader_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    async def start(self, cdp_endpoint: str | None = None) -> None:
        if not SIDECAR_ENTRY.exists():
            raise StagehandSidecarError(
                f"Stagehand sidecar not found at {SIDECAR_ENTRY}. Run `npm install` "
                f"in {SIDECAR_DIR} first."
            )
        node = _node_executable()
        http_endpoint = cdp_endpoint or self.cfg.get("cdp_endpoint", "")
        ws_endpoint = await asyncio.to_thread(_resolve_ws_endpoint, http_endpoint) if http_endpoint else ""
        env_payload = {
            "provider": self.cfg.get("provider", "openai"),
            "model": self.cfg.get("model", ""),
            "openaiApiKey": self.cfg.get("openai_api_key", ""),
            "claudeApiKey": self.cfg.get("claude_api_key", ""),
            "geminiApiKey": self.cfg.get("gemini_api_key", ""),
            "grokApiKey": self.cfg.get("grok_api_key", ""),
            "ollamaHost": self.cfg.get("ollama_host", "http://localhost:11434"),
            "ollamaModel": self.cfg.get("ollama_model", ""),
            "ollamaTimeoutSeconds": self.cfg.get("ollama_timeout_seconds", 30),
            "cdpEndpoint": ws_endpoint,
        }
        self._proc = await asyncio.create_subprocess_exec(
            node, str(SIDECAR_ENTRY),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(SIDECAR_DIR),
        )
        self._reader_task = asyncio.create_task(self._read_loop())
        asyncio.create_task(self._stderr_loop())
        # Loading @browserbasehq/stagehand and connecting over CDP
        # measured well over the default 10s request timeout (confirmed
        # live) - it's a one-time cost per run, not per-question, so a
        # generous 45s budget here doesn't affect per-observe() latency.
        await self._send({"method": "init", "params": env_payload}, timeout_ms=45000)
        logger.info("Stagehand sidecar started (provider=%s)", env_payload["provider"])

    async def rebind_page(self, page: Page) -> None:
        # The sidecar is attached to the browser/context via CDP, not a
        # single Page - Stagehand re-resolves the active page each call,
        # so no explicit rebind request is needed here today. Kept as a
        # method (no-op) so DetectionEngine.rebind() has a stable target
        # if the sidecar protocol grows a page-scoped session later.
        pass

    async def observe(self, *, selector: str, question: str, timeout_ms: int) -> dict:
        return await self._send(
            {"method": "observe", "params": {"selector": selector, "question": question}},
            timeout_ms=timeout_ms,
        )

    async def stop(self) -> None:
        if self._proc is None:
            return
        try:
            await self._send({"method": "shutdown", "params": {}}, timeout_ms=2000)
        except Exception:
            pass
        try:
            self._proc.terminate()
            await asyncio.wait_for(self._proc.wait(), timeout=5)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass
        if self._reader_task:
            self._reader_task.cancel()
        self._proc = None

    async def _send(self, message: dict, timeout_ms: int = 10000) -> dict:
        if self._proc is None or self._proc.stdin is None:
            raise StagehandSidecarError("Stagehand sidecar is not running")
        request_id = str(uuid.uuid4())
        message["id"] = request_id
        future: asyncio.Future = asyncio.get_event_loop().create_future()
        async with self._lock:
            self._pending[request_id] = future
        line = (json.dumps(message) + "\n").encode("utf-8")
        self._proc.stdin.write(line)
        await self._proc.stdin.drain()
        try:
            return await asyncio.wait_for(future, timeout=timeout_ms / 1000)
        finally:
            self._pending.pop(request_id, None)

    async def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        while True:
            try:
                line = await self._proc.stdout.readline()
            except Exception:
                break
            if not line:
                break
            try:
                payload = json.loads(line.decode("utf-8"))
            except json.JSONDecodeError:
                logger.debug("Ignoring non-JSON sidecar stdout line: %r", line[:200])
                continue
            request_id = payload.get("id")
            future = self._pending.get(request_id)
            if future is None or future.done():
                continue
            if "error" in payload:
                future.set_exception(StagehandSidecarError(payload["error"]))
            else:
                future.set_result(payload.get("result") or {})

    async def _stderr_loop(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        while True:
            try:
                line = await self._proc.stderr.readline()
            except Exception:
                break
            if not line:
                break
            logger.debug("stagehand sidecar: %s", line.decode("utf-8", errors="replace").rstrip())
