"""FastAPI entry point. Swagger UI: /docs"""
import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .agent.byot import LLMKeyInvalid, LLMKeyMissing
from .api import analyze, chat, conversations, repository, settings as settings_api, tests_gen
from .auth import routes as auth_routes
from .config import get_settings
from .db import init_db
from .indexing.embedder import warm_up
from .ingestion.pipeline import mark_interrupted_jobs



def _setup_logging() -> None:
    """App logs (backend.app.* and codesense) to the console with timestamps, independent of uvicorn's config."""
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S"))
    for name in ("backend", "codesense"):
        lg = logging.getLogger(name)
        if not lg.handlers:
            lg.addHandler(handler)
        lg.setLevel(logging.INFO)
        lg.propagate = False
    for noisy in ("httpx", "httpcore", "openai", "sentence_transformers", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


_setup_logging()
log = logging.getLogger("codesense")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.assert_secure()
    settings.repos_dir.mkdir(parents=True, exist_ok=True)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    mark_interrupted_jobs()  # edge case O1
    if not settings.KEY_ENCRYPTION_SECRET:
        log.warning("KEY_ENCRYPTION_SECRET is not set: users' Gemini keys are encrypted with a key derived "
                    "from JWT_SECRET. Set a dedicated secret before deploying.")
    if settings.ALLOW_SERVER_LLM_KEY:
        log.warning("ALLOW_SERVER_LLM_KEY=true: users without their own key use the server Gemini key")
    log.info("loading embedding model %s ...", settings.EMBED_MODEL)
    await asyncio.to_thread(warm_up)  # load before serving: no first-use import inside ingest threads
    log.info("embedding model ready")
    yield


app = FastAPI(title="CodeSense API", version="0.1.0",
              description="Multimodal Agentic RAG software-engineering assistant", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().CORS_ORIGINS.split(",") if o.strip()],
    allow_methods=["*"], allow_headers=["*"],
)


@app.exception_handler(LLMKeyMissing)
async def llm_key_missing_handler(_: Request, exc: LLMKeyMissing):
    """BYOT: the user has not saved a Gemini key yet. 428 + code so the UI can send them to Settings."""
    return JSONResponse(status_code=428, content={"detail": str(exc), "code": "llm_key_missing"})


@app.exception_handler(LLMKeyInvalid)
async def llm_key_invalid_handler(_: Request, exc: LLMKeyInvalid):
    return JSONResponse(status_code=400, content={"detail": str(exc), "code": "llm_key_invalid"})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        field = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query", "path"))
        msgs.append(f"{field}: {e.get('msg')}" if field else str(e.get("msg")))
    return JSONResponse(status_code=422, content={"detail": "; ".join(msgs) or "validation error",
                                                  "errors": jsonable_encoder(exc.errors())})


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
app.include_router(conversations.router)
app.include_router(analyze.router)
app.include_router(tests_gen.router)
app.include_router(settings_api.router)
