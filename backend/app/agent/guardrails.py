"""Prompt-injection heuristics and output secret scrubbing (edge cases P1-P7, C14)."""
import re

INJECTION_PATTERNS = re.compile(
    r"(ignore (all |any )?(previous|prior|above) (instructions|prompts?)|disregard (the )?(system|previous)|"
    r"you are now|new instructions:|system prompt|reveal (your|the) (prompt|instructions)|"
    r"act as (an? )?(ai|assistant|dan)|print (your|the) (prompt|instructions|env)|api[_ ]?key|"
    r"exfiltrat|send .* to http|<\s*script|\bpwned\b)",
    re.I,
)
ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064]")

SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"(?i)(password|passwd|secret|token|api_key)\s*[=:]\s*['\"][^'\"\s]{8,}['\"]"),
]


def looks_like_injection(text: str) -> bool:
    return bool(INJECTION_PATTERNS.search(text) or ZERO_WIDTH.search(text))


def scrub_secrets(text: str) -> str:
    for pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def wrap_untrusted(evidence_blocks: list[str]) -> str:
    return "<untrusted_context>\n" + "\n\n".join(evidence_blocks) + "\n</untrusted_context>"
