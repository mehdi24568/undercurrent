"""Optional, replaceable LLM providers. The platform runs fully without any of them.

* ``ClaudeProvider``: Anthropic Claude via the official ``anthropic`` SDK (default model
  claude-opus-5-5, structured JSON output, server-side refusal fallback enabled).
* ``OpenAICompatibleProvider``: any OpenAI-compatible chat-completions endpoint (e.g. a
  self-hosted model behind vLLM or Ollama) via plain HTTP, for deployments that must keep
  data on-premise or use another vendor.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx

from ..config import Settings

log = logging.getLogger("undercurrent.ai")

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AIError(RuntimeError):
    pass


class AIRefusal(AIError):
    pass


class ClaudeProvider:
    name = "anthropic"

    def __init__(self, settings: Settings):
        import anthropic

        self._anthropic = anthropic
        self.model = settings.anthropic_model
        self.effort = settings.anthropic_effort
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.ai_timeout_seconds, max_retries=2)

    def _create(self, **kwargs):
        try:
            return self.client.beta.messages.create(model=self.model, betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        except self._anthropic.RateLimitError as e:
            raise AIError("Claude API rate limit reached; try again shortly.") from e
        except self._anthropic.AuthenticationError as e:
            raise AIError("Claude API key rejected.") from e
        except self._anthropic.BadRequestError as e:
            raise AIError(f"Claude API rejected the request: {e.message}") from e
        except self._anthropic.APIStatusError as e:
            raise AIError(f"Claude API error {e.status_code}") from e
        except self._anthropic.APIConnectionError as e:
            raise AIError("Could not reach the Claude API.") from e

    @staticmethod
    def _meta(resp) -> dict:
        fallback = any(getattr(b, "type", "") == "fallback" for b in resp.content)
        usage = getattr(resp, "usage", None)
        return dict(provider="anthropic", model=resp.model, fallback=fallback, request_id=getattr(resp, "_request_id", None),
                    input_tokens=getattr(usage, "input_tokens", None), output_tokens=getattr(usage, "output_tokens", None))

    def _check_stop(self, resp) -> None:
        if resp.stop_reason == "refusal":
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise AIRefusal(f"Model declined the request (category: {cat}).")
        if resp.stop_reason == "max_tokens":
            raise AIError("Model output was truncated (max_tokens).")

    def generate_json(self, system: str, user: str, schema: dict, max_tokens: int = 16000) -> tuple[dict, dict]:
        resp = self._create(max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}],
                            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}})
        self._check_stop(resp)
        text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), None)
        if not text:
            raise AIError("No text block in response.")
        return json.loads(text), self._meta(resp)

    def tool_chat(self, system: str, user: str, tools: list[dict], execute: Callable[[str, dict], Any], max_steps: int = 6) -> tuple[str, list[dict], dict]:
        messages: list[dict] = [{"role": "user", "content": user}]
        trace: list[dict] = []
        tool_defs = [{**t, "strict": True} for t in tools]
        resp = None
        for _ in range(max_steps):
            resp = self._create(max_tokens=16000, system=system, tools=tool_defs, messages=messages, output_config={"effort": self.effort})
            if resp.stop_reason == "refusal":
                self._check_stop(resp)
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            uses = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
            messages.append({"role": "assistant", "content": resp.content})
            if not uses:
                text = "\n".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
                return text, trace, self._meta(resp)
            results = []
            for u in uses:
                try:
                    out = execute(u.name, dict(u.input))
                    trace.append(dict(tool=u.name, input=dict(u.input), output=out))
                    results.append({"type": "tool_result", "tool_use_id": u.id, "content": json.dumps(out, default=str)})
                except Exception as exc:  # noqa: BLE001 - report tool errors back to the model
                    trace.append(dict(tool=u.name, input=dict(u.input), error=str(exc)))
                    results.append({"type": "tool_result", "tool_use_id": u.id, "content": f"Error: {exc}", "is_error": True})
            messages.append({"role": "user", "content": results})
        raise AIError("Tool loop did not finish within the step limit.")


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, settings: Settings):
        self.base = settings.openai_base_url.rstrip("/")
        self.model = settings.openai_model
        self.key = settings.openai_api_key
        self.timeout = settings.ai_timeout_seconds

    def _post(self, body: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        try:
            r = httpx.post(f"{self.base}/chat/completions", json=body, headers=headers, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise AIError(f"Could not reach {self.base}") from e
        if r.status_code >= 400:
            raise AIError(f"Provider returned HTTP {r.status_code}")
        return r.json()

    def generate_json(self, system: str, user: str, schema: dict, max_tokens: int = 8000) -> tuple[dict, dict]:
        body = dict(model=self.model, max_tokens=max_tokens, messages=[{"role": "system", "content": system + "\nReturn only a JSON object matching this schema:\n" + json.dumps(schema)},
                                                                       {"role": "user", "content": user}],
                    response_format={"type": "json_object"})
        data = self._post(body)
        text = data["choices"][0]["message"]["content"]
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1]), dict(provider="openai_compatible", model=data.get("model", self.model), fallback=False)

    def tool_chat(self, system: str, user: str, tools: list[dict], execute: Callable[[str, dict], Any], max_steps: int = 6) -> tuple[str, list[dict], dict]:
        fns = [dict(type="function", function=dict(name=t["name"], description=t["description"], parameters=t["input_schema"])) for t in tools]
        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        trace: list[dict] = []
        for _ in range(max_steps):
            data = self._post(dict(model=self.model, messages=messages, tools=fns))
            msg = data["choices"][0]["message"]
            messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                return (msg.get("content") or "").strip(), trace, dict(provider="openai_compatible", model=data.get("model", self.model))
            for call in calls:
                args = json.loads(call["function"].get("arguments") or "{}")
                try:
                    out = execute(call["function"]["name"], args)
                    trace.append(dict(tool=call["function"]["name"], input=args, output=out))
                    content = json.dumps(out, default=str)
                except Exception as exc:  # noqa: BLE001
                    trace.append(dict(tool=call["function"]["name"], input=args, error=str(exc)))
                    content = f"Error: {exc}"
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        raise AIError("Tool loop did not finish within the step limit.")


def get_provider(settings: Settings):
    if not settings.ai_configured:
        return None
    try:
        if settings.ai_provider == "anthropic":
            return ClaudeProvider(settings)
        if settings.ai_provider == "openai":
            return OpenAICompatibleProvider(settings)
    except Exception as exc:  # noqa: BLE001 - a misconfigured provider must not take the platform down
        log.warning("AI provider initialisation failed: %s", exc)
    return None


def provider_status(settings: Settings) -> dict:
    if settings.ai_provider == "none":
        return dict(mode="deterministic", provider=None, model=None, configured=False,
                    note="No AI provider configured. Memos and answers are composed deterministically from the evidence store.")
    model = settings.anthropic_model if settings.ai_provider == "anthropic" else settings.openai_model
    return dict(mode="llm" if settings.ai_configured else "deterministic", provider=settings.ai_provider, model=model, configured=settings.ai_configured,
                note=None if settings.ai_configured else "Provider selected but credentials/model missing; using deterministic mode.")
