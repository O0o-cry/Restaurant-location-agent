from typing import Any

from restaurant_roi.assumptions import load_catalog
from restaurant_roi.config import Settings
from restaurant_roi.location.base import (
    LocationDataProvider,
    LocationQueryResult,
    MCPProviderNotConfigured,
    SiteCandidate,
    SiteSnapshot,
)
from restaurant_roi.location.mcp_provider import MCPProvider
from restaurant_roi.location.mock_provider import MockProvider


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def compute_location_score(snapshot: SiteSnapshot) -> dict[str, float]:
    """位置综合分（0–100）：客流 35%、竞争 25%、消费 20%、可达性 10%、客群匹配 10%。"""
    traffic_ratio = (
        snapshot.traffic.monthly_day_traffic_index / snapshot.city_baseline_traffic_index
        if snapshot.city_baseline_traffic_index > 0
        else 1.0
    )
    traffic_score = _clamp(traffic_ratio / 1.5 * 100, 0, 100)
    comp_score = _clamp(100 - 6 * (snapshot.competition.category_poi_count_1000m - 2), 20, 100)
    cons_level = (
        snapshot.consumption.consumption_level_10
        if snapshot.consumption.consumption_level_10 is not None
        else 5.0
    )
    consumption_score = _clamp((cons_level - 1) / 9 * 100, 0, 100)
    reach_score = _clamp(snapshot.reachability.walk_10min_area_sqkm / 1.0 * 100, 0, 100)
    tgi = snapshot.primary_tgi if snapshot.primary_tgi is not None else 1.0
    fit_score = _clamp((tgi - 0.6) / 0.8 * 100, 0, 100)
    total = (
        0.35 * traffic_score
        + 0.25 * comp_score
        + 0.20 * consumption_score
        + 0.10 * reach_score
        + 0.10 * fit_score
    )
    return {
        "traffic_ratio": round(traffic_ratio, 4),
        "traffic_score": round(traffic_score, 1),
        "competition_score": round(comp_score, 1),
        "consumption_score": round(consumption_score, 1),
        "reachability_score": round(reach_score, 1),
        "audience_fit_score": round(fit_score, 1),
        "total": round(total, 1),
    }


class LocationService:
    """位置数据门面：负责 provider 选择/显式降级、查询与能力目录。"""

    def __init__(
        self,
        provider: LocationDataProvider,
        requested_mode: str = "mock",
        fallback_reason: str | None = None,
    ) -> None:
        self.provider = provider
        self.requested_mode = requested_mode
        self.fallback_reason = fallback_reason

    @classmethod
    def from_settings(cls, settings: Settings) -> "LocationService":
        if settings.location_provider == "mcp":
            try:
                provider = MCPProvider(
                    endpoint=settings.mcp_endpoint, token=settings.mcp_token
                )
                return cls(provider, requested_mode="mcp")
            except MCPProviderNotConfigured as exc:
                return cls(MockProvider(), requested_mode="mcp", fallback_reason=str(exc))
        return cls(MockProvider(), requested_mode="mock")

    @property
    def data_mode(self) -> str:
        return self.provider.data_mode

    @property
    def is_sample(self) -> bool:
        return self.provider.data_mode == "mock"

    async def list_sites(
        self, city: str | None = None, store_type: str | None = None
    ) -> list[SiteCandidate]:
        return await self.provider.list_sites(city=city, store_type=store_type)

    async def get_snapshot(self, site_id: str, category: str | None = None) -> SiteSnapshot:
        return await self.provider.get_snapshot(site_id, category=category)

    async def query(
        self, capability: str, params: dict[str, Any] | None = None
    ) -> LocationQueryResult:
        return await self.provider.query(capability, params)

    @staticmethod
    def catalog() -> dict[str, Any]:
        return load_catalog()

    def info(self) -> dict[str, Any]:
        return {
            "provider_requested": self.requested_mode,
            "provider_active": self.provider.name,
            "data_mode": self.data_mode,
            "is_sample": self.is_sample,
            "fallback_reason": self.fallback_reason,
            "data_label": "示例/模拟数据" if self.is_sample else "云睿 MCP 查询数据",
        }
