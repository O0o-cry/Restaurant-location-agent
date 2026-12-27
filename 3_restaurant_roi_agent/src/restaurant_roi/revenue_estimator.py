"""阶段二位置侧营收区间预估（纯 Python，可单测）。

公式（显式区间估算，不是确定预测）：
    日均单量 = 基准日均单量 × 店型面积修正 × 位置修正系数 × 情景系数
    日营业额 = 日均单量 × 客单价；月营业额 = 日营业额 × 营业天数

位置修正系数 = Σ 权重_i × 因子_i，因子来自：
- 客流规模（点位月均天级客流指数 ÷ 城市基准指数）
- 客群年龄/TGI 匹配（TGI 相对城市基准 + 目标年龄关键词匹配加分）
- 消费水平（消费等级 ÷ 参考等级）
- 可达圈（步行 10 分钟可达面积 ÷ 参考面积）
- 竞争密度（直接竞品数量与同品牌数量扣减 × 需求型配套品类加分；两者分开披露）
- 车流/热力（网格热力峰值 + 可选车流指数）

禁止把“客流指数 × 转化率 = 营收”作为确定性公式；本模型只给区间与假设。
"""

from __future__ import annotations

from typing import Any

from restaurant_roi.stage2_config import load_engine_config


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _r(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def estimate_revenue(
    snapshot: dict[str, Any],
    slots: dict[str, Any],
    config: dict[str, Any] | None = None,
    *,
    vehicle_index: float | None = None,
    avg_ticket: float | None = None,
    operating_days: float | None = None,
    competition_direct_override: float | None = None,
    config_version_override: str | None = None,
) -> dict[str, Any]:
    cfg = config or load_engine_config()
    rm = cfg["revenue_model"]
    category = str(slots["category"])
    store_type = str(slots["store_type"])
    area = float(slots["area_sqm"])

    base_orders = float(rm["base_daily_orders"][category][store_type])
    area_cfg = rm["area"]
    area_ref = float(area_cfg["reference_sqm"][store_type])
    area_factor_raw = (area / area_ref) ** float(area_cfg["elasticity"][store_type])
    area_factor = _clamp(area_factor_raw, float(area_cfg["min_factor"]), float(area_cfg["max_factor"]))

    lf = rm["location_factor"]
    weights: dict[str, float] = {k: float(v) for k, v in lf["weights"].items()}
    if abs(sum(weights.values()) - 1.0) > 1e-6:
        raise ValueError(f"位置修正系数权重之和必须为 1，当前为 {sum(weights.values())}")

    # 1) 客流规模：相对城市基准的倍数，不是精确人数
    traffic_cfg = lf["traffic"]
    traffic_index = float(snapshot["traffic"]["monthly_day_traffic_index"])
    baseline = float(snapshot.get("city_baseline_traffic_index") or 0.0)
    traffic_ratio = traffic_index / baseline if baseline > 0 else 1.0
    traffic_factor = _clamp(traffic_ratio, float(traffic_cfg["min"]), float(traffic_cfg["max"]))

    # 2) 客群年龄/TGI 匹配：TGI 是相对倍数，不是百分比
    aud_cfg = lf["audience"]
    audience_list = snapshot.get("audience") or []
    tgi_values = [
        float(item["tgi"])
        for item in audience_list
        if isinstance(item, dict) and isinstance(item.get("tgi"), (int, float))
    ]
    max_tgi = max(tgi_values) if tgi_values else float(aud_cfg["reference_tgi"])
    audience_base = _clamp(
        max_tgi / float(aud_cfg["reference_tgi"]), float(aud_cfg["min"]), float(aud_cfg["max"])
    )
    keywords = aud_cfg.get("target_keywords", {}).get(category, [])
    matched_segments = [
        str(item.get("segment", ""))
        for item in audience_list
        if isinstance(item, dict) and any(k in str(item.get("segment", "")) for k in keywords)
    ]
    age_match_bonus = float(aud_cfg.get("match_bonus", 0.0)) if matched_segments else 0.0
    audience_factor = _clamp(
        audience_base + age_match_bonus, float(aud_cfg["min"]), float(aud_cfg["max"])
    )

    # 3) 消费水平
    cons_cfg = lf["consumption"]
    cons_level_raw = (snapshot.get("consumption") or {}).get("consumption_level_10")
    cons_level = float(cons_level_raw) if isinstance(cons_level_raw, (int, float)) else float(cons_cfg["reference_level"])
    consumption_factor = _clamp(
        cons_level / float(cons_cfg["reference_level"]), float(cons_cfg["min"]), float(cons_cfg["max"])
    )

    # 4) 可达圈：按中心点与出行条件查询，不按月份统计
    reach_cfg = lf["reachability"]
    walk_area = float((snapshot.get("reachability") or {}).get("walk_10min_area_sqkm") or 0.0)
    reachability_factor = _clamp(
        walk_area / float(reach_cfg["reference_sqkm"]), float(reach_cfg["min"]), float(reach_cfg["max"])
    )

    # 5) 竞争：直接竞品与需求型配套分开
    comp_cfg = lf["competition"]
    counts = dict((snapshot.get("competition") or {}).get("all_poi_counts_1000m") or {})
    direct_categories = list(comp_cfg["direct_competitor_categories"].get(category, [category]))
    computed_direct_count = sum(int(counts.get(c, 0)) for c in direct_categories)
    if computed_direct_count == 0:
        computed_direct_count = int(
            (snapshot.get("competition") or {}).get("category_poi_count_1000m") or 0
        )
    direct_count_raw = (
        float(competition_direct_override)
        if competition_direct_override is not None
        else float(computed_direct_count)
    )
    direct_count = max(0.0, direct_count_raw)
    same_brand_count = int((snapshot.get("competition") or {}).get("same_brand_count_1000m") or 0)
    direct_base = float(comp_cfg["base_direct_pois"])
    direct_factor = _clamp(
        1.0 - float(comp_cfg["direct_penalty_per_poi"]) * max(0.0, direct_count - direct_base),
        float(comp_cfg["direct_floor"]),
        float(comp_cfg["direct_ceiling"]),
    )
    same_brand_factor = max(
        float(comp_cfg["same_brand_floor"]),
        1.0 - float(comp_cfg["same_brand_penalty"]) * max(0, same_brand_count),
    )
    direct_competition_factor = _clamp(direct_factor * same_brand_factor, 0.0, 1.05)

    demand_categories = list(comp_cfg["demand_support_categories"].get(category, []))
    demand_counts = {c: int(counts.get(c, 0)) for c in demand_categories}
    demand_count = sum(demand_counts.values())
    demand_uplift = min(
        float(comp_cfg["demand_support_max_uplift"]),
        float(comp_cfg["demand_support_per_poi"]) * float(demand_count),
    )
    demand_support_factor = 1.0 + demand_uplift
    competition_factor = _clamp(
        direct_competition_factor * demand_support_factor,
        float(comp_cfg["min"]),
        float(comp_cfg["max"]),
    )

    # 6) 车流/热力：热力网格峰值 + 可选车流指数（相对指数）
    vit_cfg = lf["vitality"]
    heat_indices = list((snapshot.get("heatmap") or {}).get("indices") or [])
    heat_max = max([float(x) for x in heat_indices]) if heat_indices else 0.0
    heat_norm = _clamp(heat_max / 100.0, 0.0, 1.0)
    heat_factor = _clamp(
        float(vit_cfg["heatmap_min_factor"])
        + (float(vit_cfg["heatmap_max_factor"]) - float(vit_cfg["heatmap_min_factor"])) * heat_norm,
        float(vit_cfg["heatmap_min_factor"]),
        float(vit_cfg["heatmap_max_factor"]),
    )
    if vehicle_index is not None and float(vit_cfg["vehicle_reference_index"]) > 0:
        vehicle_factor = _clamp(
            float(vehicle_index) / float(vit_cfg["vehicle_reference_index"]),
            float(vit_cfg["vehicle_min"]),
            float(vit_cfg["vehicle_max"]),
        )
    else:
        vehicle_factor = 1.0
    vitality_factor = _clamp(
        float(vit_cfg["heatmap_weight"]) * heat_factor + float(vit_cfg["vehicle_weight"]) * vehicle_factor,
        min(float(vit_cfg["heatmap_min_factor"]), float(vit_cfg["vehicle_min"])),
        max(float(vit_cfg["heatmap_max_factor"]), float(vit_cfg["vehicle_max"])),
    )

    factor_values = {
        "traffic": traffic_factor,
        "audience": audience_factor,
        "consumption": consumption_factor,
        "reachability": reachability_factor,
        "competition": competition_factor,
        "vitality": vitality_factor,
    }
    location_raw = sum(weights[k] * factor_values[k] for k in weights)
    location_factor = _clamp(location_raw, float(lf["bounds"][0]), float(lf["bounds"][1]))

    finance_cfg = cfg["finance"]
    cat = finance_cfg["category_defaults"][category]
    ticket = float(avg_ticket if avg_ticket is not None else cat["avg_ticket"])
    days = float(operating_days if operating_days is not None else finance_cfg["operating_days_default"])

    labels = {"optimistic": "乐观", "neutral": "中性", "pessimistic": "悲观"}
    order = ("optimistic", "neutral", "pessimistic")
    scenarios: list[dict[str, Any]] = []
    for key in order:
        mult = float(rm["scenario_multipliers"][key])
        daily_orders = _r(base_orders * area_factor * location_factor * mult, 2)
        daily_revenue = _r(daily_orders * ticket, 2)
        monthly_revenue = _r(daily_revenue * days, 2)
        scenarios.append(
            {
                "key": key,
                "label": labels[key],
                "multiplier": mult,
                "daily_orders": daily_orders,
                "daily_revenue": daily_revenue,
                "monthly_revenue": monthly_revenue,
            }
        )
    by_key = {s["key"]: s for s in scenarios}

    # 风险偏好只调整三档情景的展示权重（不改变各情景本身的确定性计算）；
    # 保守型提高悲观情景权重，进取型提高乐观情景权重。
    default_risk = str(cfg["workflow"]["optional_profile_defaults"].get("risk_preference", "balanced"))
    risk_profile = str(slots.get("risk_preference") or default_risk)
    risk_cfg = cfg["profile_adjustments"]["risk_preference"].get(risk_profile) or {}
    scenario_weights = {
        k: float(v)
        for k, v in (risk_cfg.get("scenario_weights") or {"optimistic": 0.25, "neutral": 0.5, "pessimistic": 0.25}).items()
    }
    if abs(sum(scenario_weights.values()) - 1.0) > 1e-6:
        raise ValueError(f"情景权重之和必须为 1，当前为 {sum(scenario_weights.values())}")
    risk_weighted_daily_orders = _r(
        sum(scenario_weights[k] * float(by_key[k]["daily_orders"]) for k in order), 2
    )
    risk_weighted_monthly_revenue = _r(
        sum(scenario_weights[k] * float(by_key[k]["monthly_revenue"]) for k in order), 2
    )

    return {
        "model": "base_daily_orders × area_factor × location_factor × scenario_multiplier",
        "disclaimer": (
            "营收为区间估算：基准日均单量 × 店型面积修正 × 位置修正系数 × 情景系数；"
            "不是精确预测，不得把“客流指数 × 转化率 = 营收”当作确定性公式。"
        ),
        "config_version": config_version_override or cfg["meta"]["version"],
        "is_sample": True,
        "category": category,
        "store_type": store_type,
        "area_sqm": area,
        "base_daily_orders": base_orders,
        "avg_ticket": ticket,
        "operating_days": days,
        "area_factor": _r(area_factor, 4),
        "area": {
            "area_sqm": area,
            "reference_sqm": area_ref,
            "elasticity": float(area_cfg["elasticity"][store_type]),
            "factor": _r(area_factor, 4),
        },
        "location_factor": _r(location_factor, 4),
        "location_factor_raw": _r(location_raw, 4),
        "location_weights": weights,
        "factors": {
            "traffic": {
                "value": _r(traffic_factor, 4),
                "weight": weights["traffic"],
                "traffic_index": traffic_index,
                "city_baseline_index": baseline,
                "ratio": _r(traffic_ratio, 4),
                "caliber": "点位月均天级客流指数 ÷ 城市基准指数；指数是相对指数，不是精确人数，也不是百分比",
            },
            "audience": {
                "value": _r(audience_factor, 4),
                "weight": weights["audience"],
                "max_tgi": _r(max_tgi, 4),
                "matched_segments": matched_segments,
                "age_match_bonus": age_match_bonus,
                "caliber": "TGI = 区域占比 ÷ 城市占比，1 为城市基准，不是百分比；目标客群关键词匹配仅作小幅加分",
            },
            "consumption": {
                "value": _r(consumption_factor, 4),
                "weight": weights["consumption"],
                "consumption_level": cons_level,
                "reference_level": float(cons_cfg["reference_level"]),
                "caliber": "消费等级为相对分级，不是绝对消费金额",
            },
            "reachability": {
                "value": _r(reachability_factor, 4),
                "weight": weights["reachability"],
                "walk_10min_area_sqkm": walk_area,
                "reference_sqkm": float(reach_cfg["reference_sqkm"]),
                "caliber": "可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里",
            },
            "competition": {
                "value": _r(competition_factor, 4),
                "weight": weights["competition"],
                "direct_competitors": {
                    "categories": direct_categories,
                    "count": int(round(direct_count)),
                    "raw_count": direct_count,
                    "same_brand_count": same_brand_count,
                    "factor": _r(direct_competition_factor, 4),
                    "caliber": "直接竞品=同品类点位记录数，可能包含商场分区，不等同于独立门店数",
                },
                "demand_support": {
                    "categories": demand_counts,
                    "count": demand_count,
                    "uplift": _r(demand_uplift, 4),
                    "factor": _r(demand_support_factor, 4),
                    "caliber": "需求型配套=配置的互补品类点位数量（如茶饮周边的咖啡/烘焙/小吃），仅表示需求带动，不当作直接竞争",
                },
                "caliber": "竞争修正系数 = 直接竞品因子 × 同品牌因子 × 需求型配套因子",
            },
            "vitality": {
                "value": _r(vitality_factor, 4),
                "weight": weights["vitality"],
                "heat_index_max": heat_max,
                "heat_factor": _r(heat_factor, 4),
                "vehicle_index": vehicle_index,
                "vehicle_factor": _r(vehicle_factor, 4),
                "caliber": "网格热力指数仅作相对比较，不是人数或占比；车流指数为相对指数，不是精确车辆数",
            },
        },
        "scenarios": scenarios,
        "neutral": by_key["neutral"],
        "pessimistic": by_key["pessimistic"],
        "optimistic": by_key["optimistic"],
        "risk_profile": risk_profile,
        "scenario_weights": scenario_weights,
        "risk_weighted": {
            "daily_orders": risk_weighted_daily_orders,
            "monthly_revenue": risk_weighted_monthly_revenue,
            "note": "按风险偏好对乐观/中性/悲观三档结果加权；保守型提高悲观情景权重，仅用于风险提示与展示，不替代区间本身",
        },
    }
