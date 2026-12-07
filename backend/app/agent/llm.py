"""Gemini through its OpenAI-compatible endpoint (openai SDK). Retries with backoff + timeout (edge case C13)."""
import base64
import json
import logging
import time
from functools import lru_cache

from openai import APIStatusError, OpenAI

from ..config import get_settings

log = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    pass


class LLMRateLimited(LLMUnavailable):
    """429 after all attempts: the caller should stop sending requests for a while."""


class LLMBadRequest(Exception):
    """4xx other than 429: retrying will not help (bad model name, unsupported parameter, bad key)."""


@lru_cache
def _client() -> OpenAI:
    s = get_settings()
    return OpenAI(base_url=s.LLM_BASE_URL, api_key=s.LLM_API_KEY or "none", timeout=s.LLM_TIMEOUT_S, max_retries=0)


def chat(messages: list[dict], *, fast: bool = False, json_mode: bool = False, model: str | None = None,
         max_tokens: int = 1200, temperature: float = 0.1, attempts: int = 3) -> str:
    """Up to 3 attempts. 429/5xx: back off and retry. Timeout/connection error: retry once on the fast
    model (a hanging model rarely recovers within seconds), so the user waits ~2x timeout at most."""
    s = get_settings()
    current = model or (s.LLM_FAST_MODEL if fast else s.LLM_MODEL)
    if s.LLM_TEMPERATURE is not None:
        temperature = s.LLM_TEMPERATURE
    kwargs = {"messages": messages, "temperature": temperature,
              "max_tokens": max_tokens + 2048}  # thinking models spend part of the budget on reasoning
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    last, timeouts = None, 0
    waits = (2, 8, 20)[:max(1, attempts)]
    for attempt, wait in enumerate(waits):  # Gemini free tier is per-minute rate limited
        try:
            r = _client().chat.completions.create(model=current, **kwargs)
            return r.choices[0].message.content or ""
        except APIStatusError as e:
            if 400 <= e.status_code < 500 and e.status_code != 429:
                raise LLMBadRequest(f"{e.status_code} from {current}: {str(e)[:300]}")
            last = e
        except Exception as e:  # timeout / connection
            last, timeouts = e, timeouts + 1
            if timeouts >= 2:
                break
            if current != s.LLM_FAST_MODEL:
                log.warning("LLM %s timed out; falling back to %s", current, s.LLM_FAST_MODEL)
                current = s.LLM_FAST_MODEL
                continue
        if attempt < len(waits) - 1:
            time.sleep(wait)
    if isinstance(last, APIStatusError) and last.status_code == 429:
        raise LLMRateLimited(f"429 too many requests from {current}")
    raise LLMUnavailable(str(last))


def chat_stream(messages: list[dict], *, max_tokens: int = 1200, temperature: float = 0.1):
    """Yield the answer as text deltas. If streaming fails before the first token, fall back to chat()
    (retries + fast-model fallback) and yield its whole answer at once; a failure mid-stream is raised."""
    s = get_settings()
    if s.LLM_TEMPERATURE is not None:
        temperature = s.LLM_TEMPERATURE
    started = False
    try:
        stream = _client().chat.completions.create(model=s.LLM_MODEL, messages=messages, temperature=temperature,
                                                   max_tokens=max_tokens + 2048, stream=True)
        for ev in stream:
            delta = ev.choices[0].delta.content if ev.choices else None
            if delta:
                started = True
                yield delta
    except APIStatusError as e:
        if started:
            raise LLMUnavailable(str(e))
        if 400 <= e.status_code < 500 and e.status_code != 429:
            raise LLMBadRequest(f"{e.status_code} from {s.LLM_MODEL}: {str(e)[:300]}")
        yield chat(messages, max_tokens=max_tokens, temperature=temperature)
    except Exception as e:  # timeout / connection
        if started:
            raise LLMUnavailable(str(e))
        log.warning("LLM stream failed (%s); falling back to non-streaming", e)
        yield chat(messages, max_tokens=max_tokens, temperature=temperature)


def chat_json(messages: list[dict], **kw) -> dict:
    try:
        raw = chat(messages, json_mode=True, **kw)
    except LLMBadRequest:  # endpoint/model without JSON mode: ask for JSON in plain text instead
        raw = chat(messages, json_mode=False, **kw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start:end + 1])
        raise


def vision_json(prompt: str, image_bytes: bytes, mime: str, context: str = "") -> dict:
    """Send one image + instructions to the vision model and parse its JSON answer."""
    data_uri = f"data:{mime};base64,{base64.b64encode(image_bytes).decode()}"
    content = [{"type": "text", "text": prompt + (f"\n\nContext from the repository docs (untrusted):\n{context}" if context else "")},
               {"type": "image_url", "image_url": {"url": data_uri}}]
    return chat_json([{"role": "user", "content": content}], model=get_settings().VLM_MODEL,
                     max_tokens=1500, temperature=0, attempts=1)  # ingestion never waits on retries
