"""用户画像 → 测算参数/报告重点的确定性适配规则。"""

from typing import Any

from restaurant_roi.assumptions import (
    EXPERIENCE_LABELS,
    INVOLVEMENT_LABELS,
    RISK_LABELS,
    resolve_category,
    store_type_label,
    category_label,
)

DEFAULT_EXPERIENCE = "first_timer"
DEFAULT_INVOLVEMENT = "partial"
DEFAULT_RISK = "balanced"

FOCUS_LIBRARY: dict[str, list[str]] = {
    "first_timer": ["总投入与预算缺口", "流动资金与现金流", "回本周期", "新手避坑清单"],
    "some": ["投入结构", "回本周期", "三情景对比"],
    "experienced": ["营收上限与产能约束", "盈亏平衡销量", "坪效", "单因素敏感性"],
    "full_time": ["人力成本与店主机会成本", "月度经营净现金流"],
    "partial": ["投入结构", "月度经营净现金流"],
    "investor": ["托管与督导成本", "回报稳定性", "委托代理风险", "月度经营净现金流"],
    "conservative": ["悲观情景与下行风险", "盈亏平衡点", "现金流缓冲"],
    "balanced": ["三情景对比", "综合评分"],
    "aggressive": ["乐观情景与上行空间", "单因素敏感性", "回本周期"],
}


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def normalize_profile(profile: dict[str, Any] | None) -> dict[str, Any]:
    raw = profile or {}
    defaults_used: list[str] = []
    experience = raw.get("experience")
    if experience not in EXPERIENCE_LABELS:
        experience = DEFAULT_EXPERIENCE
        defaults_used.append(f"经营经验未填写，按「{EXPERIENCE_LABELS[experience]}」保守默认")
    involvement = raw.get("involvement")
    if involvement not in INVOLVEMENT_LABELS:
        involvement = DEFAULT_INVOLVEMENT
        defaults_used.append(f"在店程度未填写，按「{INVOLVEMENT_LABELS[involvement]}」中性默认")
    risk = raw.get("risk_preference")
    if risk not in RISK_LABELS:
        risk = DEFAULT_RISK
        defaults_used.append(f"风险偏好未填写，按「{RISK_LABELS[risk]}」中性默认")

    category = resolve_category(raw.get("category")) or raw.get("category")
    focus: list[str] = ["投入与预算匹配", "回本周期与现金流", "盈亏平衡点"]
    focus += FOCUS_LIBRARY[experience] + FOCUS_LIBRARY[involvement] + FOCUS_LIBRARY[risk]
    return {
        "budget": raw.get("budget"),
        "experience": experience,
        "involvement": involvement,
        "risk_preference": risk,
        "city": raw.get("city"),
        "category": category,
        "brand": raw.get("brand") or "",
        "store_type": raw.get("store_type"),
        "area_sqm": raw.get("area_sqm"),
        "site_id": raw.get("site_id"),
        "experience_defaulted": any("经营经验未填写" in d for d in defaults_used),
        "involvement_defaulted": any("在店程度未填写" in d for d in defaults_used),
        "risk_defaulted": any("风险偏好未填写" in d for d in defaults_used),
        "defaults_used": defaults_used,
        "labels": {
            "experience": EXPERIENCE_LABELS[experience],
            "involvement": INVOLVEMENT_LABELS[involvement],
            "risk_preference": RISK_LABELS[risk],
            "city": raw.get("city") or "未填写",
            "category": category_label(category),
            "store_type": store_type_label(raw.get("store_type")),
            "brand": raw.get("brand") or "未指定品牌",
        },
        "flags": {
            "first_timer": experience == "first_timer",
            "experienced": experience == "experienced",
            "full_time": involvement == "full_time",
            "investor": involvement == "investor",
            "conservative": risk == "conservative",
            "aggressive": risk == "aggressive",
        },
        "focus_areas": _dedupe(focus),
    }
