"""阶段二工具注册表与统一调用层：声明式权限、限流、租户隔离、成本、数据分级、二次确认与 tool_calls 日志。"""

from __future__ import annotations

import inspect
import logging
import re
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from restaurant_roi.models import ToolCall
from restaurant_roi.logging_conf import log_event
from restaurant_roi.stage2_config import load_engine_config, load_tool_registry_config
from restaurant_roi.trace import get_trace_id

_RATE_RE = re.compile(r"^\s*(\d+)\s*/\s*(min|minute|s|sec|hour)\s*$")
logger = logging.getLogger("restaurant_roi.tools")


class ToolError(Exception):
    pass


class ToolNotFoundError(ToolError):
    pass


class ToolNotAllowedError(ToolError):
    pass


class ToolRateLimitError(ToolError):
    pass


class ToolBudgetExceededError(ToolError):
    pass


class ToolConfirmationRequired(ToolError):
    pass


class ToolSpec(BaseModel):
    """工具声明（来自 data/tool_registry.json）。"""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    scopes: list[str] = Field(default_factory=list)
    rate_limit: str = "60/min"
    tenant_scoped: bool = True
    cost: float = Field(default=0.0, ge=0)
    data_classification: str = "internal"
    requires_user_confirm: bool = False
    allowed_states: list[str] = Field(default_factory=list)
    provider_switchable: bool = False

    @property
    def rate_limit_window_seconds(self) -> int:
        match = _RATE_RE.match(self.rate_limit)
        if not match:
            return 60
        unit = match.group(2)
        return {"min": 60, "minute": 60, "s": 1, "sec": 1, "hour": 3600}[unit]

    @property
    def rate_limit_count(self) -> int:
        match = _RATE_RE.match(self.rate_limit)
        if not match:
            return 60
        return int(match.group(1))


class ToolInvocationResult(BaseModel):
    tool: str
    tool_call_id: int
    source: str
    confidence: float = Field(ge=0, le=1)
    data: Any
    raw_result_ref: str | None = None
    degraded: bool = False
    degradation_reason: str | None = None
    latency_ms: float = 0.0
    provider: str = "internal"


