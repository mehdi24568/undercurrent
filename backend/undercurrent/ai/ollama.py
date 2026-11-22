"""Local AI through Ollama (https://ollama.com), using its documented REST API.

Endpoints used (all on the local Ollama service, default http://127.0.0.1:11434):

* ``GET  /api/version`` — is the service running, and which version
* ``GET  /api/tags``    — locally installed models
* ``POST /api/show``    — a model's details and ``capabilities`` (e.g. completion, tools, thinking)
* ``POST /api/chat``    — chat with ``stream: false``; ``format`` = a JSON schema for structured output;
  ``tools`` for function calling; ``think: false`` to skip reasoning traces on thinking models

The provider is optional. Nothing here downloads models: the user installs Ollama and pulls a model
themselves. By default only loopback addresses are allowed, so evidence never leaves the machine.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

from .providers import AIError

log = logging.getLogger("undercurrent.ai.ollama")

DEFAULT_URL = "http://127.0.0.1:11434"
SETUP_STEPS = [
    "Install Ollama from https://ollama.com/download (it runs as a local service).",
    "Pull a model in a terminal, for example: ollama pull qwen3:4b (about 2.5 GB) or qwen3:1.7b (about 1.4 GB).",
    "Return here, press Test connection, and choose the model.",
]


def is_local(url: str) -> bool:
    host = urlparse(url).hostname or ""
    if host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class OllamaClient:
    def __init__(self, base_url: str = DEFAULT_URL, timeout: float = 120.0, transport: httpx.BaseTransport | None = None,
                 allow_remote: bool = False):
        self.base = base_url.rstrip("/")
        if not allow_remote and not is_local(self.base):
            raise AIError("Ollama URL must be a local address (localhost / 127.0.0.1). Set UC_ALLOW_REMOTE_AI=true to override.")
        self.timeout = timeout
        self._client = httpx.Client(base_url=self.base, timeout=timeout, transport=transport)

    def _get(self, path: str, timeout: float | None = None) -> dict:
        try:
            r = self._client.get(path, timeout=timeout or self.timeout)
        except httpx.HTTPError as e:
            raise AIError(f"Ollama is not reachable at {self.base} ({type(e).__name__})") from e
        if r.status_code >= 400:
            raise AIError(f"Ollama returned HTTP {r.status_code} for {path}")
        return r.json()

    def _post(self, path: str, body: dict, timeout: float | None = None) -> dict:
        try:
            r = self._client.post(path, json=body, timeout=timeout or self.timeout)
        except httpx.TimeoutException as e:
            raise AIError(f"Ollama timed out after {timeout or self.timeout:.0f}s (the model may still be loading)") from e
        except httpx.HTTPError as e:
            raise AIError(f"Ollama is not reachable at {self.base} ({type(e).__name__})") from e
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", "")
            except ValueError:
                msg = r.text[:200]
            raise AIError(f"Ollama returned HTTP {r.status_code}: {msg}")
        return r.json()

    def version(self) -> str:
        return str(self._get("/api/version", timeout=3.0).get("version", "unknown"))

    def models(self) -> list[dict]:
        data = self._get("/api/tags", timeout=5.0)
        out = []
        for m in data.get("models", []):
            d = m.get("details") or {}
            out.append(dict(name=m.get("name") or m.get("model"), size_bytes=m.get("size"), modified_at=m.get("modified_at"),
                            family=d.get("family"), parameter_size=d.get("parameter_size"), quantization=d.get("quantization_level")))
        return out

    def show(self, model: str) -> dict:
        data = self._post("/api/show", {"model": model}, timeout=10.0)
        info = data.get("model_info") or {}
        ctx = next((v for k, v in info.items() if k.endswith(".context_length")), None)
        return dict(capabilities=data.get("capabilities") or [], context_length=ctx, family=(data.get("details") or {}).get("family"),
                    parameter_size=(data.get("details") or {}).get("parameter_size"))

    def chat(self, model: str, messages: list[dict], fmt: dict | None = None, tools: list[dict] | None = None, think: bool = False,
             num_ctx: int = 16384, temperature: float = 0.1, timeout: float | None = None) -> dict:
        body: dict[str, Any] = dict(model=model, messages=messages, stream=False, options=dict(temperature=temperature, num_ctx=num_ctx))
        body["think"] = think
        if fmt is not None:
            body["format"] = fmt
        if tools:
            body["tools"] = tools
        return self._post("/api/chat", body, timeout=timeout)


def status(base_url: str, model: str | None, allow_remote: bool = False) -> dict:
    """Detect the service, list models and report the selected model's capabilities. Never raises."""
    out: dict[str, Any] = dict(base_url=base_url, running=False, version=None, models=[], selected=model, selected_available=False,
                               capabilities=[], structured_output=False, tools=False, error=None, setup=SETUP_STEPS, local=is_local(base_url))
    try:
        c = OllamaClient(base_url, allow_remote=allow_remote)
        out["version"] = c.version()
        out["running"] = True
        out["models"] = c.models()
        names = {m["name"] for m in out["models"]}
        if model and model in names:
            out["selected_available"] = True
            sh = c.show(model)
            out["capabilities"] = sh["capabilities"]
            out["context_length"] = sh["context_length"]
            out["structured_output"] = "completion" in sh["capabilities"]
            out["tools"] = "tools" in sh["capabilities"]
    except AIError as e:
        out["error"] = str(e)
    return out


