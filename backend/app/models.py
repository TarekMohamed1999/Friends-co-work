"""SQLAlchemy models for doc 03 section 6. Columns marked (P) hold payload and are
set to NULL by the retention purge; the rows themselves follow metadata retention."""

import uuid
from datetime import date, datetime
from decimal import Decimal

import uuid_utils
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import Text as _Text
from sqlalchemy import cast as _cast
from sqlalchemy import type_coerce as _coerce
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.types import UserDefinedType
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def uuid7() -> uuid.UUID:
    return uuid.UUID(bytes=uuid_utils.uuid7().bytes)


class Base(DeclarativeBase):
    pass


class Row:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


def fk(table: str, nullable: bool = False, ondelete: str | None = None):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


EMBED_DIM = 1536  # the size of the embedding model's vectors (text-embedding-3-small); another size needs a new column and a reindex


class Vector(UserDefinedType):
    """A pgvector column without the pgvector package: sent as text and cast, read back as text."""
    cache_ok = True

    def __init__(self, dim: int = EMBED_DIM):
        self.dim = dim

    def get_col_spec(self, **kw) -> str:
        return f"vector({self.dim})"

    def bind_processor(self, dialect):
        return lambda v: None if v is None else "[" + ",".join(f"{x:.7g}" for x in v) + "]"

    def bind_expression(self, bindvalue):
        return _cast(_cast(bindvalue, _Text), self)

    def column_expression(self, col):
        return _coerce(_cast(col, _Text), self)

    def result_processor(self, dialect, coltype):
        return lambda v: None if v is None else [float(x) for x in v.strip("[]").split(",") if x]


USD = Numeric(12, 6)
NULLABLE_JSON = JSONB(none_as_null=True)


class User(Base, Row):
    __tablename__ = "users"
    erp_user: Mapped[str] = mapped_column(String, unique=True)
    full_name: Mapped[str] = mapped_column(String, default="")
    language: Mapped[str] = mapped_column(String(2), default="en")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    monthly_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Department(Base, Row):
    __tablename__ = "departments"
    slug: Mapped[str] = mapped_column(String, unique=True)
    name_en: Mapped[str] = mapped_column(String)
    name_ar: Mapped[str] = mapped_column(String)
    icon: Mapped[str] = mapped_column(String, default="appstore")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    erp_department: Mapped[str | None] = mapped_column(String)
    monthly_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))


class DepartmentMember(Base, Row):
    __tablename__ = "department_members"
    __table_args__ = (UniqueConstraint("user_id", "department_id"),)
    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE")
    department_id: Mapped[uuid.UUID] = fk("departments", ondelete="CASCADE")


class ModelConnection(Base, Row):
    __tablename__ = "model_connections"
    name: Mapped[str] = mapped_column(String, unique=True)
    kind: Mapped[str] = mapped_column(Enum("openrouter", "openai_compatible", name="connection_kind"))
    base_url: Mapped[str] = mapped_column(String)
    api_key_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    key_last4: Mapped[str] = mapped_column(String, default="")
    zdr_attested_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    zdr_attested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class ModelCatalog(Base, Row):
    __tablename__ = "model_catalog"
    __table_args__ = (UniqueConstraint("connection_id", "model_id"),)
    connection_id: Mapped[uuid.UUID] = fk("model_connections", ondelete="CASCADE")
    model_id: Mapped[str] = mapped_column(String)
    display_name: Mapped[str] = mapped_column(String, default="")
    price_in_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    price_out_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    price_cached_in_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    context_length: Mapped[int | None] = mapped_column(Integer)
    supports_vision: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_tools: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_json_schema: Mapped[bool] = mapped_column(Boolean, default=False)
    zdr_available: Mapped[bool] = mapped_column(Boolean, default=False)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Agent(Base, Row):
    __tablename__ = "agents"
    slug: Mapped[str] = mapped_column(String, unique=True)
    department_id: Mapped[uuid.UUID] = fk("departments")
    kind: Mapped[str] = mapped_column(Enum("agent", "orchestrator", name="agent_kind"), default="agent")
    name_en: Mapped[str] = mapped_column(String)
    name_ar: Mapped[str] = mapped_column(String)
    description_en: Mapped[str] = mapped_column(Text, default="")
    description_ar: Mapped[str] = mapped_column(Text, default="")
    code_version: Mapped[str] = mapped_column(String, default="")
    prompt_version: Mapped[str] = mapped_column(String, default="")
    required_capabilities: Mapped[list] = mapped_column(JSONB, default=list)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    connection_id: Mapped[uuid.UUID | None] = fk("model_connections", nullable=True)
    model_id: Mapped[str | None] = mapped_column(String)
    temperature: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    max_output_tokens: Mapped[int | None] = mapped_column(Integer)
    timeout_s: Mapped[int] = mapped_column(Integer, default=120)
    max_turns: Mapped[int] = mapped_column(Integer, default=8)
    monthly_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    run_cost_cap_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal("0.50"))


