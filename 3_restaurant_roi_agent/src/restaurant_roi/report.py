"""确定性 Markdown 报告生成 + 数字注册表 + 预览/确认导出服务。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.assumptions import (
    STATUS_LABELS,
    SOURCE_LABELS,
    category_label,
    data_mode_label,
    load_catalog,
    store_type_label,
)
from restaurant_roi.audit import write_audit
from restaurant_roi.consistency import NumberRegistry, check_report_text, normalize_token
from restaurant_roi.models import PlanVersion, Project, Report, Scenario, utcnow
from restaurant_roi.versioning import (
    ConfirmationRequired,
    NotFoundError,
    VersioningError,
    applied_version,
    get_version,
    latest_version,
)


class ReportExportError(VersioningError):
    pass


class ReportConsistencyError(VersioningError):
    pass


@dataclass
class GeneratedReport:
    markdown: str
    manifest: dict[str, Any]
    consistency: dict[str, Any]


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def build_report(
    project: Project, scenario: Scenario, version: PlanVersion, *, report_id: str | None = None
) -> GeneratedReport:
    result: dict[str, Any] = version.result_json or {}
    metrics: dict[str, dict[str, Any]] = result.get("metrics", {})
    ev_index: dict[str, dict[str, Any]] = result.get("evidence_index", {})
    location: dict[str, Any] = result.get("location", {})
    scores: dict[str, Any] = result.get("scores", {})
    persona: dict[str, Any] = result.get("persona", {})
    meta: dict[str, Any] = result.get("meta", {})
    summary: dict[str, Any] = result.get("summary", {})
    profile = project.profile_json or {}
    R = NumberRegistry()

    def S(text: Any) -> str:
        return R.static(str(text))

    def eid(key: str) -> str:
        return metrics.get(key, {}).get("evidence_id") or ""

    def fmt(
        key: str,
        decimals: int = 0,
        *,
        percent: bool = False,
        wan: bool = False,
        required: bool = False,
        none_text: str = "—",
    ) -> str:
        m = metrics.get(key)
        if not m:
            return S("—")
        if m.get("value") is None:
            txt = m.get("value_text") or none_text
            return S(txt)
        value = float(m["value"])
        if percent:
            token = R.number(value * 100, decimals)
            display = f"{token}%"
        elif wan:
            token = R.number(value / 10000, decimals)
            display = f"{token} 万元"
        else:
            token = R.number(value, decimals)
            display = token
        if required:
            R.require(key, token, m["evidence_id"])
        return display

    def ev(*keys: str) -> str:
        ids = []
        for key in keys:
            value = eid(key)
            if value and value not in ids:
                ids.append(value)
        return " / ".join(ids)

    def txt(key: str, default: str = "") -> str:
        m = metrics.get(key)
        if not m:
            return S(default)
        val = m.get("value_text")
        if val is None and m.get("value") is not None:
            val = str(m["value"])
        return S(val if val is not None else default)

    def sev_label(sev: str) -> str:
        return {"critical": "高", "high": "高", "medium": "中", "info": "提示"}.get(sev, sev)

    now_text = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    S(now_text)
    version_tag = S(f"v{version.version_no}")
    status_label = S(STATUS_LABELS.get(version.status, version.status))
    disclaimer = S(meta.get("disclaimer", ""))
    scenario_name = S(scenario.name)
    site_name_s = S(location.get("name") or scenario.site_name)
    site_id_s = S(location.get("site_id") or scenario.site_id)
    city_s = S(scenario.city)
    business_area_s = S(location.get("business_area") or "")
    district_s = S(location.get("district") or "")
    brand_s = S(scenario.brand or "未指定品牌")
    data_label = S(meta.get("data_label") or data_mode_label(meta.get("data_mode")))
    data_note = S(location.get("source_note") or "")
    store_label = S(store_type_label(scenario.store_type))
    cat_label = S(category_label(scenario.category))
    labels = persona.get("labels", {})
    exp_label = S(labels.get("experience", ""))
    inv_label = S(labels.get("involvement", ""))
    risk_label = S(labels.get("risk_preference", ""))

    L: list[str] = []
    L.append("# 餐饮加盟投资测算报告（示例/模拟数据）")
    L.append("")
    L.append(
        f"> **方案**：{scenario_name} ｜ **版本**：{version_tag}（{status_label}） ｜ "
        f"**生成时间**：{now_text} ｜ **位置数据**：{data_label}"
    )
    if report_id:
        L.append(f"> **报告编号**：{S(report_id)}")
    L.append(f"> **重要声明**：{disclaimer}")
    L.append("")
    if version.status != "applied":
        L.append(
            "> ⚠️ **草稿版本**：当前版本尚未经用户确认应用，仅用于预览；确认应用后方可导出正式报告。"
        )
        L.append("")

    # ---------- 一、画像与报告重点 ----------
    L.append("## 一、你的画像与报告重点")
    L.append("")
    threshold_high = fmt("verdict.threshold_high", 0, required=True)
    threshold_low = fmt("verdict.threshold_low", 0, required=True)
    profile_rows = [
        ["总预算", f"{fmt('scenario.budget', 0, required=True)} 元", S("来自用户输入")],
        [
            "城市 / 商圈",
            f"{city_s} · {district_s} · {business_area_s}",
            S("示例/数据源点位信息"),
        ],
        ["候选点位", f"{site_name_s}（{site_id_s}）", S("点位档案")],
        ["品类 / 品牌", f"{cat_label} / {brand_s}", S("用户输入")],
        ["店型 / 面积", f"{store_label} / {fmt('scenario.area_sqm', 1)} ㎡", S("用户输入")],
        ["经营经验", exp_label, S("画像标签")],
        ["在店程度", inv_label, S("画像标签")],
        [
            "风险偏好",
            f"{risk_label}（判定阈值：综合分 ≥{threshold_high} 为「值得进一步实地考察」，≥{threshold_low} 为「谨慎评估」）",
            ev("verdict.threshold_high", "verdict.threshold_low"),
        ],
    ]
    L.append(_table(["维度", "内容", "依据 / 证据"], profile_rows))
    L.append("")
    focus = persona.get("focus_areas", [])
    L.append(f"**本报告重点（按画像适配）**：{S('、'.join(focus))}")
    L.append("")
    defaults_used = persona.get("defaults_used", [])
    if defaults_used:
        L.append("**画像默认值说明**：")
        for item in defaults_used:
            L.append(f"- {S(item)}")
        L.append("")
    applied_rules = persona.get("applied_rules", [])
    if applied_rules:
        L.append("**画像适配规则（全部作为显式假设，可被用户覆盖）**：")
        L.append("")
        rule_rows = []
        for rule in applied_rules:
            rule_rows.append(
                [
                    S(rule.get("description", "")),
                    S(rule.get("effect", "")),
                    S(rule.get("evidence_id", "")),
                ]
            )
        L.append(_table(["规则", "对测算的影响", "证据"], rule_rows))
        L.append("")

    # ---------- 二、点位与位置数据摘要 ----------
    L.append(f"## 二、点位与位置数据摘要（{data_label}）")
    L.append("")
    conf = fmt("loc.data_confidence", 2)
    as_of_s = S(str(location.get("as_of") or ""))
    loc_info_rows = [
        ["点位名称", site_name_s, S("点位档案")],
        ["点位编号 / 商圈", f"{site_id_s} / {business_area_s}", S("点位档案")],
        ["城市 / 行政区", f"{city_s} / {district_s}", S("点位档案")],
        ["店型", store_label, S("点位档案")],
        ["数据模式", data_label, S("mock=示例/模拟数据；mcp=云睿 MCP 查询返回")],
        ["统计月份", as_of_s, S("统计类能力可查询最近已开放的 12 个月")],
        ["位置数据置信度", conf, ev("loc.data_confidence")],
    ]
    L.append(_table(["项目", "内容", "说明 / 证据"], loc_info_rows))
    L.append("")
    if data_note:
        L.append(f"> 数据说明：{data_note}")
        L.append("")

    loc_metric_rows: list[list[str]] = []
    loc_metric_rows.append(
        [
            "月均天级客流指数",
            fmt("loc.traffic_index", 0, required=True),
            S("相对指数，不是精确人数，也不是百分比"),
            ev("loc.traffic_index"),
        ]
    )
    if "loc.traffic_weekday_index" in metrics:
        loc_metric_rows.append(
            [
                "工作日客流指数",
                fmt("loc.traffic_weekday_index", 0),
                S("工作日（周一至周五）月均天级相对指数"),
                ev("loc.traffic_weekday_index"),
            ]
        )
    if "loc.traffic_weekend_index" in metrics:
        loc_metric_rows.append(
            [
                "周末客流指数",
                fmt("loc.traffic_weekend_index", 0),
                S("周末（周六、周日）月均天级相对指数"),
                ev("loc.traffic_weekend_index"),
            ]
        )
    if "loc.peak_hour_index" in metrics:
        loc_metric_rows.append(
            [
                "高峰时段客流指数",
                fmt("loc.peak_hour_index", 0),
                S("月均小时级客流相对指数，不是精确人数"),
                ev("loc.peak_hour_index"),
            ]
        )
    loc_metric_rows.extend(
        [
            [
                "城市基准客流指数",
                fmt("loc.city_baseline_traffic_index", 0),
                S("示例假设值，用于把点位指数换算为相对倍数"),
                ev("loc.city_baseline_traffic_index"),
            ],
            [
                S("1000 米内同类竞品 POI 数量"),
                f"{fmt('loc.competition_poi', 0)} 条",
                S("POI 数量为点位记录，可能包含商场分区，不等同于独立门店数"),
                ev("loc.competition_poi"),
            ],
            [
                S("1000 米内同品牌 POI 数量"),
                f"{fmt('loc.same_brand', 0)} 条",
                S("POI 数量为点位记录，可能包含商场分区；用于提示同品牌内部竞争"),
                ev("loc.same_brand"),
            ],
            [
                S("消费等级（1–10）"),
                fmt("loc.consumption_level", 1),
                S("消费等级为相对分级，5 为中性基准；不是绝对消费金额"),
                ev("loc.consumption_level"),
            ],
            [
                "核心客群 TGI",
                fmt("loc.audience_tgi", 2),
                S("TGI = 区域占比 ÷ 城市占比，1 为城市基准，大于 1 表示相对更集中；TGI 不是百分比"),
                ev("loc.audience_tgi"),
            ],
            [
                S("步行 10 分钟可达面积"),
                f"{fmt('loc.walk_area', 2)} km²",
                S("可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里"),
                ev("loc.walk_area"),
            ],
        ]
    )
    if "loc.heatmap_max" in metrics:
        loc_metric_rows.append(
            [
                "500 米网格热力指数峰值",
                fmt("loc.heatmap_max", 1),
                S("网格热力指数仅作相对比较，不是人数或占比"),
                ev("loc.heatmap_max"),
            ]
        )
    if "loc.resident_population_index" in metrics:
        loc_metric_rows.append(
            [
                "常住人口指数",
                fmt("loc.resident_population_index", 0),
                S("常住人口相对指数，不是精确人数"),
                ev("loc.resident_population_index"),
            ]
        )
    L.append(_table(["位置指标", "数值", "口径说明", "证据"], loc_metric_rows))
    L.append("")
    ls = location.get("location_scores", {})
    score_formula = S(
        "（位置综合分 = 0.35 × 客流分 + 0.25 × 竞争分 + 0.20 × 消费分 + 0.10 × 可达分 + 0.10 × 客群匹配分）"
    )
    L.append(
        "**位置综合分**："
        f"{fmt('loc.score.total', 1, required=True)} 分；"
        f"客流分 {fmt('loc.score.traffic', 1)}、竞争分 {fmt('loc.score.competition', 1)}、"
        f"消费分 {fmt('loc.score.consumption', 1)}、可达性分 {fmt('loc.score.reachability', 1)}、"
        f"客群匹配分 {fmt('loc.score.audience_fit', 1)} {score_formula}  [{ev('loc.score.total')}]"
    )
    L.append("")
    L.append("**位置数据口径声明（务必阅读）**：")
    for line in [
        "位置指数（客流/人口/热力/车流）是相对指数，不是精确人数，也不是百分比，只用于同源数据间的相对比较。",
        "TGI 是区域占比 ÷ 城市占比，1 为城市基准，大于 1 表示相对更集中；TGI 不是百分比。",
        "POI 数量统计的是点位记录，可能包含商场分区，不等同于独立门店数量。",
        "可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里。",
    ]:
        L.append(f"- {S(line)}")
    L.append("")

    # ---------- 三、一次性投入测算表 ----------
    L.append("## 三、一次性投入测算表")
    L.append("")
    onetime = result.get("onetime", {})
    rows = []
    for item in onetime.get("items", []):
        amount_tok = R.number(float(item.get("amount", 0)), 0)
        rows.append(
            [
                S(item.get("label", "")),
                amount_tok,
                S("可回收/可动用" if item.get("is_recoverable") else "沉没投入"),
                S(item.get("evidence_id", "")),
            ]
        )
    L.append(_table(["投入项目", "金额（元）", "资金性质", "证据"], rows))
    L.append("")
    total_tok = fmt("onetime.total", 0, required=True)
    budget_tok = fmt("scenario.budget", 0, required=True)
    remain_tok = fmt("budget.remaining", 0, required=True)
    gap_tok = fmt("budget.gap", 0, required=True)
    util_tok = fmt("budget.utilization", 1, percent=True, required=True)
    reserve_tok = fmt("budget.reserve_months", 1, required=True)
    L.append(
        _table(
            ["预算与投入汇总", "数值", "说明", "证据"],
            [
                ["一次性总投入", f"{total_tok} 元", S("全部一次性投入合计（含流动资金储备）"), ev("onetime.total")],
                ["其中可回收/可动用", f"{fmt('onetime.recoverable', 0)} 元", S("保证金 + 房租押金 + 流动资金储备"), ev("onetime.recoverable")],
                ["其中沉没投入", f"{fmt('onetime.sunk', 0)} 元", S("一次性总投入 − 可回收部分"), ev("onetime.sunk")],
                ["总预算", f"{budget_tok} 元", S("用户输入"), ev("scenario.budget")],
                ["预算剩余（可为负）", f"{remain_tok} 元", S("预算 − 一次性总投入"), ev("budget.remaining")],
                ["预算缺口", f"{gap_tok} 元", S("max(0, 一次性总投入 − 预算)"), ev("budget.gap")],
                ["预算占用率", util_tok, S("一次性总投入 ÷ 预算"), ev("budget.utilization")],
                ["流动资金预留", f"{reserve_tok} 个月", S("按画像规则调整后的预留月数"), ev("budget.reserve_months")],
            ],
        )
    )
    L.append("")

    # ---------- 四、月度成本结构 ----------
    L.append("## 四、月度成本结构")
    L.append("")
    mc = result.get("monthly_costs", {})
    fixed_rows = []
    for item in mc.get("fixed_items", []):
        fixed_rows.append([S(item.get("label", "")), R.number(float(item.get("amount", 0)), 0), S(item.get("evidence_id", ""))])
    fixed_rows.append([S("月固定现金成本合计（不含折旧）"), fmt("monthly.fixed_cash", 0, required=True), S(ev("monthly.fixed_cash"))])
    fixed_rows.append([S("月折旧摊销（非现金）"), fmt("monthly.depreciation", 0), S(ev("monthly.depreciation"))])
    fixed_rows.append([S("月固定成本合计（含折旧，会计口径）"), fmt("monthly.fixed_total", 0, required=True), S(ev("monthly.fixed_total"))])
    L.append("**固定成本（每月）**")
    L.append("")
    L.append(_table(["固定成本项目", "月金额（元）", "证据"], fixed_rows))
    L.append("")
    var_rows = []
    for item in mc.get("variable_items", []):
        ratio_tok = R.number(float(item.get("ratio", 0)) * 100, 1)
        var_rows.append([S(item.get("label", "")), f"{ratio_tok}%", S(item.get("evidence_id", ""))])
    var_rows.append([S("变动成本率合计"), f"{fmt('rate.total_variable', 1, percent=True, required=True)}", S(ev("rate.total_variable"))])
    var_rows.append([S("边际贡献率"), f"{fmt('rate.contribution_margin', 1, percent=True, required=True)}", S(ev("rate.contribution_margin"))])
    L.append("**变动成本率（随营收同比例变化）**")
    L.append("")
    L.append(_table(["变动成本项目", "占营收比", "证据"], var_rows))
    L.append("")
    L.append(S("说明：折旧摊销为非现金成本，计入会计口径利润；现金口径月度现金流不含折旧摊销。"))
    L.append("")

    # ---------- 五、营业额预估与盈亏平衡点 ----------
    L.append("## 五、营业额预估与盈亏平衡点")
    L.append("")
    L.append("**需求侧推导过程（位置数据 → 营业额）**")
    L.append("")
    demand_rows = [
        ["基准日营收（品类×店型）", f"{fmt('revenue.benchmark_daily_revenue', 0)} 元/日", S("品类×店型示例基准，不是品牌承诺营收"), ev("revenue.benchmark_daily_revenue")],
        ["客流因子", f"{fmt('revenue.traffic_factor', 3)} 倍", S("点位客流指数 ÷ 城市基准，按 0.8 次幂平滑并设上下限"), ev("revenue.traffic_factor")],
        ["竞争因子", f"{fmt('revenue.competition_factor', 3)} 倍", S("同类竞品 POI 与同品牌 POI 越多，因子越低"), ev("revenue.competition_factor")],
        ["可达性因子", f"{fmt('revenue.reachability_factor', 3)} 倍", S("步行 10 分钟可达面积相对 0.5 km² 的修正"), ev("revenue.reachability_factor")],
        ["客群匹配因子", f"{fmt('revenue.audience_factor', 3)} 倍", S("核心客群 TGI 相对 1 的修正；TGI 不是百分比"), ev("revenue.audience_factor")],
        ["进店率调整系数", f"{fmt('revenue.conversion_adjust', 2)} 倍", S("默认 1.0，可在参数面板覆盖"), ev("revenue.conversion_adjust")],
        ["需求侧预估日均客流", f"{fmt('revenue.demand_customers', 1)} 单/日", S("基准日均客流 × 上述因子连乘"), ev("revenue.demand_customers")],
        ["面积产能上限", f"{fmt('revenue.capacity_customers', 1)} 单/日", S("面积 × 品类单位面积产能；是否触顶：") + txt("revenue.capacity_capped"), ev("revenue.capacity_customers", "revenue.capacity_capped")],
        ["客单价", f"{fmt('revenue.avg_ticket', 2)} 元", S("品类基准客单价 × 消费等级因子（或用户覆盖）"), ev("revenue.avg_ticket")],
        ["需求侧日营收", f"{fmt('revenue.demand_daily', 0)} 元/日", S("需求侧日均客流 × 客单价"), ev("revenue.demand_daily")],
        ["产能上限日营收", f"{fmt('revenue.capacity_daily', 0)} 元/日", S("面积产能上限单量 × 客单价"), ev("revenue.capacity_daily")],
    ]
    L.append(_table(["步骤", "数值", "口径说明", "证据"], demand_rows))
    L.append("")
    L.append("**三情景营业额区间**")
    L.append("")
    scenario_rows = [
        ["悲观", fmt("sens.pessimistic.daily_revenue", 0), fmt("sens.pessimistic.monthly_revenue", 0), ev("sens.pessimistic.daily_revenue", "sens.pessimistic.monthly_revenue")],
        ["中性", fmt("revenue.neutral_daily", 0, required=True), fmt("revenue.neutral_monthly", 0, required=True), ev("revenue.neutral_daily", "revenue.neutral_monthly")],
        ["乐观", fmt("sens.optimistic.daily_revenue", 0), fmt("sens.optimistic.monthly_revenue", 0), ev("sens.optimistic.daily_revenue", "sens.optimistic.monthly_revenue")],
    ]
    L.append(_table(["情景", "日营收（元/日）", "月营收（元/月）", "证据"], scenario_rows))
    L.append("")
    L.append("**盈亏平衡点**")
    L.append("")
    be_rows = [
        ["会计盈亏平衡月营收", f"{fmt('breakeven.monthly_accounting', 0, required=True)} 元/月", S("月固定成本（含折旧） ÷ 边际贡献率"), ev("breakeven.monthly_accounting")],
        ["会计盈亏平衡日营收", f"{fmt('breakeven.daily_accounting', 0, required=True)} 元/日", S("会计盈亏平衡月营收 ÷ 月营业天数"), ev("breakeven.daily_accounting")],
        ["盈亏平衡日均单量", f"{fmt('breakeven.daily_customers_accounting', 1)} 单/日", S("盈亏平衡日营收 ÷ 客单价"), ev("breakeven.daily_customers_accounting")],
        ["现金盈亏平衡月营收", f"{fmt('breakeven.monthly_cash', 0)} 元/月", S("月固定现金成本（不含折旧） ÷ 边际贡献率"), ev("breakeven.monthly_cash")],
        ["现金盈亏平衡日营收", f"{fmt('breakeven.daily_cash', 0)} 元/日", S("现金盈亏平衡月营收 ÷ 月营业天数"), ev("breakeven.daily_cash")],
        ["月坪效（中性）", f"{fmt('revenue.sales_per_sqm_month', 0)} 元/㎡/月", S("中性月营收 ÷ 面积"), ev("revenue.sales_per_sqm_month")],
    ]
    L.append(_table(["盈亏平衡指标", "数值", "口径说明", "证据"], be_rows))
    L.append("")

    # ---------- 六、回本周期与回报 ----------
    L.append("## 六、回本周期与回报")
    L.append("")
    return_rows = [
        ["中性月净利润（会计口径，含折旧）", f"{fmt('profit.monthly_accounting', 0)} 元/月", ev("profit.monthly_accounting")],
        ["中性月经营净现金流（现金口径）", f"{fmt('profit.monthly_cashflow', 0, required=True)} 元/月", ev("profit.monthly_cashflow")],
        ["净利率（会计口径）", fmt("profit.margin_accounting", 1, percent=True), ev("profit.margin_accounting")],
        ["年化投资回报率（会计口径）", fmt("roi.annual", 1, percent=True), ev("roi.annual")],
        ["中性回本周期", f"{fmt('payback.months', 1, required=True, none_text='无法回本')} 个月", ev("payback.months")],
        ["回本所需整月数", f"{fmt('payback.month_ceil', 0, none_text='无法回本')} 个月", ev("payback.month_ceil")],
        ["悲观回本周期", f"{fmt('sens.pessimistic.payback', 1, none_text='无法回本')} 个月", ev("sens.pessimistic.payback")],
        ["乐观回本周期", f"{fmt('sens.optimistic.payback', 1, none_text='无法回本')} 个月", ev("sens.optimistic.payback")],
        [S("12 个月累计经营净现金流"), f"{fmt('profit.cumulative_12m', 0)} 元", ev("profit.cumulative_12m")],
        [S("24 个月累计经营净现金流"), f"{fmt('profit.cumulative_24m', 0)} 元", ev("profit.cumulative_24m")],
    ]
    L.append(_table(["回报指标", "数值", "证据"], return_rows))
    L.append("")
    L.append(
        S(
            "口径：回本周期 = 一次性总投入 ÷ 中性月经营净现金流（现金口径，折旧不产生现金流出）；"
            "月经营净现金流 ≤ 0 时记为「无法回本」。累计现金流为线性简化，不含季节波动。"
        )
    )
    L.append("")

    # ---------- 七、敏感性分析 ----------
    L.append("## 七、敏感性分析（乐观 / 中性 / 悲观 + 单因素）")
    L.append("")
    sens = result.get("sensitivity", {})
    scen_rows = []
    for outcome in sens.get("scenarios", []):
        key = outcome.get("key", "")
        cfg_eid = outcome.get("config_evidence_id") or ""
        cfg_text = S(ev_index.get(cfg_eid, {}).get("value_text", ""))
        is_neutral = key == "neutral"
        daily_key = "revenue.neutral_daily" if is_neutral else f"sens.{key}.daily_revenue"
        monthly_key = "revenue.neutral_monthly" if is_neutral else f"sens.{key}.monthly_revenue"
        cash_key = "profit.monthly_cashflow" if is_neutral else f"sens.{key}.monthly_cashflow"
        profit_key = "profit.monthly_accounting" if is_neutral else f"sens.{key}.monthly_profit"
        payback_key = "payback.months" if is_neutral else f"sens.{key}.payback"
        cm_key = "rate.contribution_margin" if is_neutral else f"sens.{key}.contribution_margin"
        scen_rows.append(
            [
                S(outcome.get("label", key)),
                f"{cfg_text} [{cfg_eid}]",
                fmt(monthly_key, 0),
                fmt(cash_key, 0),
                fmt(payback_key, 1, none_text="无法回本"),
                fmt(cm_key, 1, percent=True),
            ]
        )
    L.append(
        _table(
            ["情景", "情景压力假设", "月营收（元）", "月经营净现金流（元）", "回本周期（月）", "边际贡献率"],
            scen_rows,
        )
    )
    L.append("")
    L.append("**单因素敏感性（其余参数保持中性，按对回本周期的影响幅度排序）**")
    L.append("")
    tornado = sens.get("tornado", [])
    tor_rows = []
    for i, item in enumerate(tornado):
        key = item.get("key", "")
        low_key = f"tornado.{key}.low_payback"
        high_key = f"tornado.{key}.high_payback"
        impact_key = f"tornado.{key}.impact"
        tor_rows.append(
            [
                S(item.get("label", key)),
                S(item.get("range_label", "")),
                fmt(low_key, 1, none_text="无法回本"),
                fmt(high_key, 1, none_text="无法回本"),
                fmt(impact_key, 2, required=(i == 0)),
                ev(low_key, high_key, impact_key),
            ]
        )
    L.append(_table(["因素", "变动幅度", "下限回本（月）", "上限回本（月）", "影响幅度（月）", "证据"], tor_rows))
    L.append("")
    if tornado:
        top = tornado[0]
        top_key = top.get("key", "")
        second_part = "。"
        if len(tornado) > 1:
            second = tornado[1]
            second_key = second.get("key", "")
            second_part = (
                f"；其次为「{S(second.get('label', ''))}」"
                f"（影响约 {fmt(f'tornado.{second_key}.impact', 1)} 个月）。"
            )
        L.append(
            f"**解读**：在单因素测试中，对回本周期影响最大的因素是「{S(top.get('label', ''))}」"
            f"（{S(top.get('range_label', ''))} 变动导致回本周期变化约 {fmt(f'tornado.{top_key}.impact', 1)} 个月）"
            + second_part
        )
        L.append("")

    # ---------- 八、综合评分与判断建议 ----------
    L.append("## 八、综合评分与判断建议")
    L.append("")
    comp_rows = []
    score_key_map = {
        "payback": "score.payback",
        "profit": "score.profit",
        "budget": "score.budget",
        "location": "score.location",
        "resilience": "score.resilience",
    }
    for comp in scores.get("components", []):
        ckey = comp.get("key", "")
        weight_tok = R.number(float(comp.get("weight", 0)) * 100, 0)
        weighted_tok = R.number(float(comp.get("weighted", 0)), 2)
        comp_rows.append(
            [
                S(comp.get("label", ckey)),
                f"{weight_tok}%",
                fmt(score_key_map.get(ckey, f"score.{ckey}"), 1),
                weighted_tok,
                S(comp.get("evidence_id") or eid(score_key_map.get(ckey, ""))),
            ]
        )
    L.append(_table(["评分维度", "权重", "得分", "加权得分", "证据"], comp_rows))
    L.append("")
    L.append(
        f"**综合评分：{fmt('score.total', 1, required=True)} 分** ｜ "
        f"**判定：{S(scores.get('label', ''))}** ｜ "
        f"判定阈值：≥{threshold_high} 值得进一步考察，≥{threshold_low} 谨慎评估 ｜ [{ev('score.total')}]"
    )
    L.append("")
    L.append(f"> {S(scores.get('disclaimer', ''))}")
    L.append("")
    narrative = (
        f"**通俗解读**：按中性假设，这家{store_label}{cat_label}店一次性投入约 "
        f"{fmt('onetime.total', 2, wan=True)}，月营收约 {fmt('revenue.neutral_monthly', 2, wan=True)}，"
        f"月经营净现金流约 {fmt('profit.monthly_cashflow', 2, wan=True)}，预计 "
        f"{fmt('payback.months', 1, none_text='无法回本')} 个月回本；若经营落入悲观情景，月营收约 "
        f"{fmt('sens.pessimistic.monthly_revenue', 2, wan=True)}，回本周期约 "
        f"{fmt('sens.pessimistic.payback', 1, none_text='无法回本')} 个月（或无法回本）；若达到乐观情景，月营收约 "
        f"{fmt('sens.optimistic.monthly_revenue', 2, wan=True)}。"
    )
    L.append(narrative)
    L.append("")
    L.append("**下一步建议（按优先级）**：")
    for line in [
        "实地核验工作日/周末分时客流与周边同类门店真实排队/出杯情况，验证客流指数对应的实际转化；",
        "向品牌方索取最新书面费用清单，重点核对加盟费、保证金退还条件、抽成比例、强制采购与区域保护；",
        "拿到真实租赁合同后，在参数面板覆盖月房租、押金月数与物业费，重新测算并对比；",
        "确认流动资金储备足以覆盖至少 3–5 个月固定现金成本，并与家庭生活资金分开管理；",
        "若预算不足，优先调整面积、店型或点位，而不是压缩流动资金或忽略悲观情景。",
    ]:
        L.append(f"- {S(line)}")
    L.append("")

    # ---------- 九、风险提示 ----------
    L.append("## 九、风险提示")
    L.append("")
    risk_rows = []
    for risk in result.get("risks", []):
        risk_rows.append(
            [
                S(sev_label(risk.get("severity", "info"))),
                S(risk.get("title", "")),
                S(risk.get("message", "")),
                S(risk.get("evidence_id") or "—"),
            ]
        )
    L.append(_table(["级别", "风险点", "具体提示", "证据"], risk_rows))
    L.append("")
    L.append("**通用风险提示**：")
    for line in [
        "位置数据为示例/模拟数据（或云睿 MCP 返回的相对指数），不能直接等同于真实到店人数；",
        "示例成本模板与参考租金不是品牌方或房东报价，实际投入可能显著高于测算；",
        "实际营收受选址、产品、运营、竞争、季节与突发因素影响，存在低于悲观情景的可能；",
        "加盟合同中的退费、违约金、区域保护、供货加价与转让条款可能显著改变真实回报，请由专业人士审阅；",
        "本报告为确定性模型测算结果，不构成投资建议，不代替用户作出投资决策。",
    ]:
        L.append(f"- {S(line)}")
    L.append("")

    # ---------- 十、口径与数据来源说明 ----------
    L.append("## 十、口径与数据来源说明")
    L.append("")
    definitions = load_catalog().get("definitions", {})
    def_rows = [[S(k), S(v)] for k, v in definitions.items()]
    L.append(_table(["口径键", "定义"], def_rows))
    L.append("")
    ev_counts = meta.get("evidence_counts", {})
    cnt_parts = []
    for source_type in ["user", "mock", "mcp", "assumption", "computed"]:
        cnt = int(ev_counts.get(source_type, 0))
        cnt_parts.append(f"{S(SOURCE_LABELS.get(source_type, source_type))} {R.number(cnt, 0)} 条")
    L.append(f"**证据来源统计**：{'；'.join(cnt_parts)}。每条证据均可通过证据编号在证据库中查询来源、工具、参数、口径、时间、置信度与血缘。")
    L.append("")
    key_metrics = [
        ("一次性总投入", "onetime.total", 0, False),
        ("中性月营收", "revenue.neutral_monthly", 0, False),
        ("中性月经营净现金流", "profit.monthly_cashflow", 0, False),
        ("中性回本周期（月）", "payback.months", 1, False),
        ("会计盈亏平衡日营收", "breakeven.daily_accounting", 0, False),
        ("综合评分", "score.total", 1, False),
        ("位置综合分", "loc.score.total", 1, False),
        ("1000 米同类竞品 POI 数", "loc.competition_poi", 0, False),
        ("月均天级客流指数", "loc.traffic_index", 0, False),
    ]
    idx_rows = []
    for label, key, dec, pct in key_metrics:
        m = metrics.get(key)
        if not m:
            continue
        value_str = fmt(key, dec, percent=pct, none_text="无法回本")
        entry = ev_index.get(m.get("evidence_id", ""), {})
        idx_rows.append(
            [
                S(label),
                value_str,
                S(SOURCE_LABELS.get(entry.get("source_type", ""), entry.get("source_type", ""))),
                S(m.get("evidence_id", "")),
            ]
        )
    L.append("**核心证据索引**")
    L.append("")
    L.append(_table(["核心指标", "数值", "来源类型", "证据编号"], idx_rows))
    L.append("")
    L.append(S("—— 报告结束 ——"))
    L.append("")

    markdown = "\n".join(L)
    manifest = R.manifest()
    consistency = check_report_text(markdown, manifest)
    return GeneratedReport(markdown=markdown, manifest=manifest, consistency=consistency)


def _public_consistency(consistency_json: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "passed",
        "checked_count",
        "unique_count",
        "unmatched",
        "missing_required",
        "registry_count",
        "whitelist_count",
        "required_count",
    ]
    return {k: consistency_json.get(k) for k in keys if k in consistency_json}


class ReportService:
    def __init__(self) -> None:
        pass

    def _select_version(
        self, session: Session, scenario: Scenario, version_id: str | None = None
    ) -> PlanVersion:
        if version_id:
            version = get_version(session, version_id)
            if version.scenario_id != scenario.id:
                raise NotFoundError("指定版本不属于该方案")
            return version
        version = applied_version(session, scenario.id) or latest_version(session, scenario.id)
        if not version:
            raise ReportExportError("该方案尚未测算，请先执行测算并生成版本")
        return version

    def _report_dict(
        self,
        report: Report,
        version: PlanVersion,
        scenario: Scenario,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        meta = result.get("meta", {})
        return {
            "id": report.id,
            "project_id": report.project_id,
            "scenario_id": report.scenario_id,
            "version_id": report.version_id,
            "version_no": version.version_no,
            "version_status": version.status,
            "content_md": report.content_md,
            "consistency": _public_consistency(report.consistency_json or {}),
            "exported": report.exported,
            "exported_at": report.exported_at,
            "is_sample": bool(meta.get("is_sample", True)),
            "data_mode": meta.get("data_mode", "mock"),
            "disclaimer": meta.get("disclaimer", ""),
        }

    def _build_report_row(
        self,
        session: Session,
        project: Project,
        scenario: Scenario,
        version: PlanVersion,
        *,
        report: Report | None = None,
    ) -> Report:
        report_id = report.id if report else str(uuid4())
        generated = build_report(project, scenario, version, report_id=report_id)
        consistency_store = {
            **generated.consistency,
            "manifest": generated.manifest,
        }
        if report is None:
            report = Report(
                id=report_id,
                project_id=project.id,
                scenario_id=scenario.id,
                version_id=version.id,
                content_md=generated.markdown,
                consistency_json=consistency_store,
                exported=False,
            )
            session.add(report)
            write_audit(
                session,
                project_id=project.id,
                actor="api",
                action="preview_report",
                target_type="report",
                target_id=report.id,
                detail={
                    "scenario_id": scenario.id,
                    "version_id": version.id,
                    "version_no": version.version_no,
                    "consistency_passed": generated.consistency["passed"],
                },
            )
        else:
            report.content_md = generated.markdown
            report.consistency_json = consistency_store
        session.flush()
        return report

    def preview(
        self,
        session: Session,
        project: Project,
        scenario: Scenario,
        version_id: str | None = None,
    ) -> dict[str, Any]:
        version = self._select_version(session, scenario, version_id)
        if version.project_id != project.id:
            raise NotFoundError("指定版本不属于当前项目")
        existing = session.scalars(
            select(Report)
            .where(Report.version_id == version.id)
            .order_by(Report.created_at.desc())
            .limit(1)
        ).first()
        report = self._build_report_row(session, project, scenario, version, report=existing)
        return self._report_dict(report, version, scenario, version.result_json or {})

    def export(
        self,
        session: Session,
        project: Project,
        scenario: Scenario,
        *,
        version_id: str | None = None,
        confirmed: bool,
        actor: str = "api",
        reason: str | None = None,
    ) -> dict[str, Any]:
        version = self._select_version(session, scenario, version_id)
        if version.project_id != project.id:
            raise NotFoundError("指定版本不属于当前项目")
        if not confirmed:
            raise ConfirmationRequired(
                "export_report",
                f"即将导出方案「{scenario.name}」v{version.version_no} 的测算报告，请用户确认后再执行。",
            )
        if version.status != "applied":
            raise ReportExportError(
                f"版本 v{version.version_no} 当前为草稿状态，请先确认应用该版本后再导出报告"
            )
        existing = session.scalars(
            select(Report)
            .where(Report.version_id == version.id)
            .order_by(Report.created_at.desc())
            .limit(1)
        ).first()
        report = self._build_report_row(session, project, scenario, version, report=existing)
        consistency_store = report.consistency_json or {}
        manifest = consistency_store.get("manifest")
        if not manifest:
            raise ReportConsistencyError("报告缺少数字校验清单，无法导出")
        recheck = check_report_text(report.content_md, manifest)
        consistency_store = {
            **consistency_store,
            **recheck,
        }
        report.consistency_json = consistency_store
        if not recheck["passed"]:
            raise ReportConsistencyError(
                f"报告数字一致性校验未通过，已拒绝导出：未匹配数字 {recheck.get('unmatched')}"
            )
        report.exported = True
        report.exported_at = utcnow()
        project.pending_action_json = None
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="export_report",
            target_type="report",
            target_id=report.id,
            detail={
                "scenario_id": scenario.id,
                "version_id": version.id,
                "version_no": version.version_no,
                "consistency_passed": recheck["passed"],
                "reason": reason,
            },
        )
        session.flush()
        return self._report_dict(report, version, scenario, version.result_json or {})
