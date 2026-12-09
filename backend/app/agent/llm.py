"""Gemini through its OpenAI-compatible endpoint (openai SDK). Retries with backoff + timeout (edge case C13).
BYOT: the API key and models come from the active user's config (agent/byot.py), never from a global."""
import base64
import json
import logging
import time
from functools import lru_cache

from openai import APIStatusError, OpenAI

from ..config import get_settings
from .byot import LLMKeyInvalid, current

log = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    pass


class LLMRateLimited(LLMUnavailable):
    """429 after all attempts: the caller should stop sending requests for a while."""


class LLMBadRequest(Exception):
    """4xx other than 429: retrying will not help (bad model name, unsupported parameter, bad key)."""


@lru_cache(maxsize=256)
def _client_for(api_key: str, timeout: float) -> OpenAI:
    """One HTTP client per user key (connection reuse); the cache lives in memory only."""
    return OpenAI(base_url=get_settings().LLM_BASE_URL, api_key=api_key, timeout=timeout, max_retries=0)


def _client() -> OpenAI:
    return _client_for(current().api_key, float(get_settings().LLM_TIMEOUT_S))


def _is_key_error(e: APIStatusError) -> bool:
    text = str(e).lower()
    return e.status_code in (401, 403) or (e.status_code == 400 and ("api key" in text or "api_key" in text))


def _key_invalid(e: APIStatusError) -> LLMKeyInvalid:
    return LLMKeyInvalid(f"Google rejected your Gemini API key ({e.status_code}). Update it in Settings.")


def chat(messages: list[dict], *, fast: bool = False, json_mode: bool = False, model: str | None = None,
         max_tokens: int = 1200, temperature: float = 0.1, attempts: int = 3) -> str:
    """Up to 3 attempts. 429/5xx: back off and retry. Timeout/connection error: retry once on the fast
    model (a hanging model rarely recovers within seconds), so the user waits ~2x timeout at most."""
    s, cfg = get_settings(), current()
    model_now = model or (cfg.fast_model if fast else cfg.model)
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
            r = _client().chat.completions.create(model=model_now, **kwargs)
            return r.choices[0].message.content or ""
        except APIStatusError as e:
            if _is_key_error(e):
                raise _key_invalid(e)
            if 400 <= e.status_code < 500 and e.status_code != 429:
                raise LLMBadRequest(f"{e.status_code} from {model_now}: {str(e)[:300]}")
            last = e
        except Exception as e:  # timeout / connection
            last, timeouts = e, timeouts + 1
            if timeouts >= 2:
                break
            if model_now != cfg.fast_model:
                log.warning("LLM %s timed out; falling back to %s", model_now, cfg.fast_model)
                model_now = cfg.fast_model
                continue
        if attempt < len(waits) - 1:
            time.sleep(wait)
    if isinstance(last, APIStatusError) and last.status_code == 429:
        raise LLMRateLimited(f"429: your Gemini key hit its rate limit on {model_now}")
    raise LLMUnavailable(str(last))


def chat_stream(messages: list[dict], *, max_tokens: int = 1200, temperature: float = 0.1):
    """Yield the answer as text deltas. If streaming fails before the first token, fall back to chat()
    (retries + fast-model fallback) and yield its whole answer at once; a failure mid-stream is raised."""
    s, cfg = get_settings(), current()
    if s.LLM_TEMPERATURE is not None:
        temperature = s.LLM_TEMPERATURE
    started = False
    try:
        stream = _client().chat.completions.create(model=cfg.model, messages=messages, temperature=temperature,
                                                   max_tokens=max_tokens + 2048, stream=True)
        for ev in stream:
            delta = ev.choices[0].delta.content if ev.choices else None
            if delta:
                started = True
                yield delta
    except APIStatusError as e:
        if started:
            raise LLMUnavailable(str(e))
        if _is_key_error(e):
            raise _key_invalid(e)
        if 400 <= e.status_code < 500 and e.status_code != 429:
            raise LLMBadRequest(f"{e.status_code} from {cfg.model}: {str(e)[:300]}")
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
    return chat_json([{"role": "user", "content": content}], model=current().vision_model,
                     max_tokens=1500, temperature=0, attempts=1)  # ingestion never waits on retries


def verify_key(api_key: str, model: str | None = None, timeout: float = 30.0) -> tuple[list[str], str]:
    """Check a Gemini key: list its models, then make one tiny call with the chosen (or default) model.
    Returns (chat models available to the key, model verified). Raises LLMKeyInvalid, LLMBadRequest
    (model not usable with this key) or LLMUnavailable (Google unreachable / rate limited)."""
    from .byot import chat_models, default_model
    client = OpenAI(base_url=get_settings().LLM_BASE_URL, api_key=api_key, timeout=timeout, max_retries=0)
    try:
        models = chat_models([m.id for m in client.models.list()])
    except APIStatusError as e:
        if _is_key_error(e):
            raise _key_invalid(e)
        raise LLMUnavailable(f"Google returned {e.status_code} while listing models")
    except Exception as e:
        raise LLMUnavailable(f"could not reach Google: {type(e).__name__}")
    chosen = model or default_model(models)
    if not chosen:
        raise LLMBadRequest("this key has no Gemini chat models available")
    if model and model not in models:
        raise LLMBadRequest(f"model '{model}' is not available for this key")
    try:
        client.chat.completions.create(model=chosen, messages=[{"role": "user", "content": "Reply with: ok"}],
                                       max_tokens=512)
    except APIStatusError as e:
        if _is_key_error(e):
            raise _key_invalid(e)
        if e.status_code == 429:
            raise LLMRateLimited(f"429: your Gemini key is rate limited right now (model {chosen})")
        raise LLMBadRequest(f"model '{chosen}' rejected the test call ({e.status_code}); pick another model")
    except Exception as e:
        raise LLMUnavailable(f"model '{chosen}' did not answer the test call ({type(e).__name__}); "
                             "try again or pick another model")
    return models, chosen
