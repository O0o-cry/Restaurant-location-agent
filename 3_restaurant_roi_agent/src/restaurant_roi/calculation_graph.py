"""阶段二证据链、计算图（formula/inputs/refs/engine_version）与报告数字一致性校验。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.consistency import EVIDENCE_ID_RE, extract_numeric_tokens, normalize_token
from restaurant_roi.evidence import new_evidence_id, record_evidence
from restaurant_roi.finance_v2 import FIXED_ITEMS, ONE_TIME_ITEMS
from restaurant_roi.models import Evidence
from restaurant_roi.stage2_config import load_engine_config

SOURCE_BADGE = {
    "user": "[来源:user]",
    "mock": "[来源:mock]",
    "mcp": "[来源:mcp]",
    "assumption": "[来源:assumption]",
    "computed": "[来源:computed]",
}
SOURCE_LABEL = {
    "user": "用户输入",
    "mock": "示例/模拟数据（Mock）",
    "mcp": "云睿 MCP 查询数据",
    "assumption": "模型假设/配置",
    "computed": "确定性计算",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EvidenceDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    value_num: float | None = None
    value_text: str | None = None
    unit: str | None = None
    source: str = "computed"
    tool: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    caliber: str = ""
    confidence: float = Field(default=0.9, ge=0, le=1)
    is_sample: bool = False
    evidence_type: str = "calculation"
    parents: list[str] = Field(default_factory=list)
    raw_result_ref: str | None = None


def persist_evidence_drafts(
    session: Session,
    drafts: list[EvidenceDraft],
    *,
    project_id: str,
    version_id: str,
) -> dict[str, str]:
    """按草稿顺序落库（先统一生成 evidence_id，再写入父级血缘），返回 key → evidence_id。"""

    seen: set[str] = set()
    for draft in drafts:
        if draft.key in seen:
            raise ValueError(f"证据 key 重复：{draft.key}")
        seen.add(draft.key)
    mapping = {draft.key: new_evidence_id() for draft in drafts}
    retrieved_at = _now_iso()
    for draft in drafts:
        missing_parents = [p for p in draft.parents if p not in mapping]
        if missing_parents:
            raise ValueError(f"证据 {draft.key} 引用了不存在的父级：{missing_parents}")
        record_evidence(
            session,
            evidence_id=mapping[draft.key],
            project_id=project_id,
            version_id=version_id,
            evidence_type=draft.evidence_type,
            source=draft.source,
            tool=draft.tool,
            params=draft.params,
            raw_result_ref=draft.raw_result_ref or f"stage2:{draft.key}",
            caliber=draft.caliber or draft.label,
            retrieved_at=retrieved_at,
            confidence=draft.confidence,
            metric=draft.key,
            label=draft.label,
            value_num=draft.value_num,
            value_text=draft.value_text,
            unit=draft.unit,
            is_sample=draft.is_sample,
            lineage=[mapping[p] for p in draft.parents],
        )
    session.flush()
    return mapping


def evidence_rows_for_version(session: Session, version_id: str) -> list[Evidence]:
    return list(
        session.scalars(
            select(Evidence).where(Evidence.version_id == version_id).order_by(Evidence.created_at, Evidence.evidence_id)
        )
    )


def build_formula_list(
    finance_result: dict[str, Any],
    revenue_estimate: dict[str, Any],
    score_result: dict[str, Any],
    sensitivity_result: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    formulas: list[dict[str, Any]] = list(finance_result.get("formulas", []))
    formulas.extend(
        [
            {
                "key": "revenue.base_daily_orders",
                "expression": "配置基准日均单量（品类 × 店型，来自 engine_config.revenue_model）",
                "value": revenue_estimate["base_daily_orders"],
            },
            {
                "key": "revenue.area_factor",
                "expression": "(area_sqm ÷ reference_sqm) ^ area_elasticity，截断到配置上下界",
                "value": revenue_estimate["area_factor"],
            },
            {
                "key": "revenue.location_factor",
                "expression": "Σ weight_i × factor_i（traffic/audience/consumption/reachability/competition/vitality）",
                "value": revenue_estimate["location_factor"],
            },
            {
                "key": "revenue.neutral_daily_orders",
                "expression": "base_daily_orders × area_factor × location_factor × scenario_multiplier(中性)",
                "value": revenue_estimate["neutral"]["daily_orders"],
            },
            {
                "key": "revenue.pessimistic_daily_orders",
                "expression": "base_daily_orders × area_factor × location_factor × scenario_multiplier(悲观)",
                "value": revenue_estimate["pessimistic"]["daily_orders"],
            },
            {
                "key": "revenue.optimistic_daily_orders",
                "expression": "base_daily_orders × area_factor × location_factor × scenario_multiplier(乐观)",
                "value": revenue_estimate["optimistic"]["daily_orders"],
            },
            {
                "key": "score.total",
                "expression": "Σ score_weight_i × component_score_i（6 个可加性组件）",
                "value": score_result["total_score"],
            },
        ]
    )
    if sensitivity_result:
        counterfactual = sensitivity_result.get("counterfactual") or {}
        formulas.append(
            {
                "key": "sensitivity.counterfactual.total_score",
                "expression": "直接竞品数量减少 1 家后重算：位置修正系数 → 日均单量 → 月净现金流 → 回本周期 → 综合评分",
                "value": counterfactual.get("new_total_score"),
            }
        )
    return formulas


def _add_value_tokens(allowed: set[str], value: float) -> None:
    for digits in range(0, 5):
        allowed.add(normalize_token(f"{value:,.{digits}f}"))
    allowed.add(normalize_token(f"{value:.6f}".rstrip("0").rstrip(".")))
    allowed.add(normalize_token(str(abs(value))))


def _collect_allowed(obj: Any, allowed: set[str]) -> None:
    if obj is None or isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        _add_value_tokens(allowed, float(obj))
        return
    if isinstance(obj, str):
        allowed.update(extract_numeric_tokens(obj))
        return
    if isinstance(obj, list):
        for item in obj:
            _collect_allowed(item, allowed)
        return
    if isinstance(obj, dict):
        for value in obj.values():
            _collect_allowed(value, allowed)


def verify_report_consistency(
    text: str,
    evidence_rows: list[Evidence],
    calc_payload: dict[str, Any],
) -> dict[str, Any]:
    """报告数字一致性校验：报告中的每个数字必须能在 evidence 或 calculation_results 中找到。"""

    tokens = extract_numeric_tokens(text)
    allowed: set[str] = set()
    known_ids: set[str] = set()
    for row in evidence_rows:
        known_ids.add(row.evidence_id)
        if row.value_num is not None:
            _add_value_tokens(allowed, float(row.value_num))
        if row.value_text:
            allowed.update(extract_numeric_tokens(row.value_text))
    _collect_allowed(calc_payload.get("formula_json", []), allowed)
    _collect_allowed(calc_payload.get("result_json", {}), allowed)
    _collect_allowed(calc_payload.get("input_refs_json", {}), allowed)

    unmatched = sorted({tok for tok in tokens if tok not in allowed})
    cited_ids = sorted(set(EVIDENCE_ID_RE.findall(text)))
    invalid_ids = sorted(eid for eid in cited_ids if eid not in known_ids)
    passed = not unmatched and not invalid_ids and len(tokens) > 0 and len(cited_ids) > 0
    return {
        "passed": passed,
        "checked_count": len(tokens),
        "unique_number_count": len(set(tokens)),
        "evidence_count": len(evidence_rows),
        "cited_evidence_id_count": len(cited_ids),
        "unmatched": unmatched,
        "invalid_evidence_ids": invalid_ids,
        "allowed_token_count": len(allowed),
    }


# ============================================================ 证据草稿构建（工作流节点调用）
def build_evidence_drafts(
    *,
    slots: dict[str, Any],
    defaulted_fields: list[str],
    snapshot: dict[str, Any],
    data_source: str,
    degraded: bool,
    degradation_reason: str | None,
    revenue_estimate: dict[str, Any],
    assumptions: Any,
    assumption_meta: dict[str, Any],
    finance_result: dict[str, Any],
    scenario_financials: list[dict[str, Any]],
    scoring: dict[str, Any],
    sensitivity: dict[str, Any],
    config: dict[str, Any] | None = None,
    version_no: int,
    tool_refs: dict[str, Any] | None = None,
) -> list[EvidenceDraft]:
    cfg = config or load_engine_config()
    cv = str(cfg["meta"]["version"])
    drafts: list[EvidenceDraft] = []
    loc_source = data_source if data_source in ("mock", "mcp") else "mock"
    loc_is_sample = loc_source == "mock" or bool(snapshot.get("is_sample", True))
    factors = revenue_estimate["factors"]
    refs = tool_refs or {}

    def add(
        key: str,
        label: str,
        *,
        value_num: float | None = None,
        value_text: str | None = None,
        unit: str | None = None,
        source: str = "computed",
        tool: str | None = None,
        params: dict[str, Any] | None = None,
        caliber: str = "",
        confidence: float = 0.9,
        is_sample: bool = False,
        evidence_type: str = "calculation",
        parents: list[str] | None = None,
        raw_result_ref: str | None = None,
    ) -> None:
        drafts.append(
            EvidenceDraft(
                key=key,
                label=label,
                value_num=value_num,
                value_text=value_text,
                unit=unit,
                source=source,
                tool=tool,
                params=params or {"config_version": cv},
                caliber=caliber,
                confidence=confidence,
                is_sample=is_sample,
                evidence_type=evidence_type,
                parents=parents or [],
                raw_result_ref=raw_result_ref,
            )
        )

    from restaurant_roi.assumptions import EXPERIENCE_LABELS, INVOLVEMENT_LABELS, RISK_LABELS

    defaulted = set(defaulted_fields or [])
    cat_cfg = cfg["finance"]["category_defaults"][str(slots["category"])]
    st_cfg = cfg["finance"]["store_type_defaults"][str(slots["store_type"])]

    # ---------- 画像槽位
    add("profile.city", "城市", value_text=str(slots["city"]), source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的城市")
    add("profile.category", "品类", value_text=str(cat_cfg["display_name"]), source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的品类")
    add("profile.store_type", "店型", value_text=str(st_cfg["display_name"]), source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的店型")
    add("profile.area_sqm", "店型面积", value_num=float(slots["area_sqm"]), unit="㎡", source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的店铺面积")
    add("profile.budget", "总预算", value_num=float(slots["budget"]), unit="元", source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的总预算")
    if slots.get("business_area"):
        add("profile.business_area", "商圈", value_text=str(slots["business_area"]), source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的商圈")
    if slots.get("brand"):
        add("profile.brand", "品牌", value_text=str(slots["brand"]), source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/确认的品牌（不用于真实品牌报价）")
    if slots.get("site_id"):
        add("profile.site_id", "候选点位编号", value_text=str(slots["site_id"]), source="user", confidence=0.95, evidence_type="user_profile", caliber="用户输入/定位解析得到的候选点位编号")

    defaults = cfg["workflow"]["optional_profile_defaults"]
    profile_labels = {
        "experience": ("经营经验", EXPERIENCE_LABELS, defaults["experience"]),
        "involvement": ("在店程度", INVOLVEMENT_LABELS, defaults["involvement"]),
        "risk_preference": ("风险偏好", RISK_LABELS, defaults["risk_preference"]),
    }
    for field, (label, labels, default_value) in profile_labels.items():
        value = str(slots.get(field) or default_value)
        is_default = field in defaulted or not slots.get(field)
        add(
            f"profile.{field}",
            label,
            value_text=labels.get(value, value),
            source="assumption" if is_default else "user",
            tool="engine_config.workflow.optional_profile_defaults" if is_default else None,
            caliber="画像缺失时的默认假设（显式标注）" if is_default else "用户输入/确认的画像字段",
            confidence=0.6 if is_default else 0.95,
            is_sample=False,
            evidence_type="user_profile",
        )

    add("meta.config_version", "配置版本", value_text=cv, source="assumption", tool="stage2_config.load_engine_config", caliber="权重、阈值、假设来自版本化配置文件 engine_config.json", confidence=0.9, is_sample=False, evidence_type="config")
    add("meta.version_no", "方案版本号", value_num=float(version_no), unit="版本", source="computed", caliber="本次测算生成的方案版本号", confidence=1.0, is_sample=False)

    # ---------- 成本假设（一次性投入 + 月度固定成本 + 经营参数）
    a_sources = assumption_meta.get("sources", {})
    for field, label in ONE_TIME_ITEMS:
        src = a_sources.get(field, "assumption")
        add(
            f"assumption.{field}",
            f"一次性投入·{label}",
            value_num=round(float(getattr(assumptions, field)), 2),
            unit="元",
            source=src,
            tool="finance_v2.build_engine_assumptions",
            params={"config_version": cv, "field": field, "category": str(slots["category"]), "store_type": str(slots["store_type"])},
            caliber="示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价" if src != "user" else "用户显式覆盖的成本假设",
            confidence=0.95 if src == "user" else 0.65,
            is_sample=src in ("mock", "mcp", "assumption"),
            evidence_type="assumption",
        )
    for field, label in FIXED_ITEMS:
        src = a_sources.get(field, "assumption")
        add(
            f"assumption.{field}",
            f"月度成本·{label}",
            value_num=round(float(getattr(assumptions, field)), 2),
            unit="元/月",
            source=src,
            tool="finance_v2.build_engine_assumptions",
            params={"config_version": cv, "field": field, "category": str(slots["category"]), "store_type": str(slots["store_type"])},
            caliber="示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12" if src != "user" else "用户显式覆盖的成本假设",
            confidence=0.95 if src == "user" else 0.65,
            is_sample=src in ("mock", "mcp", "assumption"),
            evidence_type="assumption",
        )
    add("assumption.avg_ticket", "客单价假设", value_num=round(float(assumptions.avg_ticket), 2), unit="元/单", source=a_sources.get("avg_ticket", "assumption"), tool="finance_v2.build_engine_assumptions", params={"config_version": cv}, caliber="品类示例客单价；用户覆盖优先", confidence=0.9 if a_sources.get("avg_ticket") == "user" else 0.65, is_sample=a_sources.get("avg_ticket") != "user", evidence_type="assumption")
    add("assumption.cogs_ratio_pct", "食材成本率假设", value_num=round(float(assumptions.cogs_ratio) * 100.0, 2), unit="%", source=a_sources.get("cogs_ratio", "assumption"), tool="finance_v2.build_engine_assumptions", params={"config_version": cv, "ratio": float(assumptions.cogs_ratio)}, caliber="食材成本率=食材成本÷营收；示例品类假设", confidence=0.9 if a_sources.get("cogs_ratio") == "user" else 0.65, is_sample=a_sources.get("cogs_ratio") != "user", evidence_type="assumption")
    add("assumption.platform_fee_ratio_pct", "平台佣金率假设", value_num=round(float(assumptions.platform_fee_ratio) * 100.0, 2), unit="%", source=a_sources.get("platform_fee_ratio", "assumption"), tool="finance_v2.build_engine_assumptions", params={"config_version": cv, "ratio": float(assumptions.platform_fee_ratio)}, caliber="平台佣金率=平台佣金÷营收；示例假设", confidence=0.9 if a_sources.get("platform_fee_ratio") == "user" else 0.65, is_sample=a_sources.get("platform_fee_ratio") != "user", evidence_type="assumption")
    add("assumption.operating_days", "月营业天数假设", value_num=round(float(assumptions.operating_days), 2), unit="天/月", source=a_sources.get("operating_days", "assumption"), tool="finance_v2.build_engine_assumptions", params={"config_version": cv}, caliber="示例经营假设", confidence=0.65, is_sample=True, evidence_type="assumption")
    add("assumption.working_capital_months", "流动资金预留月数（画像调整后）", value_num=round(float(assumption_meta.get("working_capital_months", 0)), 2), unit="个月", source="assumption", tool="finance_v2.build_engine_assumptions", params={"config_version": cv, "profile": assumption_meta.get("profile", {})}, caliber="基础月数 + 经验/风险偏好调整，截断到配置上下界", confidence=0.65, is_sample=True, evidence_type="assumption")
    add("assumption.base_daily_orders", "基准日均单量（品类×店型）", value_num=round(float(revenue_estimate["base_daily_orders"]), 2), unit="单/日", source="assumption", tool="engine_config.revenue_model.base_daily_orders", params={"config_version": cv, "category": str(slots["category"]), "store_type": str(slots["store_type"])}, caliber="配置的示例基准日均单量，用于区间估算的起点，不是订单承诺", confidence=0.65, is_sample=True, evidence_type="assumption")
    # ---------- 位置侧指标
    tool_loc = refs.get("snapshot_tool", "location.get_snapshot")
    loc_params = {"site_id": slots.get("site_id") or snapshot.get("site_id"), "config_version": cv}
    base_loc_kwargs = dict(source=loc_source, tool=tool_loc, params=loc_params, confidence=float(snapshot.get("confidence", 0.7)), is_sample=loc_is_sample, evidence_type="location")
    add("loc.site_id", "候选点位编号", value_text=str(slots.get("site_id") or snapshot.get("site_id")), caliber="候选点位标识", **{**base_loc_kwargs, "confidence": 0.9})
    add("loc.site_name", "候选点位名称", value_text=str(snapshot.get("name", "")), caliber="示例/数据源提供的点位名称", **base_loc_kwargs)
    add("loc.data_source", "位置数据来源", value_text=loc_source, caliber="mock=示例/模拟数据；mcp=云睿 MCP 查询数据", **base_loc_kwargs)
    if degraded:
        add("loc.degradation", "数据来源降级说明", value_text=f"MCP 不可用，已降级为 Mock（原因：{degradation_reason or '未配置或调用失败'}）", source="mock", tool=tool_loc, params=loc_params, caliber="数据来源降级显式标注：降级后 source=mock，不是真实 MCP 查询结果", confidence=1.0, is_sample=True, evidence_type="location")
    add("loc.traffic_index", "月均天级客流指数", value_num=float(factors["traffic"]["traffic_index"]), unit="指数", caliber="月均天级客流指数为相对指数，不是精确人数，也不是百分比", **base_loc_kwargs)
    add("loc.city_baseline_index", "城市基准客流指数", value_num=float(factors["traffic"]["city_baseline_index"]), unit="指数", source="assumption", tool="engine_config:city_baseline", params={"city": slots["city"], "config_version": cv}, caliber="城市基准客流指数为示例假设值，用于把点位指数换算为相对倍数；不是人数", confidence=0.6, is_sample=True, evidence_type="assumption")
    add("loc.consumption_level", "消费等级（相对分级）", value_num=float(factors["consumption"]["consumption_level"]), unit="级", caliber="消费等级为相对分级，不是绝对消费金额", **base_loc_kwargs)
    add("loc.audience_tgi", "核心客群TGI", value_num=float(factors["audience"]["max_tgi"]), unit="TGI", caliber="TGI = 区域占比 ÷ 城市占比，1 为城市基准，不是百分比", **base_loc_kwargs)
    segments = factors["audience"].get("matched_segments") or [
        str(item.get("segment", "")) for item in (snapshot.get("audience") or []) if isinstance(item, dict)
    ]
    add("loc.audience_segments", "客群年龄/画像匹配片段", value_text="、".join(segments) or "无匹配片段（按中性处理）", caliber="客群画像标签，仅用于 TGI/年龄匹配判断", **base_loc_kwargs)
    add("loc.walk_area_sqkm", "步行十分钟可达面积", value_num=round(float(factors["reachability"]["walk_10min_area_sqkm"]), 4), unit="km²", caliber="可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里", **base_loc_kwargs)
    add("loc.direct_competitors", "直接竞品数量（同品类POI）", value_num=float(factors["competition"]["direct_competitors"]["count"]), unit="条", caliber="直接竞品=同品类点位记录数，POI 数量可能包含商场分区，不等同于独立门店数", **base_loc_kwargs)
    add("loc.same_brand_count", "同品牌点位数量", value_num=float(factors["competition"]["direct_competitors"]["same_brand_count"]), unit="条", caliber="同品牌 POI 点位记录数，可能包含商场分区", **base_loc_kwargs)
    add("loc.demand_support_count", "需求型配套点位数量", value_num=float(factors["competition"]["demand_support"]["count"]), unit="条", caliber="需求型配套=配置的互补品类点位数量，仅表示需求带动，不当作直接竞争；POI 可能含商场分区", **base_loc_kwargs)
    add("loc.heatmap_max", "网格热力指数峰值", value_num=round(float(factors["vitality"]["heat_index_max"]), 2), unit="热力指数（相对）", caliber="网格热力指数仅作空间相对比较，不是人数或占比", **base_loc_kwargs)
    if factors["vitality"].get("vehicle_index") is not None:
        add("loc.vehicle_index", "车流指数", value_num=round(float(factors["vitality"]["vehicle_index"]), 2), unit="指数", caliber="车流指数为相对指数，不是精确车辆数，也不是百分比", **base_loc_kwargs)
    add("loc.data_confidence", "位置数据置信度", value_num=round(float(snapshot.get("confidence", 0.7)), 4), unit="0–1", caliber="位置数据源对当前点位数据完整度与可靠性的主观置信度（示例/适配器评估）", **base_loc_kwargs)

    # ---------- 营收区间因子与三档结果
    add("revenue.traffic_ratio", "客流倍数（点位指数÷城市基准）", value_num=round(float(factors["traffic"]["ratio"]), 4), unit="倍", source="computed", parents=["loc.traffic_index", "loc.city_baseline_index"], caliber="相对倍数，不是人数", evidence_type="calculation")
    add("revenue.area_factor", "店型面积修正系数", value_num=round(float(revenue_estimate["area_factor"]), 4), unit="倍", source="computed", parents=["profile.area_sqm", "assumption.base_daily_orders"], caliber="(面积÷参考面积)^弹性，截断到配置上下界", evidence_type="calculation")
    factor_parents = {
        "traffic": ["revenue.traffic_ratio"],
        "audience": ["loc.audience_tgi", "loc.audience_segments"],
        "consumption": ["loc.consumption_level"],
        "reachability": ["loc.walk_area_sqkm"],
        "competition": ["revenue.direct_competition_factor", "revenue.demand_support_factor"],
        "vitality": ["loc.heatmap_max"] + (["loc.vehicle_index"] if factors["vitality"].get("vehicle_index") is not None else []),
    }
    add("revenue.direct_competition_factor", "直接竞品竞争因子", value_num=round(float(factors["competition"]["direct_competitors"]["factor"]), 4), unit="倍", source="computed", parents=["loc.direct_competitors", "loc.same_brand_count"], caliber="直接竞品数量超过基准的扣减 × 同品牌扣减；不含需求型配套", evidence_type="calculation")
    add("revenue.demand_support_factor", "需求型配套因子", value_num=round(float(factors["competition"]["demand_support"]["factor"]), 4), unit="倍", source="computed", parents=["loc.demand_support_count"], caliber="需求型配套点位数量带来的小幅需求提升，封顶于配置上限", evidence_type="calculation")
    labels = {
        "traffic": "位置因子·客流规模",
        "audience": "位置因子·客群年龄/TGI 匹配",
        "consumption": "位置因子·消费水平",
        "reachability": "位置因子·可达圈",
        "competition": "位置因子·竞争与配套",
        "vitality": "位置因子·车流/热力",
    }
    for key in ("traffic", "audience", "consumption", "reachability", "competition", "vitality"):
        add(
            f"revenue.factor.{key}",
            labels[key],
            value_num=round(float(factors[key]["value"]), 4),
            unit="倍",
            source="computed",
            parents=factor_parents[key],
            params={"weight": float(factors[key]["weight"]), "config_version": cv},
            caliber=f"位置修正因子的加权项：权重 {factors[key]['weight']}；{factors[key].get('caliber', '')}",
            evidence_type="calculation",
        )
    add("revenue.location_factor", "位置修正系数（加权合计）", value_num=round(float(revenue_estimate["location_factor"]), 4), unit="倍", source="computed", parents=[f"revenue.factor.{k}" for k in ("traffic", "audience", "consumption", "reachability", "competition", "vitality")], params={"weights": revenue_estimate["location_weights"], "bounds": cfg["revenue_model"]["location_factor"]["bounds"], "config_version": cv}, caliber="按配置权重对六类因子加权求和后截断到配置上下界；相对修正系数，不是预测保证", evidence_type="calculation")
    for scenario in revenue_estimate["scenarios"]:
        skey = scenario["key"]
        add(f"revenue.scenario.{skey}.label", f"情景名称（{skey}）", value_text=str(scenario["label"]), source="assumption", tool="engine_config.revenue_model.scenario_multipliers", params={"config_version": cv}, caliber="乐观/中性/悲观情景标签", confidence=0.8, is_sample=True, evidence_type="assumption")
        add(f"revenue.scenario.{skey}.multiplier", f"{scenario['label']}情景系数", value_num=round(float(scenario["multiplier"]), 4), unit="倍", source="assumption", tool="engine_config.revenue_model.scenario_multipliers", params={"config_version": cv, "scenario": skey}, caliber="配置的情景区间系数", confidence=0.65, is_sample=True, evidence_type="assumption")
        add(f"revenue.scenario.{skey}.daily_orders", f"{scenario['label']}情景日均单量", value_num=round(float(scenario["daily_orders"]), 2), unit="单/日", source="computed", parents=["assumption.base_daily_orders", "revenue.area_factor", "revenue.location_factor", f"revenue.scenario.{skey}.multiplier"], caliber="基准日均单量 × 面积修正 × 位置修正 × 情景系数；区间估算非确定承诺", evidence_type="calculation")
        add(f"revenue.scenario.{skey}.daily_revenue", f"{scenario['label']}情景日营业额", value_num=round(float(scenario["daily_revenue"]), 2), unit="元/日", source="computed", parents=[f"revenue.scenario.{skey}.daily_orders", "assumption.avg_ticket"], caliber="日均单量 × 客单价", evidence_type="calculation")
        add(f"revenue.scenario.{skey}.monthly_revenue", f"{scenario['label']}情景月营业额", value_num=round(float(scenario["monthly_revenue"]), 2), unit="元/月", source="computed", parents=[f"revenue.scenario.{skey}.daily_revenue", "assumption.operating_days"], caliber="日营业额 × 月营业天数", evidence_type="calculation")

    # ---------- 画像适配：风险偏好对三档情景加权（保守型提高悲观权重）
    risk_profile = str(revenue_estimate.get("risk_profile") or "balanced")
    risk_weights = revenue_estimate.get("scenario_weights") or {"optimistic": 0.25, "neutral": 0.5, "pessimistic": 0.25}
    weight_labels = {"optimistic": "乐观", "neutral": "中性", "pessimistic": "悲观"}
    for rkey in ("optimistic", "neutral", "pessimistic"):
        add(
            f"revenue.scenario_weights.{rkey}",
            f"{weight_labels[rkey]}情景权重（{risk_profile}）",
            value_num=round(float(risk_weights.get(rkey, 0.0)), 4),
            unit="权重",
            source="assumption",
            tool="engine_config.profile_adjustments.risk_preference.scenario_weights",
            params={"risk_preference": risk_profile, "config_version": cv},
            caliber="按风险偏好配置的三档情景权重；保守型提高悲观情景权重，权重合计为 1",
            confidence=0.65,
            is_sample=True,
            evidence_type="assumption",
        )
    risk_weighted = revenue_estimate.get("risk_weighted") or {}
    add(
        "revenue.risk_weighted_daily_orders",
        "风险偏好加权日均单量",
        value_num=round(float(risk_weighted.get("daily_orders", 0.0)), 2),
        unit="单/日",
        source="computed",
        parents=[f"revenue.scenario.{k}.daily_orders" for k in ("optimistic", "neutral", "pessimistic")]
        + [f"revenue.scenario_weights.{k}" for k in ("optimistic", "neutral", "pessimistic")],
        params={"risk_preference": risk_profile, "config_version": cv},
        caliber="风险偏好加权日均单量 = Σ 情景权重 × 情景日均单量；仅用于风险展示，不替代区间",
        evidence_type="calculation",
    )
    add(
        "revenue.risk_weighted_monthly_revenue",
        "风险偏好加权月营业额",
        value_num=round(float(risk_weighted.get("monthly_revenue", 0.0)), 2),
        unit="元/月",
        source="computed",
        parents=[f"revenue.scenario.{k}.monthly_revenue" for k in ("optimistic", "neutral", "pessimistic")]
        + [f"revenue.scenario_weights.{k}" for k in ("optimistic", "neutral", "pessimistic")],
        params={"risk_preference": risk_profile, "config_version": cv},
        caliber="风险偏好加权月营业额 = Σ 情景权重 × 情景月营业额；仅用于风险展示，不替代区间",
        evidence_type="calculation",
    )

    # ---------- 确定性财务计算
    fin = finance_result
    add("calc.one_time_total", "一次性投入合计", value_num=round(float(fin["one_time"]["total"]), 2), unit="元", source="computed", tool="finance_v2.compute_financials_v2", parents=[f"assumption.{k}" for k, _ in ONE_TIME_ITEMS], params={"config_version": cv}, caliber="一次性投入合计 = 十项一次性投入之和（含可退保证金与押金，明细见报告）", evidence_type="calculation")
    add("calc.one_time_recoverable", "其中可退保证金/押金", value_num=round(float(fin["one_time"]["recoverable_total"]), 2), unit="元", source="computed", tool="finance_v2.compute_financials_v2", parents=["assumption.deposit", "assumption.rent_deposit"], caliber="品牌保证金 + 房租押金，理论上可退但存在扣减风险", evidence_type="calculation")
    add("calc.monthly_fixed_total", "月度固定成本合计（含折旧摊销）", value_num=round(float(fin["monthly_cost"]["fixed_total"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=[f"assumption.{k}" for k, _ in FIXED_ITEMS], params={"config_version": cv}, caliber="月度固定成本 = 租金+人工+水电+杂费及物业+折旧摊销+管理费+营销", evidence_type="calculation")
    add("calc.monthly_fixed_cash_total", "月度固定现金成本（不含折旧摊销）", value_num=round(float(fin["monthly_cost"]["fixed_cash_total"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.monthly_fixed_total", "assumption.monthly_depreciation"], caliber="月度固定现金成本 = 月度固定成本 - 折旧摊销", evidence_type="calculation")
    add("calc.variable_ratio_pct", "变动成本率合计", value_num=round(float(fin["monthly_cost"]["variable_ratio"]) * 100.0, 2), unit="%", source="computed", tool="finance_v2.compute_financials_v2", parents=["assumption.cogs_ratio_pct", "assumption.platform_fee_ratio_pct"], caliber="变动成本率 = 食材成本率 + 平台佣金率", evidence_type="calculation")
    add("calc.revenue.daily_orders", "计算用日均单量（中性）", value_num=round(float(fin["revenue"]["daily_orders"]), 2), unit="单/日", source="computed", tool="finance_v2.compute_financials_v2", parents=["revenue.scenario.neutral.daily_orders"], caliber="中性情景日均单量（若用户显式覆盖则以覆盖值为准）", evidence_type="calculation")
    add("calc.revenue.avg_ticket", "计算用客单价", value_num=round(float(fin["revenue"]["avg_ticket"]), 2), unit="元/单", source="computed", tool="finance_v2.compute_financials_v2", parents=["assumption.avg_ticket"], caliber="计算用客单价（用户覆盖优先）", evidence_type="calculation")
    add("calc.revenue.operating_days", "计算用月营业天数", value_num=round(float(fin["revenue"]["operating_days"]), 2), unit="天/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["assumption.operating_days"], caliber="计算用月营业天数", evidence_type="calculation")
    add("calc.revenue.daily_revenue", "日营业额（中性）", value_num=round(float(fin["revenue"]["daily_revenue"]), 2), unit="元/日", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.revenue.daily_orders", "calc.revenue.avg_ticket"], caliber="日营业额 = 日均单量 × 客单价", evidence_type="calculation")
    add("calc.revenue.monthly_revenue", "月营业额（中性）", value_num=round(float(fin["revenue"]["monthly_revenue"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.revenue.daily_revenue", "calc.revenue.operating_days"], caliber="月营业额 = 日营业额 × 月营业天数", evidence_type="calculation")
    add("calc.cogs_cost", "月食材成本", value_num=round(float(fin["monthly_cost"]["cogs_cost"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.revenue.monthly_revenue", "assumption.cogs_ratio_pct"], caliber="月食材成本 = 月营业额 × 食材成本率", evidence_type="calculation")
    add("calc.platform_commission", "月平台佣金", value_num=round(float(fin["monthly_cost"]["platform_commission"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.revenue.monthly_revenue", "assumption.platform_fee_ratio_pct"], caliber="月平台佣金 = 月营业额 × 平台佣金率", evidence_type="calculation")
    add("calc.variable_total", "月变动成本合计", value_num=round(float(fin["monthly_cost"]["variable_total"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.cogs_cost", "calc.platform_commission"], caliber="月变动成本 = 食材成本 + 平台佣金", evidence_type="calculation")
    add("calc.monthly_total_cost", "月度总成本（含折旧摊销）", value_num=round(float(fin["monthly_cost"]["total_cost"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.monthly_fixed_total", "calc.variable_total"], caliber="月度总成本 = 月度固定成本 + 月变动成本", evidence_type="calculation")
    add("calc.monthly_net_cashflow", "月净现金流", value_num=round(float(fin["cashflow"]["monthly_net_cashflow"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.revenue.monthly_revenue", "calc.monthly_fixed_cash_total", "calc.variable_total"], caliber="月净现金流 = 月营业额 - 月度固定现金成本（不含折旧摊销）- 月变动成本", evidence_type="calculation")
    add("calc.monthly_accounting_profit", "月会计利润（含折旧摊销）", value_num=round(float(fin["cashflow"]["monthly_accounting_profit"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.revenue.monthly_revenue", "calc.monthly_total_cost"], caliber="月会计利润 = 月营业额 - 月度总成本（含折旧摊销）", evidence_type="calculation")
    if fin["cashflow"]["payback_months"] is not None:
        add("calc.payback_months", "静态回本周期（月）", value_num=round(float(fin["cashflow"]["payback_months"]), 2), unit="个月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.one_time_total", "calc.monthly_net_cashflow"], caliber="回本周期 = 一次性投入合计 ÷ 月净现金流（现金口径）", evidence_type="calculation")
    else:
        add("calc.payback_months", "静态回本周期（月）", value_num=None, value_text="当前假设下无法回本", unit="个月", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.one_time_total", "calc.monthly_net_cashflow"], caliber="月净现金流不大于零时明确“当前假设下无法回本”，返回 null，不输出伪造回本周期", evidence_type="calculation")
    add("calc.breakeven_daily_orders", "盈亏平衡日均单量", value_num=round(float(fin["breakeven"]["daily_orders"]), 2), unit="单/日", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.monthly_fixed_total", "calc.variable_ratio_pct", "calc.revenue.operating_days", "calc.revenue.avg_ticket"], caliber="盈亏平衡日均单量 = 月度固定成本（含折旧摊销）÷ 边际贡献率 ÷ 月营业天数 ÷ 客单价", evidence_type="calculation")
    add("calc.breakeven_daily_revenue", "盈亏平衡日营业额", value_num=round(float(fin["breakeven"]["daily_revenue"]), 2), unit="元/日", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.monthly_fixed_total", "calc.variable_ratio_pct", "calc.revenue.operating_days"], caliber="盈亏平衡日营业额 = 月度固定成本（含折旧摊销）÷ 边际贡献率 ÷ 月营业天数", evidence_type="calculation")
    add("calc.budget_gap", "预算缺口", value_num=round(float(fin["budget"]["gap"]), 2), unit="元", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.one_time_total", "profile.budget"], caliber="预算缺口 = max(0, 一次性投入合计 - 总预算)", evidence_type="calculation")
    add("calc.budget_remaining", "预算剩余（为负表示缺口）", value_num=round(float(fin["budget"]["remaining"]), 2), unit="元", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.one_time_total", "profile.budget"], caliber="预算剩余 = 总预算 - 一次性投入合计", evidence_type="calculation")
    if fin["budget"]["utilization"] is not None:
        add("calc.budget_utilization_pct", "预算使用率", value_num=round(float(fin["budget"]["utilization"]) * 100.0, 2), unit="%", source="computed", tool="finance_v2.compute_financials_v2", parents=["calc.one_time_total", "profile.budget"], caliber="预算使用率 = 一次性投入合计 ÷ 总预算", evidence_type="calculation")
    for sf in scenario_financials:
        sk = sf["key"]
        add(f"calc.scenario.{sk}.daily_orders", f"{sf['label']}情景计算日均单量", value_num=round(float(sf["daily_orders"]), 2), unit="单/日", source="computed", tool="finance_v2.compute_scenario_financials", parents=[f"revenue.scenario.{sk}.daily_orders"], caliber="情景日均单量", evidence_type="calculation")
        add(f"calc.scenario.{sk}.monthly_revenue", f"{sf['label']}情景月营业额", value_num=round(float(sf["monthly_revenue"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_scenario_financials", parents=[f"revenue.scenario.{sk}.monthly_revenue"], caliber="情景月营业额", evidence_type="calculation")
        add(f"calc.scenario.{sk}.monthly_net_cashflow", f"{sf['label']}情景月净现金流", value_num=round(float(sf["monthly_net_cashflow"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_scenario_financials", parents=[f"calc.scenario.{sk}.monthly_revenue", "calc.monthly_fixed_cash_total", "assumption.cogs_ratio_pct", "assumption.platform_fee_ratio_pct"], caliber="月营业额 - 月度固定现金成本 - 月变动成本", evidence_type="calculation")
        add(f"calc.scenario.{sk}.monthly_accounting_profit", f"{sf['label']}情景月会计利润", value_num=round(float(sf["monthly_accounting_profit"]), 2), unit="元/月", source="computed", tool="finance_v2.compute_scenario_financials", parents=[f"calc.scenario.{sk}.monthly_revenue", "calc.monthly_fixed_total", "assumption.cogs_ratio_pct", "assumption.platform_fee_ratio_pct"], caliber="月营业额 - 月度总成本（含折旧摊销）", evidence_type="calculation")
        if sf["payback_months"] is not None:
            add(f"calc.scenario.{sk}.payback_months", f"{sf['label']}情景回本周期", value_num=round(float(sf["payback_months"]), 2), unit="个月", source="computed", tool="finance_v2.compute_scenario_financials", parents=[f"calc.scenario.{sk}.monthly_net_cashflow", "calc.one_time_total"], caliber="一次性投入合计 ÷ 情景月净现金流", evidence_type="calculation")
        else:
            add(f"calc.scenario.{sk}.payback_months", f"{sf['label']}情景回本周期", value_num=None, value_text="当前假设下无法回本", unit="个月", source="computed", tool="finance_v2.compute_scenario_financials", parents=[f"calc.scenario.{sk}.monthly_net_cashflow", "calc.one_time_total"], caliber="情景月净现金流不大于零时明确无法回本，返回 null", evidence_type="calculation")

    # ---------- 选址评分
    for comp in scoring["components"]:
        ck = comp["key"]
        raw_val = comp.get("raw_value")
        raw_text = comp.get("raw_text")
        if raw_val is None:
            add(f"score.component.{ck}.raw", f"{comp['label']}原始指标", value_num=None, value_text=str(raw_text or "—"), source="computed", tool="scoring_v2.score_site", caliber="评分组件原始指标（非数值或无法回本时为文本）", evidence_type="calculation")
        else:
            add(f"score.component.{ck}.raw", f"{comp['label']}原始指标", value_num=round(float(raw_val), 4), value_text=raw_text, source="computed", tool="scoring_v2.score_site", caliber="评分组件原始指标", evidence_type="calculation")
        if ck == "financial":
            parents_score = ["calc.payback_months", "calc.budget_gap"]
        else:
            parents_score = [f"revenue.factor.{ck}"]
        add(f"score.component.{ck}.score", f"{comp['label']}得分", value_num=round(float(comp["score"]), 2), unit="分", source="computed", tool="scoring_v2.score_site", parents=parents_score, caliber="按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分", evidence_type="calculation")
        add(f"score.component.{ck}.weight", f"{comp['label']}权重", value_num=round(float(comp["weight"]), 4), unit="权重", source="assumption", tool="engine_config.scoring.weights", params={"config_version": cv, "component": ck}, caliber="可加性评分权重（配置化）", confidence=0.8, is_sample=True, evidence_type="assumption")
        add(f"score.component.{ck}.weighted", f"{comp['label']}加权得分", value_num=round(float(comp["weighted_score"]), 2), unit="分", source="computed", tool="scoring_v2.score_site", parents=[f"score.component.{ck}.score", f"score.component.{ck}.weight"], caliber="加权得分 = 组件得分 × 权重", evidence_type="calculation")
    add("score.total", "综合评分", value_num=round(float(scoring["total_score"]), 2), unit="分", source="computed", tool="scoring_v2.score_site", parents=[f"score.component.{c['key']}.weighted" for c in scoring["components"]], caliber="可加性加权评分 = Σ 组件得分 × 权重", evidence_type="calculation")
    thresholds = scoring["thresholds"]
    add("score.threshold_recommended", "推荐阈值（按画像调整后）", value_num=round(float(thresholds["recommended"]), 2), unit="分", source="assumption", tool="engine_config.scoring.verdict_thresholds", params={"risk_preference": scoring["profile"]["risk_preference"], "experience": scoring["profile"]["experience"], "config_version": cv}, caliber="风险偏好基础阈值 + 经验阈值调整", confidence=0.75, is_sample=True, evidence_type="assumption")
    add("score.threshold_cautious", "谨慎阈值（按画像调整后）", value_num=round(float(thresholds["cautious"]), 2), unit="分", source="assumption", tool="engine_config.scoring.verdict_thresholds", params={"risk_preference": scoring["profile"]["risk_preference"], "experience": scoring["profile"]["experience"], "config_version": cv}, caliber="风险偏好基础阈值 + 经验阈值调整", confidence=0.75, is_sample=True, evidence_type="assumption")
    add("score.payback_threshold_months", "回本周期阈值（风险偏好）", value_num=round(float(thresholds["payback_months_max"]), 2), unit="个月", source="assumption", tool="engine_config.scoring.verdict_thresholds", params={"risk_preference": scoring["profile"]["risk_preference"], "config_version": cv}, caliber="当前风险偏好允许的回本周期上限；超过则不能评为推荐", confidence=0.75, is_sample=True, evidence_type="assumption")
    add("score.verdict", "选址结论", value_text=str(scoring["verdict_label"]), source="computed", tool="scoring_v2.score_site", params={"verdict": scoring["verdict"]}, caliber="综合评分、回本周期、预算缺口与风险偏好阈值共同决定；不代替用户投资决策", evidence_type="calculation")
    add("score.verdict_code", "结论代码", value_text=str(scoring["verdict"]), source="computed", tool="scoring_v2.score_site", caliber="recommended / cautious / not_recommended", evidence_type="calculation")

    # ---------- 敏感性分析与反事实
    for item in sensitivity["items"]:
        ik = item["key"]
        add(f"sensitivity.{ik}.label", f"敏感性扰动·{item['label']}", value_text=str(item["label"]), source="assumption", tool="engine_config.sensitivity.perturbations", params={"config_version": cv, "key": ik}, caliber="配置的单因子扰动", confidence=0.8, is_sample=True, evidence_type="assumption")
        add(f"sensitivity.{ik}.new_monthly_net_cashflow", f"{item['label']}后月净现金流", value_num=round(float(item["new_monthly_net_cashflow"]), 2), unit="元/月", source="computed", tool="sensitivity_v2.analyze_sensitivity", params={"parameter": item["parameter"], "new_value": item["new_value"], "config_version": cv}, caliber="单因子扰动后重算的月净现金流", evidence_type="calculation")
        add(f"sensitivity.{ik}.delta_monthly_net_cashflow", f"{item['label']}月净现金流变动", value_num=round(float(item["delta_monthly_net_cashflow"]), 2), unit="元/月", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["calc.monthly_net_cashflow", f"sensitivity.{ik}.new_monthly_net_cashflow"], caliber="扰动后月净现金流 - 基准月净现金流", evidence_type="calculation")
        if item["new_payback_months"] is not None:
            add(f"sensitivity.{ik}.new_payback_months", f"{item['label']}后回本周期", value_num=round(float(item["new_payback_months"]), 2), unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", params={"parameter": item["parameter"], "new_value": item["new_value"], "config_version": cv}, caliber="单因子扰动后重算的回本周期", evidence_type="calculation")
        else:
            add(f"sensitivity.{ik}.new_payback_months", f"{item['label']}后回本周期", value_num=None, value_text="当前假设下无法回本", unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", params={"parameter": item["parameter"], "new_value": item["new_value"], "config_version": cv}, caliber="扰动后月净现金流不大于零，明确无法回本，不输出伪造回本周期", evidence_type="calculation")
        if item["delta_payback_months"] is not None:
            add(f"sensitivity.{ik}.delta_payback_months", f"{item['label']}回本周期变动", value_num=round(float(item["delta_payback_months"]), 2), unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="扰动后回本周期 - 基准回本周期（正数表示回本变慢）", evidence_type="calculation")
        else:
            add(f"sensitivity.{ik}.delta_payback_months", f"{item['label']}回本周期变动", value_num=None, value_text="—", unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="基准或扰动后无法回本时不计算差值", evidence_type="calculation")
        add(f"sensitivity.{ik}.new_total_score", f"{item['label']}后综合评分", value_num=round(float(item["new_total_score"]), 2), unit="分", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="单因子扰动后重算的加权评分", evidence_type="calculation")
        add(f"sensitivity.{ik}.delta_total_score", f"{item['label']}综合评分变动", value_num=round(float(item["delta_total_score"]), 2), unit="分", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["score.total", f"sensitivity.{ik}.new_total_score"], caliber="扰动后综合评分 - 基准综合评分", evidence_type="calculation")

    cf = sensitivity["counterfactual"]
    add("sensitivity.counterfactual.label", f"反事实·{cf['label']}", value_text=str(cf["label"]), source="assumption", tool="engine_config.sensitivity.counterfactual", params={"config_version": cv}, caliber="配置的反事实情景", confidence=0.8, is_sample=True, evidence_type="assumption")
    add("sensitivity.counterfactual.old_direct_competitors", "反事实前直接竞品数量", value_num=float(cf["old_direct_competitors"]), unit="条", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["loc.direct_competitors"], caliber="反事实前直接竞品点位记录数", evidence_type="calculation")
    add("sensitivity.counterfactual.new_direct_competitors", "反事实后直接竞品数量", value_num=float(cf["new_direct_competitors"]), unit="条", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["sensitivity.counterfactual.old_direct_competitors"], caliber="反事实后直接竞品点位记录数（减少 1 家，下限为零）", evidence_type="calculation")
    add("sensitivity.counterfactual.old_location_factor", "反事实前位置修正系数", value_num=round(float(cf["old_location_factor"]), 4), unit="倍", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["revenue.location_factor"], caliber="反事实前的位置修正系数", evidence_type="calculation")
    add("sensitivity.counterfactual.new_location_factor", "反事实后位置修正系数", value_num=round(float(cf["new_location_factor"]), 4), unit="倍", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["sensitivity.counterfactual.new_direct_competitors"], caliber="直接竞品减少后重算的位置修正系数", evidence_type="calculation")
    add("sensitivity.counterfactual.old_neutral_daily_orders", "反事实前中性日均单量", value_num=round(float(cf["old_neutral_daily_orders"]), 2), unit="单/日", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["revenue.scenario.neutral.daily_orders"], caliber="反事实前中性日均单量", evidence_type="calculation")
    add("sensitivity.counterfactual.new_neutral_daily_orders", "反事实后中性日均单量", value_num=round(float(cf["new_neutral_daily_orders"]), 2), unit="单/日", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["sensitivity.counterfactual.new_location_factor", "sensitivity.counterfactual.old_neutral_daily_orders"], caliber="直接竞品减少后重算的中性日均单量", evidence_type="calculation")
    add("sensitivity.counterfactual.new_monthly_net_cashflow", "反事实后月净现金流", value_num=round(float(cf["new_monthly_net_cashflow"]), 2), unit="元/月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="反事实后重算的月净现金流", evidence_type="calculation")
    add("sensitivity.counterfactual.delta_monthly_net_cashflow", "反事实月净现金流变动", value_num=round(float(cf["delta_monthly_net_cashflow"]), 2), unit="元/月", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["calc.monthly_net_cashflow", "sensitivity.counterfactual.new_monthly_net_cashflow"], caliber="反事实后月净现金流 - 基准月净现金流", evidence_type="calculation")
    if cf["new_payback_months"] is not None:
        add("sensitivity.counterfactual.new_payback_months", "反事实后回本周期", value_num=round(float(cf["new_payback_months"]), 2), unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="反事实后重算的回本周期", evidence_type="calculation")
    else:
        add("sensitivity.counterfactual.new_payback_months", "反事实后回本周期", value_num=None, value_text="当前假设下无法回本", unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="反事实后月净现金流不大于零，明确无法回本", evidence_type="calculation")
    if cf["delta_payback_months"] is not None:
        add("sensitivity.counterfactual.delta_payback_months", "反事实回本周期变动", value_num=round(float(cf["delta_payback_months"]), 2), unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="反事实后回本周期 - 基准回本周期（负数表示回本缩短）", evidence_type="calculation")
    else:
        add("sensitivity.counterfactual.delta_payback_months", "反事实回本周期变动", value_num=None, value_text="—", unit="个月", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="基准或反事实后无法回本时不计算差值", evidence_type="calculation")
    add("sensitivity.counterfactual.new_total_score", "反事实后综合评分", value_num=round(float(cf["new_total_score"]), 2), unit="分", source="computed", tool="sensitivity_v2.analyze_sensitivity", caliber="反事实重算后的综合评分", evidence_type="calculation")
    add("sensitivity.counterfactual.delta_total_score", "反事实综合评分变动", value_num=round(float(cf["delta_total_score"]), 2), unit="分", source="computed", tool="sensitivity_v2.analyze_sensitivity", parents=["score.total", "sensitivity.counterfactual.new_total_score"], caliber="反事实后综合评分 - 基准综合评分", evidence_type="calculation")
    return drafts


# ============================================================ 报告生成（带来源徽标、动态风险、证据编号）
def _row(by_key: dict[str, Evidence], key: str) -> Evidence:
    row = by_key.get(key)
    if row is None:
        raise KeyError(f"报告引用了不存在的证据 key：{key}")
    return row


def _badge(row: Evidence) -> str:
    src = row.source or row.source_type
    return SOURCE_BADGE.get(src, f"[来源:{src}]")


def _fmt(row: Evidence, decimals: int | None = None) -> str:
    if row.value_num is None:
        return row.value_text or "—"
    if decimals is None:
        value = float(row.value_num)
        decimals = 0 if abs(value) >= 1000 or value.is_integer() else 2
    return f"{float(row.value_num):,.{decimals}f}"


def _line(by_key: dict[str, Evidence], key: str, label: str, *, decimals: int | None = None, unit: str = "", with_badge: bool = True) -> str:
    row = _row(by_key, key)
    val = _fmt(row, decimals)
    unit_txt = f" {unit}" if unit and row.value_num is not None else ""
    badge = f" {_badge(row)}" if with_badge else ""
    return f"- {label}：{val}{unit_txt}{badge} [{row.evidence_id}]"


def _text(by_key: dict[str, Evidence], key: str, label: str) -> str:
    row = _row(by_key, key)
    return f"- {label}：{row.value_text} {_badge(row)} [{row.evidence_id}]"


def _cell(by_key: dict[str, Evidence], key: str, *, decimals: int | None = None, unit: str = "") -> str:
    row = _row(by_key, key)
    val = _fmt(row, decimals)
    unit_txt = f" {unit}" if unit and row.value_num is not None else ""
    return f"{val}{unit_txt} {_badge(row)} [{row.evidence_id}]"


def _payback_cell(by_key: dict[str, Evidence], key: str) -> str:
    row = _row(by_key, key)
    if row.value_num is None:
        return f"{row.value_text or '当前假设下无法回本'} {_badge(row)} [{row.evidence_id}]"
    return f"{float(row.value_num):,.2f} 个月 {_badge(row)} [{row.evidence_id}]"


def build_dynamic_risks(by_key: dict[str, Evidence], config: dict[str, Any]) -> list[str]:
    risks: list[str] = []
    cf_row = _row(by_key, "calc.monthly_net_cashflow")
    payback_row = _row(by_key, "calc.payback_months")
    gap_row = _row(by_key, "calc.budget_gap")
    total_row = _row(by_key, "calc.one_time_total")
    budget_row = _row(by_key, "profile.budget")
    thr_row = _row(by_key, "score.payback_threshold_months")
    risk_pref = (_row(by_key, "profile.risk_preference").value_text or "")

    if float(cf_row.value_num or 0.0) <= 0:
        risks.append(
            f"- 月净现金流为 {_fmt(cf_row, 2)} 元/月 {_badge(cf_row)} [{cf_row.evidence_id}]，不大于零，"
            "当前假设下无法回本；不应对外宣称任何回本周期。"
        )
    elif payback_row.value_num is not None and thr_row.value_num is not None and float(payback_row.value_num) > float(thr_row.value_num):
        risks.append(
            f"- 静态回本周期为 {_fmt(payback_row, 2)} 个月 {_badge(payback_row)} [{payback_row.evidence_id}]，"
            f"高于当前风险偏好的回本阈值 {_fmt(thr_row, 2)} 个月 {_badge(thr_row)} [{thr_row.evidence_id}]，回报速度偏慢。"
        )

    if float(gap_row.value_num or 0.0) > 0:
        risks.append(
            f"- 一次性投入 {_fmt(total_row, 0)} 元 {_badge(total_row)} [{total_row.evidence_id}] 超过总预算 "
            f"{_fmt(budget_row, 0)} 元 {_badge(budget_row)} [{budget_row.evidence_id}]，资金缺口 "
            f"{_fmt(gap_row, 0)} 元 {_badge(gap_row)} [{gap_row.evidence_id}]，需补充资金或调整店型/面积。"
        )

    pess_pb = _row(by_key, "calc.scenario.pessimistic.payback_months")
    pess_cf = _row(by_key, "calc.scenario.pessimistic.monthly_net_cashflow")
    if pess_pb.value_num is None:
        risks.append(
            f"- 悲观情景下月净现金流为 {_fmt(pess_cf, 2)} 元/月 {_badge(pess_cf)} [{pess_cf.evidence_id}]，"
            f"当前假设下无法回本 {_badge(pess_pb)} [{pess_pb.evidence_id}]，抗风险能力不足。"
        )

    direct_row = _row(by_key, "loc.direct_competitors")
    base_direct = float(config["revenue_model"]["location_factor"]["competition"]["base_direct_pois"])
    if float(direct_row.value_num or 0.0) >= base_direct * 2:
        risks.append(
            f"- 直接竞品数量为 {_fmt(direct_row, 0)} 条 {_badge(direct_row)} [{direct_row.evidence_id}]，"
            "竞争密度偏高（POI 数量可能包含商场分区，不等同独立门店数）。"
        )

    loc_factor_row = _row(by_key, "revenue.location_factor")
    if float(loc_factor_row.value_num or 1.0) < 1.0:
        risks.append(
            f"- 位置修正系数为 {_fmt(loc_factor_row, 4)} {_badge(loc_factor_row)} [{loc_factor_row.evidence_id}]，"
            "低于中性基准，位置条件对营收形成拖累。"
        )

    if "loc.degradation" in by_key:
        deg = by_key["loc.degradation"]
        risks.append(
            f"- 数据来源降级：{deg.value_text} {_badge(deg)} [{deg.evidence_id}]，相关位置数据为示例/模拟口径，"
            "结论只能用于原型演示与初步参考。"
        )
    if risk_pref in {"conservative", "保守型"} or "保守" in risk_pref:
        risks.append(
            f"- 当前画像为保守型风险偏好，请优先核对悲观情景与最坏现金流；推荐阈值已按画像收紧"
            f" {_badge(thr_row)} [{thr_row.evidence_id}]。"
        )
    if not risks:
        risks.append("- 当前假设下现金流为正、预算无缺口，但仍需以真实租金合同、实地客流核验与品牌最新招商资料为准。")
    return risks


def _formula_block(calc_payload: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for formula in calc_payload.get("formula_json", []) or []:
        key = formula.get("key", "")
        expr = formula.get("expression", "")
        lines.append(f"{key} = {expr}")
    return lines


def generate_report(
    result_payload: dict[str, Any],
    evidence_rows: list[Evidence],
    calc_payload: dict[str, Any],
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """确定性报告模板：所有数字来自证据/计算结果的格式化结果，并内联 [EV-xxxx] 与来源徽标。"""

    cfg = config or load_engine_config()
    by_key = {row.metric: row for row in evidence_rows}
    scoring = result_payload["scoring"]
    sensitivity = result_payload["sensitivity"]
    revenue = result_payload["revenue_estimate"]

    lines: list[str] = []
    lines.append("# 餐饮加盟选址与投资测算报告（阶段二受控工作流）")
    lines.append("")
    lines.append("> 数据口径：示例/模拟数据与确定性计算；本报告用于辅助理解投资测算，不构成投资建议，不代替用户作出投资决策。")
    lines.append(_text(by_key, "meta.config_version", "配置版本"))
    lines.append(_line(by_key, "meta.version_no", "方案版本号", decimals=0, unit="版"))
    lines.append("")

    lines.append("## 一、项目画像与报告重点")
    lines.append(_text(by_key, "profile.city", "城市"))
    lines.append(_text(by_key, "profile.category", "品类"))
    lines.append(_text(by_key, "profile.store_type", "店型"))
    lines.append(_line(by_key, "profile.area_sqm", "店型面积", decimals=0, unit="㎡"))
    lines.append(_line(by_key, "profile.budget", "总预算", decimals=0, unit="元"))
    if "profile.business_area" in by_key:
        lines.append(_text(by_key, "profile.business_area", "商圈"))
    if "profile.brand" in by_key:
        lines.append(_text(by_key, "profile.brand", "品牌"))
    for key, label in (("profile.experience", "经营经验"), ("profile.involvement", "在店程度"), ("profile.risk_preference", "风险偏好")):
        lines.append(_text(by_key, key, label))
    focus = scoring.get("report_focus") or []
    if focus:
        lines.append("- 画像适配的报告重点：" + "、".join(focus))
    lines.append("")

    lines.append("## 二、数据来源与口径声明")
    lines.append(_text(by_key, "loc.site_id", "候选点位"))
    lines.append(_text(by_key, "loc.site_name", "点位名称"))
    lines.append(_text(by_key, "loc.data_source", "位置数据来源"))
    if "loc.degradation" in by_key:
        deg = by_key["loc.degradation"]
        lines.append(f"- 数据来源降级：{deg.value_text} {_badge(deg)} [{deg.evidence_id}]")
    lines.append("- 口径声明：客流/人口/车流/热力指数为相对指数，不是精确人数，也不是百分比。")
    lines.append("- 口径声明：TGI = 区域占比 ÷ 城市占比，1 为城市基准，TGI 不是百分比。")
    lines.append("- 口径声明：POI 数量统计点位记录，可能包含商场分区，不等同于独立门店数。")
    lines.append("- 口径声明：可达圈按中心点与出行条件查询，不按月份统计，面积为平方公里。")
    lines.append("- 口径声明：网格热力指数仅作相对比较，不是人数或占比。")
    lines.append("- 口径声明：营收为区间估算（基准日均单量 × 面积修正 × 位置修正系数 × 情景系数），不是精确预测；不得把“客流指数 × 转化率 = 营收”当作确定性公式。")
    lines.append("")

    lines.append("## 三、位置诊断")
    lines.append(_line(by_key, "loc.traffic_index", "月均天级客流指数", decimals=0, unit="（相对指数）"))
    lines.append(_line(by_key, "loc.city_baseline_index", "城市基准客流指数", decimals=0, unit="（相对指数）"))
    lines.append(_line(by_key, "revenue.traffic_ratio", "客流倍数（点位指数 ÷ 城市基准）", decimals=4, unit="倍"))
    lines.append(_line(by_key, "loc.consumption_level", "消费等级（相对分级）", decimals=1, unit="级"))
    lines.append(_line(by_key, "loc.audience_tgi", "核心客群 TGI（相对倍数）", decimals=2))
    lines.append(_text(by_key, "loc.audience_segments", "客群年龄/画像匹配片段"))
    lines.append(_line(by_key, "loc.walk_area_sqkm", "步行十分钟可达面积", decimals=4, unit="km²"))
    lines.append(_line(by_key, "loc.direct_competitors", "直接竞品数量（同品类 POI）", decimals=0, unit="条"))
    lines.append(_line(by_key, "loc.same_brand_count", "同品牌点位数量", decimals=0, unit="条"))
    lines.append(_line(by_key, "loc.demand_support_count", "需求型配套点位数量", decimals=0, unit="条"))
    lines.append(_line(by_key, "loc.heatmap_max", "网格热力指数峰值", decimals=1))
    if "loc.vehicle_index" in by_key:
        lines.append(_line(by_key, "loc.vehicle_index", "车流指数（相对指数）", decimals=0))
    lines.append(_line(by_key, "loc.data_confidence", "位置数据置信度", decimals=2))
    lines.append("")

    lines.append("## 四、位置侧营收区间（示例/模拟口径）")
    lines.append(_line(by_key, "assumption.base_daily_orders", "基准日均单量（品类 × 店型）", decimals=2, unit="单/日"))
    lines.append(_line(by_key, "revenue.area_factor", "店型面积修正系数", decimals=4, unit="倍"))
    for key, label in (
        ("revenue.factor.traffic", "位置因子·客流规模"),
        ("revenue.factor.audience", "位置因子·客群年龄/TGI 匹配"),
        ("revenue.factor.consumption", "位置因子·消费水平"),
        ("revenue.factor.reachability", "位置因子·可达圈"),
        ("revenue.factor.competition", "位置因子·竞争与配套"),
        ("revenue.factor.vitality", "位置因子·车流/热力"),
    ):
        lines.append(_line(by_key, key, label, decimals=4, unit="倍"))
    lines.append(_line(by_key, "revenue.direct_competition_factor", "其中：直接竞品竞争因子", decimals=4, unit="倍"))
    lines.append(_line(by_key, "revenue.demand_support_factor", "其中：需求型配套因子", decimals=4, unit="倍"))
    lines.append(_line(by_key, "revenue.location_factor", "位置修正系数（六类因子加权合计）", decimals=4, unit="倍"))
    lines.append("")
    lines.append("| 情景 | 情景系数 | 日均单量 | 日营业额 | 月营业额 |")
    lines.append("|---|---|---|---|---|")
    for sk in ("optimistic", "neutral", "pessimistic"):
        label = _row(by_key, f"revenue.scenario.{sk}.label").value_text or sk
        lines.append(
            "| "
            + label
            + " | "
            + _cell(by_key, f"revenue.scenario.{sk}.multiplier", decimals=2, unit="倍")
            + " | "
            + _cell(by_key, f"revenue.scenario.{sk}.daily_orders", decimals=2, unit="单/日")
            + " | "
            + _cell(by_key, f"revenue.scenario.{sk}.daily_revenue", decimals=2, unit="元/日")
            + " | "
            + _cell(by_key, f"revenue.scenario.{sk}.monthly_revenue", decimals=2, unit="元/月")
            + " |"
        )
    lines.append("")
    lines.append(
        _line(
            by_key,
            "revenue.scenario_weights.pessimistic",
            "悲观情景权重（按风险偏好）",
            decimals=2,
            unit="权重",
        )
    )
    lines.append(
        _line(
            by_key,
            "revenue.risk_weighted_daily_orders",
            "风险偏好加权日均单量（仅用于风险展示）",
            decimals=2,
            unit="单/日",
        )
    )
    lines.append(
        _line(
            by_key,
            "revenue.risk_weighted_monthly_revenue",
            "风险偏好加权月营业额（仅用于风险展示）",
            decimals=2,
            unit="元/月",
        )
    )
    lines.append("")

    lines.append("## 五、一次性投入与预算")
    labels_one = dict(ONE_TIME_ITEMS)
    for key, label in ONE_TIME_ITEMS:
        lines.append(_line(by_key, f"assumption.{key}", label, decimals=2, unit="元"))
    lines.append(_line(by_key, "calc.one_time_total", "一次性投入合计", decimals=2, unit="元"))
    lines.append(_line(by_key, "calc.one_time_recoverable", "其中可退保证金/押金（存在扣减风险）", decimals=2, unit="元"))
    lines.append(_line(by_key, "calc.budget_gap", "预算缺口", decimals=2, unit="元"))
    lines.append(_line(by_key, "calc.budget_remaining", "预算剩余（负数表示缺口）", decimals=2, unit="元"))
    lines.append(_line(by_key, "calc.budget_utilization_pct", "预算使用率", decimals=2, unit="%"))
    lines.append(f"- 流动资金预留月数：{_fmt(_row(by_key, 'assumption.working_capital_months'), 1)} 个月 {_badge(_row(by_key, 'assumption.working_capital_months'))} [{_row(by_key, 'assumption.working_capital_months').evidence_id}]")
    lines.append("")

    lines.append("## 六、月度成本、月净现金流与盈亏平衡")
    labels_fixed = dict(FIXED_ITEMS)
    for key, label in FIXED_ITEMS:
        lines.append(_line(by_key, f"assumption.{key}", label, decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.monthly_fixed_total", "月度固定成本合计（含折旧摊销）", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.monthly_fixed_cash_total", "月度固定现金成本（不含折旧摊销）", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "assumption.avg_ticket", "客单价", decimals=2, unit="元/单"))
    lines.append(_line(by_key, "assumption.operating_days", "月营业天数", decimals=0, unit="天/月"))
    lines.append(_line(by_key, "calc.variable_ratio_pct", "变动成本率合计（食材 + 平台）", decimals=2, unit="%"))
    lines.append(_line(by_key, "assumption.cogs_ratio_pct", "食材成本率", decimals=2, unit="%"))
    lines.append(_line(by_key, "assumption.platform_fee_ratio_pct", "平台佣金率", decimals=2, unit="%"))
    lines.append(_line(by_key, "calc.revenue.daily_orders", "计算用日均单量（中性）", decimals=2, unit="单/日"))
    lines.append(_line(by_key, "calc.revenue.daily_revenue", "日营业额（中性）", decimals=2, unit="元/日"))
    lines.append(_line(by_key, "calc.revenue.monthly_revenue", "月营业额（中性）", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.cogs_cost", "月食材成本", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.platform_commission", "月平台佣金", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.variable_total", "月变动成本合计", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.monthly_total_cost", "月度总成本（含折旧摊销）", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.monthly_net_cashflow", "月净现金流", decimals=2, unit="元/月"))
    lines.append(_line(by_key, "calc.monthly_accounting_profit", "月会计利润（含折旧摊销）", decimals=2, unit="元/月"))
    pb_row = _row(by_key, "calc.payback_months")
    if pb_row.value_num is None:
        lines.append(f"- 静态回本周期：当前假设下无法回本 {_badge(pb_row)} [{pb_row.evidence_id}]（月净现金流不大于零，不输出伪造回本周期）")
    else:
        lines.append(_line(by_key, "calc.payback_months", "静态回本周期", decimals=2, unit="个月"))
    lines.append(_line(by_key, "calc.breakeven_daily_orders", "盈亏平衡日均单量", decimals=2, unit="单/日"))
    lines.append(_line(by_key, "calc.breakeven_daily_revenue", "盈亏平衡日营业额", decimals=2, unit="元/日"))
    lines.append("")

    lines.append("## 七、三情景财务结果")
    lines.append("| 情景 | 情景日均单量 | 情景月营业额 | 情景月净现金流 | 情景月会计利润 | 情景回本周期 |")
    lines.append("|---|---|---|---|---|---|")
    for sk in ("optimistic", "neutral", "pessimistic"):
        label = _row(by_key, f"revenue.scenario.{sk}.label").value_text or sk
        lines.append(
            "| "
            + label
            + " | "
            + _cell(by_key, f"calc.scenario.{sk}.daily_orders", decimals=2, unit="单/日")
            + " | "
            + _cell(by_key, f"calc.scenario.{sk}.monthly_revenue", decimals=2, unit="元/月")
            + " | "
            + _cell(by_key, f"calc.scenario.{sk}.monthly_net_cashflow", decimals=2, unit="元/月")
            + " | "
            + _cell(by_key, f"calc.scenario.{sk}.monthly_accounting_profit", decimals=2, unit="元/月")
            + " | "
            + _payback_cell(by_key, f"calc.scenario.{sk}.payback_months")
            + " |"
        )
    lines.append("")

    lines.append("## 八、选址评分与结论")
    lines.append("| 评分组件 | 原始指标 | 组件得分 | 权重 | 加权得分 |")
    lines.append("|---|---|---|---|---|")
    for comp in scoring["components"]:
        ck = comp["key"]
        raw_key = f"score.component.{ck}.raw"
        raw_row = _row(by_key, raw_key)
        raw_txt = _fmt(raw_row) if raw_row.value_num is not None else (raw_row.value_text or "—")
        if raw_row.value_num is not None and comp.get("raw_text"):
            raw_txt = f"{raw_txt} {comp['raw_text']}"
        lines.append(
            f"| {comp['label']} | {raw_txt} {_badge(raw_row)} [{raw_row.evidence_id}] | "
            + _cell(by_key, f"score.component.{ck}.score", decimals=2, unit="分")
            + " | "
            + _cell(by_key, f"score.component.{ck}.weight", decimals=2)
            + " | "
            + _cell(by_key, f"score.component.{ck}.weighted", decimals=2, unit="分")
            + " |"
        )
    lines.append(_line(by_key, "score.total", "综合评分（可加性加权）", decimals=2, unit="分"))
    lines.append(_line(by_key, "score.threshold_recommended", "推荐阈值（按画像调整后）", decimals=2, unit="分"))
    lines.append(_line(by_key, "score.threshold_cautious", "谨慎阈值（按画像调整后）", decimals=2, unit="分"))
    lines.append(_line(by_key, "score.payback_threshold_months", "回本周期阈值（风险偏好）", decimals=2, unit="个月"))
    lines.append(_text(by_key, "score.verdict", "选址结论"))
    for item in scoring.get("rationale", []):
        if any(ch.isdigit() for ch in item):
            # 说明文本里的数字必须来自证据；避免直接拼接，统一在下方由证据行展示
            continue
        lines.append(f"- 判定依据：{item}")
    lines.append("")

    lines.append("## 九、敏感性分析与反事实解释")
    for item in sensitivity["items"]:
        ik = item["key"]
        label_row = _row(by_key, f"sensitivity.{ik}.label")
        new_pb_row = _row(by_key, f"sensitivity.{ik}.new_payback_months")
        pb_txt = (
            f"{_fmt(new_pb_row, 2)} 个月 {_badge(new_pb_row)} [{new_pb_row.evidence_id}]"
            if new_pb_row.value_num is not None
            else f"当前假设下无法回本 {_badge(new_pb_row)} [{new_pb_row.evidence_id}]"
        )
        delta_pb_row = _row(by_key, f"sensitivity.{ik}.delta_payback_months")
        delta_pb_txt = (
            f"，较基准变动 {_fmt(delta_pb_row, 2)} 个月 {_badge(delta_pb_row)} [{delta_pb_row.evidence_id}]"
            if delta_pb_row.value_num is not None
            else ""
        )
        lines.append(
            f"- {label_row.value_text} {_badge(label_row)} [{label_row.evidence_id}]：月净现金流变为 "
            f"{_fmt(_row(by_key, f'sensitivity.{ik}.new_monthly_net_cashflow'), 2)} 元/月 {_badge(_row(by_key, f'sensitivity.{ik}.new_monthly_net_cashflow'))} [{_row(by_key, f'sensitivity.{ik}.new_monthly_net_cashflow').evidence_id}]"
            f"（变动 {_fmt(_row(by_key, f'sensitivity.{ik}.delta_monthly_net_cashflow'), 2)} 元/月 [{_row(by_key, f'sensitivity.{ik}.delta_monthly_net_cashflow').evidence_id}]）；回本周期变为 {pb_txt}{delta_pb_txt}；"
            f"综合评分变为 {_fmt(_row(by_key, f'sensitivity.{ik}.new_total_score'), 2)} 分 [{_row(by_key, f'sensitivity.{ik}.new_total_score').evidence_id}]。"
        )
    cf_label = _row(by_key, "sensitivity.counterfactual.label")
    cf_pb_row = _row(by_key, "sensitivity.counterfactual.new_payback_months")
    cf_pb_txt = (
        f"{_fmt(cf_pb_row, 2)} 个月 {_badge(cf_pb_row)} [{cf_pb_row.evidence_id}]"
        if cf_pb_row.value_num is not None
        else f"当前假设下无法回本 {_badge(cf_pb_row)} [{cf_pb_row.evidence_id}]"
    )
    cf_delta_pb_row = _row(by_key, "sensitivity.counterfactual.delta_payback_months")
    cf_delta_pb_txt = (
        f"（较基准变动 {_fmt(cf_delta_pb_row, 2)} 个月 {_badge(cf_delta_pb_row)} [{cf_delta_pb_row.evidence_id}]）"
        if cf_delta_pb_row.value_num is not None
        else ""
    )
    lines.append(
        f"**反事实解释**：若{cf_label.value_text} {_badge(cf_label)} [{cf_label.evidence_id}]，直接竞品数量由 "
        f"{_fmt(_row(by_key, 'sensitivity.counterfactual.old_direct_competitors'), 0)} 条 [{_row(by_key, 'sensitivity.counterfactual.old_direct_competitors').evidence_id}] 变为 "
        f"{_fmt(_row(by_key, 'sensitivity.counterfactual.new_direct_competitors'), 0)} 条 [{_row(by_key, 'sensitivity.counterfactual.new_direct_competitors').evidence_id}]，"
        f"位置修正系数由 {_fmt(_row(by_key, 'sensitivity.counterfactual.old_location_factor'), 4)} [{_row(by_key, 'sensitivity.counterfactual.old_location_factor').evidence_id}] 变为 "
        f"{_fmt(_row(by_key, 'sensitivity.counterfactual.new_location_factor'), 4)} [{_row(by_key, 'sensitivity.counterfactual.new_location_factor').evidence_id}]，"
        f"中性日均单量由 {_fmt(_row(by_key, 'sensitivity.counterfactual.old_neutral_daily_orders'), 2)} 单/日 [{_row(by_key, 'sensitivity.counterfactual.old_neutral_daily_orders').evidence_id}] 变为 "
        f"{_fmt(_row(by_key, 'sensitivity.counterfactual.new_neutral_daily_orders'), 2)} 单/日 [{_row(by_key, 'sensitivity.counterfactual.new_neutral_daily_orders').evidence_id}]，"
        f"月净现金流变为 {_fmt(_row(by_key, 'sensitivity.counterfactual.new_monthly_net_cashflow'), 2)} 元/月 [{_row(by_key, 'sensitivity.counterfactual.new_monthly_net_cashflow').evidence_id}]，"
        f"综合评分由 {_fmt(_row(by_key, 'score.total'), 2)} 分 [{_row(by_key, 'score.total').evidence_id}] 变为 "
        f"{_fmt(_row(by_key, 'sensitivity.counterfactual.new_total_score'), 2)} 分 [{_row(by_key, 'sensitivity.counterfactual.new_total_score').evidence_id}]，"
        f"回本周期变为 {cf_pb_txt}{cf_delta_pb_txt}。"
    )
    lines.append("")

    lines.append("## 十、动态风险提示")
    risks = build_dynamic_risks(by_key, cfg)
    lines.extend(risks)
    lines.append("- 提示：以上风险由本次测算结果动态生成；本报告不构成投资建议，签约前请以品牌方最新招商资料、真实租金合同、实地客流核验与专业意见为准。")
    lines.append("")

    lines.append("## 十一、计算公式与假设清单（可审计）")
    lines.append("- 以下公式来自本次 CalculationResult 的 formula 字段，输入与引用见证据编号与 calculation_results.input_refs：")
    lines.append("```text")
    lines.extend(_formula_block(calc_payload))
    lines.append("```")
    lines.append("- 全部权重、阈值、默认成本与情景系数均来自版本化配置 engine_config.json，配置版本见报告开头证据。")
    lines.append("")

    markdown = "\n".join(lines)
    consistency = verify_report_consistency(markdown, evidence_rows, calc_payload)
    badges_used = sorted({row.source or row.source_type for row in evidence_rows})
    return {
        "markdown": markdown,
        "consistency": consistency,
        "risks": risks,
        "badges_used": badges_used,
        "evidence_count": len(evidence_rows),
    }
