"""Edge cases G1, G2, G3."""
import pytest

from backend.app.ingestion.errors import IngestError
from backend.app.ingestion.fetch_github import parse_github_url, validate_ref


@pytest.mark.parametrize("url", [
    "https://github.com/paperless-ngx/paperless-ngx",
    "https://github.com/paperless-ngx/paperless-ngx/",
    "https://github.com/paperless-ngx/paperless-ngx.git",
])
def test_valid(url):
    clone, ref = parse_github_url(url)
    assert clone == "https://github.com/paperless-ngx/paperless-ngx.git" and ref is None


def test_tree_ref():
    assert parse_github_url("https://github.com/a/b/tree/dev")[1] == "dev"


@pytest.mark.parametrize("url", [
    "http://github.com/a/b", "https://gitlab.com/a/b", "git@github.com:a/b.git", "file:///etc/passwd",
    "https://github.com/a", "https://github.com.evil.com/a/b", "https://github.com/a/b?x=1", "https://github.com/../b",
    "ssh://github.com/a/b",
])
def test_invalid(url):
    with pytest.raises(IngestError):
        parse_github_url(url)


@pytest.mark.parametrize("ref", ["--upload-pack=x", "a..b", "a b"])
def test_bad_ref(ref):
    with pytest.raises(IngestError):
        validate_ref(ref)
