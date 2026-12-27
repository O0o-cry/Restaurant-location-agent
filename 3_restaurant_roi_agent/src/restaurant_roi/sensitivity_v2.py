"""阶段二单因子扰动敏感性与反事实解释（纯 Python，可单测）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from restaurant_roi.finance_v2 import EngineAssumptions, compute_financials_v2
from restaurant_roi.revenue_estimator import estimate_revenue
from restaurant_roi.scoring_v2 import score_site
from restaurant_roi.stage2_config import load_engine_config


def _fmt_payback(value: float | None) -> str:
    return "当前假设下无法回本" if value is None else f"{value:.2f} 个月"


def analyze_sensitivity(
    assumptions: EngineAssumptions,
    budget: float,
    snapshot: dict[str, Any],
    slots: dict[str, Any],
    base_finance: dict[str, Any],
    base_score: dict[str, Any],
    base_revenue_estimate: dict[str, Any],
    config: dict[str, Any] | None = None,
    *,
    vehicle_index: float | None = None,
) -> dict[str, Any]:
    cfg = config or load_engine_config()
    base_cashflow = float(base_finance["cashflow"]["monthly_net_cashflow"])
    base_payback = base_finance["cashflow"]["payback_months"]
    base_total_score = float(base_score["total_score"])

    items: list[dict[str, Any]] = []
    for p in cfg["sensitivity"]["perturbations"]:
        param = str(p["parameter"])
        original = float(getattr(assumptions, param))
        if "factor" in p:
            factor = float(p["factor"])
            new_value = original * factor
            change_pct = round((factor - 1.0) * 100.0, 2)
        else:
            delta = float(p.get("delta", 0.0))
            new_value = original + delta
            change_pct = round(delta * 100.0, 2)
        if param in {"cogs_ratio", "platform_fee_ratio"}:
            new_value = round(new_value, 4)
        else:
            new_value = round(new_value, 2)
        new_assumptions = assumptions.model_copy(update={param: new_value})
        new_finance = compute_financials_v2(new_assumptions, budget)
        new_score = score_site(base_revenue_estimate, new_finance, slots, cfg)
        new_cashflow = float(new_finance["cashflow"]["monthly_net_cashflow"])
        new_payback = new_finance["cashflow"]["payback_months"]
        delta_cashflow = round(new_cashflow - base_cashflow, 2)
        if base_payback is not None and new_payback is not None:
            delta_payback = round(new_payback - base_payback, 2)
        else:
            delta_payback = None
        explanation = (
            f"{p['label']}：月净现金流由 {base_cashflow:.2f} 元变为 {new_cashflow:.2f} 元"
            f"（变动 {delta_cashflow:+.2f} 元）；回本周期由 {_fmt_payback(base_payback)} 变为 {_fmt_payback(new_payback)}；"
            f"综合评分由 {base_total_score:.2f} 分变为 {new_score['total_score']:.2f} 分。"
        )
        items.append(
            {
                "key": p["key"],
                "label": p["label"],
                "parameter": param,
                "original_value": original,
                "new_value": new_value,
                "change_pct": change_pct,
                "new_daily_revenue": new_finance["revenue"]["daily_revenue"],
                "new_monthly_revenue": new_finance["revenue"]["monthly_revenue"],
                "new_monthly_net_cashflow": new_cashflow,
                "new_payback_available": new_finance["cashflow"]["payback_available"],
                "new_payback_months": new_payback,
                "delta_monthly_net_cashflow": delta_cashflow,
                "delta_payback_months": delta_payback,
                "payback_changed_from_unavailable": base_payback is None and new_payback is not None,
                "payback_changed_to_unavailable": base_payback is not None and new_payback is None,
                "new_total_score": new_score["total_score"],
                "delta_total_score": round(float(new_score["total_score"]) - base_total_score, 2),
                "verdict": new_score["verdict"],
                "explanation": explanation,
            }
        )

    # 反事实：直接竞品数量减少 1 家（竞争密度下降）
    cf_cfg = cfg["sensitivity"]["counterfactual"]
    old_direct = int(base_revenue_estimate["factors"]["competition"]["direct_competitors"]["count"])
    new_direct = max(0, old_direct + int(cf_cfg["direct_competitor_delta"]))
    new_revenue = estimate_revenue(
        snapshot,
        slots,
        cfg,
        vehicle_index=vehicle_index,
        avg_ticket=assumptions.avg_ticket,
        operating_days=assumptions.operating_days,
        competition_direct_override=float(new_direct),
    )
    new_daily_orders = float(new_revenue["neutral"]["daily_orders"])
    new_assumptions = assumptions.model_copy(update={"daily_orders": new_daily_orders})
    cf_finance = compute_financials_v2(new_assumptions, budget)
    cf_score = score_site(new_revenue, cf_finance, slots, cfg)
    old_lf = float(base_revenue_estimate["location_factor"])
    new_lf = float(new_revenue["location_factor"])
    old_orders = float(base_revenue_estimate["neutral"]["daily_orders"])
    new_cashflow = float(cf_finance["cashflow"]["monthly_net_cashflow"])
    new_payback = cf_finance["cashflow"]["payback_months"]
    old_pb_txt = _fmt_payback(base_payback)
    new_pb_txt = _fmt_payback(new_payback)
    explanation = (
        f"反事实：若{cf_cfg['label']}，直接竞品数量由 {old_direct} 条变为 {new_direct} 条，"
        f"位置修正系数由 {old_lf:.4f} 变为 {new_lf:.4f}，中性日均单量由 {old_orders:.2f} 单变为 {new_daily_orders:.2f} 单，"
        f"月净现金流由 {base_cashflow:.2f} 元变为 {new_cashflow:.2f} 元，综合评分由 {base_total_score:.2f} 分变为 "
        f"{cf_score['total_score']:.2f} 分，回本周期由 {old_pb_txt} 变为 {new_pb_txt}。"
    )
    counterfactual = {
        "key": cf_cfg["key"],
        "label": cf_cfg["label"],
        "parameter": "direct_competitors",
        "old_direct_competitors": old_direct,
        "new_direct_competitors": new_direct,
        "old_location_factor": old_lf,
        "new_location_factor": new_lf,
        "old_neutral_daily_orders": old_orders,
        "new_neutral_daily_orders": round(new_daily_orders, 2),
        "new_monthly_net_cashflow": new_cashflow,
        "delta_monthly_net_cashflow": round(new_cashflow - base_cashflow, 2),
        "new_payback_months": new_payback,
        "delta_payback_months": (
            round(new_payback - base_payback, 2)
            if base_payback is not None and new_payback is not None
            else None
        ),
        "new_total_score": cf_score["total_score"],
        "delta_total_score": round(float(cf_score["total_score"]) - base_total_score, 2),
        "verdict": cf_score["verdict"],
        "explanation": explanation,
    }

    return {
        "config_version": cfg["meta"]["version"],
        "method": "single_factor_perturbation + counterfactual",
        "base": {
            "monthly_net_cashflow": base_cashflow,
            "payback_months": base_payback,
            "total_score": base_total_score,
        },
        "items": items,
        "counterfactual": counterfactual,
        "note": "敏感性为确定性单因子扰动，不构成概率预测；反事实仅用于解释竞争密度变化的影响方向与量级。",
    }
