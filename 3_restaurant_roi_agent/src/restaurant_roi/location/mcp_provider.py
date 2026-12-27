import json
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from restaurant_roi.assumptions import load_mock_sites
from restaurant_roi.location.base import (
    AudienceSegment,
    CompetitionData,
    ConsumptionData,
    HeatmapData,
    LocationDataProvider,
    LocationQueryResult,
    MCPProviderNotConfigured,
    MCPResponseError,
    ReachabilityData,
    SiteCandidate,
    SiteNotFoundError,
    SiteSnapshot,
    TrafficData,
)

ToolCaller = Callable[[str, dict[str, Any]], Awaitable[Any]]

_INDEX_KEYS = {
    "uv",
    "index",
    "value",
    "trafficIndex",
    "traffic_index",
    "populationIndex",
    "popIndex",
    "pop_index",
}
_COUNT_KEYS = {"count", "total", "poiCount", "poi_count"}
_AREA_KEYS = {"area", "reachArea", "reach_area"}
_TGI_KEYS = {"tgi", "TGI"}
_CONSUMPTION_KEYS = {
    "consumption_level",
    "consumptionLevel",
    "dining_consumption_level",
    "diningConsumptionLevel",
    "consumption_level_10",
}
_HEAT_KEYS = {"index", "heat", "heatIndex", "heat_index", "value", "uv"}

# 云睿 MCP 工具名（与能力目录 id 保持一致，便于替换/映射）
TOOL_TRAFFIC_AOI_DAY = "traffic_aoi_day"
TOOL_RESIDENT_AOI_MONTH = "resident_aoi_month"
TOOL_POI_COUNT = "poi_count_region"
TOOL_REACHABILITY_WALK = "reachability_walk"
TOOL_TRAFFIC_HEAT_GRID_DAY = "traffic_heat_grid_day"

# 17 项位置能力 → 云睿 MCP 工具名（当前与能力 id 同名；真实接入时按官方工具清单校正）
CAPABILITY_TOOL_MAP: dict[str, str] = {
    "resident_region_month": "resident_region_month",
    "resident_aoi_month": "resident_aoi_month",
    "traffic_region_day": "traffic_region_day",
    "traffic_aoi_day": "traffic_aoi_day",
    "traffic_region_hour": "traffic_region_hour",
    "traffic_aoi_hour": "traffic_aoi_hour",
    "resident_fence_month": "resident_fence_month",
    "traffic_fence_day": "traffic_fence_day",
    "traffic_fence_hour": "traffic_fence_hour",
    "vehicle_fence_day": "vehicle_fence_day",
    "resident_heat_grid": "resident_heat_grid",
    "traffic_heat_grid_day": "traffic_heat_grid_day",
    "traffic_heat_grid_hour": "traffic_heat_grid_hour",
    "poi_count_region": "poi_count_region",
    "poi_detail_region": "poi_detail_region",
    "reachability_walk": "reachability_walk",
    "reachability_drive_ride": "reachability_drive_ride",
}


def _as_payload(raw: Any, tool_name: str) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MCPResponseError(f"{tool_name} 返回不是合法 JSON：{exc}") from exc
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump()
    if not isinstance(raw, dict):
        raise MCPResponseError(f"{tool_name} 返回结构不是对象：{type(raw).__name__}")
    return raw


def _iter_dicts(obj: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        found.append(obj)
        for value in obj.values():
            found.extend(_iter_dicts(value))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_iter_dicts(item))
    return found


def _first_number(payload: Any, keys: set[str]) -> float | None:
    for d in _iter_dicts(payload):
        for key in keys:
            value = d.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
            if isinstance(value, list):
                numbers = [
                    float(v)
                    for v in value
                    if isinstance(v, (int, float)) and not isinstance(v, bool)
                ]
                if numbers:
                    return numbers[0]
    return None


def normalize_traffic_day(payload: Any) -> float:
    payload = _as_payload(payload, TOOL_TRAFFIC_AOI_DAY)
    value = _first_number(payload.get("data", payload), _INDEX_KEYS)
    if value is None:
        raise MCPResponseError("客流分析返回中未找到客流指数（uv/index/value 等字段）")
    return value


def normalize_resident_index(payload: Any) -> float | None:
    payload = _as_payload(payload, TOOL_RESIDENT_AOI_MONTH)
    return _first_number(payload.get("data", payload), _INDEX_KEYS)


