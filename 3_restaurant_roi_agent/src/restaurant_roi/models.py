from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """统一返回无时区的 UTC 时间：SQLite 不保留时区，保证「刚写入」与「重新读出」序列化一致。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="未命名项目")
    profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    pending_action_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    scenarios: Mapped[list["Scenario"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="Scenario.created_at",
    )


class Scenario(Base):
    __tablename__ = "scenarios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(60))
    site_id: Mapped[str] = mapped_column(String(60))
    site_name: Mapped[str] = mapped_column(String(240), default="")
    store_type: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(30))
    brand: Mapped[str] = mapped_column(String(120), default="")
    area_sqm: Mapped[float] = mapped_column(Float)
    budget: Mapped[float] = mapped_column(Float)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    project: Mapped[Project] = relationship(back_populates="scenarios")
    versions: Mapped[list["PlanVersion"]] = relationship(
        back_populates="scenario",
        cascade="all, delete-orphan",
        order_by="PlanVersion.version_no",
    )


class PlanVersion(Base):
    __tablename__ = "plan_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    scenario_id: Mapped[str | None] = mapped_column(
        ForeignKey("scenarios.id"), index=True, nullable=True
    )
    version_no: Mapped[int] = mapped_column(Integer)
    parent_version_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    params_hash: Mapped[str] = mapped_column(String(32))
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 阶段一（底座层）新增：假设集引用与确认状态
    assumption_set_id: Mapped[str | None] = mapped_column(
        ForeignKey("assumption_sets.id"), nullable=True, index=True
    )
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    scenario: Mapped[Scenario | None] = relationship(back_populates="versions")


class Evidence(Base):
    __tablename__ = "evidence"

    evidence_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    scenario_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    version_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    source_type: Mapped[str] = mapped_column(String(20), index=True)
    source_name: Mapped[str] = mapped_column(String(240))
    tool_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    metric: Mapped[str] = mapped_column(String(120), index=True)
    label: Mapped[str] = mapped_column(String(240))
    value_num: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    caliber: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    as_of: Mapped[str] = mapped_column(String(32), default="")
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    lineage_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    # 阶段一（底座层）新增字段：type/source/tool/raw_result_ref/retrieved_at（与旧列双写兼容）
    evidence_type: Mapped[str | None] = mapped_column("type", String(40), nullable=True, index=True)
    source: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    tool: Mapped[str | None] = mapped_column(String(160), nullable=True)
    raw_result_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    retrieved_at: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    scenario_id: Mapped[str] = mapped_column(String(36), index=True)
    version_id: Mapped[str] = mapped_column(String(36), index=True)
    content_md: Mapped[str] = mapped_column(Text)
    consistency_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    exported: Mapped[bool] = mapped_column(Boolean, default=False)
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(80))
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    trace_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    meta_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ====================================================================== 阶段一（底座层）新增表
class UserProfileRecord(Base):
    """用户画像（一个项目一份，随项目创建/画像接口写入）。"""

    __tablename__ = "user_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True
    )
    city: Mapped[str | None] = mapped_column(String(60), nullable=True)
    business_area: Mapped[str | None] = mapped_column(String(80), nullable=True)
    category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(120), nullable=True)
    store_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    area_sqm: Mapped[float | None] = mapped_column(Float, nullable=True)
    budget: Mapped[float | None] = mapped_column(Float, nullable=True)
    experience: Mapped[str | None] = mapped_column(String(20), nullable=True)
    involvement: Mapped[str | None] = mapped_column(String(20), nullable=True)
    risk_preference: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SiteCandidateRecord(Base):
    """项目级候选点位档案：位置指标与示例营收区间（按 project_id + site_id 唯一）。"""

    __tablename__ = "site_candidates"
    __table_args__ = (UniqueConstraint("project_id", "site_id", name="uq_site_candidates_project_site"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    site_id: Mapped[str] = mapped_column(String(60), index=True)
    name: Mapped[str] = mapped_column(String(240), default="")
    city: Mapped[str] = mapped_column(String(60), default="")
    district: Mapped[str] = mapped_column(String(60), default="")
    business_area: Mapped[str] = mapped_column(String(80), default="")
    site_type: Mapped[str] = mapped_column(String(20), default="mall")
    address: Mapped[str] = mapped_column(String(240), default="")
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_indicators_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    revenue_range_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="mock")
    is_sample: Mapped[bool] = mapped_column(Boolean, default=True)
    evidence_id: Mapped[str | None] = mapped_column(String(24), nullable=True)
    raw_snapshot_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AssumptionSet(Base):
    """假设集：一次测算所使用的完整成本假设快照（CostAssumptions）。"""

    __tablename__ = "assumption_sets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), default="默认假设集")
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    trace_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ToolCall(Base):
    """外部/位置工具调用记录（Mock 查询同样记录，source=mock；失败也留痕）。"""

    __tablename__ = "tool_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trace_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(40), default="mock")
    tool: Mapped[str] = mapped_column(String(80), index=True)
    capability: Mapped[str | None] = mapped_column(String(80), nullable=True)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="success")
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_result_ref: Mapped[str | None] = mapped_column(String(400), nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CalculationResultRecord(Base):
    """结构化测算结果：公式、输入引用、引擎版本、结果（与版本一对一）。"""

    __tablename__ = "calculation_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    version_id: Mapped[str | None] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    assumption_set_id: Mapped[str | None] = mapped_column(
        ForeignKey("assumption_sets.id"), nullable=True, index=True
    )
    site_candidate_id: Mapped[str | None] = mapped_column(
        ForeignKey("site_candidates.id"), nullable=True, index=True
    )
    engine_version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    trace_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    input_refs_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    formula_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ====================================================================== 阶段二（受控 Agent 工作流）
class AgentWorkflowRun(Base):
    """受控 LangGraph 工作流运行快照（每个项目可多次 start，最新一次用于跟进）。"""

    __tablename__ = "agent_workflow_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    state: Mapped[str] = mapped_column(String(32), default="COLLECTING", index=True)
    slots_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    missing_slots_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    questions_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    question_round: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls_used: Mapped[int] = mapped_column(Integer, default=0)
    max_question_rounds: Mapped[int] = mapped_column(Integer, default=5)
    max_tool_calls: Mapped[int] = mapped_column(Integer, default=12)
    version_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    version_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transitions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