class ToolRegistry:
    """统一工具调用层：状态白名单 + 限流 + 租户/二次确认校验 + tool_calls 统一落库。"""

    def __init__(
        self,
        specs: dict[str, ToolSpec],
        state_allowed_tools: dict[str, list[str]] | None = None,
    ) -> None:
        self.specs = specs
        self.state_allowed_tools = state_allowed_tools or {}
        self._calls: dict[str, deque[float]] = defaultdict(deque)

    @classmethod
    def from_config(cls) -> "ToolRegistry":
        raw = load_tool_registry_config()["tools"]
        specs = {name: ToolSpec.model_validate({**spec, "name": name}) for name, spec in raw.items()}
        cfg = load_engine_config()
        state_tools = {state: list(spec.get("allowed_tools", [])) for state, spec in cfg["workflow"]["states"].items()}
        registry = cls(specs, state_tools)
        registry.validate()
        return registry

    def validate(self) -> None:
        for state, tools in self.state_allowed_tools.items():
            for name in tools:
                if name not in self.specs:
                    raise ToolError(f"状态 {state} 允许的工具未在注册表声明：{name}")
                spec = self.specs[name]
                if spec.allowed_states and state not in spec.allowed_states:
                    raise ToolError(f"工具 {name} 的 allowed_states 不包含状态 {state}")

    def get(self, name: str) -> ToolSpec:
        spec = self.specs.get(name)
        if spec is None:
            raise ToolNotFoundError(f"未声明的工具：{name}")
        return spec

    def describe(self) -> list[dict[str, Any]]:
        return [spec.model_dump() for spec in self.specs.values()]

    def _check_rate_limit(self, spec: ToolSpec, tenant_key: str) -> None:
        now = time.monotonic()
        window = spec.rate_limit_window_seconds
        bucket = self._calls[f"{tenant_key}:{spec.name}"]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= spec.rate_limit_count:
            raise ToolRateLimitError(
                f"工具 {spec.name} 触发限流（{spec.rate_limit}），请稍后重试"
            )
        bucket.append(now)

    async def invoke(
        self,
        *,
        session: Session,
        name: str,
        state_name: str,
        project_id: str,
        params: dict[str, Any],
        handler: Callable[[dict[str, Any]], Any],
        tenant_id: str | None = None,
        confirmed: bool = False,
        actor: str = "agent",
    ) -> ToolInvocationResult:
        spec = self.get(name)
        if spec.allowed_states and state_name not in spec.allowed_states:
            raise ToolNotAllowedError(
                f"状态 {state_name} 不允许调用工具 {name}（允许状态：{', '.join(spec.allowed_states)}）"
            )
        if state_name in self.state_allowed_tools and name not in self.state_allowed_tools[state_name]:
            raise ToolNotAllowedError(f"状态 {state_name} 的允许工具集不包含 {name}")
        tenant_key = (tenant_id or project_id) if spec.tenant_scoped else "global"
        if spec.tenant_scoped and not tenant_key:
            raise ToolError(f"工具 {name} 要求租户隔离（tenant_id/project_id 缺失）")
        if spec.requires_user_confirm and not confirmed:
            raise ToolConfirmationRequired(f"工具 {name} 需要用户二次确认（confirmed=true）后才能调用")
        self._check_rate_limit(spec, tenant_key)

        started = time.perf_counter()
        try:
            outcome = handler(params)
            if inspect.isawaitable(outcome):
                outcome = await outcome
            if isinstance(outcome, ToolInvocationResult):
                data = outcome.data
                source = outcome.source
                confidence = outcome.confidence
                raw_result_ref = outcome.raw_result_ref
                degraded = outcome.degraded
                degradation_reason = outcome.degradation_reason
                provider = outcome.provider
            elif isinstance(outcome, dict) and ("data" in outcome or "source" in outcome):
                data = outcome.get("data")
                source = str(outcome.get("source", "computed"))
                confidence = float(outcome.get("confidence", 1.0))
                raw_result_ref = outcome.get("raw_result_ref")
                degraded = bool(outcome.get("degraded", False))
                degradation_reason = outcome.get("degradation_reason")
                provider = str(outcome.get("provider", "internal"))
            else:
                data = outcome
                source = "computed"
                confidence = 1.0
                raw_result_ref = None
                degraded = False
                degradation_reason = None
                provider = "internal"
            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            row = ToolCall(
                trace_id=get_trace_id(),
                project_id=project_id,
                provider=provider,
                tool=name,
                capability=name,
                params_json=params,
                status="success",
                source=source,
                confidence=confidence,
                raw_result_ref=raw_result_ref,
                latency_ms=latency_ms,
            )
            session.add(row)
            session.flush()
            if not row.raw_result_ref:
                row.raw_result_ref = f"tool_calls:{row.id}"
            log_event(
                logger,
                "tool_call",
                trace_id=get_trace_id(),
                tool=name,
                state=state_name,
                project_id=project_id,
                status="success",
                source=source,
                provider=provider,
                degraded=degraded,
                cost=spec.cost,
                latency_ms=latency_ms,
            )
            return ToolInvocationResult(
                tool=name,
                tool_call_id=row.id,
                source=source,
                confidence=confidence,
                data=data,
                raw_result_ref=row.raw_result_ref,
                degraded=degraded,
                degradation_reason=degradation_reason,
                latency_ms=latency_ms,
                provider=provider,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            row = ToolCall(
                trace_id=get_trace_id(),
                project_id=project_id,
                provider=spec.name.split(".")[0],
                tool=name,
                capability=name,
                params_json=params,
                status="error",
                source="computed" if not spec.provider_switchable else "mock",
                latency_ms=latency_ms,
                error=str(exc)[:2000],
            )
            session.add(row)
            session.flush()
            log_event(
                logger,
                "tool_call",
                trace_id=get_trace_id(),
                tool=name,
                state=state_name,
                project_id=project_id,
                status="error",
                source=row.source,
                provider=spec.name.split(".")[0],
                degraded=False,
                cost=spec.cost,
                latency_ms=latency_ms,
                error=str(exc)[:300],
            )
            raise
