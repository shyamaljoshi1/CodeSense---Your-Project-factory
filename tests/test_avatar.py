"""Avatars: random first pick, validated choice, route registered (no database writes)."""
import pytest
from pydantic import ValidationError

from backend.app.auth.routes import random_avatar
from backend.app.schemas import AVATAR_COUNT, ProfileIn


def test_random_avatar_in_range_and_varied():
    picks = {random_avatar() for _ in range(500)}
    assert picks <= set(range(1, AVATAR_COUNT + 1))
    assert len(picks) > 1


@pytest.mark.parametrize("bad", [0, AVATAR_COUNT + 1, -3])
def test_profile_rejects_unknown_avatar(bad):
    with pytest.raises(ValidationError):
        ProfileIn(avatar=bad)


def test_profile_accepts_every_avatar():
    assert [ProfileIn(avatar=n).avatar for n in range(1, AVATAR_COUNT + 1)] == list(range(1, AVATAR_COUNT + 1))


def test_me_patch_route_and_avatar_files():
    from pathlib import Path

    from backend.app.main import app
    ops = app.openapi()["paths"]["/api/auth/me"]
    assert {"get", "patch"} <= set(ops)
    public = Path(__file__).resolve().parents[1] / "frontend" / "web" / "public" / "avatars"
    assert all((public / f"{n}.webp").is_file() for n in range(1, AVATAR_COUNT + 1))


def test_handles_list_and_random_handle():
    from backend.app.auth.routes import random_handle
    from backend.app.schemas import HANDLES
    assert len(HANDLES) == 30 and len(set(HANDLES)) == 30
    assert all(len(h) <= 40 for h in HANDLES)          # fits users.handle varchar(40)
    picks = {random_handle() for _ in range(300)}
    assert picks <= set(HANDLES) and len(picks) > 1


def test_handle_cannot_be_changed_via_profile():
    with pytest.raises(ValidationError):
        ProfileIn(avatar=1, handle="My Own Name")
