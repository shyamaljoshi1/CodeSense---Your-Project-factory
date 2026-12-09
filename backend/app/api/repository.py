"""POST /api/repository/ingest (GitHub URL as JSON or form, or ZIP upload) and GET .../status."""
from pathlib import Path
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from ..agent.byot import llm_config_for
from ..auth.deps import get_current_user, get_owned_repo
from ..config import get_settings
from ..db import get_db
from ..indexing import code_graph, store
from ..ingestion import pipeline
from ..ingestion.errors import IngestError
from ..ingestion.fetch_github import parse_github_url, validate_ref
from ..ingestion.zip_safe import validate_zip
from ..models import Repository, User
from ..schemas import IngestOut, ProjectRenameIn, StatusOut

router = APIRouter(prefix="/api/repository", tags=["repository"])
log = logging.getLogger(__name__)
MB = 1024 * 1024


class IngestUrlIn(BaseModel):
    github_url: str = Field(max_length=500)
    ref: str | None = Field(default=None, max_length=200)


INGEST_OPENAPI = {"requestBody": {"required": True, "content": {
    "application/json": {"schema": IngestUrlIn.model_json_schema()},
    "multipart/form-data": {"schema": {"type": "object", "properties": {
        "file": {"type": "string", "format": "binary", "description": "Repository .zip"},
        "github_url": {"type": "string"}, "ref": {"type": "string"}}}},
}}}


def project_name(source: str, ref: str | None = None) -> str:
    """One ingested repository = one project. github.com/owner/repo(.git) -> 'repo'; 'my-app.zip' -> 'my-app'."""
    base = source.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git").removesuffix(".zip").removesuffix(".ZIP")
    return (base or "project")[:150] + (f" @ {ref}" if ref else "")


async def _save_upload(upload: UploadFile, repo_id: str) -> Path:
    s = get_settings()
    if not (upload.filename or "").lower().endswith(".zip"):
        raise IngestError(415, "only .zip uploads are supported")
    dest = s.uploads_dir / f"{repo_id}.zip"
    written = 0
    with open(dest, "wb") as out:
        while block := await upload.read(1 << 20):
            written += len(block)
            if written > s.MAX_ZIP_MB * MB:                                          # Z1 (streamed)
                out.close()
                dest.unlink(missing_ok=True)
                raise IngestError(413, f"zip larger than {s.MAX_ZIP_MB} MB")
            out.write(block)
    return dest


@router.post("/ingest", response_model=IngestOut, status_code=status.HTTP_202_ACCEPTED,
             openapi_extra=INGEST_OPENAPI)
