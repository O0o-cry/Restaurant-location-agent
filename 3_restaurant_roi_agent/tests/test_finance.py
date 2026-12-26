from __future__ import annotations

import pytest

from restaurant_roi.finance import (
    FinanceInputs,
    compute_plan,
    recommend_for_score,
    score_budget,
    score_payback,
    score_profit,
)


def make_inputs(**overrides) -> FinanceInputs:
    data = {
        "area_sqm": 50,
        "budget": 300000,
        "operating_days_per_month": 30,
        "avg_ticket": 20,
        "demand_daily_customers": 500,
        "capacity_daily_customers": 400,
        "fixed_costs": {"rent": 10000, "labor": 6000, "other": 1000},
        "depreciation": 1000,
        "variable_rates": {"cogs": 0.40, "platform": 0.05, "brand": 0.05},
        "onetime_items": {
            "franchise_fee": 50000,
            "decoration": 50000,
            "equipment": 50000,
            "first_stock": 10000,
            "deposit_fee": 10000,
        },
        "working_capital_reserve_months": 3,
        "rent_deposit_months": 0,
        "risk_preference": "balanced",
        "location_score": 60.0,
        "is_sample": True,
        "flags": {},
    }
    data.update(overrides)
    return FinanceInputs(**data)


def test_totals_and_monthly_costs():
    fin = compute_plan(make_inputs())
    assert fin.fixed_cash == pytest.approx(17000)
    assert fin.monthly_fixed_total == pytest.approx(18000)
    assert fin.variable_ratio == pytest.approx(0.50)
    assert fin.contribution_margin_ratio == pytest.approx(0.50)
    assert fin.working_capital == pytest.approx(51000)
    assert fin.total_initial == pytest.approx(221000)
    assert fin.recoverable_initial == pytest.approx(61000)
    assert fin.sunk_investment == pytest.approx(160000)
    assert fin.budget["remaining"] == pytest.approx(79000)
    assert fin.budget["gap"] == pytest.approx(0)
    assert fin.budget["utilization"] == pytest.approx(221000 / 300000)
    assert fin.budget["reserve_months"] == 3
    assert len(fin.onetime_items) == 6
    assert next(i for i in fin.onetime_items if i.key == "working_capital").is_recoverable is True
    assert next(i for i in fin.onetime_items if i.key == "franchise_fee").is_recoverable is False


def test_neutral_capacity_capped_and_breakeven():
    fin = compute_plan(make_inputs())
    neutral = fin.neutral
    assert neutral.capacity_capped is True
    assert neutral.daily_customers == pytest.approx(400)
    assert neutral.daily_revenue == pytest.approx(8000)
    assert neutral.monthly_revenue == pytest.approx(240000)
    assert neutral.monthly_cashflow == pytest.approx(103000)
    assert neutral.monthly_profit == pytest.approx(102000)
    assert neutral.profit_margin == pytest.approx(0.425)
    assert neutral.payback_months == pytest.approx(221000 / 103000)
    assert fin.breakeven["monthly_accounting"] == pytest.approx(36000)
    assert fin.breakeven["daily_accounting"] == pytest.approx(1200)
    assert fin.breakeven["daily_customers_accounting"] == pytest.approx(60)
    assert fin.breakeven["monthly_cash"] == pytest.approx(34000)
    assert fin.breakeven["daily_cash"] == pytest.approx(34000 / 30)
    assert fin.profitability["annual_roi"] == pytest.approx(102000 * 12 / 221000)
    assert fin.profitability["sales_per_sqm_month"] == pytest.approx(240000 / 50)
    assert fin.profitability["payback_month_ceil"] == 3
    assert fin.profitability["cumulative_12m"] == pytest.approx(103000 * 12)
    assert fin.profitability["cumulative_24m"] == pytest.approx(103000 * 24)


def test_neutral_not_capacity_capped():
    fin = compute_plan(make_inputs(demand_daily_customers=300))
    neutral = fin.neutral
    assert neutral.capacity_capped is False
    assert neutral.daily_customers == pytest.approx(300)
    assert neutral.monthly_revenue == pytest.approx(180000)
    assert neutral.monthly_cashflow == pytest.approx(90000 - 17000)
    assert neutral.monthly_profit == pytest.approx(72000)
    assert neutral.payback_months == pytest.approx(221000 / 73000)


