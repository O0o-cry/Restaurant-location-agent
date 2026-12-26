"""可选 LLM 增强：槽位抽取 + 通俗解读（严格数字校验，失败自动回退规则/模板）。"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from restaurant_roi.assumptions import resolve_category
from restaurant_roi.chat.parser import ParsedMessage
from restaurant_roi.config import Settings
from restaurant_roi.consistency import extract_numeric_tokens

logger = logging.getLogger(__name__)


class LlmSlotPayload(BaseModel):
    intent: Literal[
        "provide_info",
        "new_scenario",
        "recalculate",
        "compare",
        "report",
        "explain",
        "clarify",
    ] | None = None
    budget: float | None = Field(default=None, description="总预算，单位：元")
    area_sqm: float | None = Field(default=None, description="店型面积，单位：平方米")
    city: str | None = None
    category: str | None = Field(default=None, description="茶饮/咖啡/快餐/烘焙/火锅/小吃")
    brand: str | None = None
    store_type: Literal["mall", "community", "street"] | None = None
    experience: Literal["first_timer", "some", "experienced"] | None = None
    involvement: Literal["full_time", "partial", "investor"] | None = None
    risk_preference: Literal["conservative", "balanced", "aggressive"] | None = None
    monthly_rent: float | None = Field(default=None, description="月房租，单位：元")
    avg_ticket: float | None = Field(default=None, description="客单价，单位：元")
    working_capital_months: float | None = Field(default=None, description="流动资金预留月数")


def _llm_available(settings: Settings | None) -> bool:
    return bool(settings and settings.llm_enabled and settings.llm_api_key)


def _build_chat_model(settings: Settings):
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url or None,
        temperature=0.0,
        timeout=25,
        max_retries=1,
    )


def llm_extract_slots(text: str, settings: Settings | None) -> ParsedMessage | None:
    """LLM 仅做槽位抽取；数值必须落在合理区间，否则丢弃。失败返回 None（由规则结果兜底）。"""
    if not _llm_available(settings):
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        model = _build_chat_model(settings).with_structured_output(LlmSlotPayload)
        prompt = (
            "你是餐饮加盟投资测算助手的槽位抽取器。只从用户这句话中抽取明确出现的槽位，不要猜测、不要计算。"
            "金额单位一律换算为元；预算/面积/城市/品类/品牌/店型/经验/在店程度/风险偏好/月房租/客单价/流动资金月数。"
            "未提到的字段留空。"
        )
        payload = model.invoke([SystemMessage(content=prompt), HumanMessage(content=text)])
        if not isinstance(payload, LlmSlotPayload):
            payload = LlmSlotPayload.model_validate(payload)
    except Exception as exc:  # noqa: BLE001 - 可选能力失败必须回退
        logger.warning("LLM slot extraction failed, fallback to rules: %s", exc)
        return None

    slots: dict[str, Any] = {}
    if payload.budget is not None and 0 < payload.budget <= 1_000_000_000:
        slots["budget"] = float(payload.budget)
    if payload.area_sqm is not None and 0 < payload.area_sqm <= 5000:
        slots["area_sqm"] = float(payload.area_sqm)
    if payload.city:
        slots["city"] = payload.city.replace("市", "").strip()
    if payload.category:
        resolved = resolve_category(payload.category)
        if resolved:
            slots["category"] = resolved
    if payload.brand:
        slots["brand"] = payload.brand.strip()
    if payload.store_type:
        slots["store_type"] = payload.store_type
    if payload.experience:
        slots["experience"] = payload.experience
    if payload.involvement:
        slots["involvement"] = payload.involvement
    if payload.risk_preference:
        slots["risk_preference"] = payload.risk_preference
    params_patch: dict[str, Any] = {}
    if payload.monthly_rent is not None and 0 <= payload.monthly_rent <= 10_000_000:
        params_patch["monthly_rent"] = float(payload.monthly_rent)
    if payload.avg_ticket is not None and 0 < payload.avg_ticket <= 10000:
        params_patch["avg_ticket"] = float(payload.avg_ticket)
    if payload.working_capital_months is not None and 0 <= payload.working_capital_months <= 24:
        params_patch["working_capital_months"] = float(payload.working_capital_months)
    if not slots and not params_patch and not payload.intent:
        return None
    return ParsedMessage(
        intent=payload.intent or "provide_info",
        slots=slots,
        params_patch=params_patch,
        method="llm",
        confidence=0.7,
    )


def merge_parsed(rule: ParsedMessage, llm: ParsedMessage | None) -> ParsedMessage:
    """规则优先：规则抽到的字段不被 LLM 覆盖，LLM 只补缺。"""
    if llm is None:
        return rule
    merged = ParsedMessage(
        intent=rule.intent,
        slots={**llm.slots, **rule.slots},
        params_patch={**llm.params_patch, **rule.params_patch},
        adds=dict(rule.adds),
        site_hint=rule.site_hint,
        confirm_target=rule.confirm_target,
        requested_version=rule.requested_version,
        method="rule+llm",
        matched=list(rule.matched) + [{"field": "llm_merged", "value": "yes", "text": "LLM 补缺"}],
        notes=list(rule.notes) + list(llm.notes),
        confidence=max(rule.confidence, 0.75),
    )
    if rule.intent == "clarify" and llm.intent and llm.intent != "clarify":
        merged.intent = llm.intent
    return merged


def validate_llm_numbers(text: str, allowed_numbers: set[str]) -> bool:
    """LLM 生成的解释文本中出现的每个数字都必须来自给定事实清单。"""
    tokens = extract_numeric_tokens(text)
    return all(tok in allowed_numbers for tok in tokens)


def llm_explain_result(result: dict[str, Any], settings: Settings | None) -> str | None:
    """可选：让 LLM 用通俗语言解释已算好的结果；任何数字不在事实清单中则丢弃。"""
    if not _llm_available(settings):
        return None
    summary = result.get("summary", {})
    facts = {
        "一次性总投入（元）": summary.get("total_initial"),
        "中性月营收（元）": summary.get("neutral_monthly_revenue"),
        "中性日营收（元）": summary.get("neutral_daily_revenue"),
        "悲观日营收（元）": summary.get("pessimistic_daily_revenue"),
        "乐观日营收（元）": summary.get("optimistic_daily_revenue"),
        "月固定现金成本（元）": summary.get("monthly_fixed_cash"),
        "中性月经营净现金流（元）": summary.get("monthly_cashflow"),
        "中性回本周期（月）": summary.get("payback_months"),
        "悲观回本周期（月）": summary.get("pessimistic_payback"),
        "盈亏平衡日营收（元）": summary.get("breakeven_daily_revenue"),
        "综合评分": summary.get("score_total"),
    }
    fact_lines = []
    allowed: set[str] = set()
    for key, value in facts.items():
        if value is None:
            continue
        text = f"{value:,.0f}" if abs(value) >= 100 else f"{value:.1f}"
        allowed.add(text.replace(",", ""))
        fact_lines.append(f"- {key}：{text}")
    prompt = (
        "请用通俗、克制的中文向首次开店的加盟商解释这份测算，2–3 句话。"
        "只能引用下面清单中的数字，禁止新增任何数字、禁止心算、禁止承诺盈利；必须提示这是示例/模型测算、不构成投资建议。\n"
        + "\n".join(fact_lines)
        + f"\n当前判定：{summary.get('recommendation_label', '')}"
    )
    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        model = _build_chat_model(settings)
        reply = model.invoke([SystemMessage(content=prompt), HumanMessage(content="请解释。")])
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        text = re.sub(r"^```.*?```$", "", text.strip(), flags=re.S).strip()
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM explanation failed, fallback to template: %s", exc)
        return None
    if not text or not validate_llm_numbers(text, allowed):
        logger.warning("LLM explanation rejected by numeric consistency check")
        return None
    return text
