"""确定性财务测算引擎（纯函数，无 I/O、无 LLM、无随机数）。

所有对外展示或写入报告的数值都由此模块计算；输入相同则输出逐位一致，可手工复算。
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ONETIME_LABELS: dict[str, str] = {
    "franchise_fee": "加盟费",
    "deposit_fee": "品牌保证金",
    "decoration": "装修装饰",
    "equipment": "设备设施",
    "first_stock": "首批原料/备货",
    "license_training": "证照/培训/设计",
    "opening_marketing": "开业营销",
    "rent_deposit": "房租押金",
    "working_capital": "流动资金储备",
}
FIXED_LABELS: dict[str, str] = {
    "rent": "房租",
    "property_fee": "物业费",
    "labor": "人力成本",
    "utilities": "水电燃气",
    "marketing": "固定营销推广",
    "insurance_misc": "保险及杂费",
    "brand_fixed": "品牌固定管理费",
    "supervisor_fee": "督导/巡店费用",
}
VARIABLE_LABELS: dict[str, str] = {
    "cogs": "原料成本",
    "platform_fee": "外卖/平台佣金",
    "brand_royalty": "品牌抽成",
    "payment_fee": "支付手续费",
    "misc_variable": "杂项变动费用",
    "trustee_fee": "托管运营费",
}
RECOVERABLE_KEYS = {"deposit_fee", "rent_deposit", "working_capital"}

RISK_THRESHOLDS: dict[str, tuple[float, float]] = {
    "conservative": (80.0, 60.0),
    "balanced": (75.0, 55.0),
    "aggressive": (70.0, 50.0),
}

DISCLAIMER = (
    "以上为基于示例/模型数据的初步参考判断，不构成投资建议；"
    "实际客流、真实租金、加盟合同条款与运营能力需自行实地核验。"
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(value, digits)


class ScenarioConfig(BaseModel):
    key: str
    label: str
    revenue_multiplier: float
    variable_cost_delta_pp: float
    fixed_cost_multiplier: float


class DriverConfig(BaseModel):
    key: str
    label: str
    kind: Literal[
        "ticket_mult",
        "demand_mult",
        "traffic_mult",
        "rent_mult",
        "cogs_mult",
        "labor_mult",
        "upfront_mult",
    ]
    low: float
    high: float
    range_label: str = "±10%"


def default_scenario_configs() -> list[ScenarioConfig]:
    return [
        ScenarioConfig(
            key="optimistic",
            label="乐观",
            revenue_multiplier=1.18,
            variable_cost_delta_pp=-0.01,
            fixed_cost_multiplier=0.98,
        ),
        ScenarioConfig(
            key="neutral",
            label="中性",
            revenue_multiplier=1.0,
            variable_cost_delta_pp=0.0,
            fixed_cost_multiplier=1.0,
        ),
        ScenarioConfig(
            key="pessimistic",
            label="悲观",
            revenue_multiplier=0.80,
            variable_cost_delta_pp=0.03,
            fixed_cost_multiplier=1.05,
        ),
    ]


def default_tornado_drivers() -> list[DriverConfig]:
    return [
        DriverConfig(key="avg_ticket", label="客单价", kind="ticket_mult", low=0.9, high=1.1, range_label="±10%"),
        DriverConfig(
            key="daily_customers", label="日均客流（转化）", kind="demand_mult", low=0.9, high=1.1, range_label="±10%"
        ),
        DriverConfig(
            key="traffic_index", label="点位客流指数", kind="traffic_mult", low=0.85, high=1.15, range_label="±15%"
        ),
        DriverConfig(key="rent", label="月房租", kind="rent_mult", low=0.9, high=1.1, range_label="±10%"),
        DriverConfig(key="cogs_ratio", label="原料成本率", kind="cogs_mult", low=0.9, high=1.1, range_label="±10%"),
        DriverConfig(key="labor", label="人力成本", kind="labor_mult", low=0.9, high=1.1, range_label="±10%"),
        DriverConfig(
            key="upfront", label="装修与设备投入", kind="upfront_mult", low=0.85, high=1.15, range_label="±15%"
        ),
    ]


class FinanceInputs(BaseModel):
    area_sqm: float = Field(gt=0)
    budget: float = Field(gt=0)
    operating_days_per_month: float = Field(default=30.0, gt=0, le=31)
    avg_ticket: float = Field(gt=0)
    demand_daily_customers: float = Field(ge=0)
    capacity_daily_customers: float = Field(ge=0)
    fixed_costs: dict[str, float]
    depreciation: float = Field(ge=0)
    variable_rates: dict[str, float]
    onetime_items: dict[str, float]
    working_capital_reserve_months: float = Field(ge=0, le=24)
    rent_deposit_months: float = Field(default=0.0, ge=0)
    risk_preference: Literal["conservative", "balanced", "aggressive"] = "balanced"
    location_score: float = Field(default=60.0, ge=0, le=100)
    traffic_elasticity: float = Field(default=0.8, gt=0, le=1.5)
    is_sample: bool = True
    flags: dict[str, bool] = Field(default_factory=dict)
    scenario_configs: list[ScenarioConfig] = Field(default_factory=default_scenario_configs)
    tornado_drivers: list[DriverConfig] = Field(default_factory=default_tornado_drivers)

    @field_validator("fixed_costs", "variable_rates", "onetime_items")
    @classmethod
    def _non_negative(cls, value: dict[str, float]) -> dict[str, float]:
        for key, amount in value.items():
            if amount < 0:
                raise ValueError(f"{key} 不能为负数")
        return value


class EvalCore(BaseModel):
    avg_ticket: float
    demand_customers: float
    capacity_customers: float
    variable_ratio: float
    fixed_cash: float
    depreciation: float
    total_initial: float
    operating_days: float


class EvalResult(BaseModel):
    daily_customers: float
    daily_revenue: float
    monthly_revenue: float
    contribution_margin_ratio: float
    monthly_cashflow: float
    monthly_profit: float
    profit_margin: float | None
    payback_months: float | None
    capacity_capped: bool


class ScenarioOutcome(BaseModel):
    key: str
    label: str
    revenue_multiplier: float
    variable_cost_delta_pp: float
    fixed_cost_multiplier: float
    daily_customers: float
    daily_revenue: float
    monthly_revenue: float
    variable_ratio: float
    contribution_margin_ratio: float
    monthly_cashflow: float
    monthly_profit: float
    profit_margin: float | None
    payback_months: float | None
    capacity_capped: bool


class OnetimeItem(BaseModel):
    key: str
    label: str
    amount: float
    is_recoverable: bool


class FixedItem(BaseModel):
    key: str
    label: str
    amount: float


class VariableItem(BaseModel):
    key: str
    label: str
    ratio: float


class TornadoItem(BaseModel):
    key: str
    label: str
    kind: str
    range_label: str
    low_param: float
    high_param: float
    low_payback: float | None
    high_payback: float | None
    impact_months: float
    direction: str


class ScoreComponent(BaseModel):
    key: str
    label: str
    score: float
    weight: float
    weighted: float


class RiskFlag(BaseModel):
    code: str
    severity: Literal["info", "medium", "high", "critical"]
    title: str
    message: str
    metric_key: str | None = None


class FinanceResult(BaseModel):
    area_sqm: float
    working_capital: float
    onetime_items: list[OnetimeItem]
    total_initial: float
    recoverable_initial: float
    sunk_investment: float
    fixed_items: list[FixedItem]
    fixed_cash: float
    depreciation: float
    monthly_fixed_total: float
    variable_items: list[VariableItem]
    variable_ratio: float
    contribution_margin_ratio: float
    scenarios: list[ScenarioOutcome]
    neutral: ScenarioOutcome
    optimistic: ScenarioOutcome
    pessimistic: ScenarioOutcome
    breakeven: dict[str, float]
    profitability: dict[str, float | int | None]
    budget: dict[str, float]
    cashflow_projection: list[dict[str, Any]]
    sensitivity: dict[str, Any]
    scores: dict[str, Any]
    risks: list[RiskFlag]


def evaluate_variant(
    core: EvalCore,
    *,
    ticket_mult: float = 1.0,
    demand_mult: float = 1.0,
    capacity_mult: float = 1.0,
    revenue_mult: float = 1.0,
    variable_ratio: float | None = None,
    fixed_cash: float | None = None,
    total_initial: float | None = None,
) -> EvalResult:
    demand = core.demand_customers * revenue_mult * demand_mult
    capacity = core.capacity_customers * capacity_mult
    capacity_capped = demand > capacity + 1e-9
    daily_customers = min(demand, capacity)
    ticket = core.avg_ticket * ticket_mult
    daily_revenue = daily_customers * ticket
    monthly_revenue = daily_revenue * core.operating_days
    var_ratio = core.variable_ratio if variable_ratio is None else variable_ratio
    cm_ratio = 1.0 - var_ratio
    fixed = core.fixed_cash if fixed_cash is None else fixed_cash
    initial = core.total_initial if total_initial is None else total_initial
    cashflow = monthly_revenue * cm_ratio - fixed
    profit = cashflow - core.depreciation
    margin = profit / monthly_revenue if monthly_revenue > 0 else None
    payback = initial / cashflow if cashflow > 0 else None
    return EvalResult(
        daily_customers=daily_customers,
        daily_revenue=daily_revenue,
        monthly_revenue=monthly_revenue,
        contribution_margin_ratio=cm_ratio,
        monthly_cashflow=cashflow,
        monthly_profit=profit,
        profit_margin=margin,
        payback_months=payback,
        capacity_capped=capacity_capped,
    )


def score_payback(payback: float | None) -> float:
    if payback is None:
        return 0.0
    if payback <= 12:
        return 100.0
    if payback <= 24:
        return 100.0 - (payback - 12) / 12 * 30
    if payback <= 36:
        return 70.0 - (payback - 24) / 12 * 30
    if payback <= 48:
        return 40.0 - (payback - 36) / 12 * 25
    if payback <= 60:
        return max(0.0, 15.0 - (payback - 48) / 12 * 15)
    return 0.0


def score_profit(margin: float | None) -> float:
    if margin is None or margin <= 0:
        return 0.0
    if margin < 0.10:
        return margin / 0.10 * 60
    if margin < 0.20:
        return 60.0 + (margin - 0.10) / 0.10 * 40
    return 100.0


def score_budget(total_initial: float, budget: float) -> float:
    if budget <= 0:
        return 0.0
    util = total_initial / budget
    if util <= 0.90:
        return 100.0
    if util <= 1.0:
        return 100.0 - (util - 0.90) / 0.10 * 15.0
    if util <= 1.10:
        return 60.0
    if util <= 1.25:
        return 30.0
    return 0.0


def score_resilience(pessimistic: ScenarioOutcome) -> float:
    if pessimistic.monthly_cashflow <= 0:
        return 5.0
    payback = pessimistic.payback_months
    if payback is None:
        return 10.0
    if payback <= 24:
        return 100.0
    if payback <= 36:
        return 75.0
    if payback <= 48:
        return 50.0
    return 25.0


def recommend_for_score(score: float, risk_preference: str = "balanced") -> dict[str, Any]:
    high, low = RISK_THRESHOLDS.get(risk_preference, RISK_THRESHOLDS["balanced"])
    if score >= high:
        key, label = "worth_further_review", "值得进一步实地考察"
    elif score >= low:
        key, label = "cautious", "可谨慎评估，建议优化关键参数后复算"
    else:
        key, label = "not_recommended", "暂不建议（除非关键假设显著改善）"
    return {
        "key": key,
        "label": label,
        "threshold_high": high,
        "threshold_low": low,
        "risk_preference": risk_preference,
        "disclaimer": DISCLAIMER,
    }


def _apply_driver(
    driver: DriverConfig,
    param: float,
    *,
    core: EvalCore,
    inp: FinanceInputs,
    variable_ratio: float,
) -> EvalResult:
    kind = driver.kind
    if kind == "ticket_mult":
        return evaluate_variant(core, ticket_mult=param)
    if kind == "demand_mult":
        return evaluate_variant(core, demand_mult=param)
    if kind == "traffic_mult":
        return evaluate_variant(core, demand_mult=param**inp.traffic_elasticity)
    if kind == "rent_mult":
        rent = inp.fixed_costs.get("rent", 0.0)
        delta_fixed = rent * (param - 1.0)
        new_fixed = core.fixed_cash + delta_fixed
        new_initial = core.total_initial + delta_fixed * inp.working_capital_reserve_months
        new_initial += rent * (param - 1.0) * inp.rent_deposit_months
        return evaluate_variant(core, fixed_cash=new_fixed, total_initial=new_initial)
    if kind == "cogs_mult":
        cogs = inp.variable_rates.get("cogs", 0.0)
        new_var = variable_ratio - cogs + cogs * param
        return evaluate_variant(core, variable_ratio=_clamp(new_var, 0.0, 0.95))
    if kind == "labor_mult":
        labor = inp.fixed_costs.get("labor", 0.0)
        delta_fixed = labor * (param - 1.0)
        new_fixed = core.fixed_cash + delta_fixed
        new_initial = core.total_initial + delta_fixed * inp.working_capital_reserve_months
        return evaluate_variant(core, fixed_cash=new_fixed, total_initial=new_initial)
    if kind == "upfront_mult":
        upfront = inp.onetime_items.get("decoration", 0.0) + inp.onetime_items.get("equipment", 0.0)
        new_initial = core.total_initial + upfront * (param - 1.0)
        return evaluate_variant(core, total_initial=new_initial)
    raise ValueError(f"未知敏感性因素类型：{kind}")


def _payback_sort_value(payback: float | None, cap: float = 120.0) -> float:
    if payback is None:
        return cap
    return min(payback, cap)


def compute_plan(inp: FinanceInputs) -> FinanceResult:
    variable_ratio = sum(inp.variable_rates.values())
    if variable_ratio >= 0.98:
        raise ValueError(f"变动成本率合计 {variable_ratio:.2%} 过高（需小于 98%），请检查输入参数")
    if inp.operating_days_per_month <= 0:
        raise ValueError("月营业天数必须大于 0")

    fixed_cash = sum(inp.fixed_costs.values())
    monthly_fixed_total = fixed_cash + inp.depreciation
    cm_ratio = 1.0 - variable_ratio
    working_capital = fixed_cash * inp.working_capital_reserve_months

    onetime_all: dict[str, float] = dict(inp.onetime_items)
    onetime_all["working_capital"] = working_capital
    total_initial = sum(onetime_all.values())
    recoverable = sum(v for k, v in onetime_all.items() if k in RECOVERABLE_KEYS)
    sunk = total_initial - recoverable

    core = EvalCore(
        avg_ticket=inp.avg_ticket,
        demand_customers=inp.demand_daily_customers,
        capacity_customers=inp.capacity_daily_customers,
        variable_ratio=variable_ratio,
        fixed_cash=fixed_cash,
        depreciation=inp.depreciation,
        total_initial=total_initial,
        operating_days=inp.operating_days_per_month,
    )

    scenarios: list[ScenarioOutcome] = []
    for cfg in inp.scenario_configs:
        var_s = _clamp(variable_ratio + cfg.variable_cost_delta_pp, 0.0, 0.95)
        fixed_s = fixed_cash * cfg.fixed_cost_multiplier
        res = evaluate_variant(
            core, revenue_mult=cfg.revenue_multiplier, variable_ratio=var_s, fixed_cash=fixed_s
        )
        scenarios.append(
            ScenarioOutcome(
                key=cfg.key,
                label=cfg.label,
                revenue_multiplier=cfg.revenue_multiplier,
                variable_cost_delta_pp=cfg.variable_cost_delta_pp,
                fixed_cost_multiplier=cfg.fixed_cost_multiplier,
                daily_customers=res.daily_customers,
                daily_revenue=res.daily_revenue,
                monthly_revenue=res.monthly_revenue,
                variable_ratio=var_s,
                contribution_margin_ratio=res.contribution_margin_ratio,
                monthly_cashflow=res.monthly_cashflow,
                monthly_profit=res.monthly_profit,
                profit_margin=res.profit_margin,
                payback_months=res.payback_months,
                capacity_capped=res.capacity_capped,
            )
        )
    by_key = {s.key: s for s in scenarios}
    neutral = by_key["neutral"]
    optimistic = by_key["optimistic"]
    pessimistic = by_key["pessimistic"]

    breakeven = {
        "monthly_accounting": monthly_fixed_total / cm_ratio,
        "daily_accounting": monthly_fixed_total / cm_ratio / inp.operating_days_per_month,
        "daily_customers_accounting": monthly_fixed_total / cm_ratio / inp.operating_days_per_month
        / inp.avg_ticket,
        "monthly_cash": fixed_cash / cm_ratio,
        "daily_cash": fixed_cash / cm_ratio / inp.operating_days_per_month,
    }

    payback = neutral.payback_months
    annual_roi = neutral.monthly_profit * 12 / total_initial if total_initial > 0 else None
    profitability = {
        "monthly_profit_accounting": neutral.monthly_profit,
        "monthly_cashflow": neutral.monthly_cashflow,
        "profit_margin": neutral.profit_margin,
        "annual_roi": annual_roi,
        "payback_months": payback,
        "payback_years": payback / 12 if payback is not None else None,
        "payback_month_ceil": math.ceil(payback) if payback is not None else None,
        "sales_per_sqm_month": neutral.monthly_revenue / inp.area_sqm,
        "cumulative_12m": neutral.monthly_cashflow * 12,
        "cumulative_24m": neutral.monthly_cashflow * 24,
    }

    budget = {
        "budget": inp.budget,
        "total_initial": total_initial,
        "remaining": inp.budget - total_initial,
        "gap": max(0.0, total_initial - inp.budget),
        "utilization": total_initial / inp.budget if inp.budget > 0 else 0.0,
        "reserve_months": inp.working_capital_reserve_months,
    }

    cashflow_projection: list[dict[str, Any]] = []
    cumulative = 0.0
    for month in range(1, 25):
        cumulative += neutral.monthly_cashflow
        cashflow_projection.append(
            {
                "month": month,
                "monthly_cashflow": neutral.monthly_cashflow,
                "cumulative_cashflow": cumulative,
                "recovered": cumulative >= total_initial,
            }
        )

    tornado: list[TornadoItem] = []
    for driver in inp.tornado_drivers:
        low_res = _apply_driver(driver, driver.low, core=core, inp=inp, variable_ratio=variable_ratio)
        high_res = _apply_driver(driver, driver.high, core=core, inp=inp, variable_ratio=variable_ratio)
        impact = abs(
            _payback_sort_value(high_res.payback_months) - _payback_sort_value(low_res.payback_months)
        )
        direction = "负相关（因素上升，回本缩短）" if driver.kind in {
            "ticket_mult",
            "demand_mult",
            "traffic_mult",
        } else "正相关（因素上升，回本拉长）"
        tornado.append(
            TornadoItem(
                key=driver.key,
                label=driver.label,
                kind=driver.kind,
                range_label=driver.range_label,
                low_param=driver.low,
                high_param=driver.high,
                low_payback=low_res.payback_months,
                high_payback=high_res.payback_months,
                impact_months=impact,
                direction=direction,
            )
        )
    tornado.sort(key=lambda item: item.impact_months, reverse=True)

    payback_score = score_payback(payback)
    profit_score = score_profit(neutral.profit_margin)
    budget_score = score_budget(total_initial, inp.budget)
    location_score = _clamp(inp.location_score, 0.0, 100.0)
    resilience_score = score_resilience(pessimistic)
    weights = {
        "payback": 0.35,
        "profit": 0.20,
        "budget": 0.15,
        "location": 0.15,
        "resilience": 0.15,
    }
    component_defs = [
        ("payback", "回本周期", payback_score),
        ("profit", "盈利质量", profit_score),
        ("budget", "预算匹配", budget_score),
        ("location", "位置条件", location_score),
        ("resilience", "抗风险能力", resilience_score),
    ]
    components = [
        ScoreComponent(
            key=key,
            label=label,
            score=round(score, 1),
            weight=weights[key],
            weighted=round(score * weights[key], 2),
        )
        for key, label, score in component_defs
    ]
    total_score = round(sum(c.weighted for c in components), 1)
    recommendation = recommend_for_score(total_score, inp.risk_preference)

    risks: list[RiskFlag] = []
    if inp.is_sample:
        risks.append(
            RiskFlag(
                code="sample_data",
                severity="info",
                title="示例/模拟数据",
                message="本方案位置数据与成本模板包含示例/模拟数据，不代表真实查询结果或品牌报价。",
            )
        )
    if budget["gap"] > 0:
        risks.append(
            RiskFlag(
                code="budget_gap",
                severity="high",
                title="预算缺口",
                message=f"一次性总投入超出预算 {budget['gap']:,.0f} 元，需追加预算、压缩投入或更换更低成本点位。",
                metric_key="budget.gap",
            )
        )
    elif budget["utilization"] >= 0.9:
        risks.append(
            RiskFlag(
                code="thin_budget_buffer",
                severity="medium",
                title="预算缓冲偏薄",
                message=f"一次性投入已占预算 {budget['utilization']:.1%}，预留流动资金仅 {budget['reserve_months']:.1f} 个月，抗意外支出能力有限。",
                metric_key="budget.remaining",
            )
        )
    if neutral.monthly_cashflow <= 0:
        risks.append(
            RiskFlag(
                code="non_positive_cashflow",
                severity="critical",
                title="中性情景无法回本",
                message="中性情景月经营净现金流 ≤ 0，按当前假设无法通过经营收回投入。",
                metric_key="profit.monthly_cashflow",
            )
        )
    if pessimistic.monthly_cashflow <= 0:
        risks.append(
            RiskFlag(
                code="pessimistic_loss",
                severity="high",
                title="悲观情景亏损",
                message="悲观情景月经营净现金流为负，若实际客流低于预期将持续消耗流动资金。",
                metric_key="sens.pessimistic.monthly_cashflow",
            )
        )
    if payback is not None:
        if payback > 36:
            risks.append(
                RiskFlag(
                    code="long_payback",
                    severity="high",
                    title="回本周期偏长",
                    message="中性情景回本周期超过 36 个月，显著高于一般餐饮加盟回本预期。",
                    metric_key="payback.months",
                )
            )
        elif payback > 24:
            risks.append(
                RiskFlag(
                    code="payback_over_24",
                    severity="medium",
                    title="回本周期超过两年",
                    message="中性情景回本周期超过 24 个月，需重点核验租金与客流稳定性。",
                    metric_key="payback.months",
                )
            )
        if payback < 12:
            risks.append(
                RiskFlag(
                    code="short_payback_caution",
                    severity="medium",
                    title="短回本周期需防乐观偏差",
                    message="中性回本周期短于 12 个月，可能对客流与招商口径偏乐观，请以悲观情景和实地客流核验为准。",
                    metric_key="payback.months",
                )
            )
    rent = inp.fixed_costs.get("rent", 0.0)
    if neutral.monthly_revenue > 0:
        rent_ratio = rent / neutral.monthly_revenue
        if rent_ratio > 0.25:
            risks.append(
                RiskFlag(
                    code="high_rent_ratio",
                    severity="high",
                    title="房租占比过高",
                    message="月房租占中性月营收比例超过 25%，租金压力大。",
                    metric_key="monthly.rent",
                )
            )
        elif rent_ratio > 0.18:
            risks.append(
                RiskFlag(
                    code="rent_ratio_elevated",
                    severity="medium",
                    title="房租占比偏高",
                    message="月房租占中性月营收比例超过 18%，需关注租金谈判与递增条款。",
                    metric_key="monthly.rent",
                )
            )
    if inp.flags.get("capacity_capped"):
        risks.append(
            RiskFlag(
                code="capacity_capped",
                severity="info",
                title="营收受面积产能上限约束",
                message="中性情景下需求超过面积产能上限，营收已按产能封顶；扩大面积或提升出杯/翻台效率可能释放上限。",
                metric_key="revenue.neutral_daily",
            )
        )
    if inp.flags.get("first_timer"):
        risks.append(
            RiskFlag(
                code="first_timer_checklist",
                severity="info",
                title="新手加盟避坑清单",
                message="首次开店请重点核对：加盟合同冷静期与退费条款、是否强制采购与加价率、区域保护范围、外卖平台抽成、房租递增条款、真实流水验证方式。",
            )
        )
    if inp.flags.get("full_time"):
        risks.append(
            RiskFlag(
                code="owner_opportunity_cost",
                severity="info",
                title="未计入店主本人机会成本",
                message="测算按全职在店核减了员工工资，但未扣除店主本人的时间机会成本；若按市场工资计入，实际回报会低于账面。",
                metric_key="monthly.labor",
            )
        )
    if inp.flags.get("investor"):
        risks.append(
            RiskFlag(
                code="investor_agency_risk",
                severity="medium",
                title="托管运营委托代理风险",
                message="纯投资托管模式已计入托管运营费与督导费，但仍需关注资金监管、真实流水核对、托管方考核与退出机制。",
                metric_key="rate.trustee_fee",
            )
        )
    return FinanceResult(
        area_sqm=inp.area_sqm,
        working_capital=working_capital,
        onetime_items=[
            OnetimeItem(
                key=key,
                label=ONETIME_LABELS.get(key, key),
                amount=amount,
                is_recoverable=key in RECOVERABLE_KEYS,
            )
            for key, amount in onetime_all.items()
        ],
        total_initial=total_initial,
        recoverable_initial=recoverable,
        sunk_investment=sunk,
        fixed_items=[
            FixedItem(key=key, label=FIXED_LABELS.get(key, key), amount=amount)
            for key, amount in inp.fixed_costs.items()
        ],
        fixed_cash=fixed_cash,
        depreciation=inp.depreciation,
        monthly_fixed_total=monthly_fixed_total,
        variable_items=[
            VariableItem(key=key, label=VARIABLE_LABELS.get(key, key), ratio=ratio)
            for key, ratio in inp.variable_rates.items()
        ],
        variable_ratio=variable_ratio,
        contribution_margin_ratio=cm_ratio,
        scenarios=scenarios,
        neutral=neutral,
        optimistic=optimistic,
        pessimistic=pessimistic,
        breakeven=breakeven,
        profitability=profitability,
        budget=budget,
        cashflow_projection=cashflow_projection,
        sensitivity={"scenarios": [s.model_dump() for s in scenarios], "tornado": [t.model_dump() for t in tornado]},
        scores={
            "components": [c.model_dump() for c in components],
            "weights": weights,
            "total": total_score,
            **recommendation,
        },
        risks=risks,
    )
