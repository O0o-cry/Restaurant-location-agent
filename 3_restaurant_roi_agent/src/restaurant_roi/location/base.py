from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field


class LocationError(Exception):
    """位置数据层基础异常。"""


class SiteNotFoundError(LocationError):
    pass


class MCPProviderNotConfigured(LocationError):
    pass


class MCPResponseError(LocationError):
    pass


class SiteCandidate(BaseModel):
    site_id: str
    name: str
    city: str
    district: str
    business_area: str
    store_type: Literal["mall", "community", "street"]
    address: str
    lng: float
    lat: float
    aoi_id: str
    adcode: str
    data_mode: str
    is_sample: bool
    source_note: str = ""


class TrafficData(BaseModel):
    monthly_day_traffic_index: float
    weekday_index: float | None = None
    weekend_index: float | None = None
    peak_hours: dict[str, float] = Field(default_factory=dict)
    data_month: str = ""
    note: str = "相对指数，不是精确人数，也不是百分比"


class CompetitionData(BaseModel):
    category_poi_count_1000m: int
    same_brand_count_1000m: int = 0
    all_poi_counts_1000m: dict[str, int] = Field(default_factory=dict)
    poi_category: str = ""
    note: str = "POI 数量统计的是点位记录，可能包含商场分区，不等同于独立门店数。"


class ConsumptionData(BaseModel):
    consumption_level_10: float | None = None
    dining_consumption_level_10: float | None = None
    resident_population_index: float | None = None
    note: str = "消费等级为 1–10 的相对分级（示例/数据源口径），不是绝对消费金额。"


class AudienceSegment(BaseModel):
    segment: str
    tgi: float
    note: str = "TGI = 区域占比 ÷ 城市占比，1 为城市基准；不是百分比。"


class ReachabilityData(BaseModel):
    walk_minutes: int = 10
    walk_10min_area_sqkm: float
    bike_10min_area_sqkm: float | None = None
    drive_10min_area_sqkm: float | None = None
    note: str = "可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里。"


class HeatmapData(BaseModel):
    scale_m: int = 500
    indices: list[float] = Field(default_factory=list)
    note: str = "网格热力指数仅作相对比较，不是人数或占比。"


class SiteSnapshot(BaseModel):
    site_id: str
    name: str
    city: str
    district: str
    business_area: str
    store_type: Literal["mall", "community", "street"]
    address: str
    lng: float
    lat: float
    aoi_id: str
    adcode: str
    rent_per_sqm_sample: float | None = None
    property_fee_per_sqm_sample: float | None = None
    traffic: TrafficData
    competition: CompetitionData
    consumption: ConsumptionData
    audience: list[AudienceSegment] = Field(default_factory=list)
    reachability: ReachabilityData
    heatmap: HeatmapData = Field(default_factory=HeatmapData)
    confidence: float = Field(ge=0, le=1, default=0.6)
    data_mode: Literal["mock", "mcp"] = "mock"
    is_sample: bool = True
    as_of: str = ""
    source_note: str = ""
    tool_trace: list[str] = Field(default_factory=list)
    city_baseline_traffic_index: float

    @property
    def primary_tgi(self) -> float | None:
        return self.audience[0].tgi if self.audience else None


class LocationDataProvider(ABC):
    name: str = "base"
    data_mode: str = "mock"

    @abstractmethod
    async def list_sites(
        self, city: str | None = None, store_type: str | None = None
    ) -> list[SiteCandidate]: ...

    @abstractmethod
    async def get_snapshot(self, site_id: str, category: str | None = None) -> SiteSnapshot: ...

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "data_mode": self.data_mode, "is_sample": self.data_mode == "mock"}
