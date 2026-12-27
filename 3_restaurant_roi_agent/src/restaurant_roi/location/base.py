from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LocationError(Exception):
    """位置数据层基础异常。"""


class SiteNotFoundError(LocationError):
    pass


class MCPProviderNotConfigured(LocationError):
    pass


class MCPResponseError(LocationError):
    pass


class UnknownCapabilityError(LocationError):
    """未知的位置能力 id（不在 17 项能力目录 / fixtures 中）。"""


class LocationParamError(LocationError):
    """位置查询参数不合法（Pydantic 校验失败后归一为统一错误）。"""


class LocationQueryParams(BaseModel):
    """位置查询参数（snake_case，所有外部输入在此做 Pydantic 校验）。"""

    model_config = ConfigDict(extra="forbid")

    site_id: str | None = Field(default=None, max_length=60, description="候选点位 id")
    ds: str | None = Field(default=None, pattern=r"^\d{6}$", description="月份 YYYYMM，如 202609")
    adcode: str | None = Field(default=None, pattern=r"^\d{6}$", description="行政区 adcode")
    aoi_id: str | None = Field(default=None, max_length=80, description="AOI / 商圈 id")
    stats_type: Literal["home", "work", "permanent", "active"] | None = Field(default=None, description="客群类型")
    profile: str | None = Field(default=None, max_length=200, description="洞察标签")
    tgi: bool | None = Field(default=None, description="是否返回客群 TGI")
    day_type: Literal["allday", "weekday", "weekend", "holiday"] | None = Field(default=None, description="日型")
    hours: list[int] | str | None = Field(default=None, description="小时列表，如 [17,18,19] 或 '17,18,19'")
    category: str | None = Field(default=None, max_length=40, description="POI 类别（如 购物中心 / tea / 咖啡）")
    brand: str | None = Field(default=None, max_length=40, description="品牌（可选）")
    radius_m: int | None = Field(default=None, ge=50, le=5000, description="圆形围栏半径（米）")
    scale: Literal[100, 500, 1000] | None = Field(default=None, description="网格大小（米）")
    loc_type: Literal["allday", "weekday", "weekend", "holiday"] | None = Field(default=None, description="热力日型")
    type: str | None = Field(default=None, max_length=20, description="区域类型：aoi/circle/wkt/adcode")
    type_info: str | int | float | None = Field(default=None, description="区域标识（aoiId / 半径 / WKT 等）")
    xy: str | None = Field(default=None, max_length=80, description="中心点坐标 '经度,纬度'")
    mode: Literal[1, 2, 3] | None = Field(default=None, description="出行方式（云睿口径：1 驾车等）")
    speed_kmh: float | None = Field(default=None, ge=5, le=80, description="骑行速度 km/h（如 12）")
    walk_minutes: int | None = Field(default=None, ge=1, le=30, description="步行分钟数")
    grid_scale: Literal[100, 500, 1000] | None = Field(default=None, description="热力网格大小（米）")

    @field_validator("hours")
    @classmethod
    def _parse_hours(cls, value: list[int] | str | None) -> list[int] | None:
        if value is None:
            return None
        if isinstance(value, str):
            parts = [p.strip() for p in value.split(",") if p.strip() != ""]
            if not parts:
                raise ValueError("hours 不能为空")
            try:
                nums = [int(p) for p in parts]
            except ValueError as exc:
                raise ValueError("hours 需为 0–23 的整数或逗号分隔字符串，如 '17,18,19'") from exc
        elif isinstance(value, list):
            nums = []
            for item in value:
                if isinstance(item, bool) or not isinstance(item, int):
                    raise ValueError("hours 元素需为 0–23 的整数")
                nums.append(item)
        else:
            raise ValueError("hours 需为 0–23 的整数列表或逗号分隔字符串")
        if not nums or any(h < 0 or h > 23 for h in nums):
            raise ValueError("hours 取值需在 0–23 之间")
        return sorted(set(nums))

    @field_validator("xy")
    @classmethod
    def _check_xy(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parts = value.split(",")
        if len(parts) != 2:
            raise ValueError("xy 需为 '经度,纬度'，如 '120.168,30.256'")
        try:
            lng, lat = float(parts[0]), float(parts[1])
        except ValueError as exc:
            raise ValueError("xy 经纬度需为数字") from exc
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            raise ValueError("xy 经纬度超出范围")
        return value


class LocationQueryResult(BaseModel):
    """统一返回结构：source、tool、params、data、caliber、retrieved_at、confidence（+ is_sample 等）。"""

    source: Literal["mock", "mcp"]
    tool: str
    params: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, Any] = Field(default_factory=dict)
    caliber: str
    retrieved_at: str
    confidence: float = Field(ge=0, le=1)
    is_sample: bool = False
    capability: str | None = None
    site_id: str | None = None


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

    async def query(
        self, capability: str, params: dict[str, Any] | None = None
    ) -> LocationQueryResult:
        """按能力 id 查询位置数据，返回统一结构（由各 Provider 实现）。"""

        raise NotImplementedError(f"{self.name} 未实现 query(capability, params)")

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "data_mode": self.data_mode, "is_sample": self.data_mode == "mock"}
