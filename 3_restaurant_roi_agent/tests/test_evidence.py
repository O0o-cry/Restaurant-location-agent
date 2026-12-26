from __future__ import annotations

import re

import pytest

EV_ID_RE = re.compile(r"^EV-[0-9A-F]{8}$")

CORE_METRIC_KEYS = [
    "scenario.area_sqm",
    "scenario.budget",
    "loc.traffic_index",
    "loc.competition_poi",
    "loc.consumption_level",
    "loc.audience_tgi",
    "loc.walk_area",
    "loc.score.total",
    "rate.total_variable",
    "rate.contribution_margin",
    "onetime.total",
    "monthly.fixed_cash",
    "monthly.fixed_total",
    "revenue.avg_ticket",
    "revenue.neutral_daily",
    "revenue.neutral_monthly",
    "profit.monthly_cashflow",
    "profit.monthly_accounting",
    "payback.months",
    "roi.annual",
    "breakeven.daily_accounting",
    "breakeven.daily_customers_accounting",
    "budget.gap",
    "budget.remaining",
    "budget.reserve_months",
    "sens.pessimistic.payback",
    "sens.optimistic.payback",
    "score.total",
    "verdict.threshold_high",
]


def _all_evidence(client, pid, vid):
    resp = client.get(f"/api/projects/{pid}/evidence", params={"version_id": vid, "limit": 1000})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_evidence_index_and_db_rows_match(make_project, client):
    pid = None
    detail, _, vdetail, result = make_project()
    pid, vid = detail["id"], vdetail["id"]
    index = result["evidence_index"]
    ev_map = result["evidence_map"]
    assert len(index) == 159
    assert len(set(index)) == len(index)
    for eid in index:
        assert EV_ID_RE.match(eid), eid
    assert set(ev_map.values()).issubset(set(index))
    assert len(set(ev_map.values())) == len(ev_map)
    for key in CORE_METRIC_KEYS:
        assert key in ev_map, key
        metric = result["metrics"][key]
        assert metric["evidence_id"] == ev_map[key]
        assert index[ev_map[key]]["value_num"] == (metric["value"] if metric["value"] is not None else index[ev_map[key]]["value_num"])
    rows = _all_evidence(client, pid, vid)
    assert len(rows) == len(index)
    assert {r["evidence_id"] for r in rows} == set(index)
    assert all(r["version_id"] == vid and r["project_id"] == pid for r in rows)
    counts = result["meta"]["evidence_counts"]
    assert counts == {"user": 9, "mock": 17, "mcp": 0, "assumption": 36, "computed": 97}
    assert sum(counts.values()) == len(index)


def test_evidence_source_type_filters(make_project, client):
    detail, _, vdetail, result = make_project()
    pid, vid = detail["id"], vdetail["id"]
    counts = result["meta"]["evidence_counts"]
    for source_type in ("user", "mock", "assumption", "computed"):
        resp = client.get(
            f"/api/projects/{pid}/evidence",
            params={"version_id": vid, "source_type": source_type, "limit": 1000},
        )
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == counts[source_type], source_type
        assert all(r["source_type"] == source_type for r in rows)
    mcp_rows = client.get(
        f"/api/projects/{pid}/evidence", params={"source_type": "mcp", "limit": 1000}
    ).json()
    assert mcp_rows == []
    filtered = client.get(
        f"/api/projects/{pid}/evidence", params={"version_id": vid, "metric": "loc.", "limit": 1000}
    ).json()
    assert len(filtered) >= 14
    assert all("loc." in r["metric"] for r in filtered)


def test_lineage_closure_and_metric_links(make_project):
    _, _, _, result = make_project()
    index = result["evidence_index"]
    ev_map = result["evidence_map"]
    for eid, rec in index.items():
        for parent in rec["lineage"]:
            assert parent in index, f"{rec['key']} 的血缘 {parent} 不在证据库中"
    total = index[ev_map["onetime.total"]]
    assert total["source_type"] == "computed"
    assert total["tool_name"] == "restaurant_roi.finance.compute_plan"
    assert total["unit"] == "元"
    assert len(total["lineage"]) >= 9
    payback = index[ev_map["payback.months"]]
    assert payback["lineage"] == [ev_map["onetime.total"], ev_map["profit.monthly_cashflow"]]
    assert payback["caliber"] == "回本周期 = 一次性总投入 ÷ 中性月经营净现金流；月净现金流 ≤ 0 时记为无法回本"
    score = index[ev_map["score.total"]]
    assert len(score["lineage"]) == 5
    assert index[ev_map["budget.gap"]]["lineage"] == [ev_map["scenario.budget"], ev_map["onetime.total"]]
    # 计算类证据的关键数字均带口径说明
    for key in CORE_METRIC_KEYS:
        assert index[ev_map[key]]["caliber"], key


