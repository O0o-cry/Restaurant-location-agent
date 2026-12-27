import json
from functools import lru_cache
from typing import Any

from restaurant_roi.config import DATA_DIR

EXPERIENCE_LABELS = {
    "first_timer": "首次开店（新手）",
    "some": "有一定经验",
    "experienced": "资深经营者",
}
INVOLVEMENT_LABELS = {
    "full_time": "全职在店",
    "partial": "兼职/部分在店",
    "investor": "纯投资（托管运营）",
}
RISK_LABELS = {
    "conservative": "保守型",
    "balanced": "稳健型",
    "aggressive": "进取型",
}
STATUS_LABELS = {
    "draft": "草稿",
    "applied": "已应用",
    "superseded": "已作废（历史版本）",
}
SOURCE_LABELS = {
    "user": "用户输入",
    "mock": "示例/模拟数据",
    "mcp": "云睿 MCP 查询",
    "assumption": "模型假设/模板",
    "computed": "确定性计算",
}
STORE_TYPE_LABELS = {
    "mall": "商场店",
    "community": "社区店",
    "street": "街边店",
}

KNOWN_BRANDS: dict[str, str] = {
    "蜜雪冰城": "tea",
    "古茗": "tea",
    "茶百道": "tea",
    "沪上阿姨": "tea",
    "霸王茶姬": "tea",
    "喜茶": "tea",
    "奈雪的茶": "tea",
    "奈雪": "tea",
    "一点点": "tea",
    "益禾堂": "tea",
    "书亦烧仙草": "tea",
    "瑞幸": "coffee",
    "瑞幸咖啡": "coffee",
    "库迪": "coffee",
    "库迪咖啡": "coffee",
    "星巴克": "coffee",
    "Manner": "coffee",
    "华莱士": "fastfood",
    "塔斯汀": "fastfood",
    "老乡鸡": "fastfood",
    "乡村基": "fastfood",
    "正新鸡排": "snack",
    "绝味鸭脖": "snack",
    "杨国福": "snack",
    "张亮麻辣烫": "snack",
    "好利来": "bakery",
    "鲍师傅": "bakery",
    "巴黎贝甜": "bakery",
    "海底捞": "hotpot",
    "小龙坎": "hotpot",
}

SUPPORTED_CITIES = ["杭州", "成都"]


@lru_cache
def load_json(name: str) -> dict[str, Any]:
    path = DATA_DIR / name
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_cost_templates() -> dict[str, Any]:
    return load_json("cost_templates.json")


def load_mock_sites() -> dict[str, Any]:
    return load_json("mock_sites.json")


def load_catalog() -> dict[str, Any]:
    return load_json("capability_catalog.json")


def load_mock_fixtures() -> dict[str, Any]:
    """17 项位置能力的 Mock fixtures（示例/模拟数据，source=mock）。"""

    return load_json("mock_location_fixtures.json")


def category_aliases() -> dict[str, str]:
    templates = load_cost_templates()
    mapping: dict[str, str] = {}
    for key, cat in templates["categories"].items():
        mapping[key] = key
        mapping[cat["display_name"]] = key
        for alias in cat.get("aliases", []):
            mapping[alias] = key
    return mapping


def resolve_category(text: str | None) -> str | None:
    if not text:
        return None
    mapping = category_aliases()
    if text in mapping:
        return mapping[text]
    for alias, key in sorted(mapping.items(), key=lambda item: -len(item[0])):
        if alias in text:
            return key
    return None


def category_label(key: str | None) -> str:
    if not key:
        return "未填写"
    cat = load_cost_templates()["categories"].get(key)
    return cat["display_name"] if cat else key


def store_type_label(key: str | None) -> str:
    return STORE_TYPE_LABELS.get(key or "", key or "未填写")


def sensitivity_range_label() -> str:
    return "±10%"


def data_mode_label(mode: str | None) -> str:
    if mode == "mcp":
        return "云睿 MCP 查询数据"
    if mode == "mock":
        return "示例/模拟数据"
    if mode == "mixed":
        return "混合数据（含示例/模拟数据）"
    return mode or "未知"