async def ingest(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = get_settings()
    ctype = request.headers.get("content-type", "")
    if int(request.headers.get("content-length") or 0) > (s.MAX_ZIP_MB + 1) * MB:
        raise HTTPException(413, f"upload larger than {s.MAX_ZIP_MB} MB")
    github_url = ref = None
    upload: UploadFile | None = None
    try:
        if ctype.startswith("application/json"):
            body = IngestUrlIn.model_validate(await request.json())
            github_url, ref = body.github_url, body.ref
        elif ctype.startswith("multipart/form-data"):
            form = await request.form()
            f = form.get("file")
            upload = f if isinstance(f, UploadFile) and f.filename else None
            github_url = (form.get("github_url") or None) if isinstance(form.get("github_url"), str) else None
            ref = form.get("ref") if isinstance(form.get("ref"), str) else None
        else:
            raise HTTPException(415, "use application/json or multipart/form-data")
    except ValidationError as e:
        raise HTTPException(422, e.errors())
    except ValueError:
        raise HTTPException(400, "malformed request body")

    if bool(github_url) == bool(upload):                                              # G10
        raise HTTPException(400, "provide exactly one of github_url or file")

    repo_id = str(uuid.uuid4())
    llm = llm_config_for(db, user.id)   # BYOT: images are read with the owner's Gemini key
    try:
        if github_url:
            clone_url, url_ref = parse_github_url(github_url)
            ref = validate_ref(ref or url_ref)
            repo = Repository(id=repo_id, owner_id=user.id, worker=pipeline.WORKER, source_type="github", source_ref=clone_url, ref=ref,
                              name=project_name(clone_url, ref))
            db.add(repo)
            db.commit()
            pipeline.submit(repo_id, github_url=clone_url, ref=ref, llm=llm)
        else:
            zip_path = await _save_upload(upload, repo_id)
            try:  # validate now: unsafe / corrupt ZIPs get 4xx immediately, not a failed job later
                validate_zip(zip_path, max_zip_mb=s.MAX_ZIP_MB, max_uncompressed_mb=s.MAX_UNCOMPRESSED_MB,
                             max_files=s.MAX_FILES)
            except IngestError:
                zip_path.unlink(missing_ok=True)
                raise
            repo = Repository(id=repo_id, owner_id=user.id, worker=pipeline.WORKER, source_type="zip", source_ref=upload.filename,
                              name=project_name(upload.filename or "upload.zip"))
            db.add(repo)
            db.commit()
            pipeline.submit(repo_id, zip_path=zip_path, llm=llm)
    except IngestError as e:
        raise HTTPException(e.status_code, e.message)
    return IngestOut(repo_id=repo_id, status="queued")


@router.get("/{repo_id}/status", response_model=StatusOut)
def get_status(repo_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = get_owned_repo(repo_id, db, user)
    return StatusOut(repo_id=r.id, name=r.name or project_name(r.source_ref, r.ref), status=r.status, stage=r.stage, progress=r.progress, detail=r.detail,
                     chunks_indexed=r.chunks_indexed or 0, source_type=r.source_type,
                     source_ref=r.source_ref, branch=r.ref, commit_sha=r.commit_sha, counts_by_type=r.counts or {},
                     skipped=r.skipped or {}, errors=r.errors or [])


@router.get("", response_model=list[StatusOut])
def list_repos(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Supporting endpoint for the UI: the current user's repositories."""
    rows = db.scalars(select(Repository).where(Repository.owner_id == user.id)
                      .order_by(Repository.created_at.desc())).all()
    return [get_status(r.id, db, user) for r in rows]


@router.patch("/{repo_id}", response_model=StatusOut)
def rename_project(repo_id: str, body: ProjectRenameIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    r = get_owned_repo(repo_id, db, user)
    r.name = body.name.strip()
    db.commit()
    return get_status(r.id, db, user)


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(repo_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Hard delete: the repository row, its chunks (with embeddings), image facts, graph edges, conversations
    and messages, plus the cloned/extracted files. A running ingestion job for it is stopped."""
    r = get_owned_repo(repo_id, db, user)
    pipeline.cancel(r.id)
    counts = store.delete_repo(db, r.id)
    pipeline.remove_files(r.id)
    code_graph.load_graph.cache_clear()
    code_graph.file_graph.cache_clear()
    log.info("user %s deleted project %s: %s", user.id, r.id[:8], counts)


# ---------------- Images (UI picker for cross-modal analysis + thumbnails) ----------------
RASTER_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


@router.get("/{repo_id}/images")
def list_images(repo_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Image chunks of the repository with the vision facts extracted so far (kind, summary, components)."""
    from ..agent import tools
    r = get_owned_repo(repo_id, db, user)
    out = []
    for c in tools.tool_list_images(db, r.id, k=500):
        facts = tools.get_image_facts(db, r.id, c) or {}
        out.append({"path": c.path, "kind": facts.get("kind"), "summary": facts.get("summary"),
                    "components": len(facts.get("components", [])), "edges": len(facts.get("edges", [])),
                    "has_facts": bool(facts), "referenced_from": (c.extra or {}).get("referenced_from", [])})
    return out


@router.get("/{repo_id}/image")
def get_image(repo_id: str, path: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Raw bytes of a raster image in the repository (path-confined; SVG is never served: edge case F15)."""
    from fastapi.responses import Response

    from ..agent import tools
    r = get_owned_repo(repo_id, db, user)
    mime = RASTER_MIME.get(Path(path).suffix.lower())
    if not mime:
        raise HTTPException(415, "only PNG/JPG/WEBP images are served")
    try:
        fp = tools.safe_path(tools.repo_root(db, r.id), path)
    except ValueError:
        raise HTTPException(404, "image not found")
    return Response(fp.read_bytes(), media_type=mime, headers={"X-Content-Type-Options": "nosniff"})