def test_location_evidence_is_labeled_sample_and_caliber_explicit(make_project):
    _, _, _, result = make_project()
    idx = result["evidence_index"]
    ev = result["evidence_map"]
    traffic = idx[ev["loc.traffic_index"]]
    assert traffic["source_type"] == "mock"
    assert traffic["source_name"] == "mock_provider.get_snapshot"
    assert traffic["tool_name"] == "mock_provider.get_snapshot"
    assert traffic["is_sample"] is True
    assert traffic["as_of"] == "2026-09"
    assert traffic["unit"] == "指数"
    assert traffic["confidence"] == pytest.approx(0.72)
    assert traffic["params"] == {
        "site_id": "HZ-MALL-01",
        "capability": "traffic_aoi_day",
        "dayType": "allday",
        "month": "2026-09",
    }
    assert "不是精确人数" in traffic["caliber"]
    tgi = idx[ev["loc.audience_tgi"]]
    assert "不是百分比" in tgi["caliber"]
    poi = idx[ev["loc.competition_poi"]]
    assert "商场分区" in poi["caliber"]
    assert poi["params"]["radius_m"] == 1000
    walk = idx[ev["loc.walk_area"]]
    assert "不按月份统计" in walk["caliber"]
    assert walk["unit"] == "km²"
    heat = idx[ev["loc.heatmap_max"]]
    assert "不是人数" in heat["caliber"]
    for key in ev:
        if key.startswith("loc.") and not key.startswith("loc.score") and key not in ("loc.traffic_ratio",):
            rec = idx[ev[key]]
            if rec["source_name"] == "mock_provider.get_snapshot":
                assert rec["is_sample"] is True
                assert rec["source_type"] == "mock"


def test_user_and_computed_evidence_semantics(make_project):
    _, _, _, result = make_project()
    idx = result["evidence_index"]
    ev = result["evidence_map"]
    area = idx[ev["scenario.area_sqm"]]
    assert area["source_type"] == "user"
    assert area["value_num"] == pytest.approx(30.0)
    assert area["is_sample"] is False
    assert area["confidence"] == pytest.approx(0.95)
    rent = idx[ev["monthly.rent"]]
    assert rent["source_type"] == "computed"
    assert rent["lineage"] == [ev["loc.rent_per_sqm_sample"], ev["scenario.area_sqm"]]
    assert "示例" in rent["caliber"]
    assert rent["value_num"] == pytest.approx(7800.0)


def test_risk_items_link_to_evidence(make_project):
    _, _, _, result = make_project()
    ev = result["evidence_map"]
    risks = {r["code"]: r for r in result["risks"]}
    assert risks["thin_budget_buffer"]["evidence_id"] == ev["budget.remaining"]
    assert risks["thin_budget_buffer"]["severity"] == "medium"
    assert risks["short_payback_caution"]["evidence_id"] == ev["payback.months"]
    assert risks["capacity_capped"]["evidence_id"] == ev["revenue.neutral_daily"]
    assert risks["first_timer_checklist"]["evidence_id"] is None
    assert risks["sample_data"]["severity"] == "info"
    for r in result["risks"]:
        if r["evidence_id"] is not None:
            assert r["evidence_id"] in result["evidence_index"]


def test_evidence_detail_endpoint_returns_lineage_records(make_project, client):
    detail, _, vdetail, result = make_project()
    pid = detail["id"]
    payback_id = result["evidence_map"]["payback.months"]
    resp = client.get(f"/api/evidence/{payback_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["evidence_id"] == payback_id
    assert body["metric"] == "payback.months"
    assert body["value_num"] == pytest.approx(result["metrics"]["payback.months"]["value"])
    lineage_ids = body["lineage"]
    assert [rec["evidence_id"] for rec in body["lineage_records"]] == lineage_ids
    by_key = {rec["metric"]: rec for rec in body["lineage_records"]}
    assert by_key["onetime.total"]["value_num"] == pytest.approx(299900.0)
    assert by_key["profit.monthly_cashflow"]["value_num"] == pytest.approx(
        result["metrics"]["profit.monthly_cashflow"]["value"]
    )
    not_found = client.get("/api/evidence/EV-NOPE0000")
    assert not_found.status_code == 404
    assert not_found.json()["detail"]["code"] == "not_found"
    # 带血缘记录的证据可以继续向上追溯一层
    top_id = body["lineage_records"][0]["evidence_id"]
    top = client.get(f"/api/evidence/{top_id}").json()
    assert top["metric"] == "onetime.total"
    assert len(top["lineage_records"]) == len(top["lineage"]) >= 9
