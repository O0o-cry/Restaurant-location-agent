from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from restaurant_roi.assumptions import load_mock_fixtures, load_mock_sites
from restaurant_roi.location.base import (
    AudienceSegment,
    CompetitionData,
    ConsumptionData,
    HeatmapData,
    LocationDataProvider,
    LocationParamError,
    LocationQueryParams,
    LocationQueryResult,
    ReachabilityData,
    SiteCandidate,
    SiteNotFoundError,
    SiteSnapshot,
    TrafficData,
    UnknownCapabilityError,
)


class MockProvider(LocationDataProvider):
    """确定性的示例/模拟位置数据提供方。

    全部数值均来自 `data/mock_sites.json`，显式标注 `is_sample=True`，不访问网络，
    不声称是真实查询结果。字段结构参照云睿 MCP 口径构造。
    """

    name = "mock-provider"
    data_mode = "mock"

    def __init__(self) -> None:
        self._raw = load_mock_sites()
        self._sites: dict[str, dict[str, Any]] = {s["site_id"]: s for s in self._raw["sites"]}
        self._cities: dict[str, dict[str, Any]] = self._raw["cities"]
        self._meta: dict[str, Any] = self._raw["meta"]
        self._fixtures: dict[str, Any] = load_mock_fixtures()
        self._capacities: dict[str, dict[str, Any]] = self._fixtures["capabilities"]
        self._fixture_meta: dict[str, Any] = self._fixtures["meta"]

    def _to_candidate(self, raw: dict[str, Any]) -> SiteCandidate:
        return SiteCandidate(
            site_id=raw["site_id"],
            name=raw["name"],
            city=raw["city"],
            district=raw["district"],
            business_area=raw["business_area"],
            store_type=raw["store_type"],
            address=raw["address"],
            lng=raw["lng"],
            lat=raw["lat"],
            aoi_id=raw["aoi_id"],
            adcode=raw["adcode"],
            data_mode="mock",
            is_sample=True,
            source_note=self._meta["disclaimer"],
        )

    async def list_sites(
        self, city: str | None = None, store_type: str | None = None
    ) -> list[SiteCandidate]:
        result = []
        for raw in self._raw["sites"]:
            if city and raw["city"] != city:
                continue
            if store_type and raw["store_type"] != store_type:
                continue
            result.append(self._to_candidate(raw))
        return sorted(result, key=lambda s: s.site_id)

    async def get_snapshot(self, site_id: str, category: str | None = None) -> SiteSnapshot:
        raw = self._sites.get(site_id)
        if not raw:
            raise SiteNotFoundError(f"未找到候选点位：{site_id}（Mock 数据包含：{', '.join(sorted(self._sites))}）")
        city_meta = self._cities[raw["city"]]
        poi_key = category or "tea"
        poi_counts = raw["competition"]["poi_counts_1000m"]
        same_brand_counts = raw["competition"].get("same_brand_counts_1000m", {})
        category_poi = int(poi_counts.get(poi_key, 6))
        same_brand = int(same_brand_counts.get(poi_key, 0))
        return SiteSnapshot(
            site_id=raw["site_id"],
            name=raw["name"],
            city=raw["city"],
            district=raw["district"],
            business_area=raw["business_area"],
            store_type=raw["store_type"],
            address=raw["address"],
            lng=raw["lng"],
            lat=raw["lat"],
            aoi_id=raw["aoi_id"],
            adcode=raw["adcode"],
            rent_per_sqm_sample=raw.get("rent_per_sqm_sample"),
            property_fee_per_sqm_sample=raw.get("property_fee_per_sqm_sample"),
            traffic=TrafficData(
                monthly_day_traffic_index=raw["traffic"]["monthly_day_traffic_index"],
                weekday_index=raw["traffic"].get("weekday_index"),
                weekend_index=raw["traffic"].get("weekend_index"),
                peak_hours={str(k): float(v) for k, v in raw["traffic"].get("peak_hours", {}).items()},
                data_month=raw["traffic"].get("data_month", self._meta["as_of"]),
            ),
            competition=CompetitionData(
                category_poi_count_1000m=category_poi,
                same_brand_count_1000m=same_brand,
                all_poi_counts_1000m={k: int(v) for k, v in poi_counts.items()},
                poi_category=poi_key,
            ),
            consumption=ConsumptionData(
                consumption_level_10=raw["consumption"]["consumption_level_10"],
                dining_consumption_level_10=raw["consumption"].get("dining_consumption_level_10"),
                resident_population_index=raw["consumption"].get("resident_population_index"),
            ),
            audience=[AudienceSegment(**seg) for seg in raw.get("audience", [])],
            reachability=ReachabilityData(**raw["reachability"]),
            heatmap=HeatmapData(**raw["heatmap"]),
            confidence=raw.get("confidence", 0.65),
            data_mode="mock",
            is_sample=True,
            as_of=raw["traffic"].get("data_month", self._meta["as_of"]),
            source_note=self._meta["disclaimer"],
            tool_trace=["mock_provider.get_snapshot"],
            city_baseline_traffic_index=city_meta["baseline_daily_traffic_index"],
        )

    # ------------------------------------------------------------------ 17 项位置能力统一查询
    def _resolve_site_params(self, site_id: str, params: dict[str, Any]) -> dict[str, Any]:
        """把候选点位注册表中的标识/坐标投影到本次查询参数上（站点级覆盖）。"""

        raw = self._sites.get(site_id)
        if not raw:
            raise SiteNotFoundError(
                f"未找到候选点位：{site_id}（Mock 数据包含：{', '.join(sorted(self._sites))}）"
            )
        merged = {**params, "site_id": site_id}
        area_type = merged.get("type")
        if area_type == "aoi" or "aoi_id" in merged:
            merged["aoi_id"] = raw["aoi_id"]
            merged["type_info"] = raw["aoi_id"]
            merged["adcode"] = raw["adcode"]
        elif area_type == "adcode" or "adcode" in merged:
            merged["adcode"] = raw["adcode"]
        merged["xy"] = f"{raw['lng']},{raw['lat']}"
        return merged

    @staticmethod
    def _shape_data(capability: str, data: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
        """按本次查询参数对 fixtures 做轻量投影，保证返回数据与 params 一致。"""

        shaped = deepcopy(data)
        hours = params.get("hours")
        if isinstance(hours, list) and isinstance(shaped.get("hours"), dict):
            selected = {str(h): shaped["hours"][str(h)] for h in hours if str(h) in shaped["hours"]}
            if selected:
                shaped["hours"] = selected
        if capability == "poi_count_region":
            category = params.get("category")
            counts = shaped.get("counts_by_category") or {}
            if category and category in counts:
                shaped["selected_category"] = category
                shaped["count"] = counts[category]
            radius = params.get("radius_m")
            if radius is not None:
                shaped["radius_m"] = radius
        return shaped

    async def query(
        self, capability: str, params: dict[str, Any] | None = None
    ) -> LocationQueryResult:
        """查询 17 项位置能力之一（示例/模拟数据），返回统一结构。"""

        spec = self._capacities.get(capability)
        if not spec:
            raise UnknownCapabilityError(
                f"未知能力：{capability}；可选：{', '.join(sorted(self._capacities))}"
            )
        incoming = {k: v for k, v in (params or {}).items() if v is not None}
        merged: dict[str, Any] = {**spec.get("default_params", {}), **incoming}
        site_id = merged.get("site_id")
        aoi_capabilities = {
            "resident_aoi_month",
            "traffic_aoi_day",
            "traffic_aoi_hour",
            "resident_heat_grid",
            "traffic_heat_grid_day",
            "traffic_heat_grid_hour",
            "poi_count_region",
            "poi_detail_region",
        }
        if not site_id and capability in aoi_capabilities:
            # 商圈/AOI/POI 类能力默认绑定 fixture 的示例点位，显式返回 site_id 便于追溯
            site_id = self._fixture_meta.get("default_site_id")
        if site_id:
            merged = self._resolve_site_params(str(site_id), merged)
        try:
            validated = LocationQueryParams.model_validate(merged)
        except ValidationError as exc:
            raise LocationParamError(f"位置查询参数不合法：{exc.errors()}") from exc
        effective = validated.model_dump(exclude_none=True)
        data = self._shape_data(capability, spec["data"], effective)
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return LocationQueryResult(
            source="mock",
            tool=spec["tool"],
            params=effective,
            data=data,
            caliber=spec["caliber"],
            retrieved_at=retrieved_at,
            confidence=float(spec.get("confidence", self._fixture_meta.get("default_confidence", 0.7))),
            is_sample=True,
            capability=capability,
            site_id=str(site_id) if site_id else None,
        )
