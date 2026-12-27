"""阶段二受控 LangGraph 状态机与工作流服务。

状态流转：
START → COLLECTING → VALIDATING → LOCATING → ESTIMATING → CALCULATING → REVIEWING
REVIEWING →(用户 confirmed=true)→ CONFIRMED →(归档/新版本替代)→ ARCHIVED
"""

from __future__ import annotations

import json
import logging
import time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Literal, TypedDict
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from restaurant_roi.agent_security import (
    extract_llm_text_slots,
    sanitize_external_text,
)
from restaurant_roi.assumptions import resolve_category
from restaurant_roi.audit import write_audit
from restaurant_roi.calc_service import params_hash
from restaurant_roi.calculation_graph import (
    build_evidence_drafts,
    build_formula_list,
    evidence_rows_for_version,
    generate_report,
    persist_evidence_drafts,
)
from restaurant_roi.chat.parser import parse_message
from restaurant_roi.config import Settings
from restaurant_roi.domain import UserProfile
from restaurant_roi.finance_v2 import (
    EngineAssumptions,
    build_engine_assumptions,
    compute_financials_v2,
    compute_scenario_financials,
)
from restaurant_roi.foundation_service import (
    PROFILE_FIELDS,
    get_profile_record,
    profile_model_from_record,
    sync_profile_record,
)
from restaurant_roi.location import (
    LocationError,
    LocationService,
    MCPProviderNotConfigured,
    MCPResponseError,
    MockProvider,
)
from restaurant_roi.logging_conf import log_event
from restaurant_roi.models import (
    AgentWorkflowRun,
    AssumptionSet,
    CalculationResultRecord,
    PlanVersion,
    Project,
    SiteCandidateRecord,
    ToolCall,
    utcnow,
)
from restaurant_roi.revenue_estimator import estimate_revenue
from restaurant_roi.scoring_v2 import score_site
from restaurant_roi.sensitivity_v2 import analyze_sensitivity
from restaurant_roi.stage2_config import engine_version, load_engine_config
from restaurant_roi.tool_registry import (
    ToolBudgetExceededError,
    ToolError,
    ToolRegistry,
)
from restaurant_roi.trace import get_trace_id
from restaurant_roi import version_manager_v2 as vm
from restaurant_roi.versioning import ConfirmationRequired, NotFoundError, VersioningError

LEVEL_LABELS = {"optimistic": "乐观", "neutral": "中性", "pessimistic": "悲观"}
logger = logging.getLogger("restaurant_roi.workflow")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Stage2Slots(BaseModel):
    """进入 VALIDATING 时的强校验槽位（缺失核心字段不进入校验/计算）。"""

    model_config = ConfigDict(extra="forbid")

    city: str = Field(min_length=1, max_length=40)
    category: str = Field(min_length=1, max_length=40)
    store_type: Literal["mall", "community", "street"]
    area_sqm: float = Field(gt=0, le=5000)
    budget: float = Field(gt=0, le=1_000_000_000)
    business_area: str | None = Field(default=None, max_length=80)
    brand: str | None = Field(default=None, max_length=100)
    site_id: str | None = Field(default=None, max_length=60)
    experience: Literal["first_timer", "some", "experienced"] | None = None
    involvement: Literal["full_time", "partial", "investor"] | None = None
    risk_preference: Literal["conservative", "balanced", "aggressive"] | None = None


class WorkflowState(TypedDict, total=False):
    run_id: str
    project_id: str
    entry: str
    actor: str
    message: str
    sanitized_text: str
    security: dict[str, Any]
    slots: dict[str, Any]
    defaulted_fields: list[str]
    missing_slots: list[str]
    questions: list[str]
    validation_errors: list[str]
    question_round: int
    max_question_rounds: int
    tool_calls_used: int
    max_tool_calls: int
    state_tool_calls: dict[str, int]
    state: str
    history: list[dict[str, Any]]
    snapshot: dict[str, Any] | None
    site_id: str | None
    vehicle_index: float | None
    data_source: str | None
    data_source_degraded: bool
    degradation_reason: str | None
    revenue_estimate: dict[str, Any] | None
    assumptions_override: dict[str, Any]
    assumptions: dict[str, Any] | None
    assumption_meta: dict[str, Any] | None
    finance_result: dict[str, Any] | None
    scenario_financials: list[dict[str, Any]] | None
    scoring: dict[str, Any] | None
    sensitivity: dict[str, Any] | None
    version_id: str | None
    version_no: int | None
    assumption_set_id: str | None
    calculation_id: str | None
    calculation: dict[str, Any] | None
    refs: dict[str, str]
    report: dict[str, Any] | None
    needs_user_input: bool
    needs_confirmation: bool
    message_to_user: str
    error: str | None
    confirmed: bool
    archive_requested: bool
    reason: str | None
    superseded_version_nos: list[int]


class WorkflowV2Error(Exception):
    pass


def build_workflow_graph(service: "WorkflowService"):
    """编译包含全部 8 个状态的 LangGraph 受控状态机。"""

    graph = StateGraph(WorkflowState)
    graph.add_node("COLLECTING", service._node_collecting)
    graph.add_node("VALIDATING", service._node_validating)
    graph.add_node("LOCATING", service._node_locating)
    graph.add_node("ESTIMATING", service._node_estimating)
    graph.add_node("CALCULATING", service._node_calculating)
    graph.add_node("REVIEWING", service._node_reviewing)
    graph.add_node("CONFIRMED", service._node_confirmed)
    graph.add_node("ARCHIVED", service._node_archived)

    graph.add_conditional_edges(
        START,
        service._entry_route,
        {"COLLECTING": "COLLECTING", "CONFIRMED": "CONFIRMED", "ARCHIVED": "ARCHIVED"},
    )
    graph.add_conditional_edges(
        "COLLECTING",
        service._route_after_collecting,
        {"VALIDATING": "VALIDATING", END: END},
    )
    graph.add_conditional_edges(
        "VALIDATING",
        service._route_after_validating,
        {"LOCATING": "LOCATING", END: END},
    )
    graph.add_conditional_edges(
        "LOCATING",
        service._route_after_locating,
        {"ESTIMATING": "ESTIMATING", END: END},
    )
    graph.add_conditional_edges(
        "ESTIMATING",
        service._route_after_estimating,
        {"CALCULATING": "CALCULATING", END: END},
    )
    graph.add_conditional_edges(
        "CALCULATING",
        service._route_after_calculating,
        {"REVIEWING": "REVIEWING", END: END},
    )
    graph.add_conditional_edges(
        "REVIEWING",
        service._route_after_reviewing,
        {"CONFIRMED": "CONFIRMED", END: END},
    )
    graph.add_conditional_edges(
        "CONFIRMED",
        service._route_after_confirmed,
        {"ARCHIVED": "ARCHIVED", END: END},
    )
    graph.add_edge("ARCHIVED", END)
    return graph.compile()


