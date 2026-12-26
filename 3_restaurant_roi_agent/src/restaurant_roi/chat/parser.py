from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from restaurant_roi.assumptions import (
    KNOWN_BRANDS,
    SUPPORTED_CITIES,
    category_aliases,
    resolve_category,
)

OTHER_CITIES = [
    "上海",
    "北京",
    "深圳",
    "广州",
    "苏州",
    "南京",
    "武汉",
    "重庆",
    "西安",
    "长沙",
    "宁波",
    "厦门",
    "青岛",
    "郑州",
    "天津",
    "合肥",
    "福州",
    "济南",
    "昆明",
    "贵阳",
]
ALL_CITY_NAMES = SUPPORTED_CITIES + [c for c in OTHER_CITIES if c not in SUPPORTED_CITIES]

STORE_KEYWORDS = [
    ("mall", ["商场店", "商场", "购物中心", "mall", "商业综合体"]),
    ("community", ["社区店", "社区", "小区", "住宅底商", "家门口"]),
    ("street", ["街边店", "街边", "临街", "商业街", "步行街", "街铺"]),
]

CATEGORY_ALIASES = sorted(category_aliases().items(), key=lambda item: -len(item[0]))
KNOWN_BRAND_KEYS = sorted(KNOWN_BRANDS.keys(), key=lambda b: -len(b))

_SET_KW = r"(?:改成|改为|调到|调整到|调整为|设为|变成|降到|涨到|提高到|提到|加到|是|为)"
_NUM = r"(\d+(?:\.\d+)?)"
_MONEY_UNIT = r"(万|w|W|元|块)?"

CONFIRM_RE = re.compile(r"^(确认|确定|确认应用|确认回退|确认导出|确认执行|确认并应用|同意|好的?[，, ]?确认|yes|apply)$", re.I)
CANCEL_RE = re.compile(r"^(取消|算了|先不|先不用|不用了|放弃|不要了|no)$", re.I)


@dataclass
class ParsedMessage:
    intent: str
    slots: dict[str, Any] = field(default_factory=dict)
    params_patch: dict[str, Any] = field(default_factory=dict)
    adds: dict[str, float] = field(default_factory=dict)
    site_hint: str | None = None
    confirm_target: str | None = None
    requested_version: int | None = None
    method: str = "rule"
    matched: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    confidence: float = 0.6

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "slots": self.slots,
            "params_patch": self.params_patch,
            "adds": self.adds,
            "site_hint": self.site_hint,
            "confirm_target": self.confirm_target,
            "requested_version": self.requested_version,
            "method": self.method,
            "matched": self.matched,
            "notes": self.notes,
            "confidence": self.confidence,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParsedMessage":
        return cls(**data)


def _to_money(num_str: str, unit: str | None, *, kind: str) -> float:
    value = float(num_str)
    u = (unit or "").strip().lower()
    if u in ("万", "w"):
        return round(value * 10000, 2)
    if u in ("元", "块"):
        return round(value, 2)
    if kind == "budget":
        return round(value * 10000, 2) if value < 1000 else round(value, 2)
    if kind == "rent":
        return round(value * 10000, 2) if value <= 100 else round(value, 2)
    return round(value, 2)


def _match_any(text: str, mapping: list[tuple[str, list[str]]]) -> str | None:
    for key, words in mapping:
        for word in words:
            if word.lower() in text.lower():
                return key
    return None


_SITE_STRIP_WORDS = [
    "商圈",
    "社区商业",
    "购物中心",
    "商场",
    "社区",
    "示例点位",
    "示例",
    "某",
]


def _site_keywords(name: str, business_area: str) -> set[str]:
    raw_tokens: set[str] = set()
    for chunk in re.split(r"[·\s（）()\-/]", f"{name} {business_area}"):
        token = chunk.strip()
        if not token:
            continue
        raw_tokens.add(token)
        for city in ALL_CITY_NAMES:
            if token.startswith(city) and len(token) > len(city):
                raw_tokens.add(token[len(city):])
    cleaned: set[str] = set()
    for token in raw_tokens:
        for word in _SITE_STRIP_WORDS:
            token = token.replace(word, "")
        token = token.strip()
        if len(token) >= 2 and token not in ALL_CITY_NAMES:
            cleaned.add(token)
    return cleaned


