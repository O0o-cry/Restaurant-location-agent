"""多方案对比：确定性汇总与通俗洞察。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.models import Project, Scenario
from restaurant_roi.versioning import applied_version, latest_version


class ComparisonError(Exception):
    pass


COMPARE_DISCLAIMER = (
    "对比结果取自各方案最新可用版本（已有已应用版本则使用已应用版本，否则使用最新草稿）；"
    "全部基于示例/模拟数据与确定性模型，仅作参考，不构成投资建议。"
)


def _fmt_money(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.0f} 元"


def _fmt_months(value: float | None) -> str:
    if value is None:
        return "无法回本"
    return f"{value:.1f} 个月"


def _fmt_score(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f} 分"


def _row_from_version(scenario: Scenario, version, result: dict[str, Any]) -> dict[str, Any]:
    summary = result.get("summary", {})
    ev_map = result.get("evidence_map", {})
    return {
        "scenario_id": scenario.id,
        "scenario_name": scenario.name,
        "site_id": scenario.site_id,
        "site_name": scenario.site_name,
        "city": scenario.city,
        "store_type": scenario.store_type,
        "category": scenario.category,
        "brand": scenario.brand,
        "area_sqm": scenario.area_sqm,
        "budget": scenario.budget,
        "version_id": version.id,
        "version_no": version.version_no,
        "version_status": version.status,
        "calculated": True,
        "data_mode": summary.get("data_mode", "mock"),
        "is_sample": True,
        "total_initial": summary.get("total_initial"),
        "budget_gap": summary.get("budget_gap"),
        "budget_remaining": summary.get("budget_remaining"),
        "monthly_fixed_cash": summary.get("monthly_fixed_cash"),
        "neutral_daily_revenue": summary.get("neutral_daily_revenue"),
        "neutral_monthly_revenue": summary.get("neutral_monthly_revenue"),
        "optimistic_daily_revenue": summary.get("optimistic_daily_revenue"),
        "pessimistic_daily_revenue": summary.get("pessimistic_daily_revenue"),
        "breakeven_daily_revenue": summary.get("breakeven_daily_revenue"),
        "monthly_cashflow": summary.get("monthly_cashflow"),
        "monthly_profit": summary.get("monthly_profit"),
        "payback_months": summary.get("payback_months"),
        "pessimistic_payback": summary.get("pessimistic_payback"),
        "score_total": summary.get("score_total"),
        "location_score": summary.get("location_score"),
        "recommendation_key": summary.get("recommendation_key"),
        "recommendation_label": summary.get("recommendation_label"),
        "capacity_capped": summary.get("capacity_capped"),
        "evidence_ids": {
            "total_initial": ev_map.get("onetime.total"),
            "payback_months": ev_map.get("payback.months"),
            "monthly_cashflow": ev_map.get("profit.monthly_cashflow"),
            "score_total": ev_map.get("score.total"),
            "location_score": ev_map.get("loc.score.total"),
        },
    }


def build_comparison(
    session: Session, project: Project, scenario_ids: list[str] | None = None
) -> dict[str, Any]:
    scenarios = list(
        session.scalars(
            select(Scenario).where(Scenario.project_id == project.id).order_by(Scenario.created_at)
        )
    )
    if scenario_ids:
        id_set = set(scenario_ids)
        scenarios = [s for s in scenarios if s.id in id_set]
    if len(scenarios) < 2:
        raise ComparisonError("至少需要两个方案才能对比；请先新增方案并完成测算")

    rows: list[dict[str, Any]] = []
    for scenario in scenarios:
        version = applied_version(session, scenario.id) or latest_version(session, scenario.id)
        if version is None:
            rows.append(
                {
                    "scenario_id": scenario.id,
                    "scenario_name": scenario.name,
                    "site_id": scenario.site_id,
                    "site_name": scenario.site_name,
                    "city": scenario.city,
                    "store_type": scenario.store_type,
                    "category": scenario.category,
                    "brand": scenario.brand,
                    "area_sqm": scenario.area_sqm,
                    "budget": scenario.budget,
                    "calculated": False,
                    "version_id": None,
                    "version_no": None,
                    "version_status": None,
                    "is_sample": True,
                    "note": "该方案尚未测算",
                }
            )
            continue
        rows.append(_row_from_version(scenario, version, version.result_json or {}))

    calculated = [r for r in rows if r.get("calculated")]
    if len(calculated) < 2:
        raise ComparisonError("至少需要两个已完成测算的方案才能生成对比")

    ranked = sorted(calculated, key=lambda r: r.get("score_total") if r.get("score_total") is not None else -1, reverse=True)

    def _best(key: str, *, reverse: bool = False, none_inf: bool = False) -> dict[str, Any] | None:
        candidates = [r for r in calculated if not (none_inf and r.get(key) is None)]
        if not candidates:
            return None
        return (max if reverse else min)(candidates, key=lambda r: r.get(key))

    best_payback = _best("payback_months", none_inf=True)
    best = {
        "score": ranked[0] if ranked else None,
        "payback": best_payback,
        "investment": _best("total_initial"),
        "cashflow": _best("monthly_cashflow", reverse=True),
        "budget_fit": _best("budget_gap"),
    }

    first, second = ranked[0], ranked[1]
    insights: list[str] = []
    insights.append(
        f"综合评分：{first['scenario_name']}（{_fmt_score(first.get('score_total'))}，"
        f"{first.get('recommendation_label', '')}）高于 {second['scenario_name']}"
        f"（{_fmt_score(second.get('score_total'))}，{second.get('recommendation_label', '')}）。"
    )
    total_gap = (first.get("total_initial") or 0) - (second.get("total_initial") or 0)
    if abs(total_gap) < 1:
        insights.append(
            f"一次性投入：两者均为 {_fmt_money(first.get('total_initial'))}，预算匹配度相近。"
        )
    else:
        higher, lower = (first, second) if total_gap > 0 else (second, first)
        insights.append(
            f"一次性投入：{higher['scenario_name']} 为 {_fmt_money(higher.get('total_initial'))}，"
            f"比 {lower['scenario_name']}（{_fmt_money(lower.get('total_initial'))}）高 {abs(total_gap):,.0f} 元。"
        )
    gap_parts = []
    for r in (first, second):
        gap = r.get("budget_gap") or 0
        gap_parts.append(
            f"{r['scenario_name']} {'存在预算缺口 ' + format(gap, ',.0f') + ' 元' if gap > 0 else '未超预算'}"
        )
    insights.append("预算匹配：" + "；".join(gap_parts) + "。")
    insights.append(
        f"回本与现金流：{first['scenario_name']} 中性回本 {_fmt_months(first.get('payback_months'))}、"
        f"月净现金流 {_fmt_money(first.get('monthly_cashflow'))}；{second['scenario_name']} 中性回本 "
        f"{_fmt_months(second.get('payback_months'))}、月净现金流 {_fmt_money(second.get('monthly_cashflow'))}。"
    )
    insights.append(
        f"抗风险与位置：{first['scenario_name']} 悲观回本 {_fmt_months(first.get('pessimistic_payback'))}、"
        f"位置综合分 {_fmt_score(first.get('location_score'))}；{second['scenario_name']} 悲观回本 "
        f"{_fmt_months(second.get('pessimistic_payback'))}、位置综合分 {_fmt_score(second.get('location_score'))}。"
    )
    capped = [r["scenario_name"] for r in calculated if r.get("capacity_capped")]
    if capped:
        insights.append(
            f"注意：{'、'.join(capped)} 的需求已超过面积产能上限，营收按产能封顶，乐观情景上行空间受限。"
        )
    insights.append(
        "建议：优先选择「在预算内、悲观情景仍可承受、且位置数据经实地核验」的方案；"
        "两张表中任一示例数据都需用真实租金合同与实地客流替换后再决策。"
    )

    best_summary = {
        "score": {"scenario_id": ranked[0]["scenario_id"], "scenario_name": ranked[0]["scenario_name"], "value": ranked[0].get("score_total")},
        "payback": (
            {"scenario_id": best["payback"]["scenario_id"], "scenario_name": best["payback"]["scenario_name"], "value": best["payback"].get("payback_months")}
            if best["payback"]
            else None
        ),
        "investment": (
            {"scenario_id": best["investment"]["scenario_id"], "scenario_name": best["investment"]["scenario_name"], "value": best["investment"].get("total_initial")}
            if best["investment"]
            else None
        ),
        "cashflow": (
            {"scenario_id": best["cashflow"]["scenario_id"], "scenario_name": best["cashflow"]["scenario_name"], "value": best["cashflow"].get("monthly_cashflow")}
            if best["cashflow"]
            else None
        ),
        "budget_fit": (
            {"scenario_id": best["budget_fit"]["scenario_id"], "scenario_name": best["budget_fit"]["scenario_name"], "value": best["budget_fit"].get("budget_gap")}
            if best["budget_fit"]
            else None
        ),
    }

    return {
        "project_id": project.id,
        "rows": rows,
        "ranked": [
            {"scenario_id": r["scenario_id"], "scenario_name": r["scenario_name"], "rank": i + 1, "score_total": r.get("score_total")}
            for i, r in enumerate(ranked)
        ],
        "best": best_summary,
        "insights": insights,
        "disclaimer": COMPARE_DISCLAIMER,
    }