class AgentGrant(Base, Row):
    __tablename__ = "agent_grants"
    __table_args__ = (UniqueConstraint("user_id", "agent_id"),)
    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE")
    agent_id: Mapped[uuid.UUID] = fk("agents", ondelete="CASCADE")
    can_run: Mapped[bool] = mapped_column(Boolean, default=True)
    can_approve: Mapped[bool] = mapped_column(Boolean, default=False)  # implies can_run


class Conversation(Base, Row):
    __tablename__ = "conversations"
    user_id: Mapped[uuid.UUID] = fk("users")
    department_id: Mapped[uuid.UUID] = fk("departments")
    title: Mapped[str] = mapped_column(String, default="")


class Run(Base, Row):
    __tablename__ = "runs"
    __table_args__ = (
        Index("ix_runs_user_created", "user_id", "created_at"),
        Index("ix_runs_dept_created", "department_id", "created_at"),
        Index("ix_runs_agent_status", "agent_id", "status"),
    )
    agent_id: Mapped[uuid.UUID] = fk("agents")
    department_id: Mapped[uuid.UUID] = fk("departments")
    user_id: Mapped[uuid.UUID] = fk("users")
    parent_run_id: Mapped[uuid.UUID | None] = fk("runs", nullable=True)
    conversation_id: Mapped[uuid.UUID | None] = fk("conversations", nullable=True)
    status: Mapped[str] = mapped_column(
        Enum("queued", "running", "awaiting_approval", "completed", "failed", "cancelled", "blocked",
             "awaiting_input", "superseded", name="run_status"),
        default="queued",
    )
    state: Mapped[list | None] = mapped_column(NULLABLE_JSON)  # (P) saved SDK input list so a run can continue (Sprint 2)
    input_fields: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P)
    output: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P)
    summary: Mapped[str] = mapped_column(String, default="")
    model_id: Mapped[str | None] = mapped_column(String)
    connection_id: Mapped[uuid.UUID | None] = fk("model_connections", nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String)
    code_version: Mapped[str | None] = mapped_column(String)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal(0))
    fx_usd_egp: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    error_type: Mapped[str | None] = mapped_column(String)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latency_ms: Mapped[int | None] = mapped_column(Integer)


class Message(Base, Row):
    __tablename__ = "messages"
    conversation_id: Mapped[uuid.UUID] = fk("conversations", ondelete="CASCADE")
    role: Mapped[str] = mapped_column(String)
    content: Mapped[str | None] = mapped_column(Text)  # (P)
    run_id: Mapped[uuid.UUID | None] = fk("runs", nullable=True)


