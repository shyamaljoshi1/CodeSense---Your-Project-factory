"""FastAPI entry point. Swagger UI: /docs"""
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import analyze, chat, repository, tests_gen
from .auth import routes as auth_routes
from .config import get_settings
from .db import init_db
from .ingestion.pipeline import mark_interrupted_jobs

log = logging.getLogger("codesense")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.assert_secure()
    settings.repos_dir.mkdir(parents=True, exist_ok=True)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    mark_interrupted_jobs()  # edge case O1
    yield


app = FastAPI(title="CodeSense API", version="0.1.0",
              description="Multimodal Agentic RAG software-engineering assistant", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().CORS_ORIGINS.split(",") if o.strip()],
    allow_methods=["*"], allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "validation error", "errors": exc.errors()})


@app.exception_handler(Exception)
async def unhandled_handler(_: Request, exc: Exception):  # edge case O2
    request_id = uuid.uuid4().hex[:12]
    log.exception("unhandled error request_id=%s", request_id)
    return JSONResponse(status_code=500, content={"detail": "internal error", "request_id": request_id})


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


app.include_router(auth_routes.router)
app.include_router(repository.router)
app.include_router(chat.router)
app.include_router(analyze.router)
app.include_router(tests_gen.router)
