"""User-facing messages for LLM failures (BYOT: the problem is usually the user's own key or quota)."""
from ..agent.llm import LLMRateLimited

MODEL_REJECTED = "Gemini rejected the request: pick another model in Settings"


def unavailable_msg(e: Exception) -> str:
    if isinstance(e, LLMRateLimited):
        return f"{e}. Wait a minute and try again."
    return "Gemini is unavailable right now, try again shortly"