class OllamaProvider:
    """Implements the same interface as the other providers: generate_json and tool_chat."""

    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 240.0, allow_remote: bool = False, client: OllamaClient | None = None):
        self.client = client or OllamaClient(base_url, timeout=timeout, allow_remote=allow_remote)
        self.model = model

    def _meta(self, data: dict, t0: float) -> dict:
        return dict(provider="ollama", model=data.get("model", self.model), fallback=False, seconds=round(time.time() - t0, 1),
                    input_tokens=data.get("prompt_eval_count"), output_tokens=data.get("eval_count"))

    def generate_json(self, system: str, user: str, schema: dict, max_tokens: int = 8000) -> tuple[dict, dict]:
        t0 = time.time()
        data = self.client.chat(self.model, [{"role": "system", "content": system}, {"role": "user", "content": user}], fmt=schema)
        text = (data.get("message") or {}).get("content") or ""
        try:
            return json.loads(text), self._meta(data, t0)
        except json.JSONDecodeError:
            start, end = text.find("{"), text.rfind("}")
            if start >= 0 and end > start:
                try:
                    return json.loads(text[start:end + 1]), self._meta(data, t0)
                except json.JSONDecodeError:
                    pass
            raise AIError("The local model did not return valid JSON") from None

    def tool_chat(self, system: str, user: str, tools: list[dict], execute: Callable[[str, dict], Any], max_steps: int = 6) -> tuple[str, list[dict], dict]:
        t0 = time.time()
        fns = [dict(type="function", function=dict(name=t["name"], description=t["description"], parameters=t["input_schema"])) for t in tools]
        allowed = {t["name"] for t in tools}
        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        trace: list[dict] = []
        for _ in range(max_steps):
            data = self.client.chat(self.model, messages, tools=fns)
            msg = data.get("message") or {}
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            calls = msg.get("tool_calls") or []
            if not calls:
                return (msg.get("content") or "").strip(), trace, self._meta(data, t0)
            for call in calls:
                fn = call.get("function") or {}
                name, args = fn.get("name"), fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                if name not in allowed:  # strict tool permissions: only the read-only tools offered
                    trace.append(dict(tool=name, input=args, error="tool not permitted"))
                    messages.append({"role": "tool", "tool_name": name or "unknown", "content": "Error: tool not permitted"})
                    continue
                try:
                    out = execute(name, args)
                    trace.append(dict(tool=name, input=args, output=out))
                    content = json.dumps(out, default=str)[:20000]
                except Exception as exc:  # noqa: BLE001 - report tool errors back to the model
                    trace.append(dict(tool=name, input=args, error=str(exc)))
                    content = f"Error: {exc}"
                messages.append({"role": "tool", "tool_name": name, "content": content})
        raise AIError("Tool loop did not finish within the step limit.")
