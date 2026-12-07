"""Gemini through its OpenAI-compatible endpoint (openai SDK). Retries with backoff + timeout (edge case C13)."""
import base64
import json
import time
from functools import lru_cache

from openai import APIStatusError, OpenAI

from ..config import get_settings


class LLMUnavailable(Exception):
    pass


class LLMBadRequest(Exception):
    """4xx other than 429: retrying will not help (bad model name, unsupported parameter, bad key)."""


@lru_cache
def _client() -> OpenAI:
    s = get_settings()
    return OpenAI(base_url=s.LLM_BASE_URL, api_key=s.LLM_API_KEY or "none", timeout=s.LLM_TIMEOUT_S, max_retries=0)


def chat(messages: list[dict], *, fast: bool = False, json_mode: bool = False, model: str | None = None,
         max_tokens: int = 1200, temperature: float = 0.1) -> str:
    s = get_settings()
    kwargs = {"model": model or (s.LLM_FAST_MODEL if fast else s.LLM_MODEL), "messages": messages,
              "temperature": temperature, "max_tokens": max_tokens}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    last = None
    for attempt, wait in enumerate((2, 8, 20)):  # Gemini free tier is per-minute rate limited
        try:
            r = _client().chat.completions.create(**kwargs)
            return r.choices[0].message.content or ""
        except APIStatusError as e:
            if 400 <= e.status_code < 500 and e.status_code != 429:
                raise LLMBadRequest(f"{e.status_code}: {str(e)[:300]}")
            last = e
            if attempt < 2:
                time.sleep(wait)
            continue
        except Exception as e:  # timeout / connection
            last = e
            if attempt < 2:
                time.sleep(wait)
    raise LLMUnavailable(str(last))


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
                     max_tokens=1500, temperature=0)
