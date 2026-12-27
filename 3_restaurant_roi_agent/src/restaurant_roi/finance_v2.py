"""阶段二确定性财务引擎（纯 Python，无 LLM、无网络、无随机数）。

口径：
- 一次性投入：加盟费、保证金、装修、设备、首批原料、证照、营销、转让费、押金、流动资金。
- 月度成本：租金、人工、水电、杂费（含物业）、折旧摊销、管理费、营销、食材成本、平台佣金。
- 月净现金流 = 月营收 - 月度现金成本（折旧摊销为非现金项，计算现金流时加回）。
- 回本周期 = 一次性投入合计 / 月净现金流；月净现金流 <= 0 时明确“当前假设下无法回本”，返回 null。
- 盈亏平衡日均单量 = 月固定成本（含折旧摊销）/ 边际贡献率 / 营业天数 / 客单价。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from restaurant_roi.stage2_config import load_engine_config

ONE_TIME_ITEMS: tuple[tuple[str, str], ...] = (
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
FIXED_ITEMS: tuple[tuple[str, str], ...] = (
    ("monthly_rent", "租金"),
    ("monthly_labor", "人工"),
    ("monthly_utilities", "水电"),
    ("monthly_misc", "杂费及物业"),
    ("monthly_depreciation", "折旧摊销"),
    ("monthly_management_fee", "管理费"),
    ("monthly_marketing", "营销"),
)
NO_PAYBACK_MESSAGE = "当前假设下无法回本（月净现金流 ≤ 0）"


class EngineAssumptions(BaseModel):
    """阶段二成本假设（不可变快照，写入 assumption_sets）。"""

    model_config = ConfigDict(extra="forbid")

    # 一次性投入（元）
    franchise_fee: float = Field(ge=0)
    deposit: float = Field(ge=0)
    decoration: float = Field(ge=0)
    equipment: float = Field(ge=0)
    first_stock: float = Field(ge=0)
    license_training: float = Field(ge=0)
    opening_marketing: float = Field(ge=0)
    transfer_fee: float = Field(ge=0)
    rent_deposit: float = Field(ge=0)
    working_capital: float = Field(ge=0)

    # 月度成本（元/月）
    monthly_rent: float = Field(ge=0)
    monthly_labor: float = Field(ge=0)
    monthly_utilities: float = Field(ge=0)
    monthly_misc: float = Field(ge=0)
    monthly_depreciation: float = Field(ge=0)
    monthly_management_fee: float = Field(ge=0)
    monthly_marketing: float = Field(ge=0)

    # 经营与变动成本
    cogs_ratio: float = Field(ge=0, lt=1)
    platform_fee_ratio: float = Field(ge=0, lt=1)
    avg_ticket: float = Field(gt=0, le=10000)
    daily_orders: float = Field(ge=0, le=100000)
    operating_days: float = Field(ge=1, le=31)

    @model_validator(mode="after")
    def _check_ratios(self) -> "EngineAssumptions":
        if self.cogs_ratio + self.platform_fee_ratio >= 0.98:
            raise ValueError("食材成本率 + 平台佣金率合计需小于 98%")
        return self

    @property
    def upfront_total(self) -> float:
        return round(sum(float(getattr(self, key)) for key, _ in ONE_TIME_ITEMS), 2)

    @property
    def fixed_total(self) -> float:
        return round(sum(float(getattr(self, key)) for key, _ in FIXED_ITEMS), 2)

    @property
    def fixed_cash_total(self) -> float:
        return round(self.fixed_total - float(self.monthly_depreciation), 2)

    @property
    def variable_ratio(self) -> float:
        return round(float(self.cogs_ratio) + float(self.platform_fee_ratio), 6)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def build_engine_assumptions(
    slots: dict[str, Any],
    snapshot: dict[str, Any],
    config: dict[str, Any] | None = None,
    *,
    daily_orders: float = 0.0,
    overrides: dict[str, Any] | None = None,
) -> tuple[EngineAssumptions, dict[str, Any]]:
    """根据画像/品类/店型/位置示例租金 + 画像调整规则生成默认假设；overrides 显式覆盖。"""

    cfg = config or load_engine_config()
    finance_cfg = cfg["finance"]
    category = str(slots["category"])
    store_type = str(slots["store_type"])
    area = float(slots["area_sqm"])
    cat = finance_cfg["category_defaults"][category]
    st = finance_cfg["store_type_defaults"][store_type]
    profile = cfg["profile_adjustments"]
    defaults = cfg["workflow"]["optional_profile_defaults"]
    experience = slots.get("experience") or defaults["experience"]
    involvement = slots.get("involvement") or defaults["involvement"]
    risk = slots.get("risk_preference") or defaults["risk_preference"]
    exp_adj = profile["experience"][experience]
    inv_adj = profile["involvement"][involvement]
    risk_adj = profile["risk_preference"][risk]

    sources: dict[str, str] = {}
    notes: list[str] = []

    staff_count = max(1, int(st["staff_count"]) + int(inv_adj.get("staff_count_add", 0)))
    monthly_labor = round(staff_count * float(st["staff_wage"]), 2)
    monthly_utilities = round(max(float(st["utilities_min"]), area * float(st["utilities_per_sqm"])), 2)
    monthly_marketing = round(float(st["monthly_marketing"]), 2)
    monthly_management_fee = round(
        float(cat["monthly_management_fee_base"]) + float(inv_adj.get("monthly_management_fee_add", 0.0)), 2
    )
    decoration = round(area * float(st["decoration_per_sqm"]), 2)

    rent_sample = snapshot.get("rent_per_sqm_sample")
    if rent_sample is not None:
        monthly_rent = round(area * float(rent_sample), 2)
        rent_source = "mock" if snapshot.get("data_mode", "mock") == "mock" else "mcp"
        notes.append("月租金按位置快照中的示例参考租金单价 × 面积估算（非真实租金合同报价）")
    else:
        monthly_rent = round(area * float(st["rent_per_sqm_default"]), 2)
        rent_source = "assumption"
        notes.append("位置快照无参考租金，月租金按配置的示例租金单价 × 面积估算")

    prop_sample = snapshot.get("property_fee_per_sqm_sample")
    if prop_sample is not None:
        property_fee = round(area * float(prop_sample), 2)
        prop_source = rent_source
    else:
        property_fee = round(area * float(st["property_fee_per_sqm"]), 2)
        prop_source = "assumption"
    monthly_misc = round(float(cat["monthly_misc_base"]) + property_fee, 2)

    depreciation_years = float(cat.get("depreciation_years", 5))
    monthly_depreciation = round((decoration + float(cat["equipment"])) / depreciation_years / 12.0, 2)

    wc_months = float(finance_cfg["working_capital_months_default"])
    wc_months += float(exp_adj.get("working_capital_months_add", 0.0))
    wc_months += float(risk_adj.get("working_capital_months_add", 0.0))
    lo, hi = finance_cfg["working_capital_months_bounds"]
    wc_months = _clamp(wc_months, float(lo), float(hi))
    cash_fixed_monthly = (
        monthly_rent + monthly_labor + monthly_utilities + monthly_misc + monthly_marketing + monthly_management_fee
    )
    working_capital = round(cash_fixed_monthly * wc_months, 2)
    rent_deposit = round(monthly_rent * float(finance_cfg["rent_deposit_months"]), 2)

    data: dict[str, Any] = {
        "franchise_fee": float(cat["franchise_fee"]),
        "deposit": float(cat["deposit"]),
        "decoration": decoration,
        "equipment": float(cat["equipment"]),
        "first_stock": float(cat["first_stock"]),
        "license_training": float(cat["license_training"]),
        "opening_marketing": float(cat["opening_marketing"]),
        "transfer_fee": float(cat.get("transfer_fee", 0.0)),
        "rent_deposit": rent_deposit,
        "working_capital": working_capital,
        "monthly_rent": monthly_rent,
        "monthly_labor": monthly_labor,
        "monthly_utilities": monthly_utilities,
        "monthly_misc": monthly_misc,
        "monthly_depreciation": monthly_depreciation,
        "monthly_management_fee": monthly_management_fee,
        "monthly_marketing": monthly_marketing,
        "cogs_ratio": float(cat["cogs_ratio"]),
        "platform_fee_ratio": float(cat["platform_fee_ratio"]),
        "avg_ticket": float(cat["avg_ticket"]),
        "daily_orders": float(daily_orders),
        "operating_days": float(finance_cfg["operating_days_default"]),
    }
    for key in data:
        sources[key] = "assumption"
    sources["monthly_rent"] = rent_source
    sources["monthly_misc"] = prop_source if prop_source == "assumption" else "assumption"
    if rent_source == "assumption":
        sources["rent_deposit"] = "assumption"
    else:
        sources["rent_deposit"] = rent_source

    applied_overrides: dict[str, float] = {}
    if overrides:
        allowed = set(EngineAssumptions.model_fields)
        for key, value in overrides.items():
            if key not in allowed:
                raise ValueError(f"不支持的假设覆盖字段：{key}")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"假设覆盖字段 {key} 必须为数值")
            data[key] = float(value)
            applied_overrides[key] = float(value)
            sources[key] = "user"

    assumptions = EngineAssumptions.model_validate(data)
    meta: dict[str, Any] = {
        "config_version": cfg["meta"]["version"],
        "is_sample": True,
        "category": category,
        "store_type": store_type,
        "profile": {
            "experience": experience,
            "involvement": involvement,
            "risk_preference": risk,
        },
        "staff_count": staff_count,
        "working_capital_months": wc_months,
        "sources": sources,
        "applied_overrides": applied_overrides,
        "profile_adjustments_applied": {
            "experience": exp_adj,
            "involvement": inv_adj,
            "risk_preference": risk_adj,
        },
        "notes": notes,
        "caliber": (
            "金额单位为人民币元；比例为营收占比；默认成本/租金为示例或配置假设（is_sample=true），"
            "用户显式覆盖字段以覆盖值为准；不构成品牌真实报价。"
        ),
    }
    return assumptions, meta


def compute_financials_v2(
    assumptions: EngineAssumptions,
    budget: float,
    *,
    base_daily_orders: float | None = None,
    operating_days: float | None = None,
) -> dict[str, Any]:
    """确定性财务计算：返回一次性投入、月度成本、现金流、回本、盈亏平衡与公式清单。"""

    operating_days = float(operating_days if operating_days is not None else assumptions.operating_days)
    avg_ticket = float(assumptions.avg_ticket)
    daily_orders = float(assumptions.daily_orders if base_daily_orders is None else base_daily_orders)
    budget = float(budget)

    daily_revenue = round(avg_ticket * daily_orders, 2)
    monthly_revenue = round(daily_revenue * operating_days, 2)

    one_time_items = [
        {"key": key, "label": label, "amount": round(float(getattr(assumptions, key)), 2)}
        for key, label in ONE_TIME_ITEMS
    ]
    one_time_total = round(sum(item["amount"] for item in one_time_items), 2)
    recoverable = round(float(assumptions.deposit) + float(assumptions.rent_deposit), 2)

    fixed_items = [
        {"key": key, "label": label, "amount": round(float(getattr(assumptions, key)), 2)}
        for key, label in FIXED_ITEMS
    ]
    fixed_total = round(sum(item["amount"] for item in fixed_items), 2)
    fixed_cash_total = round(fixed_total - float(assumptions.monthly_depreciation), 2)

    cogs_cost = round(monthly_revenue * float(assumptions.cogs_ratio), 2)
    platform_commission = round(monthly_revenue * float(assumptions.platform_fee_ratio), 2)
    variable_total = round(cogs_cost + platform_commission, 2)
    total_cost = round(fixed_total + variable_total, 2)

    monthly_net_cashflow = round(monthly_revenue - fixed_cash_total - variable_total, 2)
    monthly_accounting_profit = round(monthly_revenue - total_cost, 2)
    variable_ratio = assumptions.variable_ratio
    contribution_margin_ratio = round(1.0 - variable_ratio, 6)

    breakeven_monthly_revenue = round(fixed_total / contribution_margin_ratio, 2)
    breakeven_daily_revenue = round(breakeven_monthly_revenue / operating_days, 2)
    breakeven_daily_orders = round(breakeven_daily_revenue / avg_ticket, 2)
    breakeven_cash_daily_revenue = round(fixed_cash_total / contribution_margin_ratio / operating_days, 2)
    breakeven_cash_daily_orders = round(breakeven_cash_daily_revenue / avg_ticket, 2)

    payback_available = monthly_net_cashflow > 0
    payback_months = round(one_time_total / monthly_net_cashflow, 2) if payback_available else None
    payback_message = (
        f"静态回本周期约 {payback_months:.2f} 个月" if payback_months is not None else NO_PAYBACK_MESSAGE
    )
    annual_roi = round(monthly_net_cashflow * 12 / one_time_total, 6) if one_time_total > 0 else None
    profit_margin = round(monthly_accounting_profit / monthly_revenue, 6) if monthly_revenue > 0 else None

    budget_gap = round(max(0.0, one_time_total - budget), 2)
    budget_remaining = round(budget - one_time_total, 2)
    budget_utilization = round(one_time_total / budget, 6) if budget > 0 else None

    result: dict[str, Any] = {
        "engine": "restaurant_roi.finance_v2",
        "engine_version": "2.0.0",
        "revenue": {
            "avg_ticket": avg_ticket,
            "daily_orders": daily_orders,
            "operating_days": operating_days,
            "daily_revenue": daily_revenue,
            "monthly_revenue": monthly_revenue,
        },
        "one_time": {
            "items": one_time_items,
            "total": one_time_total,
            "recoverable_total": recoverable,
            "unit": "元",
        },
        "monthly_cost": {
            "fixed_items": fixed_items,
            "fixed_total": fixed_total,
            "fixed_cash_total": fixed_cash_total,
            "depreciation": round(float(assumptions.monthly_depreciation), 2),
            "variable_ratio": variable_ratio,
            "cogs_ratio": float(assumptions.cogs_ratio),
            "platform_fee_ratio": float(assumptions.platform_fee_ratio),
            "cogs_cost": cogs_cost,
            "platform_commission": platform_commission,
            "variable_total": variable_total,
            "total_cost": total_cost,
            "unit": "元/月",
        },
        "cashflow": {
            "monthly_net_cashflow": monthly_net_cashflow,
            "monthly_accounting_profit": monthly_accounting_profit,
            "profit_margin": profit_margin,
            "annual_roi": annual_roi,
            "payback_available": payback_available,
            "payback_months": payback_months,
            "payback_message": payback_message,
        },
        "breakeven": {
            "contribution_margin_ratio": contribution_margin_ratio,
            "monthly_revenue": breakeven_monthly_revenue,
            "daily_revenue": breakeven_daily_revenue,
            "daily_orders": breakeven_daily_orders,
            "cash_daily_revenue": breakeven_cash_daily_revenue,
            "cash_daily_orders": breakeven_cash_daily_orders,
        },
        "budget": {
            "budget": budget,
            "total_initial": one_time_total,
            "gap": budget_gap,
            "remaining": budget_remaining,
            "utilization": budget_utilization,
        },
        "flags": {
            "payback_available": payback_available,
            "negative_cashflow": monthly_net_cashflow <= 0,
            "negative_accounting_profit": monthly_accounting_profit <= 0,
            "budget_gap": budget_gap > 0,
            "high_rent_ratio": (monthly_revenue > 0 and float(assumptions.monthly_rent) / monthly_revenue > 0.25),
        },
        "formulas": [],
    }
    result["formulas"] = [
        {
            "key": "upfront_total",
            "expression": " + ".join(key for key, _ in ONE_TIME_ITEMS),
            "value": one_time_total,
        },
        {
            "key": "monthly_fixed_total",
            "expression": " + ".join(key for key, _ in FIXED_ITEMS),
            "value": fixed_total,
        },
        {
            "key": "monthly_fixed_cash_total",
            "expression": "monthly_fixed_total - monthly_depreciation",
            "value": fixed_cash_total,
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
            "key": "cogs_cost",
            "expression": "monthly_revenue × cogs_ratio",
            "value": cogs_cost,
        },
        {
            "key": "platform_commission",
            "expression": "monthly_revenue × platform_fee_ratio",
            "value": platform_commission,
        },
        {
            "key": "monthly_net_cashflow",
            "expression": "monthly_revenue - (monthly_fixed_total - monthly_depreciation) - cogs_cost - platform_commission",
            "value": monthly_net_cashflow,
        },
        {
            "key": "monthly_accounting_profit",
            "expression": "monthly_revenue - monthly_fixed_total - cogs_cost - platform_commission",
            "value": monthly_accounting_profit,
        },
        {
            "key": "payback_months",
            "expression": "upfront_total ÷ monthly_net_cashflow（仅当 monthly_net_cashflow > 0；否则为 null 表示当前假设下无法回本）",
            "value": payback_months,
        },
        {
            "key": "breakeven_daily_revenue",
            "expression": "monthly_fixed_total ÷ (1 - cogs_ratio - platform_fee_ratio) ÷ operating_days",
            "value": breakeven_daily_revenue,
        },
        {
            "key": "breakeven_daily_orders",
            "expression": "breakeven_daily_revenue ÷ avg_ticket",
            "value": breakeven_daily_orders,
        },
        {
            "key": "budget_gap",
            "expression": "max(0, upfront_total - budget)",
            "value": budget_gap,
        },
    ]
    return result


def compute_scenario_financials(
    assumptions: EngineAssumptions,
    budget: float,
    scenarios: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """按各情景日均单量重算财务结果（固定成本不变、变动成本随营收变化）。"""

    out: list[dict[str, Any]] = []
    for scenario in scenarios:
        scen_daily_orders = float(scenario["daily_orders"])
        fin = compute_financials_v2(
            assumptions,
            budget,
            base_daily_orders=scen_daily_orders,
            operating_days=assumptions.operating_days,
        )
        out.append(
            {
                "key": scenario["key"],
                "label": scenario["label"],
                "multiplier": scenario["multiplier"],
                "daily_orders": scen_daily_orders,
                "daily_revenue": fin["revenue"]["daily_revenue"],
                "monthly_revenue": fin["revenue"]["monthly_revenue"],
                "monthly_net_cashflow": fin["cashflow"]["monthly_net_cashflow"],
                "monthly_accounting_profit": fin["cashflow"]["monthly_accounting_profit"],
                "payback_available": fin["cashflow"]["payback_available"],
                "payback_months": fin["cashflow"]["payback_months"],
                "payback_message": fin["cashflow"]["payback_message"],
            }
        )
    return out


def assumptions_to_record(assumptions: EngineAssumptions) -> dict[str, Any]:
    return deepcopy(assumptions.model_dump())