class WorkflowService:
    def __init__(
        self,
        location: LocationService,
        settings: Settings,
        config: dict[str, Any] | None = None,
        registry: ToolRegistry | None = None,
    ) -> None:
        self.location = location
        self.settings = settings
        self.config = config or load_engine_config()
        self.registry = registry or ToolRegistry.from_config()
        self.graph = build_workflow_graph(self)
        self._mock_fallback = MockProvider()

    # ------------------------------------------------------------------ 通用辅助
    @property
    def workflow_cfg(self) -> dict[str, Any]:
        return self.config["workflow"]

    def _transition(self, state: WorkflowState, target: str, reason: str) -> list[dict[str, Any]]:
        history = list(state.get("history") or [])
        current = state.get("state") or "START"
        history.append({"from": current, "to": target, "reason": reason, "ts": _now_iso()})
        return history

    def _fail_state(self, state: WorkflowState, state_name: str, exc: Exception) -> dict[str, Any]:
        history = list(state.get("history") or [])
        history.append(
            {
                "from": state_name,
                "to": state_name,
                "reason": f"error: {str(exc)[:200]}",
                "ts": _now_iso(),
                "error": True,
            }
        )
        return {
            **state,
            "state": state_name,
            "history": history,
            "error": str(exc),
            "message_to_user": f"工作流在 {state_name} 停止：{exc}",
            "needs_user_input": False,
            "needs_confirmation": False,
        }

    def _check_tool_budget(self, state: WorkflowState, state_name: str) -> None:
        spec = self.config["workflow"]["states"][state_name]
        global_max = int(state.get("max_tool_calls") or self.workflow_cfg["max_tool_calls"])
        used = int(state.get("tool_calls_used") or 0)
        per_state = dict(state.get("state_tool_calls") or {})
        per_used = int(per_state.get(state_name, 0))
        per_max = int(spec.get("max_tool_calls", 0))
        if used >= global_max:
            raise ToolBudgetExceededError(f"已达到全局最大工具调用次数 {global_max}，状态 {state_name} 停止")
        if per_used >= per_max:
            raise ToolBudgetExceededError(
                f"状态 {state_name} 已达到允许的最大工具调用次数 {per_max}，停止调用"
            )

    def _bump_tool_use(self, state: WorkflowState, state_name: str) -> tuple[int, dict[str, int]]:
        used = int(state.get("tool_calls_used") or 0) + 1
        per_state = dict(state.get("state_tool_calls") or {})
        per_state[state_name] = int(per_state.get(state_name, 0)) + 1
        return used, per_state

    def _source_flags(self) -> tuple[str, bool, str | None]:
        source = self.location.provider.data_mode
        degraded = self.location.requested_mode == "mcp" and source == "mock"
        reason = None
        if degraded:
            reason = self.location.fallback_reason or "MCP 不可用，已显式降级为 Mock 示例数据"
        return source, degraded, reason

    # ------------------------------------------------------------------ 工具处理器（Mock/真实 MCP 切换与显式降级）
    async def _handle_list_sites(self, params: dict[str, Any]) -> dict[str, Any]:
        source, degraded, reason = self._source_flags()
        provider_name = self.location.provider.name
        try:
            sites = await self.location.list_sites(city=params.get("city"), store_type=params.get("store_type"))
        except (MCPProviderNotConfigured, MCPResponseError, LocationError) as exc:
            if source == "mock":
                raise
            sites = await self._mock_fallback.list_sites(city=params.get("city"), store_type=params.get("store_type"))
            source, degraded, reason = "mock", True, f"MCP 调用失败已降级 Mock：{exc}"
            provider_name = "mock-provider"
        if degraded:
            provider_name = "mock-provider"
        return {
            "data": [s.model_dump() for s in sites],
            "source": source or "mock",
            "confidence": 1.0,
            "raw_result_ref": "candidate_registry",
            "degraded": degraded,
            "degradation_reason": reason,
            "provider": provider_name,
        }

    async def _handle_snapshot(self, params: dict[str, Any]) -> dict[str, Any]:
        site_id = str(params["site_id"])
        category = params.get("category")
        source, degraded, reason = self._source_flags()
        provider_name = self.location.provider.name
        try:
            snap = await self.location.get_snapshot(site_id, category=category)
        except (MCPProviderNotConfigured, MCPResponseError, LocationError) as exc:
            if source == "mock":
                raise
            snap = await self._mock_fallback.get_snapshot(site_id, category=category)
            source, degraded, reason = "mock", True, f"MCP 调用失败已降级 Mock：{exc}"
            provider_name = "mock-provider"
        if source == "mock" or degraded:
            provider_name = "mock-provider"
        return {
            "data": snap.model_dump(),
            "source": source or snap.data_mode,
            "confidence": snap.confidence,
            "raw_result_ref": f"{'mock' if source == 'mock' else 'mcp'}_snapshot:{site_id}",
            "degraded": degraded,
            "degradation_reason": reason,
            "provider": provider_name,
        }

    async def _handle_vehicle_query(self, params: dict[str, Any]) -> dict[str, Any]:
        site_id = str(params["site_id"])
        source, degraded, reason = self._source_flags()
        provider_name = self.location.provider.name
        try:
            result = await self.location.query("vehicle_fence_day", {"site_id": site_id})
        except (MCPProviderNotConfigured, MCPResponseError, LocationError) as exc:
            if source == "mock":
                raise
            result = await self._mock_fallback.query("vehicle_fence_day", {"site_id": site_id})
            source, degraded, reason = "mock", True, f"MCP 调用失败已降级 Mock：{exc}"
            provider_name = "mock-provider"
        data = result.data or {}
        vehicle_index = data.get("uv")
        if not isinstance(vehicle_index, (int, float)):
            indices = data.get("indices") or []
            vehicle_index = indices[0] if indices and isinstance(indices[0], (int, float)) else None
        if result.source == "mock":
            source = "mock"
            provider_name = "mock-provider"
        return {
            "data": {"vehicle_index": float(vehicle_index) if isinstance(vehicle_index, (int, float)) else None, "raw": data},
            "source": source or result.source,
            "confidence": result.confidence,
            "raw_result_ref": f"capability:vehicle_fence_day:{site_id}",
            "degraded": degraded,
            "degradation_reason": reason,
            "provider": provider_name,
        }

    def _handle_estimate(self, params: dict[str, Any], state: WorkflowState) -> dict[str, Any]:
        overrides = dict(state.get("assumptions_override") or {})
        rev = estimate_revenue(
            state["snapshot"] or {},
            state["slots"],
            self.config,
            vehicle_index=state.get("vehicle_index"),
            avg_ticket=float(overrides["avg_ticket"]) if "avg_ticket" in overrides else None,
            operating_days=float(overrides["operating_days"]) if "operating_days" in overrides else None,
        )
        return {
            "data": rev,
            "source": "computed",
            "confidence": 0.7,
            "raw_result_ref": f"estimate:revenue:{state.get('site_id')}",
            "provider": "internal",
        }

    # ------------------------------------------------------------------ LangGraph 节点
    async def _node_collecting(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        cfg = self.workflow_cfg
        raw = state.get("message") or ""
        sanitized = sanitize_external_text(raw, max_len=int(cfg.get("max_input_chars", 2000)))
        text = sanitized.text
        slots = dict(state.get("slots") or {})
        if text:
            parsed = parse_message(text, has_scenario=False)
            for key, value in parsed.slots.items():
                if key in Stage2Slots.model_fields and value not in (None, ""):
                    slots[key] = value
            llm_slots = extract_llm_text_slots(text, self.settings)
            if llm_slots is not None:
                for key, value in llm_slots.model_dump(exclude_none=True).items():
                    if not slots.get(key):  # 规则优先；LLM 只填充缺失的文本/枚举槽位，不接收财务数字
                        slots[key] = value
        if slots.get("city"):
            slots["city"] = str(slots["city"]).strip().removesuffix("市")
        required = list(cfg["required_slots"])
        missing = [key for key in required if slots.get(key) in (None, "")]
        max_rounds = int(cfg["max_question_rounds"])
        round_no = int(state.get("question_round") or 0)
        history = list(state.get("history") or [])
        base: dict[str, Any] = {
            **state,
            "slots": slots,
            "sanitized_text": text,
            "security": sanitized.model_dump(),
            "defaulted_fields": list(state.get("defaulted_fields") or []),
            "max_question_rounds": max_rounds,
            "max_tool_calls": int(state.get("max_tool_calls") or cfg["max_tool_calls"]),
            "state": "COLLECTING",
            "validation_errors": [],
            "error": None,
        }
        if missing:
            if round_no < max_rounds:
                round_no += 1
                header = f"还需要补充以下信息（第 {round_no}/{max_rounds} 轮追问）："
            else:
                header = f"已连续追问 {max_rounds} 轮仍缺少必要信息，已停止推进工作流，不会猜测后直接计算；请补充："
            questions = [cfg["slot_questions"].get(key, f"请补充 {key}") for key in missing]
            history.append(
                {
                    "from": "COLLECTING",
                    "to": "COLLECTING",
                    "reason": "missing_slots: " + ",".join(missing),
                    "ts": _now_iso(),
                    "missing_slots": missing,
                    "question_round": round_no,
                }
            )
            return {
                **base,
                "history": history,
                "missing_slots": missing,
                "questions": questions,
                "question_round": round_no,
                "needs_user_input": True,
                "needs_confirmation": False,
                "message_to_user": header + "\n" + "\n".join(f"- {q}" for q in questions),
            }
        return {
            **base,
            "history": history,
            "missing_slots": [],
            "questions": [],
            "question_round": round_no,
            "needs_user_input": False,
            "needs_confirmation": False,
            "message_to_user": "",
        }

    async def _node_validating(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        history = self._transition(state, "VALIDATING", "核心槽位齐备，进入 Pydantic 校验")
        slots = dict(state.get("slots") or {})
        cfg = self.workflow_cfg
        errors: list[str] = []
        if slots.get("city"):
            slots["city"] = str(slots["city"]).strip().removesuffix("市")
        if slots.get("category"):
            resolved = resolve_category(str(slots["category"]))
            if resolved is None:
                errors.append(f"category: 不支持的品类 {slots['category']}")
            else:
                slots["category"] = resolved
        validated: Stage2Slots | None = None
        try:
            validated = Stage2Slots.model_validate(slots)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(x) for x in err.get("loc", ()))
                errors.append(f"{loc}: {err.get('msg')}")
        if validated is not None:
            if validated.city not in cfg["supported_cities"]:
                errors.append(
                    f"city: 当前示例数据不支持 {validated.city}（支持：{', '.join(cfg['supported_cities'])}）"
                )
            if validated.category not in self.config["finance"]["category_defaults"]:
                errors.append(f"category: 不在配置的品类模板中：{validated.category}")
        if errors:
            history.append(
                {
                    "from": "VALIDATING",
                    "to": "COLLECTING",
                    "reason": "validation_failed: " + "; ".join(errors)[:300],
                    "ts": _now_iso(),
                }
            )
            return {
                **state,
                "state": "COLLECTING",
                "history": history,
                "slots": slots,
                "validation_errors": errors,
                "questions": errors,
                "missing_slots": [],
                "needs_user_input": True,
                "needs_confirmation": False,
                "message_to_user": "信息校验未通过，请修正后重新提交：\n" + "\n".join(f"- {e}" for e in errors),
            }
        assert validated is not None
        new_slots = validated.model_dump(exclude_none=True)
        defaulted = list(state.get("defaulted_fields") or [])
        for field, default_value in cfg["optional_profile_defaults"].items():
            if not new_slots.get(field):
                new_slots[field] = default_value
                if field not in defaulted:
                    defaulted.append(field)
        return {
            **state,
            "state": "VALIDATING",
            "history": history,
            "slots": new_slots,
            "defaulted_fields": defaulted,
            "validation_errors": [],
            "missing_slots": [],
            "questions": [],
            "needs_user_input": False,
            "needs_confirmation": False,
            "error": None,
            "message_to_user": "",
        }

    async def _node_locating(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        history = self._transition(state, "LOCATING", "校验通过，调用位置工具集（允许：list_sites/get_snapshot/query）")
        state2: WorkflowState = {**state, "state": "LOCATING", "history": history}
        slots = dict(state.get("slots") or {})
        try:
            self._check_tool_budget(state2, "LOCATING")
            inv_sites = await self.registry.invoke(
                session=session,
                name="location.list_sites",
                state_name="LOCATING",
                project_id=state["project_id"],
                params={"city": slots["city"], "store_type": slots["store_type"]},
                handler=self._handle_list_sites,
                actor=state.get("actor", "agent"),
            )
            used, per_state = self._bump_tool_use(state2, "LOCATING")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            candidates: list[dict[str, Any]] = list(inv_sites.data or [])
            if not candidates:
                raise LocationError("未找到匹配的候选点位")
            site_id = slots.get("site_id")
            match: dict[str, Any] | None = None
            if site_id:
                match = next((c for c in candidates if c.get("site_id") == site_id), None)
            else:
                pool = candidates
                if slots.get("business_area"):
                    filtered = [
                        c for c in pool if str(slots["business_area"]) in str(c.get("business_area", ""))
                        or str(c.get("business_area", "")) in str(slots["business_area"])
                    ]
                    if filtered:
                        pool = filtered
                match = pool[0]
                site_id = str(match["site_id"])
                slots["site_id"] = site_id
            if match is None:
                question = f"未找到点位 {site_id}，请提供一个候选点位编号或商圈名称。"
                history.append({"from": "LOCATING", "to": "COLLECTING", "reason": "site_resolution_failed", "ts": _now_iso()})
                return {
                    **state2,
                    "slots": slots,
                    "state": "COLLECTING",
                    "history": history,
                    "missing_slots": ["site_id"],
                    "questions": [question],
                    "needs_user_input": True,
                    "needs_confirmation": False,
                    "message_to_user": question,
                    "error": None,
                }
            site_id = str(site_id)

            self._check_tool_budget(state2, "LOCATING")
            inv_snap = await self.registry.invoke(
                session=session,
                name="location.get_snapshot",
                state_name="LOCATING",
                project_id=state["project_id"],
                params={"site_id": site_id, "category": slots["category"]},
                handler=self._handle_snapshot,
                actor=state.get("actor", "agent"),
            )
            used, per_state = self._bump_tool_use(state2, "LOCATING")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            snapshot = dict(inv_snap.data)
            source = inv_snap.source
            degraded = bool(inv_snap.degraded)
            reason = inv_snap.degradation_reason

            vehicle_index: float | None = None
            try:
                self._check_tool_budget(state2, "LOCATING")
                inv_vehicle = await self.registry.invoke(
                    session=session,
                    name="location.query",
                    state_name="LOCATING",
                    project_id=state["project_id"],
                    params={"capability": "vehicle_fence_day", "site_id": site_id},
                    handler=self._handle_vehicle_query,
                    actor=state.get("actor", "agent"),
                )
                used, per_state = self._bump_tool_use(state2, "LOCATING")
                state2.update(tool_calls_used=used, state_tool_calls=per_state)
                vehicle_index = (inv_vehicle.data or {}).get("vehicle_index")
                degraded = degraded or bool(inv_vehicle.degraded)
                reason = reason or inv_vehicle.degradation_reason
            except ToolBudgetExceededError:
                vehicle_index = None  # 可选车流查询预算不足时不阻塞主流程

            return {
                **state2,
                "slots": slots,
                "site_id": site_id,
                "snapshot": snapshot,
                "vehicle_index": vehicle_index,
                "data_source": source,
                "data_source_degraded": degraded,
                "degradation_reason": reason,
                "state": "LOCATING",
                "history": history,
                "error": None,
                "needs_user_input": False,
            }
        except Exception as exc:  # noqa: BLE001 - 统一转为可审计的停止状态
            history.append({"from": "LOCATING", "to": "LOCATING", "reason": f"error: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            return {
                **state2,
                "slots": slots,
                "state": "LOCATING",
                "history": history,
                "error": str(exc),
                "message_to_user": f"工作流在 LOCATING 停止：{exc}",
                "needs_user_input": False,
                "needs_confirmation": False,
            }

    async def _node_estimating(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        history = self._transition(state, "ESTIMATING", "位置指标就绪，调用 estimate.revenue")
        state2: WorkflowState = {**state, "state": "ESTIMATING", "history": history}
        try:
            self._check_tool_budget(state2, "ESTIMATING")
            inv = await self.registry.invoke(
                session=session,
                name="estimate.revenue",
                state_name="ESTIMATING",
                project_id=state["project_id"],
                params={
                    "site_id": state.get("site_id"),
                    "category": state["slots"]["category"],
                    "store_type": state["slots"]["store_type"],
                    "area_sqm": state["slots"]["area_sqm"],
                    "vehicle_index": state.get("vehicle_index"),
                },
                handler=lambda p: self._handle_estimate(p, state),
                actor=state.get("actor", "agent"),
            )
            used, per_state = self._bump_tool_use(state2, "ESTIMATING")
            return {
                **state2,
                "revenue_estimate": inv.data,
                "tool_calls_used": used,
                "state_tool_calls": per_state,
                "error": None,
                "needs_user_input": False,
            }
        except Exception as exc:  # noqa: BLE001
            history.append({"from": "ESTIMATING", "to": "ESTIMATING", "reason": f"error: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            return {
                **state2,
                "state": "ESTIMATING",
                "history": history,
                "error": str(exc),
                "message_to_user": f"工作流在 ESTIMATING 停止：{exc}",
                "needs_user_input": False,
            }

    async def _node_calculating(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        actor = state.get("actor", "agent")
        history = self._transition(state, "CALCULATING", "三档营收区间就绪，执行确定性计算/评分/敏感性")
        state2: WorkflowState = {**state, "state": "CALCULATING", "history": history}
        try:
            project = session.get(Project, state["project_id"])
            if project is None:
                raise NotFoundError(f"未找到项目：{state['project_id']}")
            slots = dict(state["slots"])
            snapshot = dict(state["snapshot"] or {})
            revenue = state["revenue_estimate"] or {}
            budget = float(slots["budget"])
            overrides = dict(state.get("assumptions_override") or {})

            assumptions, assumption_meta = build_engine_assumptions(
                slots,
                snapshot,
                self.config,
                daily_orders=float(revenue["neutral"]["daily_orders"]),
                overrides=overrides,
            )

            self._check_tool_budget(state2, "CALCULATING")
            inv_fin = await self.registry.invoke(
                session=session,
                name="calc.run",
                state_name="CALCULATING",
                project_id=project.id,
                params={"site_id": state.get("site_id"), "budget": budget},
                handler=lambda p: {
                    "data": compute_financials_v2(assumptions, budget),
                    "source": "computed",
                    "confidence": 0.9,
                    "raw_result_ref": "finance_v2:compute_financials_v2",
                },
                actor=actor,
            )
            used, per_state = self._bump_tool_use(state2, "CALCULATING")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            finance = inv_fin.data

            self._check_tool_budget(state2, "CALCULATING")
            inv_score = await self.registry.invoke(
                session=session,
                name="calc.score",
                state_name="CALCULATING",
                project_id=project.id,
                params={"site_id": state.get("site_id"), "config_version": self.config["meta"]["version"]},
                handler=lambda p: {
                    "data": score_site(revenue, finance, slots, self.config),
                    "source": "computed",
                    "confidence": 0.9,
                    "raw_result_ref": "scoring_v2:score_site",
                },
                actor=actor,
            )
            used, per_state = self._bump_tool_use(state2, "CALCULATING")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            scoring = inv_score.data

            self._check_tool_budget(state2, "CALCULATING")
            inv_sens = await self.registry.invoke(
                session=session,
                name="calc.sensitivity",
                state_name="CALCULATING",
                project_id=project.id,
                params={"site_id": state.get("site_id"), "config_version": self.config["meta"]["version"]},
                handler=lambda p: {
                    "data": analyze_sensitivity(
                        assumptions,
                        budget,
                        snapshot,
                        slots,
                        finance,
                        scoring,
                        revenue,
                        self.config,
                        vehicle_index=state.get("vehicle_index"),
                    ),
                    "source": "computed",
                    "confidence": 0.9,
                    "raw_result_ref": "sensitivity_v2:analyze_sensitivity",
                },
                actor=actor,
            )
            used, per_state = self._bump_tool_use(state2, "CALCULATING")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            sensitivity = inv_sens.data
            scenario_financials = compute_scenario_financials(assumptions, budget, revenue["scenarios"])

            cv = str(self.config["meta"]["version"])
            eng_v = engine_version()
            latest = session.scalars(
                select(PlanVersion)
                .where(PlanVersion.project_id == project.id, PlanVersion.scenario_id.is_(None))
                .order_by(PlanVersion.version_no.desc())
                .limit(1)
            ).first()
            next_no = (int(latest.version_no) + 1) if latest is not None else 1
            parent_no = int(latest.version_no) if latest is not None else None

            assumption_row = AssumptionSet(
                id=str(uuid4()),
                project_id=project.id,
                name=f"v{next_no} 假设集（不可变快照）",
                assumptions_json={**assumptions.model_dump(), "_meta": assumption_meta, "config_version": cv},
                is_active=True,
                trace_id=get_trace_id(),
            )
            session.add(assumption_row)
            session.flush()

            site_id = str(state.get("site_id") or snapshot.get("site_id"))
            site_row = session.scalars(
                select(SiteCandidateRecord).where(
                    SiteCandidateRecord.project_id == project.id,
                    SiteCandidateRecord.site_id == site_id,
                )
            ).first()
            if site_row is None:
                site_row = SiteCandidateRecord(id=str(uuid4()), project_id=project.id, site_id=site_id)
                session.add(site_row)
            site_row.name = str(snapshot.get("name", ""))
            site_row.city = str(snapshot.get("city", slots["city"]))
            site_row.district = str(snapshot.get("district", ""))
            site_row.business_area = str(snapshot.get("business_area", ""))
            site_row.site_type = str(snapshot.get("store_type", slots["store_type"]))
            site_row.address = str(snapshot.get("address", ""))
            site_row.lng = snapshot.get("lng")
            site_row.lat = snapshot.get("lat")
            site_row.location_indicators_json = {
                "stage": "stage2",
                "snapshot": snapshot,
                "location_factors": revenue["factors"],
                "location_factor": revenue["location_factor"],
                "total_score": scoring["total_score"],
                "vehicle_index": state.get("vehicle_index"),
                "data_source": state.get("data_source"),
                "data_source_degraded": state.get("data_source_degraded", False),
            }
            site_row.revenue_range_json = {
                "pessimistic_daily_revenue": revenue["pessimistic"]["daily_revenue"],
                "neutral_daily_revenue": revenue["neutral"]["daily_revenue"],
                "optimistic_daily_revenue": revenue["optimistic"]["daily_revenue"],
                "pessimistic_monthly_revenue": revenue["pessimistic"]["monthly_revenue"],
                "neutral_monthly_revenue": revenue["neutral"]["monthly_revenue"],
                "optimistic_monthly_revenue": revenue["optimistic"]["monthly_revenue"],
                "basis": revenue["disclaimer"],
                "is_sample": True,
            }
            site_row.source = str(state.get("data_source") or "mock")
            site_row.is_sample = bool(state.get("data_source_degraded") or state.get("data_source") == "mock")
            site_row.raw_snapshot_ref = f"workflow_run:{state.get('run_id')}"
            site_row.trace_id = get_trace_id()
            site_row.updated_at = utcnow()
            session.flush()

            version_id = str(uuid4())
            version = PlanVersion(
                id=version_id,
                project_id=project.id,
                scenario_id=None,
                version_no=next_no,
                parent_version_no=parent_no,
                status="draft",
                params_hash=params_hash(
                    {
                        "slots": slots,
                        "assumptions": assumptions.model_dump(),
                        "site_id": site_id,
                        "config_version": cv,
                    }
                ),
                params_json={
                    "workflow_run_id": state.get("run_id"),
                    "site_id": site_id,
                    "slots": slots,
                    "assumptions": assumptions.model_dump(),
                    "assumption_meta": assumption_meta,
                    "defaulted_fields": list(state.get("defaulted_fields") or []),
                    "config_version": cv,
                    "engine_version": eng_v,
                },
                result_json={},
                note=None,
                assumption_set_id=assumption_row.id,
                confirmed=False,
                confirmed_at=None,
                confirmed_by=None,
            )
            session.add(version)
            session.flush()

            drafts = build_evidence_drafts(
                slots=slots,
                defaulted_fields=list(state.get("defaulted_fields") or []),
                snapshot=snapshot,
                data_source=str(state.get("data_source") or "mock"),
                degraded=bool(state.get("data_source_degraded", False)),
                degradation_reason=state.get("degradation_reason"),
                revenue_estimate=revenue,
                assumptions=assumptions,
                assumption_meta=assumption_meta,
                finance_result=finance,
                scenario_financials=scenario_financials,
                scoring=scoring,
                sensitivity=sensitivity,
                config=self.config,
                version_no=next_no,
                tool_refs={"snapshot_tool": "location.get_snapshot"},
            )
            refs = persist_evidence_drafts(session, drafts, project_id=project.id, version_id=version.id)
            site_row.evidence_id = refs.get("loc.data_source")
            formulas = build_formula_list(finance, revenue, scoring, sensitivity)
            calc_id = str(uuid4())
            inputs = {
                "slots": slots,
                "budget": budget,
                "site_id": site_id,
                "assumptions": assumptions.model_dump(),
                "assumption_meta": assumption_meta,
                "config_version": cv,
                "defaulted_fields": list(state.get("defaulted_fields") or []),
            }
            input_refs = {
                "inputs": inputs,
                "refs": refs,
                "evidence_ids": list(refs.values()),
                "assumption_set_id": assumption_row.id,
                "site_candidate_id": site_row.id,
                "workflow_run_id": state.get("run_id"),
                "data_source": state.get("data_source"),
                "data_source_degraded": bool(state.get("data_source_degraded", False)),
            }
            result_snapshot = {
                "finance": finance,
                "revenue_estimate": revenue,
                "scenario_financials": scenario_financials,
                "scoring": scoring,
                "sensitivity": sensitivity,
                "config_version": cv,
            }
            calc_row = CalculationResultRecord(
                id=calc_id,
                project_id=project.id,
                version_id=version.id,
                assumption_set_id=assumption_row.id,
                site_candidate_id=site_row.id,
                engine_version=eng_v,
                trace_id=get_trace_id(),
                input_refs_json=input_refs,
                formula_json=formulas,
                result_json=result_snapshot,
            )
            session.add(calc_row)
            session.flush()

            summary = {
                "total_initial": finance["one_time"]["total"],
                "monthly_revenue": finance["revenue"]["monthly_revenue"],
                "monthly_net_cashflow": finance["cashflow"]["monthly_net_cashflow"],
                "payback_available": finance["cashflow"]["payback_available"],
                "payback_months": finance["cashflow"]["payback_months"],
                "breakeven_daily_orders": finance["breakeven"]["daily_orders"],
                "total_score": scoring["total_score"],
                "verdict": scoring["verdict"],
                "verdict_label": scoring["verdict_label"],
                "data_source": state.get("data_source"),
                "data_source_degraded": bool(state.get("data_source_degraded", False)),
                "is_sample": True,
                "report_consistency_passed": None,
            }
            calculation = {
                "calculation_id": calc_id,
                "project_id": project.id,
                "version_id": version.id,
                "engine_version": eng_v,
                "formula": formulas,
                "inputs": inputs,
                "refs": refs,
                "result": result_snapshot,
            }
            payload = {
                "schema": "stage2_result_v1",
                "config_version": cv,
                "engine_version": eng_v,
                "is_sample": True,
                "data_source": state.get("data_source"),
                "data_source_degraded": bool(state.get("data_source_degraded", False)),
                "degradation_reason": state.get("degradation_reason"),
                "profile": slots,
                "defaulted_fields": list(state.get("defaulted_fields") or []),
                "site": snapshot,
                "site_id": site_id,
                "revenue_estimate": revenue,
                "assumptions": assumptions.model_dump(),
                "assumption_meta": assumption_meta,
                "finance": finance,
                "scenario_financials": scenario_financials,
                "scoring": scoring,
                "sensitivity": sensitivity,
                "calculation_id": calc_id,
                "assumption_set_id": assumption_row.id,
                "site_candidate_id": site_row.id,
                "refs": refs,
                "formulas": formulas,
                "inputs": inputs,
                "calculation": calculation,
                "report": None,
                "summary": summary,
                "meta": {
                    "version_status": "draft",
                    "version_id": version.id,
                    "version_no": next_no,
                    "workflow_run_id": state.get("run_id"),
                },
            }
            version.result_json = payload
            session.flush()

            write_audit(
                session,
                project_id=project.id,
                actor=actor,
                action="assumption_set_create",
                target_type="assumption_set",
                target_id=assumption_row.id,
                detail={"version_no": next_no, "config_version": cv, "immutable": True},
            )
            write_audit(
                session,
                project_id=project.id,
                actor=actor,
                action="version_create",
                target_type="plan_version",
                target_id=version.id,
                detail={"version_no": next_no, "status": "draft", "calculation_id": calc_id, "evidence_count": len(refs)},
            )

            return {
                **state2,
                "slots": slots,
                "assumptions": assumptions.model_dump(),
                "assumption_meta": assumption_meta,
                "finance_result": finance,
                "scenario_financials": scenario_financials,
                "scoring": scoring,
                "sensitivity": sensitivity,
                "version_id": version.id,
                "version_no": next_no,
                "assumption_set_id": assumption_row.id,
                "calculation_id": calc_id,
                "calculation": calculation,
                "refs": refs,
                "state": "CALCULATING",
                "history": history,
                "needs_confirmation": False,
                "needs_user_input": False,
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            history.append({"from": "CALCULATING", "to": "CALCULATING", "reason": f"error: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            return {
                **state2,
                "state": "CALCULATING",
                "history": history,
                "error": str(exc),
                "message_to_user": f"工作流在 CALCULATING 停止：{exc}",
                "needs_user_input": False,
                "needs_confirmation": False,
            }

    # ------------------------------------------------------------------ REVIEWING / CONFIRMED / ARCHIVED
    def _handle_report(
        self,
        payload: dict[str, Any],
        rows: list[Any],
        calc_payload: dict[str, Any],
    ) -> dict[str, Any]:
        report = generate_report(payload, rows, calc_payload, self.config)
        return {
            "data": report,
            "source": "computed",
            "confidence": 0.95,
            "raw_result_ref": f"report:{payload.get('meta', {}).get('version_id')}",
            "provider": "internal",
        }

    async def _node_reviewing(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        actor = state.get("actor", "agent")
        history = self._transition(state, "REVIEWING", "计算/证据链完成，生成报告并校验数字一致性")
        state2: WorkflowState = {**state, "state": "REVIEWING", "history": history}
        try:
            version_id = state.get("version_id")
            if not version_id:
                raise VersioningError("缺少计算生成的版本，无法生成报告")
            version = session.get(PlanVersion, version_id)
            if version is None:
                raise NotFoundError(f"未找到版本：{version_id}")
            payload = deepcopy(version.result_json or {})
            rows = evidence_rows_for_version(session, version_id)
            calc_row = vm.calc_for_version(session, version_id)
            calc_payload = {
                "formula_json": calc_row.formula_json if calc_row is not None else payload.get("formulas", []),
                "result_json": calc_row.result_json if calc_row is not None else {},
                "input_refs_json": calc_row.input_refs_json if calc_row is not None else {},
            }
            self._check_tool_budget(state2, "REVIEWING")
            inv = await self.registry.invoke(
                session=session,
                name="report.generate",
                state_name="REVIEWING",
                project_id=state["project_id"],
                params={"version_id": version_id, "evidence_count": len(rows)},
                handler=lambda p: self._handle_report(payload, rows, calc_payload),
                actor=actor,
            )
            used, per_state = self._bump_tool_use(state2, "REVIEWING")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            report = inv.data
            consistency = report.get("consistency") or {}
            if not consistency.get("passed"):
                write_audit(
                    session,
                    project_id=state["project_id"],
                    actor=actor,
                    action="report_consistency_failed",
                    target_type="plan_version",
                    target_id=version_id,
                    detail={"consistency": consistency},
                )
                raise VersioningError(
                    "报告数字一致性校验失败："
                    + json.dumps(
                        {
                            "unmatched": consistency.get("unmatched"),
                            "invalid_evidence_ids": consistency.get("invalid_evidence_ids"),
                        },
                        ensure_ascii=False,
                    )
                )
            payload["report"] = report
            summary = payload.setdefault("summary", {})
            summary["report_consistency_passed"] = True
            meta = payload.setdefault("meta", {})
            meta["version_status"] = "pending_confirm"
            meta["reviewed_at"] = _now_iso()
            version.result_json = payload
            version.status = "pending_confirm"
            session.flush()
            write_audit(
                session,
                project_id=state["project_id"],
                actor=actor,
                action="report_generate",
                target_type="plan_version",
                target_id=version_id,
                detail={
                    "consistency": consistency,
                    "evidence_count": len(rows),
                    "tool_call_id": inv.tool_call_id,
                },
            )
            write_audit(
                session,
                project_id=state["project_id"],
                actor=actor,
                action="version_submit_review",
                target_type="plan_version",
                target_id=version_id,
                detail={"version_no": state.get("version_no"), "status": "pending_confirm"},
            )
            message = (
                f"方案 v{state.get('version_no')} 报告已生成并通过数字一致性校验"
                f"（检查 {consistency.get('checked_count')} 个数字、引用 {consistency.get('cited_evidence_id_count')} 个证据编号）。"
                "当前版本状态为 pending_confirm，需用户显式 confirmed=true 后才会应用。"
            )
            calculation = deepcopy(state.get("calculation") or {})
            if calc_row is not None:
                calculation.update(
                    {
                        "calculation_id": calc_row.id,
                        "engine_version": calc_row.engine_version,
                        "formula": calc_row.formula_json,
                        "inputs": (calc_row.input_refs_json or {}).get("inputs", {}),
                        "refs": (calc_row.input_refs_json or {}).get("refs", {}),
                        "result": calc_row.result_json,
                    }
                )
            return {
                **state2,
                "report": report,
                "calculation": calculation,
                "state": "REVIEWING",
                "history": history,
                "needs_confirmation": True,
                "needs_user_input": False,
                "message_to_user": message,
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            history.append({"from": "REVIEWING", "to": "REVIEWING", "reason": f"error: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            return {
                **state2,
                "state": "REVIEWING",
                "history": history,
                "error": str(exc),
                "message_to_user": f"工作流在 REVIEWING 停止：{exc}",
                "needs_user_input": False,
                "needs_confirmation": False,
            }

    def _handle_confirm(
        self, session: Session, project: Project, version_id: str, reason: str | None, actor: str
    ) -> dict[str, Any]:
        version, superseded = vm.confirm_version(
            session, project, version_id, confirmed=True, reason=reason, actor=actor
        )
        return {
            "data": {
                "version_id": version.id,
                "version_no": version.version_no,
                "status": version.status,
                "superseded_version_nos": superseded,
            },
            "source": "computed",
            "confidence": 1.0,
            "raw_result_ref": f"version:{version.id}",
            "provider": "internal",
        }

    async def _node_confirmed(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        actor = state.get("actor", "api_user")
        history = list(state.get("history") or [])
        current = state.get("state") or "REVIEWING"
        if current != "CONFIRMED":
            history.append({"from": current, "to": "CONFIRMED", "reason": "用户 confirmed=true 二次确认应用版本", "ts": _now_iso()})
        state2: WorkflowState = {**state, "state": "CONFIRMED", "history": history}
        try:
            project = session.get(Project, state["project_id"])
            if project is None:
                raise NotFoundError(f"未找到项目：{state['project_id']}")
            version_id = state.get("version_id")
            if not version_id:
                raise VersioningError("缺少待确认版本 id")
            self._check_tool_budget(state2, "CONFIRMED")
            inv = await self.registry.invoke(
                session=session,
                name="version.confirm",
                state_name="CONFIRMED",
                project_id=project.id,
                params={"version_id": version_id, "reason": state.get("reason")},
                handler=lambda p: self._handle_confirm(session, project, version_id, state.get("reason"), actor),
                confirmed=True,
                actor=actor,
            )
            used, per_state = self._bump_tool_use(state2, "CONFIRMED")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            data = inv.data
            superseded = data.get("superseded_version_nos", [])
            message = f"已确认并应用版本 v{data.get('version_no')}。"
            if superseded:
                message += "旧已确认版本已自动归档：" + "、".join(f"v{n}" for n in superseded) + "；可通过回退恢复。"
            return {
                **state2,
                "state": "CONFIRMED",
                "history": history,
                "confirmed": True,
                "superseded_version_nos": superseded,
                "needs_confirmation": False,
                "needs_user_input": False,
                "message_to_user": message,
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            history.append({"from": "CONFIRMED", "to": "CONFIRMED", "reason": f"error: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            return {
                **state2,
                "state": "CONFIRMED",
                "history": history,
                "error": str(exc),
                "message_to_user": f"工作流在 CONFIRMED 停止：{exc}",
                "needs_confirmation": False,
                "needs_user_input": False,
            }

    def _handle_archive(
        self, session: Session, project: Project, version_id: str, reason: str | None, actor: str
    ) -> dict[str, Any]:
        version = vm.archive_version(
            session, project, version_id, confirmed=True, reason=reason, actor=actor
        )
        return {
            "data": {"version_id": version.id, "version_no": version.version_no, "status": version.status},
            "source": "computed",
            "confidence": 1.0,
            "raw_result_ref": f"version:{version.id}",
            "provider": "internal",
        }

    async def _node_archived(self, state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        actor = state.get("actor", "api_user")
        history = list(state.get("history") or [])
        current = state.get("state") or "CONFIRMED"
        if current != "ARCHIVED":
            history.append({"from": current, "to": "ARCHIVED", "reason": "已确认版本归档（历史只读保留，可回退）", "ts": _now_iso()})
        state2: WorkflowState = {**state, "state": "ARCHIVED", "history": history}
        try:
            project = session.get(Project, state["project_id"])
            if project is None:
                raise NotFoundError(f"未找到项目：{state['project_id']}")
            version_id = state.get("version_id")
            if not version_id:
                raise VersioningError("缺少待归档版本 id")
            self._check_tool_budget(state2, "ARCHIVED")
            inv = await self.registry.invoke(
                session=session,
                name="version.archive",
                state_name="ARCHIVED",
                project_id=project.id,
                params={"version_id": version_id, "reason": state.get("reason")},
                handler=lambda p: self._handle_archive(session, project, version_id, state.get("reason"), actor),
                confirmed=True,
                actor=actor,
            )
            used, per_state = self._bump_tool_use(state2, "ARCHIVED")
            state2.update(tool_calls_used=used, state_tool_calls=per_state)
            data = inv.data
            return {
                **state2,
                "state": "ARCHIVED",
                "history": history,
                "archive_requested": False,
                "needs_confirmation": False,
                "needs_user_input": False,
                "message_to_user": f"版本 v{data.get('version_no')} 已归档；全部历史与证据保留，可通过版本回退恢复为新版本。",
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            history.append({"from": "ARCHIVED", "to": "ARCHIVED", "reason": f"error: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            return {
                **state2,
                "state": "ARCHIVED",
                "history": history,
                "error": str(exc),
                "message_to_user": f"工作流在 ARCHIVED 停止：{exc}",
                "needs_confirmation": False,
                "needs_user_input": False,
            }

    # ------------------------------------------------------------------ 路由函数（受控条件）
    def _entry_route(self, state: WorkflowState) -> str:
        if state.get("entry") == "archive":
            return "ARCHIVED"
        return "CONFIRMED" if state.get("entry") == "confirm" else "COLLECTING"

    def _route_after_collecting(self, state: WorkflowState) -> str:
        if state.get("error") or state.get("missing_slots"):
            return END
        return "VALIDATING"

    def _route_after_validating(self, state: WorkflowState) -> str:
        if state.get("error") or state.get("validation_errors") or state.get("missing_slots"):
            return END
        return "LOCATING"

    def _route_after_locating(self, state: WorkflowState) -> str:
        if state.get("error") or state.get("missing_slots"):
            return END
        return "ESTIMATING"

    def _route_after_estimating(self, state: WorkflowState) -> str:
        return END if state.get("error") else "CALCULATING"

    def _route_after_calculating(self, state: WorkflowState) -> str:
        return END if state.get("error") else "REVIEWING"

    def _route_after_reviewing(self, state: WorkflowState) -> str:
        if state.get("error"):
            return END
        return "CONFIRMED" if state.get("confirmed") else END

    def _route_after_confirmed(self, state: WorkflowState) -> str:
        if state.get("error"):
            return END
        return "ARCHIVED" if state.get("archive_requested") else END

    # ------------------------------------------------------------------ 项目与状态快照
    def create_project(self, session: Session, *, name: str, profile: UserProfile, actor: str = "api") -> Project:
        data = profile.model_dump(exclude_unset=True, exclude_none=True)
        project = Project(id=str(uuid4()), name=(name or "").strip() or "我的开店方案", profile_json=data)
        session.add(project)
        session.flush()
        sync_profile_record(session, project, data)
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="create_project",
            target_type="project",
            target_id=project.id,
            detail={"via": "api_v2", "profile_fields": sorted(data.keys())},
        )
        session.flush()
        return project

    def update_profile(
        self, session: Session, project: Project, payload: dict[str, Any], *, actor: str = "api"
    ) -> UserProfile:
        """增量更新阶段二工作流使用的画像（不触碰已确认版本）。"""
        current = self._profile_slots(session, project)
        merged = {**current, **{k: v for k, v in payload.items() if v is not None}}
        profile = UserProfile(**merged)
        data = profile.model_dump(exclude_unset=True, exclude_none=True)
        project.profile_json = data
        sync_profile_record(session, project, data)
        project.updated_at = utcnow()
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="update_profile",
            target_type="project",
            target_id=project.id,
            detail={"via": "api_v2", "profile_fields": sorted(data.keys())},
        )
        session.flush()
        return profile

    def _profile_slots(self, session: Session, project: Project) -> dict[str, Any]:
        row = get_profile_record(session, project.id)
        data: dict[str, Any] = {}
        if row is not None:
            for field in PROFILE_FIELDS:
                value = getattr(row, field)
                if value not in (None, ""):
                    data[field] = value
        else:
            for field in PROFILE_FIELDS:
                value = (project.profile_json or {}).get(field)
                if value not in (None, ""):
                    data[field] = value
        return data

    @staticmethod
    def _public_state(state: WorkflowState) -> dict[str, Any]:
        keys = (
            "run_id",
            "project_id",
            "entry",
            "sanitized_text",
            "security",
            "slots",
            "defaulted_fields",
            "missing_slots",
            "questions",
            "validation_errors",
            "question_round",
            "max_question_rounds",
            "tool_calls_used",
            "max_tool_calls",
            "state_tool_calls",
            "history",
            "snapshot",
            "site_id",
            "vehicle_index",
            "data_source",
            "data_source_degraded",
            "degradation_reason",
            "revenue_estimate",
            "assumptions_override",
            "assumptions",
            "assumption_meta",
            "finance_result",
            "scenario_financials",
            "scoring",
            "sensitivity",
            "version_id",
            "version_no",
            "assumption_set_id",
            "calculation_id",
            "calculation",
            "refs",
            "report",
            "needs_user_input",
            "needs_confirmation",
            "message_to_user",
            "error",
            "confirmed",
            "archive_requested",
            "reason",
        )
        out: dict[str, Any] = {}
        for key in keys:
            if key in state:
                out[key] = state[key]
        return out

    def _state_from_run(self, run: AgentWorkflowRun) -> WorkflowState:
        state: dict[str, Any] = dict(run.result_json or {})
        state["run_id"] = run.id
        state["project_id"] = run.project_id
        state["state"] = run.state
        state["slots"] = dict(run.slots_json or {})
        state["missing_slots"] = list(run.missing_slots_json or [])
        state["questions"] = list(run.questions_json or [])
        state["validation_errors"] = list(state.get("validation_errors") or [])
        state["question_round"] = run.question_round
        state["tool_calls_used"] = run.tool_calls_used
        state["max_question_rounds"] = run.max_question_rounds
        state["max_tool_calls"] = run.max_tool_calls
        state["history"] = list(run.transitions_json or [])
        state["version_id"] = run.version_id
        state["version_no"] = run.version_no
        state["state_tool_calls"] = dict(state.get("state_tool_calls") or {})
        return state  # type: ignore[return-value]

    def _save_run(self, session: Session, run: AgentWorkflowRun, final: WorkflowState) -> None:
        old_history = list(run.transitions_json or [])
        new_history = list(final.get("history") or old_history)
        for event in new_history[len(old_history):]:
            write_audit(
                session,
                project_id=run.project_id,
                actor=str(final.get("actor") or "agent"),
                action="workflow_transition",
                target_type="workflow_run",
                target_id=run.id,
                detail={
                    "from": event.get("from"),
                    "to": event.get("to"),
                    "reason": event.get("reason"),
                    "run_state": event.get("to"),
                },
            )
        run.state = str(final.get("state") or run.state)
        run.slots_json = dict(final.get("slots") or run.slots_json or {})
        run.missing_slots_json = list(final.get("missing_slots") or [])
        run.questions_json = list(final.get("questions") or [])
        run.question_round = int(final.get("question_round") or 0)
        run.tool_calls_used = int(final.get("tool_calls_used") or 0)
        run.max_question_rounds = int(final.get("max_question_rounds") or self.workflow_cfg["max_question_rounds"])
        run.max_tool_calls = int(final.get("max_tool_calls") or self.workflow_cfg["max_tool_calls"])
        run.version_id = final.get("version_id") or run.version_id
        run.version_no = final.get("version_no") or run.version_no
        run.transitions_json = new_history
        run.message = final.get("message_to_user") or final.get("error")
        run.error = final.get("error")
        run.result_json = self._public_state(final)
        run.updated_at = utcnow()
        session.flush()

    async def _run_graph(
        self,
        session: Session,
        project: Project,
        initial: WorkflowState,
        run: AgentWorkflowRun | None,
    ) -> WorkflowState:
        started = time.perf_counter()
        try:
            final: WorkflowState = await self.graph.ainvoke(  # type: ignore[assignment]
                initial, config={"configurable": {"session": session, "actor": initial.get("actor", "agent")}}
            )
        except Exception as exc:  # noqa: BLE001
            history = list(initial.get("history") or [])
            history.append({"from": initial.get("state", "COLLECTING"), "to": initial.get("state", "COLLECTING"), "reason": f"exception: {str(exc)[:200]}", "ts": _now_iso(), "error": True})
            final = {**initial, "history": history, "error": str(exc), "message_to_user": f"工作流执行异常：{exc}"}  # type: ignore[assignment]
        if run is not None:
            self._save_run(session, run, final)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        log_event(
            logger,
            "workflow_run_completed",
            trace_id=get_trace_id(),
            run_id=run.id if run is not None else initial.get("run_id"),
            project_id=project.id,
            state=final.get("state"),
            version_no=final.get("version_no"),
            tool_calls_used=int(final.get("tool_calls_used") or 0),
            duration_ms=duration_ms,
            llm_enabled=bool(self.settings.llm_enabled),
            token_usage=None,
            token_usage_available=False,
            data_source=final.get("data_source"),
            data_source_degraded=bool(final.get("data_source_degraded", False)),
            error=final.get("error"),
        )
        if final.get("data_source_degraded"):
            log_event(
                logger,
                "data_source_degraded",
                trace_id=get_trace_id(),
                run_id=run.id if run is not None else initial.get("run_id"),
                project_id=project.id,
                requested_mode=self.location.requested_mode,
                active_mode=final.get("data_source"),
                reason=final.get("degradation_reason"),
            )
        return final

    # ------------------------------------------------------------------ 对外编排方法
    async def start_workflow(
        self,
        session: Session,
        project: Project,
        *,
        message: str | None = None,
        site_id: str | None = None,
        assumptions_override: dict[str, Any] | None = None,
        actor: str = "api",
    ) -> AgentWorkflowRun:
        cfg = self.workflow_cfg
        slots = self._profile_slots(session, project)
        if site_id:
            slots["site_id"] = site_id
        run = AgentWorkflowRun(
            id=str(uuid4()),
            project_id=project.id,
            state="COLLECTING",
            slots_json=slots,
            missing_slots_json=[],
            questions_json=[],
            question_round=0,
            tool_calls_used=0,
            max_question_rounds=int(cfg["max_question_rounds"]),
            max_tool_calls=int(cfg["max_tool_calls"]),
            transitions_json=[],
            result_json={},
        )
        session.add(run)
        session.flush()
        initial: WorkflowState = {
            "run_id": run.id,
            "project_id": project.id,
            "entry": "run",
            "actor": actor,
            "message": message or "",
            "slots": slots,
            "defaulted_fields": [],
            "missing_slots": [],
            "questions": [],
            "validation_errors": [],
            "question_round": 0,
            "max_question_rounds": int(cfg["max_question_rounds"]),
            "max_tool_calls": int(cfg["max_tool_calls"]),
            "tool_calls_used": 0,
            "state_tool_calls": {},
            "state": "COLLECTING",
            "history": [{"from": "START", "to": "COLLECTING", "reason": "workflow_start", "ts": _now_iso()}],
            "assumptions_override": dict(assumptions_override or {}),
            "needs_user_input": False,
            "needs_confirmation": False,
            "error": None,
        }
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="workflow_start",
            target_type="workflow_run",
            target_id=run.id,
            detail={"slots_initial": sorted(slots.keys()), "has_message": bool(message), "assumptions_override": assumptions_override or {}},
        )
        await self._run_graph(session, project, initial, run)
        return run

    async def send_message(
        self, session: Session, project: Project, message: str, *, actor: str = "api"
    ) -> AgentWorkflowRun:
        run = session.scalars(
            select(AgentWorkflowRun)
            .where(AgentWorkflowRun.project_id == project.id)
            .order_by(AgentWorkflowRun.created_at.desc())
            .limit(1)
        ).first()
        if run is None:
            raise NotFoundError("尚未启动工作流，请先调用 POST /api/v2/projects/{project_id}/workflow/start")
        if run.state != "COLLECTING":
            raise VersioningError(
                f"当前工作流状态为 {run.state}，不能继续以消息推进；请确认/归档，或重新调用 /workflow/start 发起新测算。"
            )
        state = self._state_from_run(run)
        state["entry"] = "run"
        state["actor"] = actor
        state["message"] = message or ""
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="workflow_message",
            target_type="workflow_run",
            target_id=run.id,
            detail={"state": run.state, "question_round": run.question_round},
        )
        await self._run_graph(session, project, state, run)
        return run

    def latest_run(self, session: Session, project_id: str) -> AgentWorkflowRun:
        run = session.scalars(
            select(AgentWorkflowRun)
            .where(AgentWorkflowRun.project_id == project_id)
            .order_by(AgentWorkflowRun.created_at.desc())
            .limit(1)
        ).first()
        if run is None:
            raise NotFoundError(f"项目 {project_id} 尚未启动工作流")
        return run

    def _latest_version(self, session: Session, project_id: str) -> PlanVersion | None:
        return session.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id, PlanVersion.scenario_id.is_(None))
            .order_by(PlanVersion.version_no.desc())
            .limit(1)
        ).first()

    def _run_for_version(self, session: Session, project_id: str, version_id: str) -> AgentWorkflowRun | None:
        return session.scalars(
            select(AgentWorkflowRun)
            .where(AgentWorkflowRun.project_id == project_id, AgentWorkflowRun.version_id == version_id)
            .order_by(AgentWorkflowRun.created_at.desc())
            .limit(1)
        ).first()

    async def confirm(
        self,
        session: Session,
        project: Project,
        *,
        version_ref: str | None = None,
        confirmed: bool = False,
        reason: str | None = None,
        actor: str = "api_user",
    ) -> dict[str, Any]:
        if not confirmed:
            raise ConfirmationRequired(
                "confirm_version",
                "即将确认并应用方案版本（旧已确认版本会自动归档，可回退），请用户确认（confirmed=true）后再执行。",
            )
        if version_ref:
            version = vm.resolve_version(session, project.id, version_ref)
        else:
            latest = self._latest_version(session, project.id)
            if latest is None:
                raise NotFoundError("当前项目没有可确认的方案版本，请先运行工作流生成版本")
            version = latest
        if version.status == "confirmed":
            run = self._run_for_version(session, project.id, version.id)
            return {
                "trace_id": get_trace_id(),
                "project_id": project.id,
                "version": vm.version_out(session, version),
                "superseded_version_nos": [],
                "workflow": self.workflow_response(session, run) if run is not None else None,
                "message": f"版本 v{version.version_no} 已处于 confirmed 状态。",
            }
        if version.status == "archived":
            raise VersioningError(
                f"版本 v{version.version_no} 已归档，不能直接确认；请使用版本回退接口从该版本恢复为新版本。"
            )
        if version.status not in {"pending_confirm", "draft"}:
            raise VersioningError(f"版本 v{version.version_no} 当前状态为 {version.status}，不可确认")

        run = self._run_for_version(session, project.id, version.id)
        if run is not None:
            initial = self._state_from_run(run)
            if initial.get("state") != "CONFIRMED":
                initial["state"] = "REVIEWING" if initial.get("state") == "REVIEWING" else initial.get("state", "REVIEWING")
        else:
            initial = {
                "project_id": project.id,
                "state": "REVIEWING",
                "history": [],
                "slots": dict((version.params_json or {}).get("slots") or {}),
                "version_id": version.id,
                "version_no": version.version_no,
            }  # type: ignore[assignment]
        initial["entry"] = "confirm"
        initial["actor"] = actor
        initial["reason"] = reason
        initial["confirmed"] = True
        initial["archive_requested"] = False
        final = await self._run_graph(session, project, initial, run)
        if final.get("error"):
            raise VersioningError(str(final["error"]))
        refreshed = vm.resolve_version(session, project.id, version.id)
        return {
            "trace_id": get_trace_id(),
            "project_id": project.id,
            "version": vm.version_out(session, refreshed),
            "superseded_version_nos": list(final.get("superseded_version_nos") or []),
            "workflow": self.workflow_response(session, run) if run is not None else None,
            "message": str(final.get("message_to_user") or ""),
        }

    async def archive(
        self,
        session: Session,
        project: Project,
        *,
        version_ref: str | None = None,
        confirmed: bool = False,
        reason: str | None = None,
        actor: str = "api_user",
    ) -> dict[str, Any]:
        if not confirmed:
            raise ConfirmationRequired(
                "archive_version",
                "即将归档已确认版本（归档后仍可通过回退恢复为新版本），请用户确认（confirmed=true）后再执行。",
            )
        if version_ref:
            version = vm.resolve_version(session, project.id, version_ref)
        else:
            latest = self._latest_version(session, project.id)
            if latest is None:
                raise NotFoundError("当前项目没有可归档的方案版本")
            version = latest
        if version.status == "archived":
            run = self._run_for_version(session, project.id, version.id)
            return {
                "trace_id": get_trace_id(),
                "project_id": project.id,
                "version": vm.version_out(session, version),
                "workflow": self.workflow_response(session, run) if run is not None else None,
                "message": f"版本 v{version.version_no} 已处于 archived 状态。",
            }
        if version.status != "confirmed":
            raise VersioningError(
                f"只有已确认版本可以归档；v{version.version_no} 当前状态为 {version.status}"
            )
        run = self._run_for_version(session, project.id, version.id)
        if run is not None:
            initial = self._state_from_run(run)
            initial["state"] = "CONFIRMED"
            initial["confirmed"] = True
        else:
            initial = {
                "project_id": project.id,
                "state": "CONFIRMED",
                "history": [],
                "slots": dict((version.params_json or {}).get("slots") or {}),
                "version_id": version.id,
                "version_no": version.version_no,
                "confirmed": True,
            }  # type: ignore[assignment]
        initial["entry"] = "archive"
        initial["archive_requested"] = True
        initial["actor"] = actor
        initial["reason"] = reason
        final = await self._run_graph(session, project, initial, run)
        if final.get("error"):
            raise VersioningError(str(final["error"]))
        refreshed = vm.resolve_version(session, project.id, version.id)
        return {
            "trace_id": get_trace_id(),
            "project_id": project.id,
            "version": vm.version_out(session, refreshed),
            "workflow": self.workflow_response(session, run) if run is not None else None,
            "message": str(final.get("message_to_user") or ""),
        }

    def report_for_version(self, session: Session, project: Project, version_ref: str) -> dict[str, Any]:
        version = vm.resolve_version(session, project.id, version_ref)
        payload = version.result_json or {}
        report = payload.get("report")
        if not isinstance(report, dict):
            raise NotFoundError(f"版本 v{version.version_no} 尚未生成报告，请先运行工作流到 REVIEWING")
        rows = evidence_rows_for_version(session, version.id)
        return {
            "trace_id": get_trace_id(),
            "project_id": project.id,
            "version": vm.version_out(session, version),
            "report": report,
            "evidence": [
                {
                    "evidence_id": row.evidence_id,
                    "key": row.metric,
                    "label": row.label,
                    "source": row.source or row.source_type,
                    "source_type": row.source_type,
                    "source_name": row.source_name,
                    "value_num": row.value_num,
                    "value_text": row.value_text,
                    "unit": row.unit,
                    "tool": row.tool or row.tool_name,
                    "params": row.params_json or {},
                    "caliber": row.caliber,
                    "confidence": row.confidence,
                    "is_sample": row.is_sample,
                    "as_of": row.as_of,
                    "retrieved_at": row.retrieved_at or row.as_of,
                    "raw_result_ref": row.raw_result_ref,
                    "lineage": row.lineage_json or [],
                }
                for row in rows
            ],
        }

    def workflow_response(self, session: Session, run: AgentWorkflowRun) -> dict[str, Any]:
        final_state: dict[str, Any] = dict(run.result_json or {})
        version_row = session.get(PlanVersion, run.version_id) if run.version_id else None
        version_dict = vm.version_out(session, version_row) if version_row is not None else None
        report = None
        if version_row is not None:
            report = (version_row.result_json or {}).get("report")
        if report is None:
            report = final_state.get("report")
        calc_row = vm.calc_for_version(session, run.version_id) if run.version_id else None
        calculation: dict[str, Any] | None = None
        if calc_row is not None:
            refs_json = calc_row.input_refs_json or {}
            calculation = {
                "calculation_id": calc_row.id,
                "project_id": calc_row.project_id,
                "version_id": calc_row.version_id,
                "engine_version": calc_row.engine_version,
                "formula": calc_row.formula_json or [],
                "inputs": refs_json.get("inputs", {}),
                "refs": refs_json.get("refs", {}),
                "input_refs": refs_json,
                "result": calc_row.result_json or {},
            }
        elif final_state.get("calculation"):
            calculation = final_state["calculation"]

        snapshot = final_state.get("snapshot") or {}
        site_summary = None
        if snapshot:
            site_summary = {
                "site_id": snapshot.get("site_id"),
                "name": snapshot.get("name"),
                "city": snapshot.get("city"),
                "district": snapshot.get("district"),
                "business_area": snapshot.get("business_area"),
                "store_type": snapshot.get("store_type"),
                "data_mode": snapshot.get("data_mode"),
                "is_sample": snapshot.get("is_sample"),
                "confidence": snapshot.get("confidence"),
                "traffic": snapshot.get("traffic"),
                "competition": snapshot.get("competition"),
                "consumption": snapshot.get("consumption"),
                "audience": snapshot.get("audience"),
                "reachability": snapshot.get("reachability"),
                "heatmap": snapshot.get("heatmap"),
            }
        needs_confirmation = bool(
            (run.state == "REVIEWING" and version_row is not None and version_row.status == "pending_confirm")
            or (version_row is not None and version_row.status == "pending_confirm")
        )
        return {
            "trace_id": get_trace_id(),
            "run_id": run.id,
            "project_id": run.project_id,
            "state": run.state,
            "needs_user_input": bool(final_state.get("needs_user_input", False)),
            "needs_confirmation": needs_confirmation,
            "missing_slots": list(run.missing_slots_json or []),
            "questions": list(run.questions_json or []),
            "question_round": run.question_round,
            "max_question_rounds": run.max_question_rounds,
            "tool_calls_used": run.tool_calls_used,
            "max_tool_calls": run.max_tool_calls,
            "slots": dict(run.slots_json or {}),
            "defaulted_fields": list(final_state.get("defaulted_fields") or []),
            "validation_errors": list(final_state.get("validation_errors") or []),
            "security": final_state.get("security"),
            "data_source": final_state.get("data_source"),
            "data_source_degraded": bool(final_state.get("data_source_degraded", False)),
            "degradation_reason": final_state.get("degradation_reason"),
            "site": site_summary,
            "revenue_estimate": final_state.get("revenue_estimate"),
            "assumptions": final_state.get("assumptions"),
            "assumption_meta": final_state.get("assumption_meta"),
            "finance": final_state.get("finance_result"),
            "scenario_financials": final_state.get("scenario_financials"),
            "calculation": calculation,
            "scoring": final_state.get("scoring"),
            "sensitivity": final_state.get("sensitivity"),
            "version": version_dict,
            "report": report,
            "transitions": list(run.transitions_json or []),
            "message": run.message,
            "error": run.error,
            "config_version": str(self.config["meta"]["version"]),
            "engine_version": engine_version(),
        }