def normalize_poi_count(payload: Any, tool_name: str = TOOL_POI_COUNT) -> int:
    payload = _as_payload(payload, tool_name)
    scope = payload.get("data", payload)
    for d in _iter_dicts(scope):
        for key in _COUNT_KEYS:
            if key not in d:
                continue
            value = d[key]
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                return int(value)
            if isinstance(value, list):
                nums = [
                    item.get("count", item.get("value"))
                    for item in value
                    if isinstance(item, dict)
                ]
                nums = [n for n in nums if isinstance(n, (int, float)) and not isinstance(n, bool)]
                if nums:
                    return int(sum(nums))
                plain = [v for v in value if isinstance(v, (int, float)) and not isinstance(v, bool)]
                if plain:
                    return int(sum(plain))
    raise MCPResponseError(f"{tool_name} 返回中未找到点位数量（data.count）")


def normalize_reachability_area(payload: Any) -> float:
    payload = _as_payload(payload, TOOL_REACHABILITY_WALK)
    scope = payload.get("data", payload)
    value = _first_number(scope, _AREA_KEYS)
    if value is None:
        raise MCPResponseError("步行可达圈返回中未找到可达面积（area）")
    return value


def normalize_heatmap_indices(payload: Any) -> list[float]:
    payload = _as_payload(payload, TOOL_TRAFFIC_HEAT_GRID_DAY)
    scope = payload.get("data", payload)
    for d in _iter_dicts(scope):
        for key in ("areaData", "heat", "indices", "grids", "list", "hot"):
            value = d.get(key)
            if isinstance(value, list) and value:
                if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
                    return [float(v) for v in value]
                indices = []
                for item in value:
                    if isinstance(item, dict):
                        for hk in _HEAT_KEYS:
                            if isinstance(item.get(hk), (int, float)):
                                indices.append(float(item[hk]))
                                break
                if indices:
                    return indices
    raise MCPResponseError("客流热力返回中未找到网格热力指数（areaData/index）")


def normalize_tgi(payload: Any, segment_hint: str | None = None) -> float | None:
    payload = _as_payload(payload, TOOL_RESIDENT_AOI_MONTH)
    candidates: list[tuple[str, float]] = []
    for d in _iter_dicts(payload.get("data", payload)):
        for key in _TGI_KEYS:
            value = d.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                label = str(d.get("name") or d.get("label") or d.get("tag") or d.get("segment") or "")
                candidates.append((label, float(value)))
    if not candidates:
        return None
    if segment_hint:
        for label, value in candidates:
            if segment_hint in label:
                return value
    return candidates[0][1]


def normalize_consumption_level(payload: Any) -> float | None:
    payload = _as_payload(payload, TOOL_RESIDENT_AOI_MONTH)
    value = _first_number(payload.get("data", payload), _CONSUMPTION_KEYS)
    if value is None:
        return None
    # 仅接受 1–10 等级口径；0–1 的分布占比不当作等级
    if 1 <= value <= 10:
        return value
    return None