def test_optimistic_and_pessimistic_scenarios():
    fin = compute_plan(make_inputs())
    # 悲观：营收 ×0.80（需求 400，仍受产能 400 限制），变动成本率 +3pp，固定现金成本 ×1.05
    assert fin.pessimistic.daily_customers == pytest.approx(400)
    assert fin.pessimistic.daily_revenue == pytest.approx(8000)
    assert fin.pessimistic.monthly_revenue == pytest.approx(240000)
    assert fin.pessimistic.contribution_margin_ratio == pytest.approx(0.47)
    assert fin.pessimistic.monthly_cashflow == pytest.approx(240000 * 0.47 - 17000 * 1.05)
    assert fin.pessimistic.monthly_profit == pytest.approx(240000 * 0.47 - 17000 * 1.05 - 1000)
    assert fin.pessimistic.payback_months == pytest.approx(221000 / (240000 * 0.47 - 17000 * 1.05))
    # 乐观：营收 ×1.18（需求 590 被封顶在 400），变动成本率 -1pp，固定现金成本 ×0.98
    assert fin.optimistic.contribution_margin_ratio == pytest.approx(0.51)
    assert fin.optimistic.monthly_cashflow == pytest.approx(240000 * 0.51 - 17000 * 0.98)
    assert fin.optimistic.monthly_profit == pytest.approx(240000 * 0.51 - 17000 * 0.98 - 1000)
    assert fin.optimistic.payback_months == pytest.approx(221000 / (240000 * 0.51 - 17000 * 0.98))
    assert [s.key for s in fin.scenarios] == ["optimistic", "neutral", "pessimistic"]


def test_unprofitable_business_has_no_payback():
    fin = compute_plan(
        make_inputs(
            fixed_costs={"rent": 50000, "labor": 0, "other": 0},
            demand_daily_customers=10,
            capacity_daily_customers=400,
        )
    )
    assert fin.neutral.monthly_cashflow == pytest.approx(6000 * 0.5 - 50000)
    assert fin.neutral.payback_months is None
    assert fin.scores["total"] < 55
    assert fin.scores["key"] == "not_recommended"
    codes = {r.code for r in fin.risks}
    assert "non_positive_cashflow" in codes
    assert "pessimistic_loss" in codes


def test_budget_gap_and_thin_buffer_scores():
    gap_fin = compute_plan(make_inputs(budget=210000))
    assert gap_fin.budget["gap"] == pytest.approx(11000)
    assert gap_fin.budget["utilization"] == pytest.approx(221000 / 210000)
    budget_score = next(c["score"] for c in gap_fin.scores["components"] if c["key"] == "budget")
    assert budget_score == pytest.approx(60.0)
    assert "budget_gap" in {r.code for r in gap_fin.risks}

    buffer_fin = compute_plan(make_inputs(budget=230000))
    buffer_score = next(c["score"] for c in buffer_fin.scores["components"] if c["key"] == "budget")
    assert buffer_score == pytest.approx(100 - ((221000 / 230000 - 0.90) / 0.10) * 15, abs=0.05)
    assert "thin_budget_buffer" in {r.code for r in buffer_fin.risks}


def test_score_helpers():
    assert score_payback(None) == 0
    assert score_payback(10) == 100
    assert score_payback(18) == pytest.approx(85.0)
    assert score_payback(30) == pytest.approx(55.0)
    assert score_payback(42) == pytest.approx(27.5)
    assert score_payback(70) == 0
    assert score_profit(None) == 0
    assert score_profit(-0.05) == 0
    assert score_profit(0.05) == pytest.approx(30.0)
    assert score_profit(0.15) == pytest.approx(80.0)
    assert score_profit(0.25) == 100
    assert score_budget(90000, 100000) == 100
    assert score_budget(95000, 100000) == pytest.approx(92.5)
    assert score_budget(105000, 100000) == 60
    assert score_budget(120000, 100000) == 30
    assert score_budget(130000, 100000) == 0


def test_recommend_thresholds_by_risk_preference():
    assert recommend_for_score(76, "balanced")["key"] == "worth_further_review"
    assert recommend_for_score(60, "balanced")["key"] == "cautious"
    assert recommend_for_score(50, "balanced")["key"] == "not_recommended"
    assert recommend_for_score(78, "conservative")["key"] == "cautious"
    assert recommend_for_score(82, "conservative")["key"] == "worth_further_review"
    assert recommend_for_score(72, "aggressive")["key"] == "worth_further_review"
    assert recommend_for_score(52, "aggressive")["key"] == "cautious"
    assert recommend_for_score(76, "conservative")["threshold_high"] == 80
    assert recommend_for_score(76, "balanced")["threshold_high"] == 75
    assert "不构成投资建议" in recommend_for_score(76)["disclaimer"]


