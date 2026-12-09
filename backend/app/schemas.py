"""Shared contracts (frozen at 0:15): Chunk, Citation, and request/response models."""
import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Modality(str, Enum):
    code = "code"
    doc = "doc"
    config = "config"
    pdf = "pdf"
    image = "image"
    openapi = "openapi"
    sql = "sql"
    log = "log"
    test_report = "test_report"


class ChunkIn(BaseModel):
    """What every parser returns. `id` and `search_text` are filled by the indexer."""
    path: str
    modality: Modality
    text: str
    language: str | None = None
    symbol: str | None = None
    symbol_type: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    page: int | None = None
    image_ref: str | None = None
    heading: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class Citation(BaseModel):
    id: int
    path: str
    modality: Modality
    start_line: int | None = None
    end_line: int | None = None
    symbol: str | None = None
    page: int | None = None
    image_ref: str | None = None

    def label(self) -> str:
        if self.modality == Modality.image:
            return f"img:{self.image_ref or self.path}"
        if self.page:
            return f"{self.path}#p{self.page}"
        if self.start_line:
            return f"{self.path}:L{self.start_line}-L{self.end_line}"
        return self.path


class Evidence(BaseModel):
    id: int
    chunk_id: str
    citation: Citation
    snippet: str
    score: float = 0.0
    source_tool: str = "hybrid_search"
    injection_flag: bool = False


# ---------- Auth ----------
PASSWORD_MIN = 8
_UPPER = re.compile(r"[A-Z]")
_SPECIAL = re.compile(r"[^A-Za-z0-9\s]")


def password_problems(pw: str) -> list[str]:
    """Registration password policy, mirrored live in the React sign-up form."""
    problems = []
    if len(pw) < PASSWORD_MIN:
        problems.append(f"at least {PASSWORD_MIN} characters")
    if not _UPPER.search(pw):
        problems.append("one uppercase letter")
    if not _SPECIAL.search(pw):
        problems.append("one special character")
    return problems


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("name is required")
        return v

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:  # edge case A12
        return v.lower()

    @field_validator("password")
    @classmethod
    def strong(cls, v: str) -> str:
        problems = password_problems(v)
        if problems:
            raise ValueError("password needs " + ", ".join(problems))
        return v


AVATAR_COUNT = 9   # web/public/avatars/1.webp .. 9.webp
# Display names shown in the app instead of the email. Assigned at random once; users cannot change them.
HANDLES = (
    "Prompt Whisperer", "Token Tamer", "Neural Nomad", "Model Maverick", "Vector Voyager", "Context Crafter",
    "Latent Legend", "Tensor Trailblazer", "Agent Architect", "Inference Ace", "Kernel Knight", "Stack Surfer",
    "Cloud Sculptor", "Docker Drifter", "Git Guardian", "Kubernetes Captain", "API Alchemist", "Pipeline Pilot",
    "Latency Slayer", "Runtime Ranger", "Byte Bandit", "Pixel Pioneer", "Cipher Seeker", "Logic Luminary",
    "Quantum Quirk", "Cache Collector", "Bug Buster", "Terminal Titan", "Synth Sage", "Zero-Day Zen",
)


class UserOut(BaseModel):
    id: int
    email: str
    name: str | None = None
    avatar: int | None = None
    handle: str | None = None


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")   # "handle" (or anything else) is rejected: 422
    avatar: int = Field(ge=1, le=AVATAR_COUNT)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


# ---------- Repository ----------
class IngestOut(BaseModel):
    repo_id: str
    status: str


class StatusOut(BaseModel):
    repo_id: str
    name: str | None = None            # project name: one ingested repository = one project
    status: str
    stage: str
    progress: float
    detail: str | None = None
    chunks_indexed: int = 0
    source_type: str
    source_ref: str
    branch: str | None = None
    commit_sha: str | None
    counts_by_type: dict[str, int]
    skipped: dict[str, int]
    errors: list[dict[str, Any]]


# ---------- Chat / Analyze / Tests ----------
class ChatIn(BaseModel):
    repo_id: str
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=20)
    conversation_id: str | None = None   # continue a saved chat; omitted -> a new conversation is created

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:  # edge case C1
        if not v.strip():
            raise ValueError("question must not be blank")
        return v.strip()


class ChatOut(BaseModel):
    answer: str
    citations: list[Citation]
    evidence: list[Evidence]
    trace: list[dict[str, Any]]
    abstained: bool
    intent: str | None = None
    conversation_id: str | None = None
    message_id: int | None = None


# ---------- Projects / conversations ----------
class ProjectRenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationOut(BaseModel):
    id: str
    repo_id: str
    title: str
    created_at: Any
    updated_at: Any
    message_count: int = 0


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: Any


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


AnalyzeMode = Literal["architecture_consistency", "log_rca", "security", "impact"]


class AnalyzeIn(BaseModel):
    repo_id: str
    mode: AnalyzeMode
    target: str | None = Field(default=None, max_length=500)          # impact: "path::symbol"
    artefact_ref: str | None = Field(default=None, max_length=1000)   # architecture_consistency
    log_text: str | None = Field(default=None, max_length=2_000_000)  # log_rca: last 50 KB analysed (N5)


class Finding(BaseModel):
    title: str
    detail: str
    severity: str | None = None
    status: str | None = None          # architecture: mapped | confirmed | not_found | undocumented | unmapped
    citations: list[Citation] = Field(default_factory=list)


class AnalyzeOut(BaseModel):
    mode: str
    summary: str
    findings: list[Finding]
    trace: list[dict[str, Any]]


class GenerateTestsIn(BaseModel):
    repo_id: str
    target: str = Field(min_length=3, max_length=500, description="path::symbol")
    framework: Literal["pytest"] = "pytest"


class GenerateTestsOut(BaseModel):
    target_behaviour: str
    test_code: str
    assumptions: list[str]
    citations: list[Citation]
    cases: list[dict[str, Any]] = Field(default_factory=list)
    removed_unsafe: list[str] = Field(default_factory=list)
    syntax_valid: bool
    review_required: bool = True
    executed: bool = False
