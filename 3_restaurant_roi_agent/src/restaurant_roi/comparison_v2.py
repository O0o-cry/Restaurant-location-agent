"""阶段三：候选点位对比与画像适配展示用的确定性汇总（纯函数，不做新的财务计算）。"""

from __future__ import annotations

from typing import Any

STORE_TYPE_LABELS = {"mall": "商场店", "community": "社区店", "street": "街边店"}


def _g(obj: Any, *path: str, default: Any = None) -> Any:
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _round(value: Any, digits: int = 2) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), digits)


def build_candidate_row(
    payload: dict[str, Any],
    *,
    project_id: str,
    label: str | None = None,
    version_no: int | None = None,
    version_status: str | None = None,
) -> dict[str, Any]:
    """把 workflow_response 或 version.result_json 归一化为对比行；只读取后端结果。"""

    site = payload.get("site") or {}
    rev = payload.get("revenue_estimate") or {}
    fin = payload.get("finance") or {}
    scoring = payload.get("scoring") or {}
    report = payload.get("report") or {}
    factors = rev.get("factors") or {}
    profile = payload.get("profile") or payload.get("slots") or {}
    version = payload.get("version") or {}
    store_type = site.get("store_type") or profile.get("store_type")
    competition = site.get("competition") or {}
    direct = _g(factors, "competition", "direct_competitors", default={}) or {}
    demand = _g(factors, "competition", "demand_support", default={}) or {}
    traffic = site.get("traffic") or {}
    heatmap = site.get("heatmap") or {}
    audience = site.get("audience") or []
    max_tgi = None
    if isinstance(audience, list):
        tgi_values = [a.get("tgi") for a in audience if isinstance(a, dict) and isinstance(a.get("tgi"), (int, float))]
        max_tgi = max(tgi_values) if tgi_values else None
    consumption = site.get("consumption") or {}
    reach = site.get("reachability") or {}

    scenarios: dict[str, dict[str, Any]] = {}
    for key in ("optimistic", "neutral", "pessimistic"):
        scenario = rev.get(key) or {}
        scenarios[key] = {
            "label": scenario.get("label"),
            "multiplier": _round(scenario.get("multiplier"), 2),
            "daily_orders": _round(scenario.get("daily_orders"), 2),
            "monthly_revenue": _round(scenario.get("monthly_revenue"), 2),
        }

    one_time = fin.get("one_time") or {}
    cash = fin.get("cashflow") or {}
    be = fin.get("breakeven") or {}
    budget = fin.get("budget") or {}
    risk_weighted = rev.get("risk_weighted") or {}

    return {
        "label": label or site.get("name") or STORE_TYPE_LABELS.get(str(store_type), str(store_type)),
        "project_id": project_id,
        "run_id": payload.get("run_id"),
        "state": payload.get("state"),
        "version_no": version_no if version_no is not None else version.get("version_no"),
        "version_status": version_status if version_status is not None else version.get("status"),
        "site_id": site.get("site_id") or payload.get("site_id"),
        "site_name": site.get("name"),
        "city": site.get("city") or profile.get("city"),
        "business_area": site.get("business_area") or profile.get("business_area"),
        "store_type": store_type,
        "store_type_label": STORE_TYPE_LABELS.get(str(store_type), str(store_type)),
        "area_sqm": _round(profile.get("area_sqm"), 2),
        "data_source": payload.get("data_source") or site.get("data_mode"),
        "data_source_degraded": bool(payload.get("data_source_degraded", False)),
        "degradation_reason": payload.get("degradation_reason"),
        "is_sample": bool(site.get("is_sample", True)),
        "location": {
            "traffic_index": _round(_g(traffic, "monthly_day_traffic_index"), 0),
            "city_baseline_index": _round(site.get("city_baseline_traffic_index"), 0),
            "traffic_ratio": _round(_g(factors, "traffic", "ratio"), 4),
            "consumption_level": _round(_g(factors, "consumption", "consumption_level"), 1),
            "max_tgi": _round(max_tgi, 2),
            "walk_10min_area_sqkm": _round(reach.get("walk_10min_area_sqkm"), 4),
            "direct_competitors": _round(direct.get("count"), 0),
            "same_brand_count": _round(direct.get("same_brand_count"), 0),
            "demand_support_count": _round(demand.get("count"), 0),
            "heatmap_max": _round(heatmap.get("max_index"), 1),
            "vehicle_index": _round(payload.get("vehicle_index"), 0),
            "confidence": _round(site.get("confidence"), 2),
            "location_factor": _round(rev.get("location_factor"), 4),
        },
        "revenue": {
            "base_daily_orders": _round(rev.get("base_daily_orders"), 2),
            "area_factor": _round(rev.get("area_factor"), 4),
            "optimistic": scenarios["optimistic"],
            "neutral": scenarios["neutral"],
            "pessimistic": scenarios["pessimistic"],
            "risk_weighted_daily_orders": _round(risk_weighted.get("daily_orders"), 2),
            "risk_weighted_monthly_revenue": _round(risk_weighted.get("monthly_revenue"), 2),
            "scenario_weights": rev.get("scenario_weights"),
        },
        "finance": {
            "total_initial": _round(one_time.get("total"), 2),
            "monthly_revenue": _round(cash.get("monthly_revenue") if "monthly_revenue" in cash else _g(fin, "revenue", "monthly_revenue"), 2),
            "monthly_net_cashflow": _round(cash.get("monthly_net_cashflow"), 2),
            "payback_available": bool(cash.get("payback_available", False)),
            "payback_months": _round(cash.get("payback_months"), 2),
            "payback_message": cash.get("payback_message"),
            "breakeven_daily_orders": _round(be.get("daily_orders"), 2),
            "budget_gap": _round(budget.get("gap"), 2),
        },
        "score": {
            "total_score": _round(scoring.get("total_score"), 2),
            "verdict": scoring.get("verdict"),
            "verdict_label": scoring.get("verdict_label"),
            "report_focus": list(scoring.get("report_focus") or []),
        },
        "risks": list(report.get("risks") or []),
        "report_consistency_passed": bool(_g(report, "consistency", "passed", default=False)),
        "assumption_set_id": payload.get("assumption_set_id"),
        "profile": {
            "experience": profile.get("experience"),
            "involvement": profile.get("involvement"),
            "risk_preference": profile.get("risk_preference"),
            "budget": _round(profile.get("budget"), 2),
        },
    }


def compare_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """两候选对比差异：仅做后端结果相减，不重新估算。"""

    if len(rows) < 2:
        return {"base_label": rows[0]["label"] if rows else None, "other_label": None}
    a, b = rows[0], rows[1]

    def diff(path: tuple[str, ...]) -> float | None:
        av = _g(a, *path)
        bv = _g(b, *path)
        if av is None or bv is None:
            return None
        return round(float(bv) - float(av), 2)

    return {
        "base_label": a["label"],
        "other_label": b["label"],
        "definition": "差值为 候选B - 候选A；仅由后端结果相减，不构成预测",
        "total_initial_diff": diff(("finance", "total_initial")),
        "monthly_net_cashflow_diff": diff(("finance", "monthly_net_cashflow")),
        "neutral_monthly_revenue_diff": diff(("revenue", "neutral", "monthly_revenue")),
        "payback_months_diff": diff(("finance", "payback_months")),
        "breakeven_daily_orders_diff": diff(("finance", "breakeven_daily_orders")),
        "total_score_diff": diff(("score", "total_score")),
        "risk_weighted_monthly_revenue_diff": diff(("revenue", "risk_weighted_monthly_revenue")),
    }
