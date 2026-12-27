"""阶段一（可运行底座）业务编排。

覆盖：用户画像入库、17 项位置能力查询与审计、成本假设集、确定性测算结果、
项目级方案版本与确认门禁。所有写操作均带 trace_id，并写 audit_logs / tool_calls。
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from restaurant_roi.assumptions import (
    category_label,
    load_cost_templates,
    load_mock_fixtures,
    store_type_label,
)
from restaurant_roi.audit import write_audit
from restaurant_roi.calc_service import ASSUMPTION_AS_OF, params_hash
from restaurant_roi.domain import (
    CalculationResponse,
    CalculationResult,
    CalculateRequest,
    ConfirmVersionRequest,
    ConfirmVersionResponse,
    CostAssumptions,
    FormulaItem,
    LocationQueryRequest,
    LocationQueryResponse,
    PlanVersion,
    ProfileUpdateResponse,
    RevenueRange,
    SiteCandidate,
    UserProfile,
    VersionListResponse,
)
from restaurant_roi.evidence import record_evidence
from restaurant_roi.location import LocationService, compute_location_score
from restaurant_roi.location.base import LocationQueryResult, SiteSnapshot
from restaurant_roi.models import (
    AssumptionSet,
    CalculationResultRecord,
    PlanVersion as PlanVersionRow,
    Project,
    SiteCandidateRecord,
    ToolCall,
    UserProfileRecord,
    utcnow,
)
from restaurant_roi.trace import get_trace_id
from restaurant_roi.versioning import ConfirmationRequired, NotFoundError

PROFILE_FIELDS: tuple[str, ...] = (
    "city",
    "business_area",
    "category",
    "brand",
    "store_type",
    "area_sqm",
    "budget",
    "experience",
    "involvement",
    "risk_preference",
)

ONE_TIME_FIELDS: tuple[tuple[str, str], ...] = (
    ("franchise_fee", "加盟费"),
    ("deposit", "品牌保证金"),
    ("decoration", "装修"),
    ("equipment", "设备"),
    ("first_stock", "首批原料"),
    ("license_training", "证照/培训"),
    ("opening_marketing", "开业营销"),
    ("transfer_fee", "转让费"),
    ("rent_deposit", "房租押金"),
    ("working_capital", "流动资金"),
)
FIXED_FIELDS: tuple[tuple[str, str], ...] = (
    ("monthly_rent", "月租金"),
    ("monthly_labor", "月人工"),
    ("monthly_utilities", "月水电"),
    ("other_fixed_monthly", "其他固定月费"),
)
SCENARIO_MULTIPLIERS: tuple[tuple[str, str, float], ...] = (
    ("pessimistic", "悲观", 0.9),
    ("neutral", "中性", 1.0),
    ("optimistic", "乐观", 1.1),
)
ENGINE_NAME = "restaurant_roi.foundation_service.compute_financials"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _r2(value: float | None) -> float | None:
    return None if value is None else round(float(value), 2)


def _trace() -> str | None:
    return get_trace_id()


# ============================================================ 用户画像
def sync_profile_record(
    session: Session, project: Project, profile_data: dict[str, Any] | None = None
) -> UserProfileRecord:
    """把项目画像同步到 user_profiles 表（一个项目一行），供旧 PATCH 与新 POST 接口共用。"""

    data = profile_data if profile_data is not None else (project.profile_json or {})
    row = session.scalars(
        select(UserProfileRecord).where(UserProfileRecord.project_id == project.id)
    ).first()
    if row is None:
        row = UserProfileRecord(id=str(uuid4()), project_id=project.id)
        session.add(row)
    for field in PROFILE_FIELDS:
        setattr(row, field, data.get(field))
    row.updated_at = utcnow()
    session.flush()
    return row


def get_profile_record(session: Session, project_id: str) -> UserProfileRecord | None:
    return session.scalars(
        select(UserProfileRecord).where(UserProfileRecord.project_id == project_id)
    ).first()


def profile_model_from_record(row: UserProfileRecord | None, fallback: dict[str, Any] | None = None) -> UserProfile:
    data: dict[str, Any] = {}
    if row is not None:
        data = {f: getattr(row, f) for f in PROFILE_FIELDS if getattr(row, f) is not None}
    elif fallback:
        data = {f: fallback.get(f) for f in PROFILE_FIELDS if fallback.get(f) not in (None, "")}
    return UserProfile(**data)


def update_profile(
    session: Session,
    project: Project,
    payload: UserProfile,
    *,
    actor: str = "api",
) -> ProfileUpdateResponse:
    """POST /api/projects/{id}/profile：按 UserProfile 做增量更新 + 证据 + 审计。"""

    incoming = payload.model_dump(exclude_unset=True, exclude_none=True)
    merged = {**(project.profile_json or {}), **incoming}
    project.profile_json = merged
    project.updated_at = utcnow()
    row = sync_profile_record(session, project, merged)
    now = _now_iso()
    evidence = record_evidence(
        session,
        project_id=project.id,
        evidence_type="user_profile",
        source="user",
        tool=None,
        params={"fields": sorted(incoming.keys())},
        raw_result_ref=f"user_profiles:{row.id}",
        caliber="用户输入/确认的画像字段；本次仅更新显式提交的字段，未提交字段保持原值",
        retrieved_at=now,
        confidence=0.95,
        metric="profile.update",
        label="用户画像更新",
        value_text=json.dumps(incoming, ensure_ascii=False),
        is_sample=False,
    )
    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="update_profile",
        target_type="user_profile",
        target_id=row.id,
        detail={"fields": sorted(incoming.keys()), "evidence_id": evidence.evidence_id},
    )
    session.flush()
    return ProfileUpdateResponse(
        trace_id=_trace(),
        project_id=project.id,
        profile=profile_model_from_record(row),
        profile_id=row.id,
        updated_fields=sorted(incoming.keys()),
        evidence_id=evidence.evidence_id,
    )


# ============================================================ 候选点位
def _sample_revenue_range(
    snapshot: SiteSnapshot, category: str | None, store_type: str
) -> RevenueRange:
    """示例营收区间：品类×店型基准日营收 × 客流因子（确定性、显式示例口径，不是预测）。"""

    templates = load_cost_templates()
    category_key = category if category in templates["categories"] else "tea"
    cat = templates["categories"][category_key]
    base = float(cat.get("benchmark_daily_revenue", {}).get(store_type, 0.0) or 0.0)
    baseline = float(snapshot.city_baseline_traffic_index or 0.0)
    ratio = snapshot.traffic.monthly_day_traffic_index / baseline if baseline > 0 else 1.0
    factor = max(0.7, min(1.3, ratio))
    neutral = base * factor
    return RevenueRange(
        pessimistic_daily_revenue=round(neutral * 0.85, 2),
        neutral_daily_revenue=round(neutral, 2),
        optimistic_daily_revenue=round(neutral * 1.15, 2),
        basis=(
            f"示例/模拟：{category_label(category_key)}×{store_type_label(store_type)}基准日营收 {base:.0f} 元"
            f" × 客流因子 {factor:.4f}（点位月均天级客流指数 ÷ 城市基准，截断到 0.7–1.3）；非真实预测"
        ),
        is_sample=True,
    )


def site_candidate_schema(row: SiteCandidateRecord) -> SiteCandidate:
    revenue_range = RevenueRange.model_validate(row.revenue_range_json) if row.revenue_range_json else None
    return SiteCandidate(
        candidate_id=row.id,
        project_id=row.project_id,
        site_id=row.site_id,
        name=row.name,
        city=row.city,
        district=row.district,
        business_area=row.business_area,
        site_type=row.site_type,  # type: ignore[arg-type]
        site_type_label=store_type_label(row.site_type),
        address=row.address,
        lng=row.lng,
        lat=row.lat,
        location_indicators=row.location_indicators_json or {},
        revenue_range=revenue_range,
        source=row.source,
        is_sample=row.is_sample,
        evidence_id=row.evidence_id,
        raw_snapshot_ref=row.raw_snapshot_ref,
        trace_id=row.trace_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def ensure_site_candidate(
    session: Session,
    project: Project,
    location: LocationService,
    site_id: str,
    *,
    category: str | None = None,
    evidence_id: str | None = None,
    raw_result_ref: str | None = None,
) -> tuple[SiteCandidateRecord, SiteSnapshot, str]:
    """查询/刷新项目候选点位档案；没有现成证据时补充一条 location 证据。"""

    snapshot = await location.get_snapshot(site_id, category=category)
    row = session.scalars(
        select(SiteCandidateRecord).where(
            SiteCandidateRecord.project_id == project.id, SiteCandidateRecord.site_id == site_id
        )
    ).first()
    now = _now_iso()
    loc_evidence_id = evidence_id
    if loc_evidence_id is None:
        snapshot_payload = {
            "site_id": snapshot.site_id,
            "name": snapshot.name,
            "traffic": snapshot.traffic.model_dump(),
            "competition": snapshot.competition.model_dump(),
            "consumption": snapshot.consumption.model_dump(),
            "audience": [a.model_dump() for a in snapshot.audience],
            "reachability": snapshot.reachability.model_dump(),
            "heatmap": snapshot.heatmap.model_dump(),
            "data_mode": snapshot.data_mode,
            "is_sample": snapshot.is_sample,
        }
        ev = record_evidence(
            session,
            project_id=project.id,
            evidence_type="location",
            source=snapshot.data_mode if snapshot.data_mode in ("mock", "mcp") else "mock",
            tool=f"{location.provider.name}.get_snapshot",
            params={"site_id": site_id, "category": category or snapshot.store_type},
            raw_result_ref=raw_result_ref or f"fixture:site_snapshot:{snapshot.site_id}",
            caliber=(
                "位置指数为相对指数，不是精确人数，也不是百分比；TGI 是相对倍数不是百分比；"
                "POI 数量统计点位记录可能包含商场分区；可达圈按中心点与出行条件查询、不按月份统计；"
                "网格热力指数不是人数或占比。数据说明：" + (snapshot.source_note or "示例/模拟数据")
            ),
            retrieved_at=now,
            confidence=snapshot.confidence,
            metric="location.snapshot",
            label=f"位置快照：{snapshot.name}",
            value_text=json.dumps(snapshot_payload, ensure_ascii=False),
            unit=None,
            is_sample=snapshot.is_sample,
        )
        session.flush()
        loc_evidence_id = ev.evidence_id

    if row is None:
        row = SiteCandidateRecord(id=str(uuid4()), project_id=project.id, site_id=site_id)
        session.add(row)
    revenue_range = _sample_revenue_range(snapshot, category, snapshot.store_type)
    row.name = snapshot.name
    row.city = snapshot.city
    row.district = snapshot.district
    row.business_area = snapshot.business_area
    row.site_type = snapshot.store_type
    row.address = snapshot.address
    row.lng = snapshot.lng
    row.lat = snapshot.lat
    row.location_indicators_json = {
        "snapshot": snapshot.model_dump(),
        "location_score": compute_location_score(snapshot),
    }
    row.revenue_range_json = revenue_range.model_dump()
    row.source = "mock" if snapshot.data_mode == "mock" else "mcp"
    row.is_sample = bool(snapshot.is_sample)
    row.evidence_id = loc_evidence_id
    row.raw_snapshot_ref = raw_result_ref or f"fixture:site_snapshot:{snapshot.site_id}"
    row.trace_id = _trace()
    row.updated_at = utcnow()
    session.flush()
    return row, snapshot, loc_evidence_id


# ============================================================ 位置能力查询
def _default_site_id() -> str:
    meta = load_mock_fixtures()["meta"]
    return str(meta.get("default_site_id") or "HZ-MALL-01")


async def query_location(
    session: Session,
    project: Project,
    location: LocationService,
    payload: LocationQueryRequest,
    *,
    actor: str = "api",
) -> LocationQueryResponse:
    """POST /api/projects/{id}/location/query：Mock/MCP 统一查询 + tool_calls + evidence + 候选点位刷新。"""

    params_in: dict[str, Any] = payload.params.model_dump(exclude_none=True)
    site_id = payload.site_id or params_in.get("site_id")
    if not site_id:
        latest = session.scalars(
            select(SiteCandidateRecord)
            .where(SiteCandidateRecord.project_id == project.id)
            .order_by(SiteCandidateRecord.updated_at.desc())
            .limit(1)
        ).first()
        site_id = latest.site_id if latest else _default_site_id()

    params: dict[str, Any] = {**params_in, "site_id": site_id}
    started = time.perf_counter()
    try:
        result: LocationQueryResult = await location.query(payload.capability, params)
    except Exception as exc:  # noqa: BLE001 - 失败也写入 tool_calls/audit 后再抛出
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        failed = ToolCall(
            trace_id=_trace(),
            project_id=project.id,
            provider=location.provider.name,
            tool=payload.capability,
            capability=payload.capability,
            params_json=params,
            status="error",
            source=location.provider.data_mode,
            latency_ms=latency_ms,
            error=str(exc)[:2000],
        )
        session.add(failed)
        session.flush()
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="location_query",
            target_type="tool_call",
            target_id=str(failed.id),
            detail={"capability": payload.capability, "status": "error", "error": str(exc)[:500]},
        )
        session.flush()
        session.commit()  # 失败记录必须落库，避免请求异常导致回滚丢失
        raise

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    tool_call = ToolCall(
        trace_id=_trace(),
        project_id=project.id,
        provider=location.provider.name,
        tool=result.tool,
        capability=payload.capability,
        params_json=result.params,
        status="success",
        source=result.source,
        confidence=result.confidence,
        latency_ms=latency_ms,
    )
    session.add(tool_call)
    session.flush()
    raw_ref = f"tool_calls:{tool_call.id}"
    tool_call.raw_result_ref = raw_ref

    evidence = record_evidence(
        session,
        project_id=project.id,
        evidence_type="location",
        source=result.source,
        tool=result.tool,
        params=result.params,
        raw_result_ref=raw_ref,
        caliber=result.caliber,
        retrieved_at=result.retrieved_at,
        confidence=result.confidence,
        metric=f"location.{payload.capability}",
        label=f"位置查询：{payload.capability}（{site_id}）",
        value_text=json.dumps(result.data, ensure_ascii=False),
        is_sample=result.is_sample,
    )
    session.flush()

    profile = project.profile_json or {}
    try:
        site_row, _snapshot, _ = await ensure_site_candidate(
            session,
            project,
            location,
            site_id,
            category=profile.get("category"),
            evidence_id=evidence.evidence_id,
            raw_result_ref=raw_ref,
        )
    except Exception:
        # 查询本身成功时，站点档案刷新失败不应吞掉主结果；记录后继续返回查询结果
        site_row = None

    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="location_query",
        target_type="site_candidate",
        target_id=site_row.id if site_row is not None else site_id,
        detail={
            "capability": payload.capability,
            "site_id": site_id,
            "source": result.source,
            "evidence_id": evidence.evidence_id,
            "tool_call_id": tool_call.id,
            "latency_ms": latency_ms,
        },
    )
    session.flush()
    return LocationQueryResponse(
        trace_id=_trace(),
        project_id=project.id,
        location=result,
        evidence_id=evidence.evidence_id,
        tool_call_id=tool_call.id,
        site_candidate=site_candidate_schema(site_row) if site_row is not None else None,
    )


# ============================================================ 确定性测算（阶段一）
def default_assumptions(profile: UserProfile | None) -> CostAssumptions:
    """按画像面积缩放示例成本模板中的租金/装修/押金；其余取 CostAssumptions 默认示例值。"""

    base = CostAssumptions()
    area = profile.area_sqm if profile is not None else None
    if not area:
        return base
    monthly_rent = round(260.0 * float(area), 2)
    return base.model_copy(
        update={
            "monthly_rent": monthly_rent,
            "decoration": round(1800.0 * float(area), 2),
            "rent_deposit": round(monthly_rent * 2, 2),
        }
    )


def compute_financials(
    assumptions: CostAssumptions, budget: float, *, is_sample: bool = True
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """确定性财务计算（纯 Python，无 LLM、无随机数）：投入/月成本/营收/盈亏平衡/回本/三情景。"""

    one_time_items = {field: _r2(getattr(assumptions, field)) for field, _ in ONE_TIME_FIELDS}
    upfront_total = _r2(sum(float(getattr(assumptions, field)) for field, _ in ONE_TIME_FIELDS))
    fixed_items = {field: _r2(getattr(assumptions, field)) for field, _ in FIXED_FIELDS}
    monthly_fixed_total = _r2(sum(float(getattr(assumptions, field)) for field, _ in FIXED_FIELDS))
    variable_ratio = round(assumptions.cogs_ratio + assumptions.platform_fee_ratio, 6)
    cm_ratio = round(1.0 - variable_ratio, 6)
    daily_revenue = _r2(assumptions.avg_ticket * assumptions.daily_orders)
    monthly_revenue = _r2(daily_revenue * assumptions.operating_days)
    variable_cost = _r2(monthly_revenue * variable_ratio)
    monthly_profit = _r2(monthly_revenue - variable_cost - monthly_fixed_total)
    profit_margin = round(monthly_profit / monthly_revenue, 6) if monthly_revenue else None
    breakeven_monthly_revenue = _r2(monthly_fixed_total / cm_ratio)
    breakeven_daily_revenue = _r2(breakeven_monthly_revenue / assumptions.operating_days)
    breakeven_daily_orders = _r2(breakeven_daily_revenue / assumptions.avg_ticket)
    payback_months = _r2(upfront_total / monthly_profit) if monthly_profit and monthly_profit > 0 else None
    annual_roi = round(monthly_profit * 12 / upfront_total, 6) if upfront_total else None
    budget = float(budget)
    budget_gap = _r2(max(0.0, upfront_total - budget))
    budget_remaining = _r2(budget - upfront_total)
    budget_utilization = round(upfront_total / budget, 6) if budget > 0 else None

    scenarios: list[dict[str, Any]] = []
    for key, label, multiplier in SCENARIO_MULTIPLIERS:
        rev = _r2(monthly_revenue * multiplier)
        var_cost = _r2(rev * variable_ratio)
        profit = _r2(rev - var_cost - monthly_fixed_total)
        scenarios.append(
            {
                "key": key,
                "label": label,
                "revenue_multiplier": multiplier,
                "daily_revenue": _r2(daily_revenue * multiplier),
                "monthly_revenue": rev,
                "monthly_variable_cost": var_cost,
                "monthly_profit": profit,
                "payback_months": _r2(upfront_total / profit) if profit and profit > 0 else None,
            }
        )
    scenario_by_key = {s["key"]: s for s in scenarios}

    result: dict[str, Any] = {
        "engine": ENGINE_NAME,
        "is_sample": bool(is_sample),
        "assumption_basis": "成本假设来自 CostAssumptions（默认值为示例/模拟模板；用户提交值优先）",
        "one_time": {"items": one_time_items, "total": upfront_total, "unit": "元"},
        "monthly_cost": {
            "fixed_items": fixed_items,
            "fixed_total": monthly_fixed_total,
            "variable_ratio": variable_ratio,
            "cogs_ratio": assumptions.cogs_ratio,
            "platform_fee_ratio": assumptions.platform_fee_ratio,
            "variable_cost_at_neutral": variable_cost,
            "total_cost_at_neutral": _r2(variable_cost + monthly_fixed_total),
            "unit": "元/月",
        },
        "revenue": {
            "avg_ticket": assumptions.avg_ticket,
            "daily_orders": assumptions.daily_orders,
            "operating_days": assumptions.operating_days,
            "daily_revenue": daily_revenue,
            "monthly_revenue": monthly_revenue,
            "unit": "元",
        },
        "profit": {
            "monthly_profit": monthly_profit,
            "profit_margin": profit_margin,
            "annual_roi": annual_roi,
            "payback_months": payback_months,
            "payback_positive": payback_months is not None,
        },
        "breakeven": {
            "monthly_revenue": breakeven_monthly_revenue,
            "daily_revenue": breakeven_daily_revenue,
            "daily_orders": breakeven_daily_orders,
        },
        "budget": {
            "budget": budget,
            "total_initial": upfront_total,
            "gap": budget_gap,
            "remaining": budget_remaining,
            "utilization": budget_utilization,
        },
        "scenarios": scenarios,
        "summary": {
            "total_initial": upfront_total,
            "monthly_revenue": monthly_revenue,
            "monthly_profit": monthly_profit,
            "payback_months": payback_months,
            "breakeven_daily_revenue": breakeven_daily_revenue,
            "budget_gap": budget_gap,
            "pessimistic_payback_months": scenario_by_key["pessimistic"]["payback_months"],
            "optimistic_payback_months": scenario_by_key["optimistic"]["payback_months"],
            "is_sample": bool(is_sample),
        },
    }

    formulas: list[dict[str, Any]] = [
        {
            "key": "upfront_total",
            "expression": " + ".join(field for field, _ in ONE_TIME_FIELDS),
            "value": upfront_total,
        },
        {
            "key": "monthly_fixed_total",
            "expression": " + ".join(field for field, _ in FIXED_FIELDS),
            "value": monthly_fixed_total,
        },
        {
            "key": "variable_ratio",
            "expression": "cogs_ratio + platform_fee_ratio",
            "value": variable_ratio,
        },
        {
            "key": "daily_revenue",
            "expression": "avg_ticket × daily_orders",
            "value": daily_revenue,
        },
        {
            "key": "monthly_revenue",
            "expression": "daily_revenue × operating_days",
            "value": monthly_revenue,
        },
        {
            "key": "monthly_profit",
            "expression": "monthly_revenue × (1 − cogs_ratio − platform_fee_ratio) − monthly_fixed_total",
            "value": monthly_profit,
        },
        {
            "key": "breakeven_monthly_revenue",
            "expression": "monthly_fixed_total ÷ (1 − cogs_ratio − platform_fee_ratio)",
            "value": breakeven_monthly_revenue,
        },
        {
            "key": "breakeven_daily_revenue",
            "expression": "breakeven_monthly_revenue ÷ operating_days",
            "value": breakeven_daily_revenue,
        },
        {
            "key": "breakeven_daily_orders",
            "expression": "breakeven_daily_revenue ÷ avg_ticket",
            "value": breakeven_daily_orders,
        },
        {
            "key": "payback_months",
            "expression": "upfront_total ÷ monthly_profit（仅当 monthly_profit > 0；否则 null 表示无法回本）",
            "value": payback_months,
        },
        {
            "key": "annual_roi",
            "expression": "monthly_profit × 12 ÷ upfront_total",
            "value": annual_roi,
        },
    ]
    for key, _label, multiplier in SCENARIO_MULTIPLIERS:
        formulas.append(
            {
                "key": f"scenario_{key}_payback_months",
                "expression": f"upfront_total ÷ (monthly_revenue × {multiplier} × (1 − variable_ratio) − monthly_fixed_total)",
                "value": scenario_by_key[key]["payback_months"],
            }
        )
    return result, formulas


def _calc_id_for_version(session: Session, version_id: str) -> str | None:
    row = session.scalars(
        select(CalculationResultRecord)
        .where(CalculationResultRecord.version_id == version_id)
        .order_by(CalculationResultRecord.created_at.desc())
        .limit(1)
    ).first()
    return row.id if row is not None else None


def plan_version_schema(
    version: PlanVersionRow, *, calculation_id: str | None = None, engine_version: str | None = None
) -> PlanVersion:
    result = version.result_json or {}
    return PlanVersion(
        id=version.id,
        project_id=version.project_id,
        scenario_id=version.scenario_id,
        version_no=version.version_no,
        parent_version_no=version.parent_version_no,
        status=version.status,  # type: ignore[arg-type]
        assumption_set_id=version.assumption_set_id,
        confirmed=bool(version.confirmed),
        confirmed_at=version.confirmed_at,
        confirmed_by=version.confirmed_by,
        created_at=version.created_at,
        applied_at=version.applied_at,
        note=version.note,
        calculation_id=calculation_id,
        engine_version=engine_version,
        result_summary=result.get("summary", {}) if isinstance(result, dict) else {},
    )


async def calculate_project(
    session: Session,
    project: Project,
    location: LocationService,
    payload: CalculateRequest,
    *,
    engine_version: str = "1.0.0",
    actor: str = "api",
) -> CalculationResponse:
    """POST /api/projects/{id}/calculate：假设集 + 点位 + 确定性计算 → 草稿版本 + 证据 + 审计。"""

    profile_row = get_profile_record(session, project.id)
    profile = profile_model_from_record(profile_row, project.profile_json or {})
    if profile_row is None:
        profile_row = sync_profile_record(session, project, project.profile_json or {})

    site_row: SiteCandidateRecord | None = None
    site_id = payload.site_id
    if site_id is None:
        site_row = session.scalars(
            select(SiteCandidateRecord)
            .where(SiteCandidateRecord.project_id == project.id)
            .order_by(SiteCandidateRecord.updated_at.desc())
            .limit(1)
        ).first()
        site_id = site_row.site_id if site_row is not None else _default_site_id()
    site_row, snapshot, loc_evidence_id = await ensure_site_candidate(
        session, project, location, site_id, category=profile.category
    )
    site_id = site_row.site_id

    assumption_source = "assumption"
    assumption_is_sample = False
    assumption_conf = 0.65
    assumption_tool = "cost_templates:default_assumptions"
    assumption_row: AssumptionSet
    if payload.assumption_set_id:
        found = session.get(AssumptionSet, payload.assumption_set_id)
        if found is None or found.project_id != project.id:
            raise NotFoundError(f"未找到假设集：{payload.assumption_set_id}")
        assumption_row = found
        assumptions = CostAssumptions.model_validate(assumption_row.assumptions_json)
        assumption_conf = 0.8
        assumption_tool = "assumption_sets:active"
    elif payload.assumptions is not None:
        assumptions = payload.assumptions
        assumption_source = "user"
        assumption_conf = 0.95
        assumption_is_sample = False
        assumption_tool = "api:CostAssumptions"
        for other in session.scalars(
            select(AssumptionSet).where(
                AssumptionSet.project_id == project.id, AssumptionSet.is_active.is_(True)
            )
        ):
            other.is_active = False
        assumption_row = AssumptionSet(
            id=str(uuid4()),
            project_id=project.id,
            name=(payload.note or "用户提交假设集")[:120],
            assumptions_json=assumptions.model_dump(),
            is_active=True,
            trace_id=_trace(),
        )
        session.add(assumption_row)
        session.flush()
    else:
        active = session.scalars(
            select(AssumptionSet)
            .where(AssumptionSet.project_id == project.id, AssumptionSet.is_active.is_(True))
            .order_by(AssumptionSet.created_at.desc())
            .limit(1)
        ).first()
        if active is not None:
            assumption_row = active
            assumptions = CostAssumptions.model_validate(assumption_row.assumptions_json)
            assumption_conf = 0.8
            assumption_is_sample = assumption_row.name.startswith("默认假设集")
            assumption_tool = "assumption_sets:active"
        else:
            assumptions = default_assumptions(profile)
            assumption_is_sample = True
            assumption_row = AssumptionSet(
                id=str(uuid4()),
                project_id=project.id,
                name="默认假设集（示例成本模板）",
                assumptions_json=assumptions.model_dump(),
                is_active=True,
                trace_id=_trace(),
            )
            session.add(assumption_row)
            session.flush()

    now = _now_iso()
    assumption_evidence = record_evidence(
        session,
        project_id=project.id,
        evidence_type="assumption",
        source=assumption_source,
        tool=assumption_tool,
        params=assumptions.model_dump(),
        raw_result_ref=f"assumption_sets:{assumption_row.id}",
        caliber=(
            "成本假设口径：一次性投入与月度固定成本单位为元；cogs_ratio / platform_fee_ratio 为营收占比；"
            "默认值为示例/模拟模板（非真实品牌报价），用户提交的假设以提交值为准"
        ),
        retrieved_at=now,
        confidence=assumption_conf,
        metric="assumption.set",
        label=f"成本假设集：{assumption_row.name}",
        value_text=json.dumps(assumptions.model_dump(), ensure_ascii=False),
        unit="元",
        is_sample=assumption_is_sample,
    )
    session.flush()

    result, formulas = compute_financials(
        assumptions, budget=float(profile.budget or 0.0), is_sample=bool(snapshot.is_sample)
    )
    next_no = int(
        session.scalar(
            select(func.max(PlanVersionRow.version_no)).where(
                PlanVersionRow.project_id == project.id
            )
        )
        or 0
    ) + 1
    version = PlanVersionRow(
        id=str(uuid4()),
        project_id=project.id,
        scenario_id=None,
        version_no=next_no,
        parent_version_no=None,
        status="draft",
        params_hash=params_hash({"site_id": site_id, "assumptions": assumptions.model_dump()}),
        params_json={
            "site_id": site_id,
            "assumption_set_id": assumption_row.id,
            "assumptions": assumptions.model_dump(),
        },
        result_json=result,
        note=payload.note,
        assumption_set_id=assumption_row.id,
        confirmed=False,
        confirmed_at=None,
        confirmed_by=None,
    )
    session.add(version)
    session.flush()

    calc_id = str(uuid4())
    input_refs: dict[str, Any] = {
        "site_id": site_id,
        "site_candidate_id": site_row.id,
        "assumption_set_id": assumption_row.id,
        "profile_id": profile_row.id if profile_row is not None else None,
        "evidence_ids": [assumption_evidence.evidence_id, loc_evidence_id],
        "assumption_snapshot": assumptions.model_dump(),
    }
    calc_row = CalculationResultRecord(
        id=calc_id,
        project_id=project.id,
        version_id=version.id,
        assumption_set_id=assumption_row.id,
        site_candidate_id=site_row.id,
        engine_version=engine_version,
        trace_id=_trace(),
        input_refs_json=input_refs,
        formula_json=formulas,
        result_json=result,
    )
    session.add(calc_row)
    session.flush()

    computed_specs: list[tuple[str, str, float | None, str, str]] = [
        (
            "calc.upfront_total",
            "一次性投入合计",
            result["one_time"]["total"],
            "元",
            "upfront_total = 加盟费+保证金+装修+设备+首批原料+证照培训+开业营销+转让费+房租押金+流动资金",
        ),
        (
            "calc.monthly_revenue",
            "月营业额（中性）",
            result["revenue"]["monthly_revenue"],
            "元/月",
            "monthly_revenue = avg_ticket × daily_orders × operating_days",
        ),
        (
            "calc.monthly_profit",
            "月经营利润（中性）",
            result["profit"]["monthly_profit"],
            "元/月",
            "monthly_profit = monthly_revenue × (1 − cogs_ratio − platform_fee_ratio) − monthly_fixed_total",
        ),
        (
            "calc.payback_months",
            "静态回本周期（中性）",
            result["profit"]["payback_months"],
            "月",
            "payback_months = upfront_total ÷ monthly_profit（仅当 monthly_profit > 0）",
        ),
        (
            "calc.breakeven_daily_revenue",
            "盈亏平衡日营业额",
            result["breakeven"]["daily_revenue"],
            "元/天",
            "breakeven_daily_revenue = monthly_fixed_total ÷ (1 − cogs_ratio − platform_fee_ratio) ÷ operating_days",
        ),
    ]
    evidence_ids: list[str] = [assumption_evidence.evidence_id, loc_evidence_id]
    for metric, label, value, unit, expression in computed_specs:
        ev = record_evidence(
            session,
            project_id=project.id,
            evidence_type="calculation",
            source="computed",
            tool=ENGINE_NAME,
            params={"assumption_set_id": assumption_row.id, "site_id": site_id, "calculation_id": calc_id},
            raw_result_ref=f"calculation_results:{calc_id}",
            caliber=expression,
            retrieved_at=now,
            confidence=0.9,
            metric=metric,
            label=label,
            value_num=value,
            value_text=None if value is not None else "无法回本（月经营利润 ≤ 0）",
            unit=unit,
            is_sample=bool(snapshot.is_sample),
            version_id=version.id,
        )
        evidence_ids.append(ev.evidence_id)

    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="calculate",
        target_type="plan_version",
        target_id=version.id,
        detail={
            "version_no": version.version_no,
            "calculation_id": calc_id,
            "site_id": site_id,
            "assumption_set_id": assumption_row.id,
            "summary": result["summary"],
            "evidence_ids": evidence_ids,
        },
    )
    session.flush()

    return CalculationResponse(
        trace_id=_trace(),
        project_id=project.id,
        version=plan_version_schema(version, calculation_id=calc_id, engine_version=engine_version),
        calculation=CalculationResult(
            calculation_id=calc_id,
            project_id=project.id,
            version_id=version.id,
            engine_version=engine_version,
            formula=[FormulaItem(**item) for item in formulas],
            input_refs=input_refs,
            result=result,
            assumption_set_id=assumption_row.id,
            site_candidate_id=site_row.id,
            trace_id=_trace(),
            created_at=calc_row.created_at or utcnow(),
        ),
        evidence_ids=evidence_ids,
        message=f"已保存为草稿版本 v{version.version_no}；需用户确认后才会成为已应用版本",
    )


# ============================================================ 版本列表 / 确认
def list_project_versions(session: Session, project: Project) -> VersionListResponse:
    versions = list(
        session.scalars(
            select(PlanVersionRow)
            .where(PlanVersionRow.project_id == project.id)
            .order_by(PlanVersionRow.version_no.desc())
        )
    )
    out: list[PlanVersion] = []
    for version in versions:
        calc_id = _calc_id_for_version(session, version.id)
        engine_version = None
        if calc_id:
            calc_row = session.get(CalculationResultRecord, calc_id)
            engine_version = calc_row.engine_version if calc_row is not None else None
        out.append(plan_version_schema(version, calculation_id=calc_id, engine_version=engine_version))
    return VersionListResponse(trace_id=_trace(), project_id=project.id, versions=out)


def _resolve_project_version(session: Session, project: Project, version_ref: str) -> PlanVersionRow:
    version: PlanVersionRow | None = None
    if version_ref.isdigit():
        version = session.scalars(
            select(PlanVersionRow).where(
                PlanVersionRow.project_id == project.id,
                PlanVersionRow.version_no == int(version_ref),
            )
        ).first()
    if version is None:
        found = session.get(PlanVersionRow, version_ref)
        if found is not None and found.project_id == project.id:
            version = found
    if version is None:
        raise NotFoundError(f"项目 {project.id} 下未找到版本：{version_ref}")
    return version


def confirm_project_version(
    session: Session,
    project: Project,
    version_ref: str,
    payload: ConfirmVersionRequest,
    *,
    actor: str = "api_user",
) -> ConfirmVersionResponse:
    """POST /api/projects/{id}/versions/{version}/confirm：仅 confirmed=true 才应用，旧已应用版本变为 superseded。"""

    version = _resolve_project_version(session, project, version_ref)
    calc_id = _calc_id_for_version(session, version.id)
    calc_row = session.get(CalculationResultRecord, calc_id) if calc_id else None
    engine_version = calc_row.engine_version if calc_row is not None else None

    if not payload.confirmed:
        raise ConfirmationRequired(
            "apply_version",
            f"即将把项目「{project.name}」的方案版本 v{version.version_no} 设为已应用版本"
            "（当前已应用版本会变为历史版本，可回退），请用户确认后再执行。",
        )
    superseded: list[int] = []
    if version.status != "applied":
        others = list(
            session.scalars(
                select(PlanVersionRow).where(
                    PlanVersionRow.project_id == project.id,
                    PlanVersionRow.scenario_id.is_(None),
                    PlanVersionRow.status == "applied",
                    PlanVersionRow.id != version.id,
                )
            )
        )
        for other in others:
            other.status = "superseded"
            superseded.append(other.version_no)
        version.status = "applied"
        version.applied_at = utcnow()
        version.confirmed = True
        version.confirmed_at = version.applied_at
        version.confirmed_by = actor
        result = json.loads(json.dumps(version.result_json or {}))
        if isinstance(result, dict):
            meta = result.setdefault("meta", {})
            if isinstance(meta, dict):
                meta["version_status"] = "applied"
                meta["applied_by"] = actor
            version.result_json = result
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="apply_version",
            target_type="plan_version",
            target_id=version.id,
            detail={
                "version_no": version.version_no,
                "superseded_version_nos": superseded,
                "reason": payload.reason,
                "source": "foundation_api",
            },
        )
        session.flush()
    return ConfirmVersionResponse(
        trace_id=_trace(),
        project_id=project.id,
        version=plan_version_schema(version, calculation_id=calc_id, engine_version=engine_version),
        superseded_version_nos=superseded,
        message=(
            f"已应用 v{version.version_no}"
            + (f"；以下版本已变为历史版本：{', '.join(f'v{n}' for n in superseded)}" if superseded else "")
        ),
    )
