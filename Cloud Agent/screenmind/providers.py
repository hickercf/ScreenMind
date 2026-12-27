"""Small provider boundary: deterministic demo or a resilient GLM/OpenAI-compatible API."""
import asyncio
import json
import re
import time
import httpx
from .store import encode


_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class ProviderError(Exception):
    """Sanitized error safe to show in the console; never includes credentials or bodies."""


def normalize_assistant_message(message):
    """Normalize GLM / DeepSeek / OpenAI-compatible tool-call envelopes safely."""
    if not isinstance(message, dict):
        raise ValueError("Invalid message")
    cleaned = {k: v for k, v in message.items() if k in {"role", "content", "tool_calls", "reasoning_content"}}
    cleaned.setdefault("role", "assistant")
    raw_calls = cleaned.get("tool_calls")
    if raw_calls is not None:
        if not isinstance(raw_calls, list):
            raise ValueError("tool_calls must be a list")
        normalized_calls = []
        for idx, call in enumerate(raw_calls):
            if not isinstance(call, dict):
                raise ValueError("tool_call entry must be an object")
            fn = call.get("function")
            if not isinstance(fn, dict):
                raise ValueError("tool_call missing function object")
            call_id = call.get("id")
            if not isinstance(call_id, str) or not call_id.strip():
                call_id = f"call_{idx + 1}"
            name = fn.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("tool_call missing function name")
            args = fn.get("arguments", "{}")
            if isinstance(args, dict):
                args = encode(args)
            elif args is None:
                args = "{}"
            elif isinstance(args, str):
                stripped = args.strip()
                if match := _FENCE_RE.fullmatch(stripped):
                    stripped = match.group(1).strip()
                args = stripped or "{}"
            else:
                raise ValueError("Invalid tool_call arguments type")
            normalized_calls.append({
                "id": call_id,
                "type": call.get("type") or "function",
                "function": {"name": name.strip(), "arguments": args},
            })
        cleaned["tool_calls"] = normalized_calls
    return cleaned


class MockProvider:
    mode = "mock"

    def __init__(self, delay=0.35, registry=None):
        from .agents import Registry
        self.delay = delay
        self.registry = registry or Registry()

    async def complete(self, messages, tools, **_options):
        await asyncio.sleep(self.delay)
        context = json.loads(messages[1]["content"])
        return self.registry.get(context.get("subagent_id", "information")).mock_reply(messages)

    @staticmethod
    def call(name, arguments):
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "demo_" + name, "type": "function",
            "function": {"name": name, "arguments": encode(arguments)},
        }]}

    async def close(self):
        pass


_RETRYABLE_ZHIPU_CODES = {"1302", "1303", "1305"}


def _is_retryable_error_response(response) -> bool:
    if response.status_code in {429, 500, 502, 503, 504}:
        return True
    if response.status_code in {400, 403}:
        try:
            err = response.json().get("error")
            if isinstance(err, dict) and str(err.get("code", "")) in _RETRYABLE_ZHIPU_CODES:
                return True
        except Exception:
            pass
    return False


class CompatibleProvider:
    mode = "openai-compatible"

    def __init__(self, settings, transport=None):
        self.settings = settings
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.model_timeout, connect=10),
            limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
            follow_redirects=False, transport=transport,
        )
        self.last_stats = {}

    def _build_payload(self, model, messages, tools, *, max_tokens=4096):
        payload = {
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "stream": False,
            "max_tokens": max_tokens,
            "temperature": 0.1,
        }
        model_low = (model or "").lower()
        if getattr(self.settings, "disable_thinking", False) or (model_low.startswith("glm-5") and "flash" in model_low):
            payload["thinking"] = {"type": "disabled"}
        return payload

    async def _post_once(self, base_url, model, model_key, messages, tools, *, read_timeout=None, retries=3, max_tokens=4096):
        payload = self._build_payload(model, messages, tools, max_tokens=max_tokens)
        request_options = {}
        if read_timeout is not None:
            request_options["timeout"] = httpx.Timeout(self.settings.model_timeout, connect=10, read=read_timeout)
        started = time.monotonic()
        timeout_attempts = 0
        for attempt in range(retries):
            try:
                response = await self.client.post(
                    base_url + "/chat/completions", json=payload,
                    headers={"Authorization": "Bearer " + model_key},
                    **request_options,
                )
                if _is_retryable_error_response(response) and attempt < retries - 1:
                    await asyncio.sleep(0.5 * 2 ** attempt)
                    continue
                if response.status_code >= 300:
                    raise ProviderError(f"模型服务返回 HTTP {response.status_code}，请检查配置或稍后重试")
                data = response.json()
                message = normalize_assistant_message(data["choices"][0]["message"])
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                self.last_stats = {
                    "model": model,
                    "elapsed_ms": round((time.monotonic() - started) * 1000),
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                }
                return message
            except httpx.TimeoutException:
                timeout_attempts += 1
                # Avoid burning full task_timeout on repeated slow read timeouts when failover or extended budget is active.
                if attempt == retries - 1 or read_timeout is not None or (timeout_attempts >= 1 and getattr(self.settings, "fallback_model", "")):
                    raise ProviderError("模型连接失败或超时，已达到重试上限") from None
                await asyncio.sleep(0.5 * 2 ** attempt)
            except httpx.TransportError:
                if attempt == retries - 1:
                    raise ProviderError("模型连接失败或超时，已达到重试上限") from None
                await asyncio.sleep(0.5 * 2 ** attempt)
            except (ValueError, KeyError, IndexError, TypeError):
                raise ProviderError("模型响应格式不符合 Chat Completions 协议") from None
        raise ProviderError("模型请求失败")

    async def complete(self, messages, tools, *, read_timeout=None, max_tokens=4096):
        try:
            return await self._post_once(
                self.settings.base_url, self.settings.model, self.settings.model_key,
                messages, tools, read_timeout=read_timeout, retries=3, max_tokens=max_tokens,
            )
        except ProviderError:
            fb_model = getattr(self.settings, "fallback_model", "")
            fb_url = getattr(self.settings, "fallback_base_url", "") or self.settings.base_url
            fb_key = getattr(self.settings, "fallback_model_key", "") or self.settings.model_key
            if fb_url and fb_model and fb_key:
                result = await self._post_once(
                    fb_url, fb_model, fb_key, messages, tools,
                    read_timeout=read_timeout, retries=2, max_tokens=max_tokens,
                )
                self.last_stats["failover"] = True
                return result
            raise

    async def close(self):
        await self.client.aclose()
