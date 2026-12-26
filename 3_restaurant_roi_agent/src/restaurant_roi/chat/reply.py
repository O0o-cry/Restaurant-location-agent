from __future__ import annotations

from typing import Any

from restaurant_roi.assumptions import EXPERIENCE_LABELS, INVOLVEMENT_LABELS, RISK_LABELS, category_label, store_type_label

DEFAULT_DISCLAIMER = (
    "以上为基于示例/模型数据的初步参考，不构成投资建议；实际客流、真实租金与加盟合同条款请自行核验。"
)
NEXT_STEPS = [
    "补充或修改参数，例如「房租改成 1.2 万」「预算改成 35 万」「流动资金预留 4 个月」",
    "「再算一个社区店方案」对比不同店型",
    "「对比方案」查看多方案差异；「生成报告」预览报告与口径",
    "「应用方案」→ 回复「确认应用」后将草稿设为已应用版本（可回退）",
]


def money(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.0f} 元"


def months(value: float | None) -> str:
    if value is None:
        return "无法回本"
    return f"{value:.1f} 个月"


def pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def wan(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value / 10000:.2f} 万元"


def compose_calc_reply(
    result: dict[str, Any],
    version_summary: dict[str, Any],
    scenario_name: str,
    *,
    created_new: bool = True,
    extra_note: str | None = None,
) -> str:
    summary = result.get("summary", {})
    scores = result.get("scores", {})
    risks = result.get("risks", [])
    persona = result.get("persona", {})
    ev = result.get("evidence_map", {})
    worst = [r for r in risks if r.get("severity") in ("critical", "high")][:3]
    other = [r for r in risks if r.get("severity") == "medium"][:3]
    risk_lines = worst + other
    if not risk_lines:
        risk_lines = risks[:3]

    lines: list[str] = []
    action_word = "已生成草稿版本" if created_new else "参数未变化，复用当前版本"
    lines.append(
        f"**{action_word} v{version_summary['version_no']}**（{scenario_name}）"
        f"｜位置数据：{summary.get('location_label', '示例/模拟数据')}｜成本模板：示例/模拟数据"
    )
    if extra_note:
        lines.append(f"> {extra_note}")
    lines.append("")
    lines.append(
        f"- **一次性总投入**：{money(summary.get('total_initial'))}"
        f"（预算 {money(summary.get('budget'))}，剩余 {money(summary.get('budget_remaining'))}，"
        f"预算缺口 {money(summary.get('budget_gap'))}；流动资金预留 {result.get('budget', {}).get('reserve_months', 0):.1f} 个月）"
        f" `{ev.get('onetime.total', '')}`"
    )
    lines.append(
        f"- **月度固定成本**：现金 {money(summary.get('monthly_fixed_cash'))}（含折旧摊销合计 {money(summary.get('monthly_fixed_total'))}）"
        f" `{ev.get('monthly.fixed_cash', '')}`"
    )
    lines.append(
        f"- **营业额区间**：中性日营收 **{money(summary.get('neutral_daily_revenue'))}**（月 {money(summary.get('neutral_monthly_revenue'))}）；"
        f"悲观 {money(summary.get('pessimistic_daily_revenue'))}/日 ~ 乐观 {money(summary.get('optimistic_daily_revenue'))}/日"
        f" `{ev.get('revenue.neutral_daily', '')}`"
    )
    lines.append(
        f"- **盈亏平衡点**：日营收 {money(summary.get('breakeven_daily_revenue'))}"
        f"（约 {summary.get('breakeven_daily_customers', 0):.1f} 单/日）"
        f" `{ev.get('breakeven.daily_accounting', '')}`"
    )
    lines.append(
        f"- **回报测算**：中性月经营净现金流 {money(summary.get('monthly_cashflow'))}，月净利润（会计口径）{money(summary.get('monthly_profit'))}；"
        f"中性回本 **{months(summary.get('payback_months'))}**（悲观 {months(summary.get('pessimistic_payback'))}）"
        f" `{ev.get('payback.months', '')}`"
    )
    lines.append(
        f"- **综合评分**：**{scores.get('total', 0):.1f} 分** → {scores.get('label', '')}"
        f"（{scores.get('risk_preference', '')}阈值：≥{scores.get('threshold_high', 0):.0f} 值得进一步考察，≥{scores.get('threshold_low', 0):.0f} 谨慎评估）"
        f" `{ev.get('score.total', '')}`"
    )
    if summary.get("capacity_capped"):
        lines.append("- 提示：中性需求已超过面积产能上限，营收按产能封顶，乐观情景上行空间受限。")
    rules = persona.get("applied_rules", [])
    if rules:
        lines.append("- 画像适配：" + "；".join(r.get("effect", "") for r in rules) + "（均带证据，可在参数面板覆盖）")
    if risk_lines:
        lines.append("- 主要风险：" + "；".join(f"{r.get('title', '')}（{r.get('message', '')}）" for r in risk_lines))
    focus = persona.get("focus_areas", [])
    if focus:
        lines.append(f"- 本报告重点：{'、'.join(focus[:6])}")
    lines.append("")
    lines.append("**下一步**：")
    for step in NEXT_STEPS[:4]:
        lines.append(f"- {step}")
    lines.append("")
    lines.append(DEFAULT_DISCLAIMER)
    return "\n".join(lines)


