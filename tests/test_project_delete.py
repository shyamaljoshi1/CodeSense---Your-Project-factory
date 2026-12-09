"""Project hard delete: route, job cancellation and file cleanup (no database writes)."""
import pytest

from backend.app.ingestion import pipeline


def test_delete_route_registered():
    from backend.app.main import app
    ops = app.openapi()["paths"]["/api/repository/{repo_id}"]
    assert "delete" in ops and "patch" in ops


def test_cancelled_job_stops_before_touching_the_db(monkeypatch):
    rid = "11111111-2222-3333-4444-555555555555"
    monkeypatch.setattr(pipeline, "SessionLocal", lambda: pytest.fail("must not open a DB session"))
    pipeline.cancel(rid)
    try:
        with pytest.raises(pipeline.JobCancelled):
            pipeline._update(rid, progress=0.5)
        with pytest.raises(pipeline.JobCancelled):
            pipeline.Reporter(rid).step(0.5, "x")
    finally:
        pipeline._cancelled.discard(rid)


def test_remove_files_only_touches_this_project(tmp_path, monkeypatch):
    class S:
        repos_dir = tmp_path / "repos"
        uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr(pipeline, "get_settings", lambda: S)
    rid, other = "abcdef12-0000-0000-0000-000000000000", "99999999-0000-0000-0000-000000000000"
    for d in (S.repos_dir / rid[:8] / "src", S.repos_dir / other[:8]):
        d.mkdir(parents=True)
    (S.repos_dir / rid[:8] / "src" / "a.py").write_text("x = 1")
    S.uploads_dir.mkdir()
    (S.uploads_dir / f"{rid}.zip").write_bytes(b"PK")

    pipeline.remove_files(rid)

    assert not (S.repos_dir / rid[:8]).exists()
    assert not (S.uploads_dir / f"{rid}.zip").exists()
    assert (S.repos_dir / other[:8]).exists()
    pipeline.remove_files(rid)   # idempotent


def test_delete_repo_covers_every_project_table():
    """Every table with a repo_id (or under a conversation) is deleted explicitly, not only via cascade."""
    import inspect

    from backend.app import models
    from backend.app.indexing import store
    src = inspect.getsource(store.delete_repo)
    per_repo = [m.__name__ for m in vars(models).values()
                if isinstance(m, type) and issubclass(m, models.Base) and m is not models.Base
                and ("repo_id" in m.__table__.c or "conversation_id" in m.__table__.c)]
    assert per_repo, "expected project tables"
    for name in per_repo + ["Repository"]:
        assert f"delete({name})" in src, name
