from typing import Any

from restaurant_roi.assumptions import load_mock_sites
from restaurant_roi.location.base import (
    AudienceSegment,
    CompetitionData,
    ConsumptionData,
    HeatmapData,
    LocationDataProvider,
    ReachabilityData,
    SiteCandidate,
    SiteNotFoundError,
    SiteSnapshot,
    TrafficData,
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
