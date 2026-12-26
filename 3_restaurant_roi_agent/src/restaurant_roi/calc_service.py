from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.assumptions import load_cost_templates, resolve_category
from restaurant_roi.audit import write_audit
from restaurant_roi.evidence import EvidenceCollector, save_evidence
from restaurant_roi.finance import (
    DriverConfig,
    FinanceInputs,
    ScenarioConfig,
    compute_plan,
)
from restaurant_roi.location import LocationService, compute_location_score
from restaurant_roi.location.base import LocationError, SiteSnapshot
from restaurant_roi.models import PlanVersion, Project, Scenario
from restaurant_roi.persona import normalize_profile
from restaurant_roi.schemas import ScenarioParams

REPORT_DISCLAIMER = (
    "本报告基于用户输入、示例/模拟成本模板与位置数据（或云睿 MCP 返回数据）自动生成，"
    "仅作为投资测算参考，不构成投资建议，不代替用户作出投资决策。"
    "签约前请以品牌方最新招商资料、真实租金合同、实地客流核验与专业法律/财务意见为准。"
)

ASSUMPTION_AS_OF = "2026-12"


class CalcError(Exception):
    """测算服务异常基类。"""


class InputValidationError(CalcError):
    pass


class SiteResolutionError(CalcError):
    pass


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def params_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class CalculationService:
    """位置快照 → 证据 → 确定性计算 → 草稿版本的编排服务。"""

    def __init__(self, location: LocationService, engine_version: str = "1.0.0") -> None:
        self.location = location
        self.engine_version = engine_version

    async def calculate(
        self,
        session: Session,
        project: Project,
        scenario: Scenario,
        *,
        actor: str = "api",
        note: str | None = None,
    ) -> tuple[PlanVersion, dict[str, Any], bool]:
        """计算并保存为 draft 版本。返回 (version, result, created_new)。"""
        templates = load_cost_templates()
        shared = templates["shared"]
        store_types = templates["store_types"]
        categories = templates["categories"]

        category = resolve_category(scenario.category) or scenario.category
        if category not in categories:
            raise InputValidationError(
                f"不支持的品类：{scenario.category}；可选：{', '.join(categories.keys())}"
            )
        if scenario.store_type not in store_types:
            raise InputValidationError(
                f"不支持的店型：{scenario.store_type}；可选：{', '.join(store_types.keys())}"
            )
        if scenario.area_sqm <= 0:
            raise InputValidationError("店型面积必须大于 0")
        if scenario.budget <= 0:
            raise InputValidationError("预算必须大于 0")

        try:
            overrides_raw = ScenarioParams.model_validate(scenario.params_json or {}).as_dict()
        except Exception as exc:  # noqa: BLE001
            raise InputValidationError(f"方案覆盖参数不合法：{exc}") from exc
        overrides: dict[str, Any] = overrides_raw

        try:
            snapshot = await self.location.get_snapshot(scenario.site_id, category=category)
        except LocationError as exc:
            raise SiteResolutionError(str(exc)) from exc

        cat = categories[category]
        st = store_types[scenario.store_type]
        profile_norm = normalize_profile(project.profile_json)
        flags: dict[str, bool] = dict(profile_norm["flags"])
        labels: dict[str, str] = dict(profile_norm["labels"])
        location_scores = compute_location_score(snapshot)

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        calc_ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        loc_mode = snapshot.data_mode
        loc_source_name = (
            "mock_provider.get_snapshot" if loc_mode == "mock" else "mcp_provider.get_snapshot"
        )
        loc_tool = loc_source_name
        loc_conf = snapshot.confidence
        loc_sample = snapshot.is_sample
        loc_as_of = snapshot.as_of or today
        template_as_of = templates["meta"].get("as_of", ASSUMPTION_AS_OF)
        overall_is_sample = True  # 成本模板在 Phase 1 始终为示例/模拟数据

        col = EvidenceCollector()
        applied_rule_specs: list[dict[str, str]] = []

        # ---------- 证据记录辅助 ----------
        def add_user(
            key: str,
            value: Any,
            label: str,
            *,
            unit: str | None = "元",
            text: bool = False,
            caliber: str = "用户输入/确认",
            params: dict[str, Any] | None = None,
        ) -> str:
            return col.add(
                key,
                source_type="user",
                source_name="用户输入",
                tool_name=None,
                label=label,
                value_num=None if text else float(value),
                value_text=str(value) if text else None,
                unit=unit,
                params=params or {},
                caliber=caliber,
                confidence=0.95,
                as_of=today,
                is_sample=False,
            )

        def add_assumption(
            key: str,
            value: Any,
            label: str,
            *,
            source_name: str,
            unit: str | None = "元",
            text: bool = False,
            caliber: str,
            params: dict[str, Any] | None = None,
            confidence: float = 0.65,
            is_sample: bool = True,
            as_of: str = template_as_of,
            parents: list[str] | None = None,
        ) -> str:
            return col.add(
                key,
                source_type="assumption",
                source_name=source_name,
                tool_name=None,
                label=label,
                value_num=None if text else float(value),
                value_text=str(value) if text else None,
                unit=unit,
                params=params or {},
                caliber=caliber,
                confidence=confidence,
                as_of=as_of,
                is_sample=is_sample,
                parents=parents,
            )

        def add_loc(
            key: str,
            value: Any,
            label: str,
            *,
            unit: str | None,
            caliber: str,
            text: bool = False,
            params: dict[str, Any] | None = None,
            confidence: float | None = None,
            sample: bool | None = None,
            as_of: str | None = None,
        ) -> str:
            return col.add(
                key,
                source_type=loc_mode,
                source_name=loc_source_name,
                tool_name=loc_tool,
                label=label,
                value_num=None if text else float(value),
                value_text=str(value) if text else None,
                unit=unit,
                params=params or {"site_id": snapshot.site_id},
                caliber=caliber,
                confidence=loc_conf if confidence is None else confidence,
                as_of=as_of or loc_as_of,
                is_sample=loc_sample if sample is None else sample,
            )

        def add_calc(
            key: str,
            value: float | None,
            label: str,
            *,
            unit: str | None,
            caliber: str,
            parents: list[str],
            value_text: str | None = None,
            params: dict[str, Any] | None = None,
            source_name: str = "finance.compute_plan",
            tool_name: str = "restaurant_roi.finance.compute_plan",
            is_sample: bool | None = None,
        ) -> str:
            return col.add(
                key,
                source_type="computed",
                source_name=source_name,
                tool_name=tool_name,
                label=label,
                value_num=None if value is None else float(value),
                value_text=value_text,
                unit=unit,
                params=params or {},
                caliber=caliber,
                confidence=0.9,
                as_of=today,
                is_sample=overall_is_sample if is_sample is None else is_sample,
                parents=parents,
            )

        # ---------- 1. 画像与方案上下文 ----------
        add_user("scenario.area_sqm", scenario.area_sqm, "店型面积", unit="㎡")
        add_user("scenario.budget", scenario.budget, "总预算", unit="元")
        add_user("profile.city", scenario.city, "城市", unit=None, text=True)
        add_user("profile.category", category, "品类", unit=None, text=True)
        add_user("profile.brand", scenario.brand or "未指定品牌", "品牌", unit=None, text=True)
        add_user("profile.store_type", scenario.store_type, "店型", unit=None, text=True)
        profile_fields = [
            ("profile.experience", profile_norm["experience"], profile_norm["experience_defaulted"], "经营经验"),
            ("profile.involvement", profile_norm["involvement"], profile_norm["involvement_defaulted"], "在店程度"),
            ("profile.risk_preference", profile_norm["risk_preference"], profile_norm["risk_defaulted"], "风险偏好"),
        ]
        for key, value, defaulted, label in profile_fields:
            if defaulted:
                add_assumption(
                    key,
                    value,
                    label,
                    source_name="persona_rule:default_profile",
                    unit=None,
                    text=True,
                    caliber="画像缺失时的保守/中性默认值（可在对话或参数面板中修改）",
                    params={"profile": project.profile_json},
                    confidence=0.6,
                    is_sample=False,
                    as_of=today,
                )
            else:
                add_user(key, value, label, unit=None, text=True)

        # ---------- 2. 位置数据与证据 ----------
        add_loc("loc.site_id", snapshot.site_id, "候选点位", unit=None, text=True, caliber="候选点位标识")
        add_loc("loc.site_name", snapshot.name, "点位名称", unit=None, text=True, caliber="示例/数据源提供的点位名称")
        add_loc(
            "loc.data_mode",
            snapshot.data_mode,
            "位置数据来源模式",
            unit=None,
            text=True,
            caliber="mock=示例/模拟数据；mcp=云睿 MCP 查询返回",
        )
        add_loc(
            "loc.traffic_index",
            snapshot.traffic.monthly_day_traffic_index,
            "月均天级客流指数",
            unit="指数",
            caliber="月均天级客流指数为相对指数，不是精确人数，也不是百分比；仅用于同源数据相对比较",
            params={
                "site_id": snapshot.site_id,
                "capability": "traffic_aoi_day",
                "dayType": "allday",
                "month": snapshot.traffic.data_month,
            },
        )
        if snapshot.traffic.weekday_index is not None:
            add_loc(
                "loc.traffic_weekday_index",
                snapshot.traffic.weekday_index,
                "工作日客流指数",
                unit="指数",
                caliber="工作日（周一至周五）月均天级客流相对指数，不是精确人数",
                params={"site_id": snapshot.site_id, "dayType": "weekday"},
            )
        if snapshot.traffic.weekend_index is not None:
            add_loc(
                "loc.traffic_weekend_index",
                snapshot.traffic.weekend_index,
                "周末客流指数",
                unit="指数",
                caliber="周末（周六、周日）月均天级客流相对指数，不是精确人数",
                params={"site_id": snapshot.site_id, "dayType": "weekend"},
            )
        if snapshot.traffic.peak_hours:
            peak_key = max(snapshot.traffic.peak_hours, key=lambda k: snapshot.traffic.peak_hours[k])
            peak_val = snapshot.traffic.peak_hours[peak_key]
            add_loc(
                "loc.peak_hour_index",
                peak_val,
                f"高峰时段（{peak_key}点）客流指数",
                unit="指数",
                caliber="月均小时级客流相对指数，不是精确人数",
                params={"site_id": snapshot.site_id, "dayType": "weekend", "hours": peak_key},
            )
        add_assumption(
            "loc.city_baseline_traffic_index",
            snapshot.city_baseline_traffic_index,
            "城市基准客流指数",
            source_name="assumption:city_baseline_traffic_index",
            unit="指数",
            caliber="城市基准客流指数（示例假设值），用于将点位指数换算为相对倍数；不是人数",
            params={"city": snapshot.city},
            confidence=0.6,
            is_sample=True,
            as_of=loc_as_of,
        )
        add_loc(
            "loc.competition_poi",
            snapshot.competition.category_poi_count_1000m,
            "1000米内同类竞品POI数量",
            unit="条（点位记录）",
            caliber="POI 数量统计的是点位记录，可能包含商场分区，不等同于独立门店数；半径 1000 米",
            params={"site_id": snapshot.site_id, "radius_m": 1000, "category": category},
        )
        add_loc(
            "loc.same_brand",
            snapshot.competition.same_brand_count_1000m,
            "1000米内同品牌POI数量",
            unit="条（点位记录）",
            caliber="POI 数量统计的是点位记录，可能包含商场分区；用于提示同品牌内部竞争",
            params={"site_id": snapshot.site_id, "radius_m": 1000, "category": category},
        )
        if snapshot.consumption.consumption_level_10 is not None:
            add_loc(
                "loc.consumption_level",
                snapshot.consumption.consumption_level_10,
                "消费等级（1–10）",
                unit="级",
                caliber="消费等级 1–10 的相对分级，5 为中性基准；不是绝对消费金额",
            )
        else:
            add_assumption(
                "loc.consumption_level",
                5.0,
                "消费等级（1–10）",
                source_name="assumption:neutral_consumption_level",
                unit="级",
                caliber="位置数据源未返回消费等级，显式按中性 5 级处理",
                confidence=0.5,
                is_sample=False,
                as_of=today,
            )
        if snapshot.primary_tgi is not None:
            add_loc(
                "loc.audience_tgi",
                snapshot.primary_tgi,
                "核心客群TGI",
                unit="TGI",
                caliber="TGI = 区域占比 ÷ 城市占比，1 为城市基准，大于 1 表示相对更集中；TGI 不是百分比",
                params={"site_id": snapshot.site_id, "segment": snapshot.audience[0].segment},
            )
        else:
            add_assumption(
                "loc.audience_tgi",
                1.0,
                "核心客群TGI",
                source_name="assumption:neutral_tgi",
                unit="TGI",
                caliber="位置数据源未返回客群 TGI，显式按中性 1.0 处理（TGI 不是百分比）",
                confidence=0.5,
                is_sample=False,
                as_of=today,
            )
        add_loc(
            "loc.walk_area",
            snapshot.reachability.walk_10min_area_sqkm,
            "步行10分钟可达面积",
            unit="km²",
            caliber="可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里",
            params={"site_id": snapshot.site_id, "walk_minutes": snapshot.reachability.walk_minutes},
        )
        if snapshot.heatmap.indices:
            add_loc(
                "loc.heatmap_max",
                max(snapshot.heatmap.indices),
                "网格热力指数峰值",
                unit="热力指数（相对）",
                caliber="网格热力指数仅作相对比较，不是人数或占比",
                params={"site_id": snapshot.site_id, "scale_m": snapshot.heatmap.scale_m},
            )
        if snapshot.consumption.resident_population_index is not None:
            add_loc(
                "loc.resident_population_index",
                snapshot.consumption.resident_population_index,
                "常住人口指数",
                unit="指数",
                caliber="常住人口相对指数，不是精确人数",
            )
        add_loc(
            "loc.data_confidence",
            snapshot.confidence,
            "位置数据置信度",
            unit="0–1",
            caliber="位置数据源对当前点位数据完整度与可靠性的主观置信度（示例/适配器评估）",
        )
        if snapshot.rent_per_sqm_sample is not None:
            add_loc(
                "loc.rent_per_sqm_sample",
                snapshot.rent_per_sqm_sample,
                "参考租金单价（示例）",
                unit="元/㎡/月",
                caliber="示例参考租金单价，非真实报价；仅用于未填写月房租时的估算",
            )
        if snapshot.property_fee_per_sqm_sample is not None:
            add_loc(
                "loc.property_fee_per_sqm_sample",
                snapshot.property_fee_per_sqm_sample,
                "参考物业费单价（示例）",
                unit="元/㎡/月",
                caliber="示例参考物业费单价，非真实报价",
            )

        # ---------- 3. 位置综合分 ----------
        add_calc(
            "loc.score.traffic",
            location_scores["traffic_score"],
            "位置-客流得分",
            unit="分",
            caliber="客流得分 = clamp(点位指数 ÷ 城市基准 ÷ 1.5 × 100, 0, 100)",
            parents=["loc.traffic_index", "loc.city_baseline_traffic_index"],
            source_name="location.compute_location_score",
            tool_name="restaurant_roi.location.compute_location_score",
            is_sample=loc_sample,
        )
        add_calc(
            "loc.score.competition",
            location_scores["competition_score"],
            "位置-竞争得分",
            unit="分",
            caliber="竞争得分 = clamp(100 − 6 × (同类POI数 − 2), 20, 100)",
            parents=["loc.competition_poi"],
            source_name="location.compute_location_score",
            tool_name="restaurant_roi.location.compute_location_score",
            is_sample=loc_sample,
        )
        add_calc(
            "loc.score.consumption",
            location_scores["consumption_score"],
            "位置-消费得分",
            unit="分",
            caliber="消费得分 = clamp((消费等级 − 1) ÷ 9 × 100, 0, 100)",
            parents=["loc.consumption_level"],
            source_name="location.compute_location_score",
            tool_name="restaurant_roi.location.compute_location_score",
            is_sample=loc_sample,
        )
        add_calc(
            "loc.score.reachability",
            location_scores["reachability_score"],
            "位置-可达性得分",
            unit="分",
            caliber="可达性得分 = clamp(步行10分钟面积 ÷ 1.0 × 100, 0, 100)",
            parents=["loc.walk_area"],
            source_name="location.compute_location_score",
            tool_name="restaurant_roi.location.compute_location_score",
            is_sample=loc_sample,
        )
        add_calc(
            "loc.score.audience_fit",
            location_scores["audience_fit_score"],
            "位置-客群匹配得分",
            unit="分",
            caliber="客群匹配得分 = clamp((TGI − 0.6) ÷ 0.8 × 100, 0, 100)",
            parents=["loc.audience_tgi"],
            source_name="location.compute_location_score",
            tool_name="restaurant_roi.location.compute_location_score",
            is_sample=loc_sample,
        )
        add_calc(
            "loc.score.total",
            location_scores["total"],
            "位置综合分",
            unit="分",
            caliber="位置综合分 = 0.35×客流分 + 0.25×竞争分 + 0.20×消费分 + 0.10×可达分 + 0.10×客群匹配分",
            parents=[
                "loc.score.traffic",
                "loc.score.competition",
                "loc.score.consumption",
                "loc.score.reachability",
                "loc.score.audience_fit",
            ],
            source_name="location.compute_location_score",
            tool_name="restaurant_roi.location.compute_location_score",
            is_sample=loc_sample,
        )

        # ---------- 4. 营收因子与需求侧 ----------
        if "operating_days_per_month" in overrides:
            operating_days = float(overrides["operating_days_per_month"])
            add_user("revenue.operating_days", operating_days, "月营业天数", unit="天/月")
        else:
            operating_days = float(shared["operating_days_per_month"])
            add_assumption(
                "revenue.operating_days",
                operating_days,
                "月营业天数",
                source_name="cost_template:shared",
                unit="天/月",
                caliber="默认按每月营业 30 天计（示例假设，可覆盖）",
                params={"key": "operating_days_per_month"},
            )

        add_assumption(
            "revenue.avg_ticket_base",
            cat["avg_ticket"],
            "品类基准客单价",
            source_name=f"cost_template:{category}",
            unit="元",
            caliber="品类示例基准客单价（示例/模拟数据，非品牌真实定价）",
            params={"category": category, "key": "avg_ticket"},
        )
        consumption_level = (
            snapshot.consumption.consumption_level_10
            if snapshot.consumption.consumption_level_10 is not None
            else 5.0
        )
        ticket_factor = clamp(
            1 + shared["ticket_consumption_weight"] * (consumption_level - shared["ticket_consumption_base_level"]),
            0.85,
            1.20,
        )
        add_calc(
            "revenue.ticket_factor",
            ticket_factor,
            "客单价消费等级因子",
            unit="倍",
            caliber="客单价因子 = clamp(1 + 0.03 × (消费等级 − 5), 0.85, 1.20)",
            parents=["loc.consumption_level"],
        )
        if "avg_ticket" in overrides:
            avg_ticket = float(overrides["avg_ticket"])
            add_user(
                "revenue.avg_ticket",
                avg_ticket,
                "客单价（用户覆盖）",
                unit="元",
                caliber="用户覆盖的客单价，优先于模型模板值",
            )
        else:
            avg_ticket = float(cat["avg_ticket"]) * ticket_factor
            add_calc(
                "revenue.avg_ticket",
                avg_ticket,
                "客单价（模型估算）",
                unit="元",
                caliber="客单价 = 品类基准客单价 × 客单价消费等级因子",
                parents=["revenue.avg_ticket_base", "revenue.ticket_factor"],
            )

        benchmark_daily_revenue = float(cat["benchmark_daily_revenue"][scenario.store_type])
        add_assumption(
            "revenue.benchmark_daily_revenue",
            benchmark_daily_revenue,
            "基准日营收（品类×店型）",
            source_name=f"cost_template:{category}",
            unit="元/日",
            caliber="品类×店型的示例中性基准日营收，仅用于需求侧基准；不是品牌方承诺营收",
            params={"category": category, "store_type": scenario.store_type},
        )
        benchmark_daily_customers = benchmark_daily_revenue / float(cat["avg_ticket"])
        add_calc(
            "revenue.benchmark_daily_customers",
            benchmark_daily_customers,
            "基准日均客流（单量）",
            unit="单/日",
            caliber="基准日均客流 = 基准日营收 ÷ 品类基准客单价（用于需求侧估算，不等同实际到店人数）",
            parents=["revenue.benchmark_daily_revenue", "revenue.avg_ticket_base"],
        )
        traffic_ratio = snapshot.traffic.monthly_day_traffic_index / snapshot.city_baseline_traffic_index
        add_calc(
            "loc.traffic_ratio",
            traffic_ratio,
            "客流指数相对倍数",
            unit="倍",
            caliber="点位月均天级客流指数 ÷ 城市基准客流指数（相对倍数，不是人数）",
            parents=["loc.traffic_index", "loc.city_baseline_traffic_index"],
        )
        traffic_factor = clamp(traffic_ratio ** shared["traffic_elasticity"], 0.55, 1.80)
        add_calc(
            "revenue.traffic_factor",
            traffic_factor,
            "客流因子",
            unit="倍",
            caliber="客流因子 = clamp((点位指数 ÷ 城市基准)^0.8, 0.55, 1.80)",
            parents=["loc.traffic_ratio"],
        )
        poi_count = snapshot.competition.category_poi_count_1000m
        same_brand = snapshot.competition.same_brand_count_1000m
        competition_factor = clamp(
            1 - shared["competition_penalty_per_poi"] * max(0, poi_count - shared["competition_base_pois"]),
            shared["competition_floor"],
            1.0,
        ) * clamp(1 - shared["same_brand_penalty"] * same_brand, shared["same_brand_floor"], 1.0)
        add_calc(
            "revenue.competition_factor",
            competition_factor,
            "竞争因子",
            unit="倍",
            caliber="竞争因子 = clamp(1 − 0.025 × max(0, 同类POI数 − 4), 0.65, 1.00) × clamp(1 − 0.05 × 同品牌数, 0.85, 1.00)",
            parents=["loc.competition_poi", "loc.same_brand"],
        )
        reachability_factor = clamp(
            shared["reachability_base"]
            + shared["reachability_weight"]
            * (snapshot.reachability.walk_10min_area_sqkm / shared["reachability_ref_area_sqkm"]),
            0.93,
            1.10,
        )
        add_calc(
            "revenue.reachability_factor",
            reachability_factor,
            "可达性因子",
            unit="倍",
            caliber="可达性因子 = clamp(0.90 + 0.10 × (步行10分钟面积 ÷ 0.5), 0.93, 1.10)",
            parents=["loc.walk_area"],
        )
        audience_tgi = snapshot.primary_tgi if snapshot.primary_tgi is not None else 1.0
        audience_factor = clamp(1 + shared["audience_tgi_weight"] * (audience_tgi - 1), 0.92, 1.10)
        add_calc(
            "revenue.audience_factor",
            audience_factor,
            "客群匹配因子",
            unit="倍",
            caliber="客群匹配因子 = clamp(1 + 0.08 × (TGI − 1), 0.92, 1.10)；TGI 不是百分比",
            parents=["loc.audience_tgi"],
        )
        if "conversion_adjust" in overrides:
            conversion_adjust = float(overrides["conversion_adjust"])
            add_user(
                "revenue.conversion_adjust",
                conversion_adjust,
                "进店率调整系数",
                unit="倍",
                caliber="用户覆盖的进店率调整系数",
            )
        else:
            conversion_adjust = float(shared["conversion_adjust"])
            add_assumption(
                "revenue.conversion_adjust",
                conversion_adjust,
                "进店率调整系数",
                source_name="cost_template:shared",
                unit="倍",
                caliber="默认 1.0 表示不额外调整进店转化；可覆盖",
                params={"key": "conversion_adjust"},
            )

        demand_customers = (
            benchmark_daily_customers
            * traffic_factor
            * competition_factor
            * reachability_factor
            * audience_factor
            * conversion_adjust
        )
        add_calc(
            "revenue.demand_customers",
            demand_customers,
            "需求侧预估日均客流",
            unit="单/日",
            caliber="需求侧预估日均客流 = 基准日均客流 × 客流因子 × 竞争因子 × 可达性因子 × 客群匹配因子 × 进店率调整系数",
            parents=[
                "revenue.benchmark_daily_customers",
                "revenue.traffic_factor",
                "revenue.competition_factor",
                "revenue.reachability_factor",
                "revenue.audience_factor",
                "revenue.conversion_adjust",
            ],
        )
        capacity_customers = scenario.area_sqm * float(cat["orders_per_sqm"])
        add_calc(
            "revenue.capacity_customers",
            capacity_customers,
            "面积产能上限（单/日）",
            unit="单/日",
            caliber="面积产能上限 = 面积 × 品类单位面积产能（单/㎡/日，示例假设）",
            parents=["scenario.area_sqm"],
            params={"orders_per_sqm": cat["orders_per_sqm"], "category": category},
        )
        capacity_capped = demand_customers > capacity_customers + 1e-9
        flags["capacity_capped"] = capacity_capped
        add_calc(
            "revenue.capacity_capped",
            1.0 if capacity_capped else 0.0,
            "是否触及面积产能上限",
            unit=None,
            caliber="需求侧预估客流是否超过面积产能上限；超过时中性营收按产能封顶",
            parents=["revenue.demand_customers", "revenue.capacity_customers"],
            value_text="是" if capacity_capped else "否",
        )
        demand_daily = demand_customers * avg_ticket
        capacity_daily = capacity_customers * avg_ticket
        add_calc(
            "revenue.demand_daily",
            demand_daily,
            "需求侧预估日营收",
            unit="元/日",
            caliber="需求侧日营收 = 需求侧预估日均客流 × 客单价",
            parents=["revenue.demand_customers", "revenue.avg_ticket"],
        )
        add_calc(
            "revenue.capacity_daily",
            capacity_daily,
            "产能上限日营收",
            unit="元/日",
            caliber="产能上限日营收 = 面积产能上限单量 × 客单价",
            parents=["revenue.capacity_customers", "revenue.avg_ticket"],
        )

        # ---------- 5. 变动成本率 ----------
        def resolve_ratio(
            key: str,
            override_name: str,
            template_value: float,
            label: str,
            caliber: str,
            source_key: str,
        ) -> float:
            if override_name in overrides:
                value = float(overrides[override_name])
                add_user(key, value, label, unit="比例", caliber=f"用户覆盖：{caliber}")
                return value
            add_assumption(
                key,
                template_value,
                label,
                source_name="cost_template:shared",
                unit="比例",
                caliber=caliber,
                params={"key": source_key},
            )
            return float(template_value)

        cogs_ratio = resolve_ratio(
            "rate.cogs",
            "cogs_ratio",
            float(cat["cogs_ratio"]),
            "原料成本率",
            "原料成本 ÷ 营收（示例参考值）",
            "cogs_ratio",
        )
        # 原料率来自品类模板而非 shared：修正来源标注
        if "cogs_ratio" not in overrides:
            rec = col.record("rate.cogs")
            rec.source_name = f"cost_template:{category}"
        platform_fee_ratio = resolve_ratio(
            "rate.platform_fee",
            "platform_fee_ratio",
            float(shared["platform_fee_ratio"]),
            "外卖/平台佣金率",
            "外卖及团购平台佣金 ÷ 营收（示例参考值）",
            "platform_fee_ratio",
        )
        brand_royalty_ratio = resolve_ratio(
            "rate.brand_royalty",
            "brand_royalty_ratio",
            float(shared["brand_royalty_ratio"]),
            "品牌抽成率",
            "品牌管理/抽成 ÷ 营收（示例参考值，实际以加盟合同为准）",
            "brand_royalty_ratio",
        )
        payment_fee_ratio = float(shared["payment_fee_ratio"])
        add_assumption(
            "rate.payment_fee",
            payment_fee_ratio,
            "支付手续费率",
            source_name="cost_template:shared",
            unit="比例",
            caliber="支付通道手续费 ÷ 营收（示例 0.6%）",
            params={"key": "payment_fee_ratio"},
        )
        misc_variable_ratio = float(shared["misc_variable_ratio"])
        add_assumption(
            "rate.misc_variable",
            misc_variable_ratio,
            "杂项变动费用率",
            source_name="cost_template:shared",
            unit="比例",
            caliber="包装耗材等杂项变动费用 ÷ 营收（示例 1%）",
            params={"key": "misc_variable_ratio"},
        )
        if "trustee_fee_ratio" in overrides:
            trustee_fee_ratio = float(overrides["trustee_fee_ratio"])
            add_user(
                "rate.trustee_fee",
                trustee_fee_ratio,
                "托管运营费率",
                unit="比例",
                caliber="用户覆盖的托管运营费率",
            )
        elif flags.get("investor"):
            trustee_fee_ratio = float(shared["trustee_fee_ratio_investor"])
            add_assumption(
                "rate.trustee_fee",
                trustee_fee_ratio,
                "托管运营费率",
                source_name="persona_rule:investor_trustee_fee",
                unit="比例",
                caliber="纯投资（托管）画像：按营收计提托管运营费（示例 8%，可覆盖）",
                params={"rule": "investor_trustee_fee"},
                confidence=0.8,
                is_sample=False,
                as_of=today,
            )
            applied_rule_specs.append(
                {
                    "rule_id": "investor_trustee_fee",
                    "description": "纯投资（托管）画像",
                    "effect": f"托管运营费按营收的 {trustee_fee_ratio:.1%} 计提",
                    "evidence_key": "rate.trustee_fee",
                }
            )
        else:
            trustee_fee_ratio = 0.0
            add_assumption(
                "rate.trustee_fee",
                0.0,
                "托管运营费率",
                source_name="cost_template:shared",
                unit="比例",
                caliber="非纯投资画像不单独计提托管运营费",
                params={"key": "trustee_fee_ratio_non_investor"},
            )
        social_insurance_rate = float(shared["social_insurance_rate"])
        add_assumption(
            "rate.social_insurance",
            social_insurance_rate,
            "社保公积金系数",
            source_name="cost_template:shared",
            unit="比例",
            caliber="按工资的 18% 估算社保等用工附加成本（示例假设）",
            params={"key": "social_insurance_rate"},
        )
        variable_rates = {
            "cogs": cogs_ratio,
            "platform_fee": platform_fee_ratio,
            "brand_royalty": brand_royalty_ratio,
            "payment_fee": payment_fee_ratio,
            "misc_variable": misc_variable_ratio,
            "trustee_fee": trustee_fee_ratio,
        }
        total_variable_ratio = sum(variable_rates.values())
        add_calc(
            "rate.total_variable",
            total_variable_ratio,
            "变动成本率合计",
            unit="比例",
            caliber="变动成本率 = 原料 + 平台佣金 + 品牌抽成 + 支付手续费 + 杂项变动 + 托管运营费",
            parents=[f"rate.{k}" for k in variable_rates],
        )
        contribution_margin_ratio = 1.0 - total_variable_ratio
        add_calc(
            "rate.contribution_margin",
            contribution_margin_ratio,
            "边际贡献率",
            unit="比例",
            caliber="边际贡献率 = 1 − 变动成本率合计",
            parents=["rate.total_variable"],
        )

        # ---------- 6. 一次性投入与固定成本 ----------
        def resolve_money(
            key: str,
            override_name: str,
            template_value: float,
            label: str,
            source_name: str,
            caliber: str,
            params: dict[str, Any] | None = None,
        ) -> float:
            if override_name in overrides:
                value = float(overrides[override_name])
                add_user(key, value, label, unit="元", caliber=f"用户覆盖：{caliber}")
                return value
            add_assumption(
                key,
                template_value,
                label,
                source_name=source_name,
                unit="元",
                caliber=caliber,
                params=params or {},
            )
            return float(template_value)

        franchise_fee = resolve_money(
            "onetime.franchise_fee",
            "franchise_fee",
            float(cat["franchise_fee"]),
            "加盟费",
            f"cost_template:{category}",
            "品牌加盟费（示例参考值，非真实报价）",
            {"key": "franchise_fee", "category": category},
        )
        deposit_fee = resolve_money(
            "onetime.deposit_fee",
            "deposit_fee",
            float(cat["deposit_fee"]),
            "品牌保证金",
            f"cost_template:{category}",
            "品牌保证金（示例参考值，通常可退但占用资金）",
            {"key": "deposit_fee", "category": category},
        )
        if "decoration_per_sqm" in overrides:
            decoration_per_sqm = float(overrides["decoration_per_sqm"])
            add_user(
                "onetime.decoration_per_sqm",
                decoration_per_sqm,
                "装修单价",
                unit="元/㎡",
                caliber="用户覆盖的装修单价",
            )
        else:
            decoration_per_sqm = float(st["decoration_per_sqm"])
            add_assumption(
                "onetime.decoration_per_sqm",
                decoration_per_sqm,
                "装修单价",
                source_name=f"cost_template:store_type:{scenario.store_type}",
                unit="元/㎡",
                caliber="按店型的示例装修单价（元/㎡，非真实报价）",
                params={"store_type": scenario.store_type, "key": "decoration_per_sqm"},
            )
        decoration = decoration_per_sqm * scenario.area_sqm
        add_calc(
            "onetime.decoration",
            decoration,
            "装修装饰",
            unit="元",
            caliber="装修装饰 = 装修单价 × 面积",
            parents=["onetime.decoration_per_sqm", "scenario.area_sqm"],
        )
        equipment = resolve_money(
            "onetime.equipment",
            "equipment",
            float(cat["equipment"]),
            "设备设施",
            f"cost_template:{category}",
            "厨房/吧台/收银等设备设施（示例参考值）",
            {"key": "equipment", "category": category},
        )
        first_stock = resolve_money(
            "onetime.first_stock",
            "first_stock",
            float(cat["first_stock"]),
            "首批原料/备货",
            f"cost_template:{category}",
            "首批原料与耗材备货（示例参考值）",
            {"key": "first_stock", "category": category},
        )
        license_training = resolve_money(
            "onetime.license_training",
            "license_training",
            float(shared["license_training"]),
            "证照/培训/设计",
            "cost_template:shared",
            "证照办理、培训与设计等（示例参考值）",
            {"key": "license_training"},
        )
        opening_marketing = resolve_money(
            "onetime.opening_marketing",
            "opening_marketing",
            float(st["opening_marketing"]),
            "开业营销",
            f"cost_template:store_type:{scenario.store_type}",
            "开业活动与营销物料（示例参考值）",
            {"key": "opening_marketing", "store_type": scenario.store_type},
        )

        # 房租
        if "monthly_rent" in overrides:
            monthly_rent = float(overrides["monthly_rent"])
            add_user(
                "monthly.rent",
                monthly_rent,
                "月房租",
                unit="元/月",
                caliber="用户覆盖的月房租（建议以真实租赁合同为准）",
            )
            rent_source = "user"
        elif snapshot.rent_per_sqm_sample is not None:
            monthly_rent = snapshot.rent_per_sqm_sample * scenario.area_sqm
            add_calc(
                "monthly.rent",
                monthly_rent,
                "月房租",
                unit="元/月",
                caliber="月房租 = 点位参考租金单价（示例） × 面积；非真实报价，请以实际租赁合同覆盖",
                parents=["loc.rent_per_sqm_sample", "scenario.area_sqm"],
                source_name="calc_service.resolve_rent",
                tool_name="restaurant_roi.calc_service",
            )
            rent_source = "sample"
        else:
            raise InputValidationError(
                "当前位置数据未提供租金参考（如 MCP 模式），请在方案参数中填写 monthly_rent（月房租）后再测算"
            )
        if "rent_deposit_months" in overrides:
            rent_deposit_months = float(overrides["rent_deposit_months"])
            add_user(
                "onetime.rent_deposit_months",
                rent_deposit_months,
                "房租押金月数",
                unit="月",
                caliber="用户覆盖的房租押金月数",
            )
        else:
            rent_deposit_months = float(st["rent_deposit_months"])
            add_assumption(
                "onetime.rent_deposit_months",
                rent_deposit_months,
                "房租押金月数",
                source_name=f"cost_template:store_type:{scenario.store_type}",
                unit="月",
                caliber="按店型的示例押金月数（商场店 2 个月、社区/街边 1 个月）",
                params={"store_type": scenario.store_type, "key": "rent_deposit_months"},
            )
        rent_deposit = monthly_rent * rent_deposit_months
        add_calc(
            "onetime.rent_deposit",
            rent_deposit,
            "房租押金",
            unit="元",
            caliber="房租押金 = 月房租 × 押金月数（通常可退但占用资金）",
            parents=["monthly.rent", "onetime.rent_deposit_months"],
        )

        # 物业费
        if "property_fee" in overrides:
            property_fee = float(overrides["property_fee"])
            add_user("monthly.property_fee", property_fee, "物业费", unit="元/月", caliber="用户覆盖的月物业费")
        else:
            if snapshot.property_fee_per_sqm_sample is not None:
                property_per_sqm = snapshot.property_fee_per_sqm_sample
                prop_parent = "loc.property_fee_per_sqm_sample"
                prop_source = ("computed", None)
            else:
                prop_parent = "monthly.property_fee_per_sqm"
                add_assumption(
                    "monthly.property_fee_per_sqm",
                    float(st["property_fee_per_sqm"]),
                    "物业费单价",
                    source_name=f"cost_template:store_type:{scenario.store_type}",
                    unit="元/㎡/月",
                    caliber="按店型的示例物业费单价",
                    params={"store_type": scenario.store_type, "key": "property_fee_per_sqm"},
                )
                property_per_sqm = float(st["property_fee_per_sqm"])
                prop_source = ("assumption", None)
            property_fee = property_per_sqm * scenario.area_sqm
            add_calc(
                "monthly.property_fee",
                property_fee,
                "物业费",
                unit="元/月",
                caliber="物业费 = 物业费单价 × 面积",
                parents=[prop_parent, "scenario.area_sqm"],
                source_name="calc_service.resolve_property_fee",
                tool_name="restaurant_roi.calc_service",
            )

        # 人力
        base_staff = int(
            clamp(
                math.ceil(scenario.area_sqm / float(cat["area_per_staff"])),
                int(cat["min_staff"]),
                int(cat["max_staff"]),
            )
        )
        add_calc(
            "monthly.staff_count_base",
            base_staff,
            "基础员工数（按面积）",
            unit="人",
            caliber="基础员工数 = clamp(ceil(面积 ÷ 品类人均面积), 品类最少人数, 品类最多人数)",
            parents=["scenario.area_sqm"],
            params={"area_per_staff": cat["area_per_staff"], "min_staff": cat["min_staff"], "max_staff": cat["max_staff"]},
        )
        if "staff_count" in overrides:
            staff_count = int(overrides["staff_count"])
            add_user("monthly.staff_count", staff_count, "员工数（用户覆盖）", unit="人", caliber="用户覆盖的员工人数")
        elif flags.get("full_time") and base_staff > 1:
            staff_count = base_staff - 1
            add_assumption(
                "persona.full_time.staff_reduction",
                1,
                "全职在店核减员工数",
                source_name="persona_rule:full_time_staff_reduction",
                unit="人",
                caliber="店主全职在店可顶岗 1 名员工（模型假设，未计店主本人机会成本；可覆盖 staff_count）",
                params={"rule": "full_time_staff_reduction"},
                confidence=0.8,
                is_sample=False,
                as_of=today,
            )
            add_calc(
                "monthly.staff_count",
                staff_count,
                "员工数（画像调整后）",
                unit="人",
                caliber="员工数 = 基础员工数 − 1（全职在店店主顶岗）",
                parents=["monthly.staff_count_base", "persona.full_time.staff_reduction"],
            )
            applied_rule_specs.append(
                {
                    "rule_id": "full_time_staff_reduction",
                    "description": "全职在店画像",
                    "effect": "按店主顶岗核减 1 名员工工资（未计店主机会成本）",
                    "evidence_key": "persona.full_time.staff_reduction",
                }
            )
        else:
            staff_count = base_staff
            add_calc(
                "monthly.staff_count",
                staff_count,
                "员工数",
                unit="人",
                caliber="员工数 = 基础员工数",
                parents=["monthly.staff_count_base"],
            )
        if "staff_wage" in overrides:
            staff_wage = float(overrides["staff_wage"])
            add_user("monthly.staff_wage", staff_wage, "员工月工资", unit="元/人/月", caliber="用户覆盖的员工月工资")
        else:
            staff_wage = float(cat["staff_wage"])
            add_assumption(
                "monthly.staff_wage",
                staff_wage,
                "员工月工资",
                source_name=f"cost_template:{category}",
                unit="元/人/月",
                caliber="品类示例月工资（未含社保，社保另按系数计）",
                params={"category": category, "key": "staff_wage"},
            )
        labor = staff_count * staff_wage * (1 + social_insurance_rate)
        add_calc(
            "monthly.labor",
            labor,
            "人力成本",
            unit="元/月",
            caliber="人力成本 = 员工数 × 月工资 × (1 + 社保系数 18%)",
            parents=["monthly.staff_count", "monthly.staff_wage", "rate.social_insurance"],
        )
        if "utilities_monthly" in overrides:
            utilities = float(overrides["utilities_monthly"])
            add_user("monthly.utilities", utilities, "水电燃气", unit="元/月", caliber="用户覆盖的月水电燃气费")
        else:
            utilities = max(float(cat["utility_min"]), float(cat["utility_per_sqm"]) * scenario.area_sqm)
            add_assumption(
                "monthly.utilities",
                utilities,
                "水电燃气",
                source_name=f"cost_template:{category}",
                unit="元/月",
                caliber="水电燃气 = max(保底, 单位面积能耗 × 面积)（示例假设）",
                params={
                    "category": category,
                    "area_sqm": scenario.area_sqm,
                    "utility_per_sqm": cat["utility_per_sqm"],
                    "utility_min": cat["utility_min"],
                },
            )
        marketing_fixed = resolve_money(
            "monthly.marketing",
            "marketing_fixed",
            float(st["marketing_fixed"]),
            "固定营销推广",
            f"cost_template:store_type:{scenario.store_type}",
            "每月固定营销推广费用（示例参考值）",
            {"key": "marketing_fixed", "store_type": scenario.store_type},
        )
        insurance_misc = resolve_money(
            "monthly.insurance_misc",
            "insurance_misc",
            float(shared["insurance_misc_monthly"]),
            "保险及杂费",
            "cost_template:shared",
            "保险、办公杂费等固定支出（示例参考值）",
            {"key": "insurance_misc_monthly"},
        )
        brand_fixed = resolve_money(
            "monthly.brand_fixed",
            "brand_fixed_fee",
            float(shared["brand_fixed_fee_monthly"]),
            "品牌固定管理费",
            "cost_template:shared",
            "品牌固定管理费（默认 0，若合同有固定月费请覆盖）",
            {"key": "brand_fixed_fee_monthly"},
        )
        if "supervisor_fee" in overrides:
            supervisor_fee = float(overrides["supervisor_fee"])
            add_user("monthly.supervisor_fee", supervisor_fee, "督导/巡店费用", unit="元/月", caliber="用户覆盖的督导/巡店费用")
        elif flags.get("investor"):
            supervisor_fee = float(shared["supervisor_fee_investor"])
            add_assumption(
                "monthly.supervisor_fee",
                supervisor_fee,
                "督导/巡店费用",
                source_name="persona_rule:investor_supervisor_fee",
                unit="元/月",
                caliber="纯投资（托管）画像：新增督导/巡店固定费用（示例 1,500 元/月，可覆盖）",
                params={"rule": "investor_supervisor_fee"},
                confidence=0.8,
                is_sample=False,
                as_of=today,
            )
            applied_rule_specs.append(
                {
                    "rule_id": "investor_supervisor_fee",
                    "description": "纯投资（托管）画像",
                    "effect": f"新增督导/巡店固定费用 {supervisor_fee:,.0f} 元/月",
                    "evidence_key": "monthly.supervisor_fee",
                }
            )
        else:
            supervisor_fee = 0.0
            add_assumption(
                "monthly.supervisor_fee",
                0.0,
                "督导/巡店费用",
                source_name="cost_template:shared",
                unit="元/月",
                caliber="非纯投资画像不单独计提督导费",
                params={"key": "supervisor_fee_non_investor"},
            )

        fixed_costs = {
            "rent": monthly_rent,
            "property_fee": property_fee,
            "labor": labor,
            "utilities": utilities,
            "marketing": marketing_fixed,
            "insurance_misc": insurance_misc,
            "brand_fixed": brand_fixed,
            "supervisor_fee": supervisor_fee,
        }
        fixed_cash = sum(fixed_costs.values())
        fixed_parents = [
            "monthly.rent",
            "monthly.property_fee",
            "monthly.labor",
            "monthly.utilities",
            "monthly.marketing",
            "monthly.insurance_misc",
            "monthly.brand_fixed",
            "monthly.supervisor_fee",
        ]
        add_calc(
            "monthly.fixed_cash",
            fixed_cash,
            "月固定现金成本合计",
            unit="元/月",
            caliber="月固定现金成本 = 房租 + 物业费 + 人力 + 水电燃气 + 固定营销 + 保险杂费 + 品牌固定管理费 + 督导费（不含折旧）",
            parents=fixed_parents,
        )
        depreciation_years = float(shared["depreciation_years"])
        depreciation = (decoration + equipment) / (depreciation_years * 12)
        add_calc(
            "monthly.depreciation",
            depreciation,
            "月折旧摊销",
            unit="元/月",
            caliber="月折旧摊销 = (装修装饰 + 设备设施) ÷ 折旧年限(5年) ÷ 12（直线法）",
            parents=["onetime.decoration", "onetime.equipment"],
            params={"depreciation_years": depreciation_years},
        )
        monthly_fixed_total = fixed_cash + depreciation
        add_calc(
            "monthly.fixed_total",
            monthly_fixed_total,
            "月固定成本合计（含折旧）",
            unit="元/月",
            caliber="月固定成本（会计口径） = 月固定现金成本 + 月折旧摊销",
            parents=["monthly.fixed_cash", "monthly.depreciation"],
        )

        # ---------- 7. 流动资金预留月数（画像适配） ----------
        base_reserve = float(shared["base_reserve_months"])
        add_assumption(
            "budget.reserve_months_base",
            base_reserve,
            "基础流动资金预留月数",
            source_name="cost_template:shared",
            unit="月",
            caliber="基础流动资金预留 3 个月固定现金成本（示例假设）",
            params={"key": "base_reserve_months"},
        )
        if "working_capital_months" in overrides:
            reserve_months = float(overrides["working_capital_months"])
            add_user(
                "budget.reserve_months",
                reserve_months,
                "流动资金预留月数（用户覆盖）",
                unit="月",
                caliber="用户覆盖的流动资金预留月数",
            )
        else:
            reserve_months = base_reserve
            reserve_parents = ["budget.reserve_months_base"]
            if flags.get("first_timer"):
                extra = float(shared["first_timer_extra_reserve_months"])
                reserve_months += extra
                add_assumption(
                    "persona.first_timer.reserve_months",
                    extra,
                    "首次开店追加流动资金月数",
                    source_name="persona_rule:first_timer_reserve",
                    unit="月",
                    caliber="首次开店画像：追加 1 个月流动资金预留（更保守的现金缓冲）",
                    params={"rule": "first_timer_reserve"},
                    confidence=0.8,
                    is_sample=False,
                    as_of=today,
                )
                reserve_parents.append("persona.first_timer.reserve_months")
                applied_rule_specs.append(
                    {
                        "rule_id": "first_timer_reserve",
                        "description": "首次开店画像",
                        "effect": "流动资金预留月数 +1（更保守的现金缓冲）",
                        "evidence_key": "persona.first_timer.reserve_months",
                    }
                )
            if flags.get("conservative"):
                extra = float(shared["conservative_extra_reserve_months"])
                reserve_months += extra
                add_assumption(
                    "persona.conservative.reserve_months",
                    extra,
                    "保守型追加流动资金月数",
                    source_name="persona_rule:conservative_reserve",
                    unit="月",
                    caliber="保守型画像：追加 1 个月流动资金预留",
                    params={"rule": "conservative_reserve"},
                    confidence=0.8,
                    is_sample=False,
                    as_of=today,
                )
                add_assumption(
                    "persona.conservative.threshold",
                    math.ceil(80),
                    "保守型判定阈值（综合分）",
                    source_name="persona_rule:conservative_threshold",
                    unit="分",
                    caliber="保守型画像：综合分 ≥80 才判定为『值得进一步实地考察』，≥60 为『谨慎评估』",
                    params={"rule": "conservative_threshold"},
                    confidence=0.8,
                    is_sample=False,
                    as_of=today,
                )
                reserve_parents.append("persona.conservative.reserve_months")
                applied_rule_specs.append(
                    {
                        "rule_id": "conservative_reserve",
                        "description": "保守型画像",
                        "effect": "流动资金预留月数 +1，并提高综合判定阈值（≥80 才『值得进一步考察』）",
                        "evidence_key": "persona.conservative.reserve_months",
                    }
                )
            add_calc(
                "budget.reserve_months",
                reserve_months,
                "流动资金预留月数",
                unit="月",
                caliber="流动资金预留月数 = 基础 3 个月 + 首次开店 1 个月 + 保守型 1 个月（可由用户覆盖）",
                parents=reserve_parents,
                source_name="calc_service.resolve_reserve",
                tool_name="restaurant_roi.calc_service",
            )
        working_capital = fixed_cash * reserve_months
        add_calc(
            "onetime.working_capital",
            working_capital,
            "流动资金储备",
            unit="元",
            caliber="流动资金储备 = 月固定现金成本 × 预留月数",
            parents=["monthly.fixed_cash", "budget.reserve_months"],
        )

        # ---------- 8. 组装 FinanceInputs → 纯函数计算 ----------
        scenario_cfgs = [
            ScenarioConfig(
                key=key,
                label=c["label"],
                revenue_multiplier=c["revenue_multiplier"],
                variable_cost_delta_pp=c["variable_cost_delta_pp"],
                fixed_cost_multiplier=c["fixed_cost_multiplier"],
            )
            for key, c in templates["scenario_config"].items()
        ]
        tornado_cfgs = [DriverConfig(**d) for d in templates["tornado_drivers"]]
        onetime_items = {
            "franchise_fee": franchise_fee,
            "deposit_fee": deposit_fee,
            "decoration": decoration,
            "equipment": equipment,
            "first_stock": first_stock,
            "license_training": license_training,
            "opening_marketing": opening_marketing,
            "rent_deposit": rent_deposit,
        }
        inputs = FinanceInputs(
            area_sqm=scenario.area_sqm,
            budget=scenario.budget,
            operating_days_per_month=operating_days,
            avg_ticket=avg_ticket,
            demand_daily_customers=demand_customers,
            capacity_daily_customers=capacity_customers,
            fixed_costs=fixed_costs,
            depreciation=depreciation,
            variable_rates=variable_rates,
            onetime_items=onetime_items,
            working_capital_reserve_months=reserve_months,
            rent_deposit_months=rent_deposit_months,
            risk_preference=profile_norm["risk_preference"],
            location_score=location_scores["total"],
            traffic_elasticity=float(shared["traffic_elasticity"]),
            is_sample=overall_is_sample,
            flags=flags,
            scenario_configs=scenario_cfgs,
            tornado_drivers=tornado_cfgs,
        )
        try:
            fin = compute_plan(inputs)
        except ValueError as exc:
            raise InputValidationError(str(exc)) from exc

        # ---------- 9. 记录财务输出证据 ----------
        onetime_parent_keys = [f"onetime.{k}" for k in onetime_items.keys()] + ["onetime.working_capital"]
        add_calc(
            "onetime.total",
            fin.total_initial,
            "一次性总投入",
            unit="元",
            caliber="一次性总投入 = 加盟费 + 保证金 + 装修装饰 + 设备设施 + 首批原料 + 证照培训 + 开业营销 + 房租押金 + 流动资金储备",
            parents=onetime_parent_keys,
        )
        add_calc(
            "onetime.recoverable",
            fin.recoverable_initial,
            "可回收/可动用投入",
            unit="元",
            caliber="可回收部分 = 品牌保证金 + 房租押金 + 流动资金储备（保证金/押金以合同可退为前提）",
            parents=["onetime.deposit_fee", "onetime.rent_deposit", "onetime.working_capital"],
        )
        add_calc(
            "onetime.sunk",
            fin.sunk_investment,
            "沉没投入",
            unit="元",
            caliber="沉没投入 = 一次性总投入 − 可回收/可动用部分",
            parents=["onetime.total", "onetime.recoverable"],
        )

        neutral = fin.neutral
        optimistic = fin.optimistic
        pessimistic = fin.pessimistic

        add_calc(
            "revenue.neutral_daily",
            neutral.daily_revenue,
            "中性日营收",
            unit="元/日",
            caliber="中性日营收 = min(需求侧预估日均客流, 面积产能上限) × 客单价",
            parents=["revenue.demand_daily", "revenue.capacity_daily", "revenue.avg_ticket"],
            params={"capacity_capped": neutral.capacity_capped},
        )
        add_calc(
            "revenue.neutral_monthly",
            neutral.monthly_revenue,
            "中性月营收",
            unit="元/月",
            caliber="中性月营收 = 中性日营收 × 月营业天数",
            parents=["revenue.neutral_daily", "revenue.operating_days"],
        )
        add_calc(
            "profit.monthly_cashflow",
            neutral.monthly_cashflow,
            "中性月经营净现金流",
            unit="元/月",
            caliber="月经营净现金流 = 月营收 × 边际贡献率 − 月固定现金成本（不含折旧，现金口径）",
            parents=["revenue.neutral_monthly", "rate.contribution_margin", "monthly.fixed_cash"],
            value_text="无法覆盖固定现金成本" if neutral.monthly_cashflow <= 0 else None,
        )
        add_calc(
            "profit.monthly_accounting",
            neutral.monthly_profit,
            "中性月净利润（会计口径）",
            unit="元/月",
            caliber="月净利润（会计口径） = 月经营净现金流 − 月折旧摊销",
            parents=["profit.monthly_cashflow", "monthly.depreciation"],
        )
        add_calc(
            "profit.margin_accounting",
            neutral.profit_margin,
            "净利率（会计口径）",
            unit="比例",
            caliber="净利率 = 月净利润 ÷ 中性月营收",
            parents=["profit.monthly_accounting", "revenue.neutral_monthly"],
        )
        payback = neutral.payback_months
        add_calc(
            "payback.months",
            payback,
            "中性回本周期",
            unit="月",
            caliber="回本周期 = 一次性总投入 ÷ 中性月经营净现金流；月净现金流 ≤ 0 时记为无法回本",
            parents=["onetime.total", "profit.monthly_cashflow"],
            value_text="无法回本" if payback is None else None,
        )
        add_calc(
            "payback.month_ceil",
            fin.profitability["payback_month_ceil"],
            "回本所需整月数",
            unit="月",
            caliber="回本所需整月数 = ceil(回本周期)",
            parents=["payback.months"],
            value_text="无法回本" if fin.profitability["payback_month_ceil"] is None else None,
        )
        add_calc(
            "payback.years",
            fin.profitability["payback_years"],
            "中性回本周期（年）",
            unit="年",
            caliber="回本周期（年） = 回本周期（月） ÷ 12",
            parents=["payback.months"],
            value_text="无法回本" if fin.profitability["payback_years"] is None else None,
        )
        add_calc(
            "roi.annual",
            fin.profitability["annual_roi"],
            "年化投资回报率（会计口径）",
            unit="比例",
            caliber="年化 ROI = 中性月净利润（会计口径） × 12 ÷ 一次性总投入",
            parents=["profit.monthly_accounting", "onetime.total"],
        )
        add_calc(
            "revenue.sales_per_sqm_month",
            fin.profitability["sales_per_sqm_month"],
            "月坪效",
            unit="元/㎡/月",
            caliber="坪效 = 中性月营收 ÷ 面积",
            parents=["revenue.neutral_monthly", "scenario.area_sqm"],
        )
        add_calc(
            "profit.cumulative_12m",
            fin.profitability["cumulative_12m"],
            "12个月累计经营净现金流",
            unit="元",
            caliber="12 个月累计经营净现金流 = 中性月经营净现金流 × 12（线性简化，不含季节波动）",
            parents=["profit.monthly_cashflow"],
        )
        add_calc(
            "profit.cumulative_24m",
            fin.profitability["cumulative_24m"],
            "24个月累计经营净现金流",
            unit="元",
            caliber="24 个月累计经营净现金流 = 中性月经营净现金流 × 24（线性简化，不含季节波动）",
            parents=["profit.monthly_cashflow"],
        )

        sens_parents = [
            "revenue.demand_customers",
            "revenue.capacity_customers",
            "revenue.avg_ticket",
            "revenue.operating_days",
            "rate.total_variable",
            "monthly.fixed_cash",
            "onetime.total",
        ]
        for key, outcome, desc in [
            ("optimistic", optimistic, "乐观情景：营收乘数 1.18、变动成本率 −1.0pp、固定现金成本 ×0.98"),
            ("pessimistic", pessimistic, "悲观情景：营收乘数 0.80、变动成本率 +3.0pp、固定现金成本 ×1.05"),
        ]:
            add_calc(
                f"sens.{key}.daily_revenue",
                outcome.daily_revenue,
                f"{outcome.label}日营收",
                unit="元/日",
                caliber=f"{desc}；日营收 = min(需求客流×营收乘数, 产能上限) × 客单价",
                parents=sens_parents,
            )
            add_calc(
                f"sens.{key}.monthly_revenue",
                outcome.monthly_revenue,
                f"{outcome.label}月营收",
                unit="元/月",
                caliber=f"{desc}；月营收 = 日营收 × 月营业天数",
                parents=[f"sens.{key}.daily_revenue", "revenue.operating_days"],
            )
            add_calc(
                f"sens.{key}.contribution_margin",
                outcome.contribution_margin_ratio,
                f"{outcome.label}边际贡献率",
                unit="比例",
                caliber=f"{desc}；边际贡献率 = 1 − (变动成本率 + 情景调整)",
                parents=["rate.total_variable"],
            )
            add_calc(
                f"sens.{key}.monthly_cashflow",
                outcome.monthly_cashflow,
                f"{outcome.label}月经营净现金流",
                unit="元/月",
                caliber=f"{desc}；月经营净现金流 = 月营收 × 边际贡献率 − 固定现金成本×情景乘数",
                parents=[f"sens.{key}.monthly_revenue", f"sens.{key}.contribution_margin", "monthly.fixed_cash"],
            )
            add_calc(
                f"sens.{key}.monthly_profit",
                outcome.monthly_profit,
                f"{outcome.label}月净利润",
                unit="元/月",
                caliber=f"{desc}；月净利润 = 月经营净现金流 − 月折旧摊销",
                parents=[f"sens.{key}.monthly_cashflow", "monthly.depreciation"],
            )
            add_calc(
                f"sens.{key}.profit_margin",
                outcome.profit_margin,
                f"{outcome.label}净利率",
                unit="比例",
                caliber=f"{desc}；净利率 = 月净利润 ÷ 月营收",
                parents=[f"sens.{key}.monthly_profit", f"sens.{key}.monthly_revenue"],
            )
            add_calc(
                f"sens.{key}.payback",
                outcome.payback_months,
                f"{outcome.label}回本周期",
                unit="月",
                caliber=f"{desc}；回本周期 = 一次性总投入 ÷ 情景月经营净现金流",
                parents=["onetime.total", f"sens.{key}.monthly_cashflow"],
                value_text="无法回本" if outcome.payback_months is None else None,
            )

        add_calc(
            "breakeven.monthly_accounting",
            fin.breakeven["monthly_accounting"],
            "会计盈亏平衡月营收",
            unit="元/月",
            caliber="会计盈亏平衡月营收 = 月固定成本（含折旧） ÷ 边际贡献率",
            parents=["monthly.fixed_total", "rate.contribution_margin"],
        )
        add_calc(
            "breakeven.daily_accounting",
            fin.breakeven["daily_accounting"],
            "会计盈亏平衡日营收",
            unit="元/日",
            caliber="会计盈亏平衡日营收 = 会计盈亏平衡月营收 ÷ 月营业天数",
            parents=["breakeven.monthly_accounting", "revenue.operating_days"],
        )
        add_calc(
            "breakeven.daily_customers_accounting",
            fin.breakeven["daily_customers_accounting"],
            "盈亏平衡日均单量",
            unit="单/日",
            caliber="盈亏平衡日均单量 = 盈亏平衡日营收 ÷ 客单价",
            parents=["breakeven.daily_accounting", "revenue.avg_ticket"],
        )
        add_calc(
            "breakeven.monthly_cash",
            fin.breakeven["monthly_cash"],
            "现金盈亏平衡月营收",
            unit="元/月",
            caliber="现金盈亏平衡月营收 = 月固定现金成本（不含折旧） ÷ 边际贡献率",
            parents=["monthly.fixed_cash", "rate.contribution_margin"],
        )
        add_calc(
            "breakeven.daily_cash",
            fin.breakeven["daily_cash"],
            "现金盈亏平衡日营收",
            unit="元/日",
            caliber="现金盈亏平衡日营收 = 现金盈亏平衡月营收 ÷ 月营业天数",
            parents=["breakeven.monthly_cash", "revenue.operating_days"],
        )

        add_calc(
            "budget.remaining",
            fin.budget["remaining"],
            "预算剩余",
            unit="元",
            caliber="预算剩余 = 预算 − 一次性总投入（可为负）",
            parents=["scenario.budget", "onetime.total"],
        )
        add_calc(
            "budget.gap",
            fin.budget["gap"],
            "预算缺口",
            unit="元",
            caliber="预算缺口 = max(0, 一次性总投入 − 预算)",
            parents=["scenario.budget", "onetime.total"],
        )
        add_calc(
            "budget.utilization",
            fin.budget["utilization"],
            "预算占用率",
            unit="比例",
            caliber="预算占用率 = 一次性总投入 ÷ 预算",
            parents=["onetime.total", "scenario.budget"],
        )

        for item in fin.sensitivity["tornado"]:
            key = item["key"]
            label = item["label"]
            low_pb = item["low_payback"]
            high_pb = item["high_payback"]
            add_calc(
                f"tornado.{key}.low_payback",
                low_pb,
                f"单因素-{label}（下限）回本周期",
                unit="月",
                caliber=f"单因素敏感性：{label} {item['range_label']} 下限，其余参数保持中性；无法回本按 120 个月计入影响排序",
                parents=["payback.months", "onetime.total", "revenue.neutral_monthly"],
                params={"driver": key, "param": item["low_param"]},
                value_text="无法回本" if low_pb is None else None,
            )
            add_calc(
                f"tornado.{key}.high_payback",
                high_pb,
                f"单因素-{label}（上限）回本周期",
                unit="月",
                caliber=f"单因素敏感性：{label} {item['range_label']} 上限，其余参数保持中性；无法回本按 120 个月计入影响排序",
                parents=["payback.months", "onetime.total", "revenue.neutral_monthly"],
                params={"driver": key, "param": item["high_param"]},
                value_text="无法回本" if high_pb is None else None,
            )
            add_calc(
                f"tornado.{key}.impact",
                item["impact_months"],
                f"单因素-{label}回本影响幅度",
                unit="月",
                caliber="影响幅度 = |上限回本周期 − 下限回本周期|（无法回本按 120 个月计）",
                parents=[f"tornado.{key}.low_payback", f"tornado.{key}.high_payback"],
            )

        add_calc(
            "score.payback",
            next(c["score"] for c in fin.scores["components"] if c["key"] == "payback"),
            "评分-回本周期",
            unit="分",
            caliber="回本周期得分：≤12月=100；12–24月线性 100→70；24–36月 70→40；36–48月 40→15；48–60月 15→0；无法回本=0",
            parents=["payback.months"],
        )
        add_calc(
            "score.profit",
            next(c["score"] for c in fin.scores["components"] if c["key"] == "profit"),
            "评分-盈利质量",
            unit="分",
            caliber="盈利质量得分：净利率 ≤0=0；0–10% 线性 0→60；10–20% 线性 60→100；≥20%=100",
            parents=["profit.margin_accounting"],
        )
        add_calc(
            "score.budget",
            next(c["score"] for c in fin.scores["components"] if c["key"] == "budget"),
            "评分-预算匹配",
            unit="分",
            caliber="预算匹配得分：预算占用 ≤90%=100；90–100% 线性 100→85；超预算 ≤10%=60；≤25%=30；>25%=0",
            parents=["onetime.total", "scenario.budget"],
        )
        add_calc(
            "score.location",
            next(c["score"] for c in fin.scores["components"] if c["key"] == "location"),
            "评分-位置条件",
            unit="分",
            caliber="位置条件得分 = 位置综合分",
            parents=["loc.score.total"],
        )
        add_calc(
            "score.resilience",
            next(c["score"] for c in fin.scores["components"] if c["key"] == "resilience"),
            "评分-抗风险能力",
            unit="分",
            caliber="抗风险得分：悲观情景现金流 ≤0=5；悲观回本 ≤24月=100；24–36月=75；36–48月=50；>48月=25；无法回本=10",
            parents=["sens.pessimistic.monthly_cashflow", "sens.pessimistic.payback"],
        )
        add_calc(
            "score.total",
            fin.scores["total"],
            "综合评分",
            unit="分",
            caliber="综合评分 = 0.35×回本分 + 0.20×盈利质量分 + 0.15×预算匹配分 + 0.15×位置分 + 0.15×抗风险分（权重固定）",
            parents=["score.payback", "score.profit", "score.budget", "score.location", "score.resilience"],
        )
        add_assumption(
            "verdict.threshold_high",
            fin.scores["threshold_high"],
            "判定阈值（值得进一步实地考察）",
            source_name="finance.risk_thresholds",
            unit="分",
            caliber="按风险偏好设定的综合分阈值：≥高阈值→值得进一步实地考察；≥低阈值→谨慎评估；否则暂不建议",
            params={"risk_preference": profile_norm["risk_preference"]},
            confidence=0.9,
            is_sample=False,
            as_of=today,
        )
        add_assumption(
            "verdict.threshold_low",
            fin.scores["threshold_low"],
            "判定阈值（谨慎评估）",
            source_name="finance.risk_thresholds",
            unit="分",
            caliber="按风险偏好设定的综合分阈值：≥高阈值→值得进一步实地考察；≥低阈值→谨慎评估；否则暂不建议",
            params={"risk_preference": profile_norm["risk_preference"]},
            confidence=0.9,
            is_sample=False,
            as_of=today,
        )
        for outcome in fin.scenarios:
            cfg_text = (
                f"营收乘数 {outcome.revenue_multiplier:.2f}；变动成本率调整 "
                f"{outcome.variable_cost_delta_pp * 100:+.1f}pp；固定现金成本乘数 {outcome.fixed_cost_multiplier:.2f}"
            )
            add_assumption(
                f"sens.{outcome.key}.config",
                cfg_text,
                f"{outcome.label}情景压力假设",
                source_name="cost_template:scenario_config",
                unit=None,
                text=True,
                caliber="情景压力假设（示例参数）：营收乘数作用于需求侧客流，变动成本率调整按百分点叠加，固定现金成本乘数作用于月固定现金成本（不含折旧）",
                params={
                    "scenario": outcome.key,
                    "revenue_multiplier": outcome.revenue_multiplier,
                    "variable_cost_delta_pp": outcome.variable_cost_delta_pp,
                    "fixed_cost_multiplier": outcome.fixed_cost_multiplier,
                },
            )

        # ---------- 10. 组装结果 ----------
        metric_map = col.metric_map()
        evidence_map = col.key_to_eid()
        evidence_index = col.to_index()

        def attach_eid(flag: dict[str, Any]) -> dict[str, Any]:
            out = dict(flag)
            mk = out.get("metric_key")
            out["evidence_id"] = metric_map.get(mk, {}).get("evidence_id") if mk else None
            return out

        risks_with_eid = [attach_eid(r.model_dump()) for r in fin.risks]
        applied_rules = [
            {
                "rule_id": spec["rule_id"],
                "description": spec["description"],
                "effect": spec["effect"],
                "evidence_id": col.id(spec["evidence_key"]),
            }
            for spec in applied_rule_specs
            if col.has(spec["evidence_key"])
        ]

        result: dict[str, Any] = {
            "meta": {
                "engine_version": self.engine_version,
                "generated_at": calc_ts,
                "data_mode": snapshot.data_mode,
                "data_label": "示例/模拟数据" if snapshot.is_sample else "云睿 MCP 查询数据",
                "is_sample": overall_is_sample,
                "cost_template_is_sample": True,
                "location_is_sample": snapshot.is_sample,
                "location_provider": self.location.info(),
                "disclaimer": REPORT_DISCLAIMER,
                "evidence_counts": col.summary_counts(),
            },
            "inputs": {
                "city": scenario.city,
                "site_id": scenario.site_id,
                "site_name": snapshot.name,
                "store_type": scenario.store_type,
                "category": category,
                "brand": scenario.brand,
                "area_sqm": scenario.area_sqm,
                "budget": scenario.budget,
                "overrides": overrides,
                "resolved": {
                    "monthly_rent": monthly_rent,
                    "property_fee": property_fee,
                    "avg_ticket": avg_ticket,
                    "conversion_adjust": conversion_adjust,
                    "cogs_ratio": cogs_ratio,
                    "staff_count": staff_count,
                    "staff_wage": staff_wage,
                    "marketing_fixed": marketing_fixed,
                    "working_capital_months": reserve_months,
                    "franchise_fee": franchise_fee,
                    "deposit_fee": deposit_fee,
                    "decoration_per_sqm": decoration_per_sqm,
                    "equipment": equipment,
                    "first_stock": first_stock,
                    "opening_marketing": opening_marketing,
                    "license_training": license_training,
                    "rent_deposit_months": rent_deposit_months,
                    "utilities_monthly": utilities,
                    "insurance_misc": insurance_misc,
                    "brand_fixed_fee": brand_fixed,
                    "brand_royalty_ratio": brand_royalty_ratio,
                    "platform_fee_ratio": platform_fee_ratio,
                    "trustee_fee_ratio": trustee_fee_ratio,
                    "supervisor_fee": supervisor_fee,
                    "operating_days_per_month": operating_days,
                },
            },
            "location": {
                **snapshot.model_dump(),
                "location_scores": location_scores,
                "label": "示例/模拟数据" if snapshot.is_sample else "云睿 MCP 查询数据",
            },
            "onetime": {
                "items": [
                    {
                        **item.model_dump(),
                        "evidence_id": evidence_map[f"onetime.{item.key}"],
                    }
                    for item in fin.onetime_items
                ],
                "total": fin.total_initial,
                "total_evidence_id": evidence_map["onetime.total"],
                "recoverable": fin.recoverable_initial,
                "recoverable_evidence_id": evidence_map["onetime.recoverable"],
                "sunk": fin.sunk_investment,
                "sunk_evidence_id": evidence_map["onetime.sunk"],
            },
            "monthly_costs": {
                "fixed_items": [
                    {
                        **item.model_dump(),
                        "evidence_id": evidence_map[f"monthly.{item.key}"],
                    }
                    for item in fin.fixed_items
                ],
                "variable_items": [
                    {
                        **item.model_dump(),
                        "evidence_id": evidence_map[f"rate.{item.key}"],
                    }
                    for item in fin.variable_items
                ],
                "fixed_cash": fin.fixed_cash,
                "fixed_cash_evidence_id": evidence_map["monthly.fixed_cash"],
                "depreciation": fin.depreciation,
                "depreciation_evidence_id": evidence_map["monthly.depreciation"],
                "fixed_total": fin.monthly_fixed_total,
                "fixed_total_evidence_id": evidence_map["monthly.fixed_total"],
                "variable_ratio": fin.variable_ratio,
                "variable_ratio_evidence_id": evidence_map["rate.total_variable"],
                "contribution_margin_ratio": fin.contribution_margin_ratio,
                "contribution_margin_evidence_id": evidence_map["rate.contribution_margin"],
            },
            "revenue": {
                "avg_ticket": avg_ticket,
                "avg_ticket_evidence_id": evidence_map["revenue.avg_ticket"],
                "benchmark_daily_revenue": benchmark_daily_revenue,
                "demand_daily_customers": demand_customers,
                "capacity_daily_customers": capacity_customers,
                "capacity_capped": capacity_capped,
                "capacity_capped_evidence_id": evidence_map["revenue.capacity_capped"],
                "neutral": {
                    "daily": neutral.daily_revenue,
                    "daily_evidence_id": evidence_map["revenue.neutral_daily"],
                    "monthly": neutral.monthly_revenue,
                    "monthly_evidence_id": evidence_map["revenue.neutral_monthly"],
                    "daily_customers": neutral.daily_customers,
                },
                "optimistic": {
                    "daily": optimistic.daily_revenue,
                    "daily_evidence_id": evidence_map["sens.optimistic.daily_revenue"],
                    "monthly": optimistic.monthly_revenue,
                    "monthly_evidence_id": evidence_map["sens.optimistic.monthly_revenue"],
                },
                "pessimistic": {
                    "daily": pessimistic.daily_revenue,
                    "daily_evidence_id": evidence_map["sens.pessimistic.daily_revenue"],
                    "monthly": pessimistic.monthly_revenue,
                    "monthly_evidence_id": evidence_map["sens.pessimistic.monthly_revenue"],
                },
                "sales_per_sqm_month": fin.profitability["sales_per_sqm_month"],
                "sales_per_sqm_evidence_id": evidence_map["revenue.sales_per_sqm_month"],
            },
            "breakeven": {
                **fin.breakeven,
                "evidence_ids": {
                    "monthly_accounting": evidence_map["breakeven.monthly_accounting"],
                    "daily_accounting": evidence_map["breakeven.daily_accounting"],
                    "daily_customers_accounting": evidence_map["breakeven.daily_customers_accounting"],
                    "monthly_cash": evidence_map["breakeven.monthly_cash"],
                    "daily_cash": evidence_map["breakeven.daily_cash"],
                },
            },
            "profitability": {
                **fin.profitability,
                "evidence_ids": {
                    "monthly_profit_accounting": evidence_map["profit.monthly_accounting"],
                    "monthly_cashflow": evidence_map["profit.monthly_cashflow"],
                    "profit_margin": evidence_map["profit.margin_accounting"],
                    "annual_roi": evidence_map["roi.annual"],
                    "payback_months": evidence_map["payback.months"],
                    "payback_years": evidence_map["payback.years"],
                    "payback_month_ceil": evidence_map["payback.month_ceil"],
                    "cumulative_12m": evidence_map["profit.cumulative_12m"],
                    "cumulative_24m": evidence_map["profit.cumulative_24m"],
                },
            },
            "budget": {
                **fin.budget,
                "evidence_ids": {
                    "remaining": evidence_map["budget.remaining"],
                    "gap": evidence_map["budget.gap"],
                    "utilization": evidence_map["budget.utilization"],
                    "reserve_months": evidence_map["budget.reserve_months"],
                },
            },
            "sensitivity": {
                "scenarios": [
                    {
                        **outcome.model_dump(),
                        "daily_evidence_id": evidence_map[
                            f"sens.{outcome.key}.daily_revenue"
                        ]
                        if outcome.key != "neutral"
                        else evidence_map["revenue.neutral_daily"],
                        "monthly_evidence_id": evidence_map[
                            f"sens.{outcome.key}.monthly_revenue"
                        ]
                        if outcome.key != "neutral"
                        else evidence_map["revenue.neutral_monthly"],
                        "cashflow_evidence_id": evidence_map[
                            f"sens.{outcome.key}.monthly_cashflow"
                        ]
                        if outcome.key != "neutral"
                        else evidence_map["profit.monthly_cashflow"],
                        "profit_evidence_id": evidence_map[
                            f"sens.{outcome.key}.monthly_profit"
                        ]
                        if outcome.key != "neutral"
                        else evidence_map["profit.monthly_accounting"],
                        "payback_evidence_id": evidence_map[f"sens.{outcome.key}.payback"]
                        if outcome.key != "neutral"
                        else evidence_map["payback.months"],
                        "config_evidence_id": evidence_map[f"sens.{outcome.key}.config"],
                    }
                    for outcome in fin.scenarios
                ],
                "tornado": [
                    {
                        **item,
                        "low_payback_evidence_id": evidence_map[f"tornado.{item['key']}.low_payback"],
                        "high_payback_evidence_id": evidence_map[f"tornado.{item['key']}.high_payback"],
                        "impact_evidence_id": evidence_map[f"tornado.{item['key']}.impact"],
                    }
                    for item in fin.sensitivity["tornado"]
                ],
            },
            "scores": {
                **fin.scores,
                "evidence_ids": {
                    "total": evidence_map["score.total"],
                    "payback": evidence_map["score.payback"],
                    "profit": evidence_map["score.profit"],
                    "budget": evidence_map["score.budget"],
                    "location": evidence_map["score.location"],
                    "resilience": evidence_map["score.resilience"],
                },
            },
            "risks": risks_with_eid,
            "persona": {
                "labels": labels,
                "flags": flags,
                "defaults_used": profile_norm["defaults_used"],
                "focus_areas": profile_norm["focus_areas"],
                "applied_rules": applied_rules,
            },
            "metrics": metric_map,
            "evidence_map": evidence_map,
            "evidence_index": evidence_index,
            "cashflow_projection": fin.cashflow_projection,
        }

        summary = {
            "scenario_name": scenario.name,
            "site_name": snapshot.name,
            "site_id": scenario.site_id,
            "city": scenario.city,
            "store_type": scenario.store_type,
            "category": category,
            "brand": scenario.brand,
            "area_sqm": scenario.area_sqm,
            "budget": scenario.budget,
            "data_mode": snapshot.data_mode,
            "location_label": "示例/模拟数据" if snapshot.is_sample else "云睿 MCP 查询数据",
            "is_sample": True,
            "total_initial": fin.total_initial,
            "budget_gap": fin.budget["gap"],
            "budget_remaining": fin.budget["remaining"],
            "monthly_fixed_cash": fin.fixed_cash,
            "monthly_fixed_total": fin.monthly_fixed_total,
            "neutral_daily_revenue": neutral.daily_revenue,
            "neutral_monthly_revenue": neutral.monthly_revenue,
            "optimistic_daily_revenue": optimistic.daily_revenue,
            "pessimistic_daily_revenue": pessimistic.daily_revenue,
            "breakeven_daily_revenue": fin.breakeven["daily_accounting"],
            "breakeven_daily_customers": fin.breakeven["daily_customers_accounting"],
            "monthly_cashflow": neutral.monthly_cashflow,
            "monthly_profit": neutral.monthly_profit,
            "payback_months": neutral.payback_months,
            "optimistic_payback": optimistic.payback_months,
            "pessimistic_payback": pessimistic.payback_months,
            "score_total": fin.scores["total"],
            "recommendation_key": fin.scores["key"],
            "recommendation_label": fin.scores["label"],
            "location_score": location_scores["total"],
            "capacity_capped": neutral.capacity_capped,
            "risk_count": len(risks_with_eid),
            "high_risk_count": sum(1 for r in risks_with_eid if r["severity"] in ("high", "critical")),
            "risk_codes": [r["code"] for r in risks_with_eid],
        }

        # ---------- 11. 幂等检查 + 版本落库 ----------
        hash_payload = {
            "site_id": scenario.site_id,
            "city": scenario.city,
            "store_type": scenario.store_type,
            "category": category,
            "brand": scenario.brand,
            "area_sqm": scenario.area_sqm,
            "budget": scenario.budget,
            "overrides": overrides,
            "experience": profile_norm["experience"],
            "involvement": profile_norm["involvement"],
            "risk_preference": profile_norm["risk_preference"],
            "data_mode": snapshot.data_mode,
            "as_of": snapshot.as_of,
            "traffic_index": snapshot.traffic.monthly_day_traffic_index,
            "poi_count": poi_count,
            "same_brand": same_brand,
            "consumption_level": snapshot.consumption.consumption_level_10,
            "primary_tgi": snapshot.primary_tgi,
            "walk_area": snapshot.reachability.walk_10min_area_sqkm,
            "engine_version": self.engine_version,
        }
        p_hash = params_hash(hash_payload)
        latest = session.scalars(
            select(PlanVersion)
            .where(PlanVersion.scenario_id == scenario.id)
            .order_by(PlanVersion.version_no.desc())
        ).first()
        if (
            latest is not None
            and latest.params_hash == p_hash
            and latest.result_json.get("meta", {}).get("engine_version") == self.engine_version
        ):
            return latest, latest.result_json, False

        next_no = (latest.version_no + 1) if latest else 1
        version = PlanVersion(
            id=str(uuid4()),
            project_id=project.id,
            scenario_id=scenario.id,
            version_no=next_no,
            parent_version_no=latest.version_no if latest else None,
            status="draft",
            params_hash=p_hash,
            params_json={
                "scenario": {
                    "name": scenario.name,
                    "city": scenario.city,
                    "site_id": scenario.site_id,
                    "site_name": snapshot.name,
                    "store_type": scenario.store_type,
                    "category": category,
                    "brand": scenario.brand,
                    "area_sqm": scenario.area_sqm,
                    "budget": scenario.budget,
                },
                "overrides": overrides,
                "profile": {
                    "experience": profile_norm["experience"],
                    "involvement": profile_norm["involvement"],
                    "risk_preference": profile_norm["risk_preference"],
                },
                "resolved": result["inputs"]["resolved"],
                "location_snapshot_key": {
                    "site_id": snapshot.site_id,
                    "data_mode": snapshot.data_mode,
                    "as_of": snapshot.as_of,
                    "traffic_index": snapshot.traffic.monthly_day_traffic_index,
                },
            },
            result_json={},
            note=note,
        )
        session.add(version)
        session.flush()

        save_evidence(
            session,
            project_id=project.id,
            scenario_id=scenario.id,
            version_id=version.id,
            collector=col,
        )

        result["meta"]["version_id"] = version.id
        result["meta"]["version_no"] = next_no
        result["meta"]["version_status"] = "draft"
        result["summary"] = summary
        version.result_json = result

        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="calculate",
            target_type="plan_version",
            target_id=version.id,
            detail={
                "scenario_id": scenario.id,
                "version_no": next_no,
                "parent_version_no": version.parent_version_no,
                "params_hash": p_hash,
                "total_initial": fin.total_initial,
                "score_total": fin.scores["total"],
                "recommendation_key": fin.scores["key"],
                "data_mode": snapshot.data_mode,
                "is_sample": True,
            },
        )
        session.flush()
        return version, result, True
