"""阶段二选址评分（可加性加权评分，权重/阈值来自配置）。"""

from __future__ import annotations

from typing import Any

from restaurant_roi.stage2_config import load_engine_config


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _linear_score(value: float, zero_at: float, full_at: float) -> float:
    if full_at == zero_at:
        return 0.0
    raw = (value - zero_at) / (full_at - zero_at) * 100.0
    return _clamp(raw, 0.0, 100.0)


def score_site(
    revenue_estimate: dict[str, Any],
    finance_result: dict[str, Any],
    slots: dict[str, Any],
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = config or load_engine_config()
    sc = cfg["scoring"]
    weights: dict[str, float] = {k: float(v) for k, v in sc["weights"].items()}
    if abs(sum(weights.values()) - 1.0) > 1e-6:
        raise ValueError(f"评分权重之和必须为 1，当前为 {sum(weights.values())}")

    factors = revenue_estimate["factors"]
    ranges = sc["ranges"]
    fin_cfg = sc["financial"]
    finance = finance_result["cashflow"]
    budget = finance_result["budget"]

    if not finance["payback_available"] or finance["payback_months"] is None:
        financial_raw = float(fin_cfg["negative_cashflow_score"])
    else:
        financial_raw = _linear_score(
            float(finance["payback_months"]),
            float(fin_cfg["payback_zero_at_months"]),
            float(fin_cfg["payback_full_at_months"]),
        )
    budget_penalty = float(fin_cfg["budget_gap_penalty"]) if float(budget["gap"]) > 0 else 0.0
    financial_score = _clamp(financial_raw - budget_penalty, 0.0, 100.0)

    raw_values = {
        "traffic": float(factors["traffic"]["ratio"]),
        "competition": float(factors["competition"]["value"]),
        "consumption": float(factors["consumption"]["value"]),
        "reachability": float(factors["reachability"]["value"]),
        "audience": float(factors["audience"]["value"]),
    }
    labels = {
        "traffic": "客流规模",
        "competition": "竞争与配套",
        "consumption": "消费水平",
        "reachability": "可达圈",
        "audience": "客群匹配",
        "financial": "财务回报（回本与预算）",
    }
    components: list[dict[str, Any]] = []
    total = 0.0
    for key in ("traffic", "competition", "consumption", "reachability", "audience"):
        rng = ranges[key]
        score = _linear_score(raw_values[key], float(rng["zero_at"]), float(rng["full_at"]))
        weighted = score * weights[key]
        total += weighted
        components.append(
            {
                "key": key,
                "label": labels[key],
                "raw_value": round(raw_values[key], 4),
                "score": round(score, 2),
                "weight": weights[key],
                "weighted_score": round(weighted, 2),
            }
        )
    weighted_fin = financial_score * weights["financial"]
    total += weighted_fin
    components.append(
        {
            "key": "financial",
            "label": labels["financial"],
            "raw_value": finance["payback_months"],
            "raw_text": (
                f"回本周期 {finance['payback_months']} 个月"
                if finance["payback_months"] is not None
                else "当前假设下无法回本"
            ),
            "score": round(financial_score, 2),
            "weight": weights["financial"],
            "weighted_score": round(weighted_fin, 2),
            "budget_penalty": round(budget_penalty, 2),
        }
    )
    total = round(total, 2)

    defaults = cfg["workflow"]["optional_profile_defaults"]
    profile_adj = cfg["profile_adjustments"]
    experience = slots.get("experience") or defaults["experience"]
    involvement = slots.get("involvement") or defaults["involvement"]
    risk = slots.get("risk_preference") or defaults["risk_preference"]
    exp_adj = profile_adj["experience"][experience]
    inv_adj = profile_adj["involvement"][involvement]
    risk_adj = profile_adj["risk_preference"][risk]

    thresholds = sc["verdict_thresholds"][risk]
    exp_add = float(exp_adj.get("score_threshold_add", 0.0))
    recommended_threshold = float(thresholds["recommended"]) + exp_add
    cautious_threshold = float(thresholds["cautious"]) + exp_add
    payback_max = float(thresholds["payback_months_max"])

    payback = finance["payback_months"]
    gap = float(budget["gap"])
    rationale: list[str] = []
    if payback is None:
        verdict = "not_recommended"
        rationale.append("月净现金流不大于零，当前假设下无法回本，直接判定为不建议。")
    elif total >= recommended_threshold and payback <= payback_max and gap <= 0:
        verdict = "recommended"
        rationale.append("综合得分达到风险偏好推荐阈值，回本周期在阈值内且预算无缺口。")
    elif total >= cautious_threshold:
        verdict = "cautious"
        if gap > 0:
            rationale.append("一次性投入超出预算，存在资金缺口，不能评为推荐。")
        if payback > payback_max:
            rationale.append("回本周期超过当前风险偏好允许上限，需谨慎评估。")
        if total < recommended_threshold:
            rationale.append("综合得分未达到推荐阈值，但达到谨慎评估阈值。")
    else:
        verdict = "not_recommended"
        rationale.append("综合得分低于谨慎评估阈值。")
    if gap > 0:
        rationale.append("预算缺口触发财务评分扣分，并限制最高结论为谨慎评估。")

    focus: list[str] = []
    for adj in (exp_adj, inv_adj, risk_adj):
        for item in adj.get("report_focus", []):
            if item not in focus:
                focus.append(item)

    return {
        "method": "additive_weighted_score",
        "config_version": cfg["meta"]["version"],
        "weights": weights,
        "components": components,
        "total_score": total,
        "profile": {"experience": experience, "involvement": involvement, "risk_preference": risk},
        "thresholds": {
            "recommended": round(recommended_threshold, 2),
            "cautious": round(cautious_threshold, 2),
            "payback_months_max": payback_max,
            "base_recommended": float(thresholds["recommended"]),
            "base_cautious": float(thresholds["cautious"]),
            "experience_threshold_add": exp_add,
        },
        "verdict": verdict,
        "verdict_label": sc["verdict_labels"][verdict],
        "rationale": rationale,
        "report_focus": focus,
        "payback_months": payback,
        "budget_gap": gap,
    }
