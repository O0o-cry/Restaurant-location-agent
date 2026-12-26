from __future__ import annotations

import asyncio

import pytest

from restaurant_roi.config import Settings
from restaurant_roi.location import (
    LocationService,
    MCPProvider,
    MCPProviderNotConfigured,
    MCPResponseError,
    MockProvider,
    SiteNotFoundError,
    compute_location_score,
)
from restaurant_roi.location import mcp_provider as mcp_mod


@pytest.fixture(scope="module")
def mock_provider() -> MockProvider:
    return MockProvider()


def test_mock_list_sites_filters(mock_provider: MockProvider):
    all_sites = asyncio.run(mock_provider.list_sites())
    assert len(all_sites) == 8
    hz = asyncio.run(mock_provider.list_sites(city="杭州"))
    assert [s.site_id for s in hz] == ["HZ-COMM-01", "HZ-MALL-01", "HZ-MALL-02", "HZ-MALL-03", "HZ-STREET-01"]
    mall = asyncio.run(mock_provider.list_sites(store_type="mall"))
    assert {s.site_id for s in mall} == {"HZ-MALL-01", "HZ-MALL-02", "HZ-MALL-03", "CD-MALL-01"}
    community_cd = asyncio.run(mock_provider.list_sites(city="成都", store_type="community"))
    assert [s.site_id for s in community_cd] == ["CD-COMM-01"]
    assert all(s.is_sample and s.data_mode == "mock" for s in all_sites)


def test_mock_snapshot_fields_and_category_switch(mock_provider: MockProvider):
    snap = asyncio.run(mock_provider.get_snapshot("HZ-MALL-01", category="tea"))
    assert snap.data_mode == "mock"
    assert snap.is_sample is True
    assert snap.as_of == "2026-09"
    assert snap.traffic.monthly_day_traffic_index == 150000
    assert snap.traffic.weekday_index == 118000
    assert snap.traffic.weekend_index == 210000
    assert snap.competition.category_poi_count_1000m == 14
    assert snap.competition.same_brand_count_1000m == 1
    assert snap.competition.poi_category == "tea"
    assert snap.consumption.consumption_level_10 == 8
    assert snap.primary_tgi == pytest.approx(1.32)
    assert snap.reachability.walk_10min_area_sqkm == pytest.approx(0.85)
    assert snap.heatmap.scale_m == 500
    assert snap.heatmap.indices == [34.5, 79.1, 62.4, 100.0]
    assert snap.city_baseline_traffic_index == 105000
    assert snap.confidence == pytest.approx(0.72)
    assert snap.rent_per_sqm_sample == 260
    assert "不是精确人数" in snap.traffic.note
    assert "不是百分比" in snap.audience[0].note
    assert "商场分区" in snap.competition.note
    assert "不按月份统计" in snap.reachability.note
    coffee = asyncio.run(mock_provider.get_snapshot("HZ-MALL-01", category="coffee"))
    assert coffee.competition.category_poi_count_1000m == 11
    assert coffee.competition.same_brand_count_1000m == 2


def test_mock_snapshot_deterministic_and_unknown_site(mock_provider: MockProvider):
    a = asyncio.run(mock_provider.get_snapshot("HZ-COMM-01", category="tea"))
    b = asyncio.run(mock_provider.get_snapshot("HZ-COMM-01", category="tea"))
    assert a.model_dump() == b.model_dump()
    with pytest.raises(SiteNotFoundError):
        asyncio.run(mock_provider.get_snapshot("NOT-EXIST-99", category="tea"))


def test_location_score_formula(mock_provider: MockProvider):
    snap = asyncio.run(mock_provider.get_snapshot("HZ-MALL-01", category="tea"))
    scores = compute_location_score(snap)
    assert scores["total"] == pytest.approx(73.4)
    assert scores["traffic_ratio"] == pytest.approx(150000 / 105000, rel=1e-4)
    assert scores["traffic_score"] == pytest.approx(min(100, (150000 / 105000) / 1.5 * 100), abs=0.1)
    assert scores["competition_score"] == pytest.approx(100 - 6 * (14 - 2))
    assert scores["consumption_score"] == pytest.approx((8 - 1) / 9 * 100, abs=0.1)
    assert scores["reachability_score"] == pytest.approx(85.0)
    assert scores["audience_fit_score"] == pytest.approx((1.32 - 0.6) / 0.8 * 100, abs=0.1)
    assert 0 <= scores["total"] <= 100
    community = asyncio.run(mock_provider.get_snapshot("HZ-COMM-01", category="tea"))
    assert compute_location_score(community)["total"] < scores["total"]


def test_mcp_provider_requires_tool_caller():
    with pytest.raises(MCPProviderNotConfigured):
        MCPProvider()
    service = LocationService.from_settings(Settings(location_provider="mcp"))
    info = service.info()
    assert info["provider_requested"] == "mcp"
    assert info["provider_active"] == "mock-provider"
    assert info["data_mode"] == "mock"
    assert info["is_sample"] is True
    assert "MCPProvider" in info["fallback_reason"]