def compose_confirm_prompt(pending: dict[str, Any]) -> str:
    prompt = pending.get("prompt") or "请确认是否执行该操作。"
    action = pending.get("action")
    keyword = {"apply_version": "确认应用", "rollback": "确认回退", "export_report": "确认导出"}.get(action, "确认")
    return (
        f"**需要你确认后才会执行**：{prompt}\n\n"
        f"请回复「{keyword}」或点击界面上的确认按钮；回复「取消」可放弃。\n"
        f"> 系统不会在未经确认的情况下覆盖已应用假设或导出报告。"
    )


def compose_missing_reply(missing: list[str], profile: dict[str, Any]) -> str:
    slot_names = {
        "city": "城市（示例数据支持：杭州、成都）",
        "category": "品类（茶饮/咖啡/快餐/烘焙/火锅/小吃）",
        "store_type": "店型（商场店/社区店/街边店）",
        "area_sqm": "店型面积（㎡）",
        "budget": "总预算（万元或元）",
    }
    lines = ["为了给你测算投资回报，我还需要以下信息："]
    for key in missing:
        lines.append(f"- {slot_names.get(key, key)}")
    filled = []
    if profile.get("city"):
        filled.append(f"城市：{profile['city']}")
    if profile.get("category"):
        filled.append(f"品类：{category_label(profile['category'])}")
    if profile.get("store_type"):
        filled.append(f"店型：{store_type_label(profile['store_type'])}")
    if profile.get("area_sqm"):
        filled.append(f"面积：{profile['area_sqm']:.0f} ㎡")
    if profile.get("budget"):
        filled.append(f"预算：{profile['budget'] / 10000:.1f} 万元")
    if filled:
        lines.append("")
        lines.append("已记录：" + "；".join(filled) + "。")
    lines.append("")
    lines.append(
        "你可以一次说清，例如：「我想在杭州开一家蜜雪冰城奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守」。"
    )
    return "\n".join(lines)


def compose_clarify_reply(has_scenario: bool) -> str:
    if has_scenario:
        return (
            "我没完全理解你的意思。可以试试：\n"
            "- 改参数：「房租改成 1.2 万」「预算改成 35 万」「面积改成 40 平」「换成社区店」「换一个点位」\n"
            "- 重算：「重新算一下」\n"
            "- 对比与报告：「对比方案」「生成报告」\n"
            "- 确认类：「应用方案」→「确认应用」；「回退到上一版」→「确认回退」"
        )
    return (
        "我还没拿到足够的开店信息。请告诉我：城市、品类、店型、面积、预算；可选补充品牌、经验、是否全职在店、风险偏好。\n"
        "示例：「我想在杭州开一家蜜雪冰城奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守」。"
    )


def compose_help_reply(provider_info: dict[str, Any] | None = None) -> str:
    data_line = "当前为示例/模拟数据模式，全部结果仅用于原型演示。"
    if provider_info and not provider_info.get("is_sample", True):
        data_line = "当前位置数据来自云睿 MCP 查询返回；成本模板仍为示例参考。"
    return (
        "我是餐饮加盟选址与投资测算助手，可以帮你：\n"
        "1. 对话收集城市、品类品牌、店型面积、预算、经验、在店程度与风险偏好；\n"
        "2. 基于位置数据（客流指数、竞争、消费、TGI、可达圈、热力）估算营业额区间与盈亏平衡点；\n"
        "3. 生成一次性投入表、月度成本表、回本周期、乐观/中性/悲观敏感性与评分；\n"
        "4. 支持多方案对比、草稿版本、确认应用与回退、报告预览与确认导出。\n\n"
        f"{data_line}\n\n"
        "试试直接说：「我想在杭州开一家奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守」。"
    )


def compose_sites_reply(sites: list[Any], provider_info: dict[str, Any] | None = None) -> str:
    if not sites:
        return "没有找到符合条件的候选点位。示例数据支持杭州、成都，店型含商场店/社区店/街边店。"
    label = (provider_info or {}).get("data_label", "示例/模拟数据")
    lines = [f"当前可选候选点位（{label}）：", ""]
    for s in sites:
        lines.append(
            f"- `{s.site_id}` {s.name}｜{s.city}·{s.business_area}｜{store_type_label(s.store_type)}"
        )
    lines.append("")
    lines.append("说「换成点位 HZ-MALL-02」或在参数面板切换点位即可重新测算。")
    return "\n".join(lines)