def parse_message(
    text: str,
    *,
    sites: list[Any] | None = None,
    has_scenario: bool = False,
) -> ParsedMessage:
    raw = (text or "").strip()
    lower = raw.lower()
    result = ParsedMessage(intent="clarify")
    matched: list[dict[str, Any]] = []

    def hit(field_name: str, value: Any, matched_text: str) -> None:
        matched.append({"field": field_name, "value": value, "text": matched_text})

    # ---------- 1. 确认 / 取消 ----------
    if CONFIRM_RE.match(raw):
        result.intent = "confirm"
        if "回退" in raw:
            result.confirm_target = "rollback"
        elif "导出" in raw:
            result.confirm_target = "export"
        elif "应用" in raw:
            result.confirm_target = "apply"
        else:
            result.confirm_target = "any"
        result.confidence = 0.95
        return result
    for kw, target in [("确认应用", "apply"), ("确认回退", "rollback"), ("确认导出", "export"), ("确认执行", "any")]:
        if kw in raw:
            result.intent = "confirm"
            result.confirm_target = target
            result.confidence = 0.95
            return result
    if CANCEL_RE.match(raw):
        result.intent = "cancel"
        result.confidence = 0.95
        return result

    # ---------- 2. 动作类意图 ----------
    if any(k in raw for k in ["回退", "撤销", "退回", "恢复到上一", "恢复版本"]):
        result.intent = "rollback"
        m = re.search(r"(?:v|V|第)\s*(\d+)\s*(?:版|版本)?", raw)
        if m:
            result.requested_version = int(m.group(1))
        result.confidence = 0.9
        return result
    if any(k in raw for k in ["应用方案", "应用当前", "应用这个", "应用版本", "采用这个", "就用这个", "覆盖当前", "设为已应用", "保存并应用"]):
        result.intent = "apply"
        result.confidence = 0.9
        return result
    if "导出" in raw:
        result.intent = "export"
        result.confidence = 0.9
        return result
    if any(k in raw for k in ["生成报告", "看看报告", "看报告", "报告预览", "出报告"]) or (raw in ("报告", "生成报告")):
        result.intent = "report"
        result.confidence = 0.9
        return result
    if any(k in raw for k in ["对比", "比较", "哪个方案好", "哪个更好", "哪个好"]):
        result.intent = "compare"
        result.confidence = 0.88
        return result
    if any(k in raw for k in ["怎么用", "帮助", "能做什么", "支持什么", "使用说明"]) or raw in ("你好", "hi", "hello", "在吗"):
        result.intent = "help"
        result.confidence = 0.9
        return result
    if any(k in raw for k in ["有哪些点位", "候选点位", "推荐点位", "看看点位", "列出点位", "有哪些位置", "有哪些商场", "有哪些社区"]):
        result.intent = "list_sites"
        result.confidence = 0.85
        return result
    wants_recalc = any(
        k in raw
        for k in ["重新算", "重算", "再算一遍", "刷新测算", "更新测算", "重新测算", "再算一下"]
    )
    is_new_scenario = any(
        k in raw for k in ["再看一个", "再算一个", "新增方案", "加一个方案", "另一个方案", "再开一家", "再搞一个", "对比另一个", "新增一个", "再来一个"]
    )

    # ---------- 3. 槽位抽取 ----------
    slots: dict[str, Any] = {}
    params_patch: dict[str, Any] = {}
    adds: dict[str, float] = {}

    # 预算（加法 / 赋值）
    add_budget = re.search(rf"预算[^。；，,]{{0,4}}(?:增加|加|多|提高|涨)\s*{_NUM}\s*{_MONEY_UNIT}", raw)
    if add_budget:
        delta = _to_money(add_budget.group(1), add_budget.group(2), kind="budget")
        adds["budget"] = delta
        hit("adds.budget", delta, add_budget.group(0))
    else:
        set_budget = re.search(rf"(?:总?预算|投入预算|资金)[^0-9]{{0,6}}?\s*(?:{_SET_KW})?\s*{_NUM}\s*{_MONEY_UNIT}", raw)
        if set_budget:
            value = _to_money(set_budget.group(1), set_budget.group(2), kind="budget")
            slots["budget"] = value
            hit("budget", value, set_budget.group(0))

    # 面积（加法 / 赋值）
    add_area = re.search(rf"面积[^。；，,]{{0,4}}(?:增加|加|多|扩大|加大)\s*{_NUM}\s*(?:平米|平方米|平方|㎡|平)?", raw)
    if add_area:
        delta = float(add_area.group(1))
        adds["area_sqm"] = delta
        hit("adds.area_sqm", delta, add_area.group(0))
    else:
        set_area = re.search(rf"(?:面积\s*(?:{_SET_KW})?\s*)?{_NUM}\s*(?:平米|平方米|平方|㎡|平)", raw)
        if set_area:
            value = float(set_area.group(1))
            if 1 <= value <= 5000:
                slots["area_sqm"] = value
                hit("area_sqm", value, set_area.group(0))

    # 房租
    rent_set = re.search(rf"(?:月房租|月租金|房租|租金)\s*(?:{_SET_KW})?\s*{_NUM}\s*{_MONEY_UNIT}", raw)
    if rent_set:
        value = _to_money(rent_set.group(1), rent_set.group(2), kind="rent")
        if value > 0:
            params_patch["monthly_rent"] = value
            hit("monthly_rent", value, rent_set.group(0))
    else:
        rent_add = re.search(rf"(?:月房租|房租|租金)\s*(?:增加|涨|加|降|减少)\s*{_NUM}\s*{_MONEY_UNIT}", raw)
        if rent_add:
            delta = _to_money(rent_add.group(1), rent_add.group(2), kind="rent")
            if any(k in rent_add.group(0) for k in ["降", "减少"]):
                delta = -delta
            adds["monthly_rent"] = delta
            hit("adds.monthly_rent", delta, rent_add.group(0))

    # 客单价
    ticket_m = re.search(rf"客单价\s*(?:{_SET_KW})?\s*{_NUM}\s*元?", raw)
    if ticket_m:
        value = float(ticket_m.group(1))
        if value > 0:
            params_patch["avg_ticket"] = value
            hit("avg_ticket", value, ticket_m.group(0))

    # 流动资金预留月数
    wc_m = re.search(r"(?:流动资金|周转金|备用金)[^。；，,]{0,8}?(\d+)\s*个?月", raw) or re.search(
        r"预留\s*(\d+)\s*个?月", raw
    )
    if wc_m:
        value = int(wc_m.group(1))
        if 0 <= value <= 24:
            params_patch["working_capital_months"] = value
            hit("working_capital_months", value, wc_m.group(0))

    # 员工数
    staff_m = re.search(r"(\d+)\s*(?:个|名)?\s*(?:员工|店员|人手)", raw)
    if staff_m:
        value = int(staff_m.group(1))
        if 1 <= value <= 100:
            params_patch["staff_count"] = value
            hit("staff_count", value, staff_m.group(0))

    # 转化调整
    conv_m = re.search(rf"进店率调整系数\s*(?:{_SET_KW})?\s*{_NUM}", raw)
    if conv_m:
        value = float(conv_m.group(1))
        if 0 < value <= 3:
            params_patch["conversion_adjust"] = value
            hit("conversion_adjust", value, conv_m.group(0))

    # 城市
    for city in ALL_CITY_NAMES:
        if city in raw:
            slots["city"] = city
            hit("city", city, city)
            break

    # 店型
    store_type = _match_any(raw, STORE_KEYWORDS)
    if store_type:
        slots["store_type"] = store_type
        hit("store_type", store_type, store_type)

    # 品牌（先匹配已知品牌）
    for brand in KNOWN_BRAND_KEYS:
        if brand in raw:
            slots["brand"] = brand
            hit("brand", brand, brand)
            if brand in KNOWN_BRANDS and "category" not in slots:
                # 品牌只有在文本未明确提及其它品类时才辅助推断品类
                explicit_category = next((key for alias, key in CATEGORY_ALIASES if alias in raw), None)
                slots["category"] = explicit_category or KNOWN_BRANDS[brand]
            break

    # 品类
    if "category" not in slots or "brand" not in slots:
        for alias, key in CATEGORY_ALIASES:
            if alias in raw:
                slots["category"] = key
                hit("category", key, alias)
                break

    # 品牌（兜底句式）
    if "brand" not in slots:
        brand_m = re.search(r"(?:加盟|品牌是|品牌叫|品牌为|品牌选)\s*([\u4e00-\u9fa5A-Za-z0-9·]{2,12})", raw)
        if brand_m:
            candidate = brand_m.group(1).strip()
            generic = ["一家", "奶茶", "咖啡", "快餐", "烘焙", "火锅", "小吃", "餐饮", "什么", "哪个", "一个"]
            if candidate and not any(g in candidate for g in generic):
                slots["brand"] = candidate
                hit("brand", candidate, brand_m.group(0))

    # 经验
    if any(k in raw for k in ["第一次开店", "新手", "没经验", "没有经验", "小白", "首次开店", "第一次做餐饮"]):
        slots["experience"] = "first_timer"
        hit("experience", "first_timer", "新手关键词")
    elif any(k in raw for k in ["开过店", "有经验", "老手", "做过餐饮", "开了几家", "开了两家", "开了三家", "资深"]):
        slots["experience"] = "experienced"
        hit("experience", "experienced", "资深关键词")
    elif any(k in raw for k in ["有一点经验", "少量经验", "做过几年", "有些经验"]):
        slots["experience"] = "some"
        hit("experience", "some", "少量经验关键词")

    # 在店程度
    if any(k in raw for k in ["纯投资", "托管", "不参与经营", "雇人管理", "甩手掌柜", "不坐店", "只投资", "投资项目"]):
        slots["involvement"] = "investor"
        hit("involvement", "investor", "投资/托管关键词")
    elif any(k in raw for k in ["全职在店", "全职看店", "自己看店", "自己在店", "亲自看店", "自己经营", "全职经营", "我自己看店", "自己守店"]):
        slots["involvement"] = "full_time"
        hit("involvement", "full_time", "全职在店关键词")
    elif any(k in raw for k in ["兼职", "偶尔看店", "部分时间在店", "副业"]):
        slots["involvement"] = "partial"
        hit("involvement", "partial", "兼职关键词")

    # 风险偏好
    if any(k in raw for k in ["保守", "低风险", "不想冒风险", "求稳"]):
        slots["risk_preference"] = "conservative"
        hit("risk_preference", "conservative", "保守关键词")
    elif any(k in raw for k in ["激进", "进取", "高风险", "愿意冒险", "追求高回报", "搏一把"]):
        slots["risk_preference"] = "aggressive"
        hit("risk_preference", "aggressive", "进取关键词")
    elif any(k in raw for k in ["稳健", "平衡", "中等风险", "风险适中", "风险中性"]):
        slots["risk_preference"] = "balanced"
        hit("risk_preference", "balanced", "稳健关键词")

    # 点位：显式编号 / 名称关键词 / 换一个
    site_id_m = re.search(r"\b([A-Z]{2}-[A-Z]+-\d{2})\b", raw, re.I)
    if site_id_m:
        slots["site_id"] = site_id_m.group(1).upper()
        hit("site_id", slots["site_id"], site_id_m.group(0))
    elif any(k in raw for k in ["换一个点位", "换个点位", "下一个点位", "换一家", "换个位置", "换一个位置", "换到另一个点位"]):
        result.site_hint = "next"
        hit("site_hint", "next", "换点位关键词")
    elif sites:
        for site in sites:
            site_id = getattr(site, "site_id", None) or site.get("site_id")
            name = getattr(site, "name", None) or site.get("name", "")
            area = getattr(site, "business_area", None) or site.get("business_area", "")
            for token in _site_keywords(name, area):
                if token and token in raw:
                    slots["site_id"] = site_id
                    hit("site_id", site_id, token)
                    break
            if "site_id" in slots:
                break

    # 修正：若用户同时给了城市/店型但没有给点位，且城市/店型与当前点位不匹配时由服务层处理

    # ---------- 4. 意图判定 ----------
    has_changes = bool(slots or params_patch or adds or result.site_hint)
    if is_new_scenario:
        result.intent = "new_scenario"
    elif has_changes:
        result.intent = "provide_info"
    elif wants_recalc:
        result.intent = "recalculate"
        result.confidence = 0.9
    elif any(k in raw for k in ["为什么", "怎么算", "怎么得出", "什么意思", "解释", "口径", "依据", "逻辑", "计算公式"]):
        result.intent = "explain"
    elif raw.endswith("?") or raw.endswith("？"):
        result.intent = "clarify"
    else:
        result.intent = "clarify"

    result.slots = slots
    result.params_patch = params_patch
    result.adds = adds
    result.matched = matched
    result.confidence = 0.85 if matched else 0.5
    return result