def test_normalizers_for_mcp_payloads():
    assert mcp_mod.normalize_traffic_day({"data": {"query": {"uv": 130159}}}) == 130159
    assert mcp_mod.normalize_traffic_day('{"data": {"index": 42}}') == 42
    with pytest.raises(MCPResponseError):
        mcp_mod.normalize_traffic_day({"data": {"query": {}}})
    assert mcp_mod.normalize_poi_count({"data": {"count": [{"count": 14}]}}) == 14
    assert mcp_mod.normalize_poi_count({"data": {"count": 5}}) == 5
    with pytest.raises(MCPResponseError):
        mcp_mod.normalize_poi_count({"data": {}})
    assert mcp_mod.normalize_reachability_area({"data": {"indexData": {"query": {"area": 0.8185}}}}) == pytest.approx(0.8185)
    assert mcp_mod.normalize_heatmap_indices(
        {"data": {"query": {"areaData": [{"heatIndex": 34.49}, {"heatIndex": 79.09}]}}}
    ) == pytest.approx([34.49, 79.09])
    assert mcp_mod.normalize_heatmap_indices({"data": {"indices": [1, 2.5]}}) == [1.0, 2.5]
    with pytest.raises(MCPResponseError):
        mcp_mod.normalize_heatmap_indices({"data": {}})
    payload = {"data": {"query": {"tgi": [{"name": "a", "tgi": 1.2}, {"name": "年轻", "tgi": 1.4}]}}}
    assert mcp_mod.normalize_tgi(payload) == pytest.approx(1.2)
    assert mcp_mod.normalize_tgi(payload, "年轻") == pytest.approx(1.4)
    assert mcp_mod.normalize_consumption_level({"data": {"query": {"consumption_level": 8}}}) == 8
    assert mcp_mod.normalize_consumption_level({"data": {"query": {"consumption_level": 0.23}}}) is None


def test_mcp_provider_with_fake_tool_caller():
    calls: list[tuple[str, dict]] = []

    async def fake_caller(tool: str, args: dict):
        calls.append((tool, args))
        if tool == "traffic_aoi_day":
            return {"data": {"query": {"uv": 130000 if args["dayType"] == "allday" else 180000}}}
        if tool == "resident_aoi_month":
            return {
                "data": {
                    "query": {
                        "uv": 30000,
                        "tgi": [{"name": "年轻客群", "tgi": 1.25}],
                        "consumption_level": 7,
                    }
                }
            }
        if tool == "poi_count_region":
            if args["brandOrCategory"] == "brand":
                return {"data": {"count": 3}}
            return {"data": {"count": [{"code": "DEMO", "count": 9}]}}
        if tool == "reachability_walk":
            return {"data": {"indexData": {"query": {"area": 0.77, "wkt": "POLYGON((0 0,1 0,1 1,0 0))"}}}}
        if tool == "traffic_heat_grid_day":
            return {"data": {"query": {"areaData": [{"index": 20.0}, {"index": 80.0}]}}}
        raise AssertionError(f"unexpected tool {tool}")

    provider = MCPProvider(
        fake_caller,
        category_codes={"tea": "DEMO"},
        brand_codes={"tea": "BRAND"},
    )
    snap = asyncio.run(provider.get_snapshot("HZ-MALL-01", category="tea"))
    assert snap.data_mode == "mcp"
    assert snap.is_sample is False
    assert snap.traffic.monthly_day_traffic_index == 130000
    assert snap.traffic.weekend_index == 180000
    assert snap.competition.category_poi_count_1000m == 9
    assert snap.competition.same_brand_count_1000m == 3
    assert snap.reachability.walk_10min_area_sqkm == pytest.approx(0.77)
    assert snap.primary_tgi == pytest.approx(1.25)
    assert snap.consumption.consumption_level_10 == 7
    assert max(snap.heatmap.indices) == 80.0
    assert snap.rent_per_sqm_sample is None
    assert snap.property_fee_per_sqm_sample is None
    assert snap.confidence == pytest.approx(0.85)
    assert "mcp_provider" not in snap.source_note
    assert "云睿 MCP" in snap.source_note
    assert "poi_count_region" in snap.tool_trace
    assert "traffic_heat_grid_day" in snap.tool_trace
    assert any(c[0] == "traffic_aoi_day" and c[1]["dayType"] == "weekend" for c in calls)
    assert any(c[0] == "poi_count_region" and c[1]["brandOrCategory"] == "brand" for c in calls)


def test_mcp_provider_missing_codes_and_upstream_error():
    async def ok_caller(tool: str, args: dict):
        if tool == "traffic_aoi_day":
            return {"data": {"query": {"uv": 1000}}}
        if tool == "resident_aoi_month":
            return {"data": {"query": {"uv": 100}}}
        raise AssertionError(tool)

    provider = MCPProvider(ok_caller)
    with pytest.raises(MCPProviderNotConfigured):
        asyncio.run(provider.get_snapshot("HZ-MALL-01", category="tea"))

    async def broken_caller(tool: str, args: dict):
        raise RuntimeError("upstream timeout")

    broken = MCPProvider(broken_caller, category_codes={"tea": "DEMO"})
    with pytest.raises(MCPResponseError):
        asyncio.run(broken.get_snapshot("HZ-MALL-01", category="tea"))