class RunFile(Base, Row):
    __tablename__ = "run_files"
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    filename: Mapped[str | None] = mapped_column(String)  # (P) names can be sensitive
    mime: Mapped[str] = mapped_column(String)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String)
    pages: Mapped[int | None] = mapped_column(Integer)
    storage_path: Mapped[str | None] = mapped_column(String)  # (P) file deleted at purge
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LlmCall(Base, Row):
    __tablename__ = "llm_calls"
    __table_args__ = (Index("ix_llm_calls_run_seq", "run_id", "seq"),)
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    seq: Mapped[int] = mapped_column(Integer)
    connection_id: Mapped[uuid.UUID | None] = fk("model_connections", nullable=True)
    model_id: Mapped[str] = mapped_column(String)
    provider: Mapped[str | None] = mapped_column(String)
    request_body: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P) exact bytes sent, no keys
    response_body: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal(0))
    cost_source: Mapped[str] = mapped_column(Enum("provider", "catalog", name="cost_source"), default="provider")
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    http_status: Mapped[int | None] = mapped_column(Integer)
    finish_reason: Mapped[str | None] = mapped_column(String)
    zdr_enforced: Mapped[bool] = mapped_column(Boolean, default=False)
    generation_id: Mapped[str | None] = mapped_column(String)


class ToolCall(Base, Row):
    __tablename__ = "tool_calls"
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_calls", nullable=True)
    tool_name: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(Enum("read", "write_proposal", name="tool_kind"))
    args: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P)
    result: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P)
    status: Mapped[str] = mapped_column(String, default="ok")
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class RunStep(Base, Row):
    """A named step of a run, so progress shows again after a reload. No document content."""
    __tablename__ = "run_steps"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Enum("file_read", "model_call", "tool_call", "evidence_check", "other", name="step_kind"))
    label: Mapped[str] = mapped_column(String, default="")
    state: Mapped[str] = mapped_column(Enum("running", "done", "failed", name="step_state"), default="running")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunPlanItem(Base, Row):
    """The agent's visible to-do list, replaced on every update_plan call."""
    __tablename__ = "run_plan_items"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    seq: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)  # (P)
    state: Mapped[str] = mapped_column(Enum("todo", "doing", "done", "skipped", name="plan_state"), default="todo")
    note: Mapped[str | None] = mapped_column(Text)  # (P)