def test_tornado_sensitivity_drivers():
    fin = compute_plan(make_inputs())
    tornado = fin.sensitivity["tornado"]
    assert len(tornado) == 7
    assert [t["impact_months"] for t in tornado] == sorted(
        [t["impact_months"] for t in tornado], reverse=True
    )
    by_key = {t["key"]: t for t in tornado}
    # 中性基准需求 500 已被产能 400 封顶：客流指数 ±15% 与日均客流 ±10% 均不改变实际营收（回本不变）
    assert 500 * 0.85**0.8 > 400
    for capped in ("traffic_index", "daily_customers"):
        assert by_key[capped]["low_payback"] == pytest.approx(221000 / 103000)
        assert by_key[capped]["high_payback"] == pytest.approx(221000 / 103000)
        assert by_key[capped]["impact_months"] == pytest.approx(0.0)
    # 房租 ±10%：低 9000 → 固定现金 16000、初始投入 218000；高 11000 → 固定现金 18000、初始投入 224000
    assert by_key["rent"]["low_payback"] == pytest.approx(218000 / (240000 * 0.5 - 16000))
    assert by_key["rent"]["high_payback"] == pytest.approx(224000 / (240000 * 0.5 - 18000))
    # 原料成本率 ±10%（0.36 / 0.44）
    assert by_key["cogs_ratio"]["low_payback"] == pytest.approx(221000 / (240000 * 0.54 - 17000))
    assert by_key["cogs_ratio"]["high_payback"] == pytest.approx(221000 / (240000 * 0.46 - 17000))
    # 装修与设备 ±15%（各 5 万）
    assert by_key["upfront"]["low_payback"] == pytest.approx(206000 / 103000)
    assert by_key["upfront"]["high_payback"] == pytest.approx(236000 / 103000)
    # 客单价 ±10%（18 / 22）
    assert by_key["avg_ticket"]["low_payback"] == pytest.approx(221000 / (400 * 18 * 30 * 0.5 - 17000))
    assert by_key["avg_ticket"]["high_payback"] == pytest.approx(221000 / (400 * 22 * 30 * 0.5 - 17000))
    assert by_key["avg_ticket"]["high_payback"] < by_key["avg_ticket"]["low_payback"]
    for positive in ("rent", "cogs_ratio", "labor", "upfront"):
        assert by_key[positive]["high_payback"] > by_key[positive]["low_payback"]
    for item in tornado:
        assert item["impact_months"] == pytest.approx(
            abs(
                min(item["high_payback"] if item["high_payback"] is not None else 120, 120)
                - min(item["low_payback"] if item["low_payback"] is not None else 120, 120)
            )
        )


def test_flags_generate_risk_flags():
    fin = compute_plan(
        make_inputs(
            flags={
                "first_timer": True,
                "full_time": True,
                "investor": True,
                "capacity_capped": True,
            },
            location_score=80.0,
        )
    )
    codes = {r.code for r in fin.risks}
    assert {
        "sample_data",
        "first_timer_checklist",
        "owner_opportunity_cost",
        "investor_agency_risk",
        "capacity_capped",
    }.issubset(codes)
    assert any(r.metric_key == "revenue.neutral_daily" for r in fin.risks if r.code == "capacity_capped")


def test_invalid_variable_ratio_raises():
    with pytest.raises(ValueError):
        compute_plan(make_inputs(variable_rates={"cogs": 0.60, "platform": 0.20, "brand": 0.20}))
    with pytest.raises(ValueError):
        FinanceInputs(area_sqm=30, budget=300000, avg_ticket=20, demand_daily_customers=1,
                      capacity_daily_customers=1, fixed_costs={"rent": -1}, depreciation=0,
                      variable_rates={}, onetime_items={}, working_capital_reserve_months=3)


def test_deterministic_same_inputs_same_output():
    a = compute_plan(make_inputs()).model_dump()
    b = compute_plan(make_inputs()).model_dump()
    assert a == b