class MCPProvider(LocationDataProvider):
    """云睿 MCP 适配器。

    - 注入 `tool_caller(tool_name, arguments) -> dict` 即可接入真实 MCP 工具调用
      （例如由 langchain-mcp-adapters / MCP ClientSession 包装得到）。
    - 本适配器只做「参数构造 + 响应归一化 + 口径标注」，不伪造缺失字段；
      缺失的关键字段会抛出 MCPResponseError，调用方据此降级或提示，不会静默造数。
    - 未注入调用器时构造即抛 MCPProviderNotConfigured，由 LocationService 显式回退 Mock。

    真实 MCP 接入点与配置位置（不硬编码密钥）：
    - 配置项（环境变量前缀 RESTAURANT_）：`RESTAURANT_LOCATION_PROVIDER=mcp`、
      `RESTAURANT_MCP_ENDPOINT=<云睿 MCP SSE/StreamableHTTP 地址>`、
      `RESTAURANT_MCP_TOKEN=<访问令牌>`（仅从环境变量/.env 读取，见 config.Settings）。
    - 鉴权：由传输层在请求头 `Authorization: Bearer <token>` 中携带，本适配器不打印、不落库令牌。
    - 接入点：在 `LocationService.from_settings` 构造 MCPProvider 时注入
      `tool_caller(tool_name, arguments) -> dict`（可用 MCP ClientSession /
      langchain-mcp-adapters 包装 `call_tool`）；能力名与云睿工具名映射表见
      `CAPABILITY_TOOL_MAP`。17 项 `query(capability, params)` 为统一占位入口，
      未注入 `tool_caller` 时显式报错，不伪造 MCP 返回。
    """

    name = "mcp-provider"
    data_mode = "mcp"

    def __init__(
        self,
        tool_caller: ToolCaller | None = None,
        *,
        endpoint: str | None = None,
        token: str | None = None,
        category_codes: dict[str, str] | None = None,
        brand_codes: dict[str, str] | None = None,
        ds: str = "202609",
    ) -> None:
        if tool_caller is None:
            hint = "已提供 endpoint/token，但 Phase 1 尚未接入 HTTP 传输层" if endpoint else "未注入 tool_caller"
            raise MCPProviderNotConfigured(
                f"MCPProvider 未就绪：{hint}。请通过 tool_caller 注入云睿 MCP 工具调用器，或使用 mock provider。"
            )
        self._tool_caller = tool_caller
        self._endpoint = endpoint
        self._token = token
        self._category_codes = category_codes or {}
        self._brand_codes = brand_codes or {}
        self._ds = ds
        raw = load_mock_sites()
        self._sites: dict[str, dict[str, Any]] = {s["site_id"]: s for s in raw["sites"]}
        self._cities: dict[str, dict[str, Any]] = raw["cities"]
        self._meta: dict[str, Any] = raw["meta"]

    async def _call(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            raw = await self._tool_caller(tool_name, args)
        except MCPResponseError:
            raise
        except Exception as exc:  # noqa: BLE001 - 适配层需要把上游异常统一为可审计错误
            raise MCPResponseError(f"调用 {tool_name} 失败：{exc}") from exc
        return _as_payload(raw, tool_name)

    async def list_sites(
        self, city: str | None = None, store_type: str | None = None
    ) -> list[SiteCandidate]:
        result = []
        for raw in self._sites.values():
            if city and raw["city"] != city:
                continue
            if store_type and raw["store_type"] != store_type:
                continue
            result.append(
                SiteCandidate(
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
                    data_mode="mcp",
                    is_sample=False,
                    source_note="站点标识/坐标为本地演示注册表；位置指标由云睿 MCP 查询返回。",
                )
            )
        return sorted(result, key=lambda s: s.site_id)

    async def get_snapshot(self, site_id: str, category: str | None = None) -> SiteSnapshot:
        raw = self._sites.get(site_id)
        if not raw:
            raise SiteNotFoundError(f"未在 MCP 站点注册表中找到点位：{site_id}")
        ds = self._ds
        month = f"{ds[:4]}-{ds[4:6]}" if len(ds) >= 6 else ds
        trace: list[str] = []

        traffic_raw = await self._call(
            TOOL_TRAFFIC_AOI_DAY, {"ds": ds, "aoiId": raw["aoi_id"], "dayType": "allday"}
        )
        trace.append(TOOL_TRAFFIC_AOI_DAY)
        traffic_index = normalize_traffic_day(traffic_raw)

        weekend_index: float | None = None
        try:
            weekend_raw = await self._call(
                TOOL_TRAFFIC_AOI_DAY, {"ds": ds, "aoiId": raw["aoi_id"], "dayType": "weekend"}
            )
            trace.append(f"{TOOL_TRAFFIC_AOI_DAY}:weekend")
            weekend_index = normalize_traffic_day(weekend_raw)
        except MCPResponseError:
            weekend_index = None

        resident_raw = await self._call(
            TOOL_RESIDENT_AOI_MONTH,
            {
                "ds": ds,
                "aoiId": raw["aoi_id"],
                "statsType": "permanent",
                "profile": "人口指数,消费水平分布",
                "tgiFlag": "true",
            },
        )
        trace.append(TOOL_RESIDENT_AOI_MONTH)
        resident_index = normalize_resident_index(resident_raw)
        tgi_value = normalize_tgi(resident_raw)
        consumption_level = normalize_consumption_level(resident_raw)

        category_key = category or "tea"
        category_code = self._category_codes.get(category_key)
        if not category_code:
            raise MCPProviderNotConfigured(
                f"MCPProvider 缺少品类 {category_key} 的分类码映射（category_codes），无法查询周边竞争；请按云睿最新分类码表配置。"
            )
        poi_raw = await self._call(
            TOOL_POI_COUNT,
            {
                "ds": ds,
                "type": "aoi",
                "typeInfo": raw["aoi_id"],
                "brandOrCategory": "category",
                "code": category_code,
            },
        )
        trace.append(TOOL_POI_COUNT)
        poi_count = normalize_poi_count(poi_raw)

        same_brand_count = 0
        brand_code = self._brand_codes.get(category_key) or self._brand_codes.get("default")
        if brand_code:
            brand_raw = await self._call(
                TOOL_POI_COUNT,
                {
                    "ds": ds,
                    "type": "aoi",
                    "typeInfo": raw["aoi_id"],
                    "brandOrCategory": "brand",
                    "code": brand_code,
                },
            )
            trace.append(f"{TOOL_POI_COUNT}:brand")
            same_brand_count = normalize_poi_count(brand_raw, f"{TOOL_POI_COUNT}:brand")

        reach_raw = await self._call(
            TOOL_REACHABILITY_WALK,
            {"xy": f"{raw['lng']},{raw['lat']}", "typeInfo": 10},
        )
        trace.append(TOOL_REACHABILITY_WALK)
        walk_area = normalize_reachability_area(reach_raw)

        heat_raw = await self._call(
            TOOL_TRAFFIC_HEAT_GRID_DAY,
            {"ds": ds, "type": "aoi", "typeInfo": raw["aoi_id"], "locType": "allday", "scale": 500},
        )
        trace.append(TOOL_TRAFFIC_HEAT_GRID_DAY)
        heat_indices = normalize_heatmap_indices(heat_raw)

        city_meta = self._cities[raw["city"]]
        missing_notes = []
        if consumption_level is None:
            missing_notes.append("云睿返回未提供 1–10 消费等级（测算时将显式按中性 5 级假设处理）")
        if tgi_value is None:
            missing_notes.append("云睿返回未提供客群 TGI（测算时将显式按中性 1.0 假设处理）")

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
            rent_per_sqm_sample=None,
            property_fee_per_sqm_sample=None,
            traffic=TrafficData(
                monthly_day_traffic_index=traffic_index,
                weekday_index=None,
                weekend_index=weekend_index,
                peak_hours={},
                data_month=month,
            ),
            competition=CompetitionData(
                category_poi_count_1000m=poi_count,
                same_brand_count_1000m=same_brand_count,
                all_poi_counts_1000m={category_key: poi_count},
                poi_category=category_key,
            ),
            consumption=ConsumptionData(
                consumption_level_10=consumption_level,
                dining_consumption_level_10=consumption_level,
                resident_population_index=resident_index,
            ),
            audience=(
                [AudienceSegment(segment="云睿返回首选客群", tgi=tgi_value)]
                if tgi_value is not None
                else []
            ),
            reachability=ReachabilityData(walk_minutes=10, walk_10min_area_sqkm=walk_area),
            heatmap=HeatmapData(scale_m=500, indices=heat_indices),
            confidence=0.85 if not missing_notes else 0.72,
            data_mode="mcp",
            is_sample=False,
            as_of=month,
            source_note=(
                "云睿 MCP 返回数据（经适配器归一化）；位置指数为相对指数，不是精确人数。"
                + ("；" + "；".join(missing_notes) if missing_notes else "")
            ),
            tool_trace=trace,
            city_baseline_traffic_index=city_meta["baseline_daily_traffic_index"],
        )

    async def query(
        self, capability: str, params: dict[str, Any] | None = None
    ) -> LocationQueryResult:
        """17 项能力的统一入口（占位）。

        真实接入需要注入 tool_caller + endpoint + token，并按云睿最新文档确认各工具
        参数（camelCase）与响应字段后逐项开放；未配置时显式失败，绝不返回 source=mcp 的假数据。
        """

        if capability not in CAPABILITY_TOOL_MAP:
            raise MCPResponseError(f"未知能力：{capability}")
        raise MCPProviderNotConfigured(
            f"MCPProvider.query 尚未接入能力 {capability}（计划映射到云睿 MCP 工具 "
            f"{CAPABILITY_TOOL_MAP[capability]}）。请配置 RESTAURANT_MCP_ENDPOINT、"
            "RESTAURANT_MCP_TOKEN 并注入 tool_caller 后启用；当前请使用 location_provider=mock。"
        )
