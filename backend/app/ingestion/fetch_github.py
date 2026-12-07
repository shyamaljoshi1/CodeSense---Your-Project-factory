"""Validate a public GitHub URL and shallow-clone it. Never prompts for credentials."""
import os
import re
import subprocess
from pathlib import Path

from .errors import IngestError

# owner: 1-39 chars [A-Za-z0-9-]; repo: [A-Za-z0-9._-]
GITHUB_RE = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/(?P<repo>[A-Za-z0-9._-]{1,100}?)"
    r"(?:\.git)?(?:/tree/(?P<ref>[A-Za-z0-9._/-]{1,200}))?/?$"
)
REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")


def parse_github_url(url: str) -> tuple[str, str | None]:
    """Return (normalised clone URL, ref from /tree/<ref> or None). Edge cases G1, G2, G3."""
    m = GITHUB_RE.match(url.strip())
    if not m or m.group("repo") in {".", ".."}:
        raise IngestError(400, "invalid GitHub URL: expected https://github.com/<owner>/<repo>")
    return f"https://github.com/{m.group('owner')}/{m.group('repo')}.git", m.group("ref")


def validate_ref(ref: str | None) -> str | None:
    if ref is None or ref == "":
        return None
    if not REF_RE.match(ref) or ref.startswith("-") or ".." in ref:
        raise IngestError(400, "invalid ref")
    return ref


def clone(url: str, dest: Path, ref: str | None, timeout_s: int) -> str:
    """Shallow clone; returns the commit SHA. Raises IngestError on failure (G4, G5, G6, G9)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", "GIT_ASKPASS": "echo"}
    cmd = ["git", "clone", "--depth", "1", "--single-branch", "--no-recurse-submodules"]
    if ref:
        cmd += ["--branch", ref]
    cmd += ["--", url, str(dest)]
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise IngestError(504, f"git clone timed out after {timeout_s}s")
    if r.returncode != 0:
        err = r.stderr.lower()
        if "not found" in err or "could not read username" in err or "authentication" in err:
            raise IngestError(404, "repository not found or not public")
        if "remote branch" in err and "not found" in err:
            raise IngestError(404, f"ref not found: {ref}")
        raise IngestError(502, "git clone failed: " + r.stderr.strip()[-300:])
    sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
    return sha.stdout.strip()