class ProposedAction(Base, Row):
    __tablename__ = "proposed_actions"
    __table_args__ = (Index("ix_proposals_user_status", "user_id", "status"),)
    run_id: Mapped[uuid.UUID] = fk("runs")
    user_id: Mapped[uuid.UUID] = fk("users")  # runner = the only approver
    agent_id: Mapped[uuid.UUID] = fk("agents")
    action: Mapped[str] = mapped_column(Enum("insert_draft", "update_draft", "call_method", name="proposal_action"))
    target_doctype: Mapped[str] = mapped_column(String)
    target_name: Mapped[str | None] = mapped_column(String)
    payload: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P) after decision
    preview: Mapped[dict | None] = mapped_column(NULLABLE_JSON)
    base_modified: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        Enum("pending", "executing", "executed", "rejected", "failed", "expired", "superseded", name="proposal_status"),
        default="pending",
    )
    # Sprint 2: proposals made by one package (an orchestrator run) execute in order; one may depend on another's result
    package_run_id: Mapped[uuid.UUID | None] = fk("runs", nullable=True)
    position: Mapped[int | None] = mapped_column(Integer)
    depends_on: Mapped[uuid.UUID | None] = fk("proposed_actions", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    result_doctype: Mapped[str | None] = mapped_column(String)
    result_name: Mapped[str | None] = mapped_column(String)
    erp_error: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RunQuestion(Base, Row):
    """A question the agent asked the user (FR-AGT-11). The run waits as `awaiting_input` until it is answered or expires."""
    __tablename__ = "run_questions"
    __table_args__ = (UniqueConstraint("run_id", "seq"), Index("ix_run_questions_run_status", "run_id", "status"))
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    seq: Mapped[int] = mapped_column(Integer)
    key: Mapped[str | None] = mapped_column(String)  # code-driven agents find their answer again by this key when the run replays
    question: Mapped[str] = mapped_column(Text)  # (P)
    options: Mapped[list | None] = mapped_column(NULLABLE_JSON)  # (P) [{"label", "value"}]
    allow_free_text: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(Enum("open", "answered", "expired", name="question_status"), default="open")
    answer: Mapped[str | None] = mapped_column(Text)  # (P) as shown to the user
    answer_value: Mapped[str | None] = mapped_column(Text)  # (P) the chosen option's value, or the free text
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RunMessage(Base, Row):
    """Chat on the agent page (FR-AGT-12). Corrections are also copied to `feedback` (FR-AGT-13)."""
    __tablename__ = "run_messages"
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    role: Mapped[str] = mapped_column(Enum("user", "agent", name="message_role"))
    kind: Mapped[str] = mapped_column(Enum("message", "correction", "question", "answer", name="message_kind"), default="message")
    content: Mapped[str | None] = mapped_column(Text)  # (P)
    output_version: Mapped[int | None] = mapped_column(Integer)


class RunOutput(Base, Row):
    """Every version of a run's output; `runs.output` mirrors the latest (D19)."""
    __tablename__ = "run_outputs"
    __table_args__ = (UniqueConstraint("run_id", "version"),)
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    version: Mapped[int] = mapped_column(Integer)
    output: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # (P)
    reason: Mapped[str] = mapped_column(Enum("first", "correction", "answer", "edit", name="output_reason"), default="first")


class InventoryDocument(Base, Row):
    """A document in a department's Inventory (reference material the librarian agent can find, M-70). Not memory: it never changes an agent's rules."""
    __tablename__ = "inventory_documents"
    department_id: Mapped[uuid.UUID] = fk("departments")
    user_id: Mapped[uuid.UUID | None] = fk("users", nullable=True)  # who uploaded it, or whose approved push created it
    doc_type: Mapped[str] = mapped_column(String)  # price_list | project_breakdown | rate_analysis | specification | supplier_quotation | other | approved_breakdown
    title: Mapped[str] = mapped_column(String)
    notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String, default="upload")  # upload | run (an engineer-approved push)
    status: Mapped[str] = mapped_column(String, default="queued")  # queued | indexing | ready | failed
    error: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    filename: Mapped[str | None] = mapped_column(String)  # (P)
    storage_path: Mapped[str | None] = mapped_column(String)  # (P)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    price_rows: Mapped[int] = mapped_column(Integer, default=0)
    index_model: Mapped[str | None] = mapped_column(String)
    meta: Mapped[dict | None] = mapped_column(NULLABLE_JSON)  # supplier, project, list date, currency; for a run precedent the run and the item


class InventoryChunk(Base, Row):
    __tablename__ = "inventory_chunks"
    document_id: Mapped[uuid.UUID] = fk("inventory_documents", ondelete="CASCADE")
    seq: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)  # (P)
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    model: Mapped[str | None] = mapped_column(String)


class InventoryPrice(Base, Row):
    """One row of a price list: what the pricing agent can use as a source (M-43: counts even when older than the age limit, with a flag)."""
    __tablename__ = "inventory_prices"
    document_id: Mapped[uuid.UUID] = fk("inventory_documents", ondelete="CASCADE")
    item_name: Mapped[str] = mapped_column(String)
    unit: Mapped[str | None] = mapped_column(String)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    currency: Mapped[str | None] = mapped_column(String)
    supplier: Mapped[str | None] = mapped_column(String)
    list_date: Mapped[str | None] = mapped_column(String)
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    model: Mapped[str | None] = mapped_column(String)


class RunPrivate(Base, Row):
    """Data behind a result that no user may see: the purchase and contract prices of a pricing run (M-57). No API reads it."""
    __tablename__ = "run_private"
    __table_args__ = (UniqueConstraint("run_id", "key"),)
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    key: Mapped[str] = mapped_column(String)
    data: Mapped[dict | list | None] = mapped_column(NULLABLE_JSON)  # (P)