def compose_compare_reply(comparison: dict[str, Any]) -> str:
    lines = ["**多方案对比**（各方案最新可用版本）", ""]
    headers = ["方案", "点位", "一次性投入（元）", "中性月营收（元）", "月净现金流（元）", "回本（月）", "悲观回本（月）", "综合分", "判定"]
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for r in comparison.get("rows", []):
        if not r.get("calculated"):
            lines.append(f"| {r.get('scenario_name', '')} | {r.get('site_name', '')} | 未测算 | — | — | — | — | — | — |")
            continue
        pb = r.get("payback_months")
        ppb = r.get("pessimistic_payback")
        lines.append(
            "| "
            + " | ".join(
                [
                    str(r.get("scenario_name", "")),
                    f"{r.get('site_id', '')} · {r.get('site_name', '')}",
                    f"{(r.get('total_initial') or 0):,.0f}",
                    f"{(r.get('neutral_monthly_revenue') or 0):,.0f}",
                    f"{(r.get('monthly_cashflow') or 0):,.0f}",
                    "无法回本" if pb is None else f"{pb:.1f}",
                    "无法回本" if ppb is None else f"{ppb:.1f}",
                    f"{(r.get('score_total') or 0):.1f}",
                    str(r.get("recommendation_label", "")),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("**对比洞察**：")
    for insight in comparison.get("insights", []):
        lines.append(f"- {insight}")
    lines.append("")
    lines.append(comparison.get("disclaimer", ""))
    return "\n".join(lines)


def compose_report_reply(report: dict[str, Any]) -> str:
    c = report.get("consistency", {})
    status = report.get("version_status", "draft")
    lines = [
        f"**报告预览已生成**：v{report.get('version_no')}（{'已应用' if status == 'applied' else '草稿'}）",
        f"- 数字一致性校验：{'✅ 通过' if c.get('passed') else '❌ 未通过'}（校验 {c.get('checked_count', 0)} 个数字 token，未匹配 {len(c.get('unmatched') or [])} 个）",
        "- 报告包含：画像与报告重点、位置数据摘要与口径声明、一次性投入表、月度成本结构、营业额区间与盈亏平衡、回本周期、三情景与单因素敏感性、综合评分与建议、风险提示、口径与证据索引。",
    ]
    if status != "applied":
        lines.append("- 当前为草稿版本：请在「参数与版本」页点击「确认应用」，或回复「应用方案」→「确认应用」后再导出。")
    else:
        lines.append("- 请回复「导出报告」并确认后导出正式版本。")
    lines.append("- 全文可在界面「报告与导出」页查看。")
    return "\n".join(lines)


def compose_exported_reply(report: dict[str, Any]) -> str:
    c = report.get("consistency", {})
    return (
        f"✅ **报告已导出**（报告编号 `{report.get('id')}`，方案版本 v{report.get('version_no')}）\n"
        f"- 数字一致性校验：{'通过' if c.get('passed') else '未通过'}"
        f"（校验 {c.get('checked_count', 0)} 个数字 token）\n"
        f"- 导出时间：{report.get('exported_at')}\n"
        f"- 导出动作已写入审计日志；报告全文可在「报告与导出」页查看或复制。"
    )


def compose_explain_reply(result: dict[str, Any]) -> str:
    summary = result.get("summary", {})
    revenue = result.get("revenue", {})
    return (
        "**测算口径与逻辑（确定性公式，LLM 不参与计算）**\n\n"
        "1. **营收预估**：基准日营收（品类×店型示例）→ 乘以客流因子（点位月均天级客流指数 ÷ 城市基准，按 0.8 次幂平滑）、竞争因子（同类 POI 越多越低）、可达性因子（步行 10 分钟面积）、客群匹配因子（TGI 相对 1 的修正）与进店率调整系数 → 得到需求侧日均客流；再与「面积 × 单位面积产能」的产能上限取较小值，乘以客单价得到日营收。\n"
        "2. **月度成本**：固定成本 = 房租 + 物业 + 人力（员工数×工资×1.18）+ 水电 + 固定营销 + 保险杂费 + 品牌固定管理费 + 督导费；折旧 =（装修+设备）÷ 5 年 ÷ 12；变动成本率 = 原料率 + 平台佣金 + 品牌抽成 + 支付手续费 + 杂项 + 托管运营费（仅投资型）。\n"
        "3. **盈亏平衡**：会计平衡月营收 = 月固定成本（含折旧）÷ 边际贡献率；再除以 30 天得到日营收，除以客单价得到日均单量。\n"
        "4. **回本周期**：一次性总投入 ÷ 中性月经营净现金流（现金口径，不含折旧）；月净现金流 ≤ 0 记为「无法回本」。\n"
        "5. **敏感性**：乐观（营收 ×1.18、变动成本率 −1pp、固定现金成本 ×0.98）、悲观（营收 ×0.80、变动成本率 +3pp、固定现金成本 ×1.05）；单因素对客单价、客流、房租、原料率、人力、装修设备做 ±10%（客流指数 ±15%）冲击。\n\n"
        f"当前方案：一次性总投入 {money(summary.get('total_initial'))}；中性日营收 {money(summary.get('neutral_daily_revenue'))}；"
        f"盈亏平衡日营收 {money(summary.get('breakeven_daily_revenue'))}；回本 {months(summary.get('payback_months'))}；"
        f"综合评分 {summary.get('score_total', 0):.1f} 分。\n\n"
        "口径：位置指数不是精确人数；TGI 不是百分比；POI 数量可能包含商场分区；可达圈不按月统计。"
    )