class LearningEvent(Base, Row):
    """One thing an engineer did that the platform can learn from (M-77, FR-LRN-01): an edit as a diff, an approval, a rejection, the ERP item chosen for a search, a style answer,
    an approved push. Write-only until the reuse step is built. It never holds prices, suppliers or documents (M-57); `data` carries item text, parts, units and quantities only.
    Not a payload column: it outlives the retention purge, because learning needs it."""
    __tablename__ = "learning_events"
    __table_args__ = (Index("ix_learning_events_kind_key", "kind", "key"), Index("ix_learning_events_run", "run_id"))
    department_id: Mapped[uuid.UUID | None] = fk("departments", nullable=True)
    run_id: Mapped[uuid.UUID | None] = fk("runs", nullable=True, ondelete="SET NULL")
    user_id: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    agent_slug: Mapped[str | None] = mapped_column(String)
    item_no: Mapped[str | None] = mapped_column(String)  # the BOQ item number the event is about
    kind: Mapped[str] = mapped_column(String)  # edit | approve | reject | item_chosen | style_answer | push
    key: Mapped[str | None] = mapped_column(String)  # the normalised text it is found by later (item text, or "<part>|<item name>")
    data: Mapped[dict | None] = mapped_column(NULLABLE_JSON)


class LearnedMapping(Base, Row):
    """A fact the engineers confirmed, reused before a model is called (FR-LRN-02, FR-LRN-07). Versioned; only an approved version is used; an approved one can be retired
    (rolled back to the previous version). Created in a later step; this step only creates the table."""
    __tablename__ = "learned_mappings"
    __table_args__ = (UniqueConstraint("department_id", "kind", "key", "part", "version"),)
    department_id: Mapped[uuid.UUID] = fk("departments")
    kind: Mapped[str] = mapped_column(String)  # item_map | style | rule
    key: Mapped[str] = mapped_column(String)
    part: Mapped[str] = mapped_column(String, default="")  # material_items | labor_items | subcontract_items | equipment_items, or "" when it does not apply
    value: Mapped[dict | None] = mapped_column(NULLABLE_JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String, default="proposed")  # proposed | approved | retired
    source_event_id: Mapped[uuid.UUID | None] = fk("learning_events", nullable=True, ondelete="SET NULL")
    approved_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelCache(Base, Row):
    """Answers to model calls kept for identical input (FR-LRN-03). The key includes the prompt version and model, so a changed prompt never serves an old answer.
    Created in a later step; this step only creates the table."""
    __tablename__ = "model_cache"
    cache_key: Mapped[str] = mapped_column(String, unique=True)
    prompt_version: Mapped[str] = mapped_column(String)
    model_id: Mapped[str] = mapped_column(String)
    answer: Mapped[dict | list | None] = mapped_column(NULLABLE_JSON)  # (P)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Feedback(Base, Row):
    __tablename__ = "feedback"
    run_id: Mapped[uuid.UUID] = fk("runs", ondelete="CASCADE")
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_calls", nullable=True)
    user_id: Mapped[uuid.UUID] = fk("users")
    verdict: Mapped[str] = mapped_column(Enum("correct", "partly", "incorrect", "hallucination", name="verdict"))
    note: Mapped[str | None] = mapped_column(Text)


class UsageDaily(Base, Row):
    __tablename__ = "usage_daily"
    __table_args__ = (
        UniqueConstraint("day", "department_id", "agent_id", "user_id", "connection_id", "model_id", name="uq_usage_daily"),
        Index("ix_usage_daily_day", "day"),
    )
    day: Mapped[date] = mapped_column(Date)
    department_id: Mapped[uuid.UUID] = fk("departments")
    agent_id: Mapped[uuid.UUID] = fk("agents")
    user_id: Mapped[uuid.UUID] = fk("users")
    connection_id: Mapped[uuid.UUID | None] = fk("model_connections", nullable=True)
    model_id: Mapped[str] = mapped_column(String)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal(0))


class AuditEvent(Base, Row):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_at_event", "at", "event"),)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_user_id: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    event: Mapped[str] = mapped_column(String)
    object_type: Mapped[str | None] = mapped_column(String)
    object_id: Mapped[str | None] = mapped_column(String)
    before: Mapped[dict | None] = mapped_column(NULLABLE_JSON)
    after: Mapped[dict | None] = mapped_column(NULLABLE_JSON)
    ip: Mapped[str | None] = mapped_column(String)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
