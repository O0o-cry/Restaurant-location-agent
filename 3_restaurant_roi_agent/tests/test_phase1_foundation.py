"""阶段一（可运行底座）测试：Schema / SQLite / MockProvider 17 项能力 / 7 个最小 API。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from restaurant_roi.assumptions import load_catalog, load_mock_fixtures
from restaurant_roi.db import Database, init_db
from restaurant_roi.domain import (
    CAPABILITY_IDS,
    CalculationResult,
    CostAssumptions,
    Evidence,
    LocationQueryRequest,
    PlanVersion,
    RevenueRange,
    SiteCandidate,
    UserProfile,
)
from restaurant_roi.location import (
    MCPProvider,
    MCPProviderNotConfigured,
    MockProvider,
    SiteNotFoundError,
)
from restaurant_roi.location.base import (
    LocationParamError,
    LocationQueryResult,
    UnknownCapabilityError,
)
from restaurant_roi.models import (
    AssumptionSet,
    AuditLog,
    CalculationResultRecord,
    Evidence as EvidenceRow,
    PlanVersion as PlanVersionRow,
    Project,
    SiteCandidateRecord,
    ToolCall,
    UserProfileRecord,
)

REQUIRED_TABLES = {
    "projects",
    "user_profiles",
    "site_candidates",
    "assumption_sets",
    "plan_versions",
    "evidence",
    "tool_calls",
    "calculation_results",
    "audit_logs",
}


# ---------------------------------------------------------------- Schema
def test_schema_user_profile_and_cost_assumptions():
    profile = UserProfile(
        city="杭州市",
        business_area=" 湖滨商圈 ",
        category="奶茶",
        brand=" 蜜雪冰城 ",
        store_type="mall",
        area_sqm=30,
        budget=300000,
        experience="first_timer",
        involvement="full_time",
        risk_preference="conservative",
    )
    assert profile.city == "杭州"
    assert profile.business_area == "湖滨商圈" and profile.brand == "蜜雪冰城"
    assert profile.category == "tea"
    assert profile.missing_required() == []
    assert UserProfile(city="杭州").missing_required() == ["category", "store_type", "area_sqm", "budget"]

    with pytest.raises(ValidationError):
        UserProfile(store_type="airport")
    with pytest.raises(ValidationError):
        UserProfile(area_sqm=-1)
    with pytest.raises(ValidationError):
        UserProfile(budget=100, unknown_field="x")
    with pytest.raises(ValidationError):
        UserProfile(category="未知品类XYZ")

    a = CostAssumptions()
    assert a.upfront_total == pytest.approx(299900.0)
    assert a.monthly_fixed_total == pytest.approx(19220.0)
    assert a.model_dump()["cogs_ratio"] == pytest.approx(0.36)
    with pytest.raises(ValidationError):
        CostAssumptions(cogs_ratio=0.95, platform_fee_ratio=0.05)
    with pytest.raises(ValidationError):
        CostAssumptions(avg_ticket=0)
    with pytest.raises(ValidationError):
        CostAssumptions(operating_days=32)


def test_schema_site_evidence_calculation_plan_version():
    site = SiteCandidate(
        site_id="HZ-MALL-01",
        site_type="mall",
        location_indicators={"traffic_index": 150000},
        revenue_range=RevenueRange(
            pessimistic_daily_revenue=4000,
            neutral_daily_revenue=5000,
            optimistic_daily_revenue=6000,
        ),
    )
    assert site.is_sample is True and site.site_type == "mall"
    with pytest.raises(ValidationError):
        SiteCandidate(site_id="X", site_type="villa")
    with pytest.raises(ValidationError):
        RevenueRange(
            pessimistic_daily_revenue=-1,
            neutral_daily_revenue=1,
            optimistic_daily_revenue=1,
        )

    ev = Evidence(
        evidence_id="EV-ABC12345",
        type="location",
        source="mock",
        tool="traffic_aoi_day",
        params={"site_id": "HZ-MALL-01"},
        raw_result_ref="tool_calls:1",
        caliber="相对指数，不是精确人数",
        retrieved_at="2026-12-26T00:00:00+00:00",
        confidence=0.72,
    )
    assert ev.source == "mock" and ev.caliber
    with pytest.raises(ValidationError):
        Evidence(
            evidence_id="EV-ABC12345",
            type="location",
            source="real",
            caliber="x",
            retrieved_at="t",
            confidence=0.5,
        )
    with pytest.raises(ValidationError):
        Evidence(
            evidence_id="EV-ABC12345",
            type="location",
            source="mock",
            caliber="x",
            retrieved_at="t",
            confidence=1.5,
        )

    calc = CalculationResult(
        calculation_id="calc-1",
        project_id="p-1",
        engine_version="1.0.0",
        formula=[{"key": "upfront_total", "expression": "sum(items)", "value": 1.0}],
        input_refs={"assumption_set_id": "a-1"},
        result={"summary": {"total_initial": 1.0}},
    )
    assert calc.engine_version == "1.0.0" and calc.formula[0].key == "upfront_total"
    with pytest.raises(ValidationError):
        CalculationResult(calculation_id="c", project_id="p")  # 缺 engine_version

    pv = PlanVersion(id="v-1", project_id="p-1", version_no=1, status="draft", confirmed=False)
    assert pv.applied_at is None and pv.assumption_set_id is None
    with pytest.raises(ValidationError):
        PlanVersion(id="v-1", project_id="p-1", version_no=0, status="draft")
    with pytest.raises(ValidationError):
        PlanVersion(id="v-1", project_id="p-1", version_no=1, status="bogus")
    # 阶段二扩展生命周期：允许 pending_confirm / confirmed / archived
    archived = PlanVersion(id="v-1", project_id="p-1", version_no=1, status="archived")
    assert archived.status == "archived"


def test_schema_location_query_request_capability():
    req = LocationQueryRequest(capability="traffic_aoi_day", params={"day_type": "weekend"})
    assert req.capability == "traffic_aoi_day"
    with pytest.raises(ValidationError):
        LocationQueryRequest(capability="not_a_capability")
    with pytest.raises(ValidationError):
        LocationQueryRequest(capability="traffic_aoi_day", params={"unknown": 1})


# ---------------------------------------------------------------- SQLite
def test_sqlite_init_tables_pragmas_and_read_write(tmp_path: Path):
    db_file = tmp_path / "nested" / "app.db"
    db = init_db(f"sqlite:///{db_file.as_posix()}")
    try:
        assert db_file.exists()
        tables = set(db.table_names())
        assert REQUIRED_TABLES <= tables
        assert str(db.pragma("journal_mode")).lower() == "wal"
        assert int(db.pragma("foreign_keys")) == 1
        assert int(db.pragma("busy_timeout")) == 5000

        with db.session() as s:
            project = Project(id="p-1", name="读写测试", profile_json={"city": "杭州"})
            s.add(project)
            s.flush()
            s.add(
                UserProfileRecord(
                    id="up-1", project_id="p-1", city="杭州", category="tea", store_type="mall"
                )
            )
            s.flush()
        with db.session() as s:
            row = s.get(UserProfileRecord, "up-1")
            assert row is not None and row.city == "杭州" and row.store_type == "mall"
            assert s.get(Project, "p-1").name == "读写测试"

        # 外键约束：不存在的 project_id 必须被拒绝
        with pytest.raises(IntegrityError):
            with db.session() as s:
                s.add(UserProfileRecord(id="up-bad", project_id="missing-project"))
                s.flush()

        # reset 可幂等重建
        db2 = init_db(f"sqlite:///{db_file.as_posix()}", reset=True)
        assert REQUIRED_TABLES <= set(db2.table_names())
        with db2.session() as s:
            assert s.scalar(select(func.count()).select_from(Project)) == 0
        db2.dispose()
    finally:
        db.dispose()


# ---------------------------------------------------------------- MockProvider
def test_mock_provider_covers_17_capabilities_with_unified_structure():
    fixtures = load_mock_fixtures()
    catalog = load_catalog()
    catalog_ids = [c["id"] for c in catalog["capabilities"]]
    assert set(CAPABILITY_IDS) == set(fixtures["capabilities"]) == set(catalog_ids)
    assert len(CAPABILITY_IDS) == 17

    provider = MockProvider()
    for capability in CAPABILITY_IDS:
        result = asyncio.run(provider.query(capability, {}))
        assert isinstance(result, LocationQueryResult)
        dumped = result.model_dump()
        for key in ("source", "tool", "params", "data", "caliber", "retrieved_at", "confidence"):
            assert key in dumped, (capability, key)
        assert dumped["source"] == "mock"
        assert result.is_sample is True
        assert result.tool == capability
        assert result.caliber.strip()
        assert result.retrieved_at
        assert 0.0 <= result.confidence <= 1.0
        assert isinstance(result.data, dict) and result.data
        assert result.capability == capability


def test_mock_provider_calibers_and_param_projection():
    provider = MockProvider()

    day = asyncio.run(provider.query("traffic_aoi_day", {"site_id": "HZ-MALL-01", "day_type": "weekend"}))
    assert day.site_id == "HZ-MALL-01"
    assert day.params["aoi_id"] == "DEMO-AOI-HZ-001"
    assert day.data["uv"] == 130159
    assert "不是精确人数" in day.caliber

    hours = asyncio.run(provider.query("traffic_aoi_hour", {"site_id": "HZ-MALL-01", "hours": [17, 18]}))
    assert list(hours.data["hours"]) == ["17", "18"]
    assert hours.data["hours"]["17"] == 24951
    assert "不按月份" in hours.caliber or "按小时分组" in hours.caliber

    tgi = asyncio.run(provider.query("resident_aoi_month", {}))
    assert "TGI 不是百分比" in tgi.caliber and tgi.data["uv"] == 419

    pois = asyncio.run(provider.query("poi_count_region", {"category": "咖啡"}))
    assert pois.data["count"] == 11 and pois.data["selected_category"] == "咖啡"
    assert "商场分区" in pois.caliber

    details = asyncio.run(provider.query("poi_detail_region", {}))
    assert details.data["count"] == len(details.data["items"]) == 14

    heat = asyncio.run(provider.query("resident_heat_grid", {}))
    assert "不是人数或占比" in heat.caliber

    reach = asyncio.run(provider.query("reachability_drive_ride", {}))
    assert "不按月份统计" in reach.caliber
    assert reach.data["drive"]["area_sqkm"] == 3.81
    assert reach.data["bike"]["area_sqkm"] == 6.74

    with pytest.raises(UnknownCapabilityError):
        asyncio.run(provider.query("unknown_capability", {}))
    with pytest.raises(LocationParamError):
        asyncio.run(provider.query("traffic_aoi_day", {"ds": "2026-09"}))
    with pytest.raises(SiteNotFoundError):
        asyncio.run(provider.query("traffic_aoi_day", {"site_id": "NOT-EXIST"}))


def test_mcp_provider_is_explicit_placeholder():
    with pytest.raises(MCPProviderNotConfigured):
        MCPProvider()
    provider = object.__new__(MCPProvider)
    with pytest.raises(MCPProviderNotConfigured) as exc_info:
        asyncio.run(provider.query("traffic_aoi_day", {}))
    message = str(exc_info.value)
    assert "traffic_aoi_day" in message and "RESTAURANT_MCP_ENDPOINT" in message


# ---------------------------------------------------------------- API
def _new_project(client) -> str:
    resp = client.post(
        "/api/projects",
        json={
            "name": "阶段一验收项目",
            "profile": {
                "city": "杭州市",
                "category": "茶饮",
                "store_type": "mall",
                "area_sqm": 30,
                "budget": 300000,
                "experience": "first_timer",
                "involvement": "full_time",
                "risk_preference": "conservative",
            },
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def test_phase1_api_flow_end_to_end(client, app):
    # 1) /health + trace 透传
    health = client.get("/health", headers={"X-Trace-Id": "tr_custom_phase1_test"})
    assert health.status_code == 200
    h = health.json()
    assert h["status"] == "ok"
    assert h["trace_id"] == "tr_custom_phase1_test"
    assert health.headers["x-trace-id"] == "tr_custom_phase1_test"
    assert h["db"]["tables"] >= len(REQUIRED_TABLES)
    generated = client.get("/health")
    assert generated.json()["trace_id"].startswith("tr_")
    assert generated.headers["x-trace-id"] == generated.json()["trace_id"]

    # 2) POST /api/projects
    created = client.post(
        "/api/projects",
        json={
            "name": "阶段一验收项目",
            "profile": {
                "city": "杭州市",
                "category": "茶饮",
                "store_type": "mall",
                "area_sqm": 30,
                "budget": 300000,
                "experience": "first_timer",
                "involvement": "full_time",
                "risk_preference": "conservative",
            },
        },
    )
    assert created.status_code == 200, created.text
    created_body = created.json()
    pid = created_body["id"]
    trace_id = created_body["trace_id"]
    assert trace_id and trace_id == created.headers["x-trace-id"]
    assert created_body["profile"]["category"] == "tea"
    db = app.state.db
    with db.session() as s:
        profile_row = s.scalars(
            select(UserProfileRecord).where(UserProfileRecord.project_id == pid)
        ).first()
        assert profile_row is not None
        assert profile_row.city == "杭州" and profile_row.store_type == "mall"

    # 3) POST /api/projects/{id}/profile（增量更新）
    prof = client.post(
        f"/api/projects/{pid}/profile",
        json={"business_area": "湖滨商圈", "brand": "蜜雪冰城（示例）", "risk_preference": "balanced"},
    )
    assert prof.status_code == 200, prof.text
    prof_body = prof.json()
    assert prof_body["trace_id"] == prof.headers["x-trace-id"]
    assert prof_body["updated_fields"] == ["brand", "business_area", "risk_preference"]
    assert prof_body["profile"]["city"] == "杭州"
    assert prof_body["profile"]["risk_preference"] == "balanced"
    assert prof_body["evidence_id"].startswith("EV-")
    assert prof_body["profile_id"]
    with db.session() as s:
        assert s.get(Project, pid).profile_json["business_area"] == "湖滨商圈"
        ev = s.get(EvidenceRow, prof_body["evidence_id"])
        assert ev is not None and ev.evidence_type == "user_profile" and ev.source == "user"

    # 4) POST /api/projects/{id}/location/query（Mock，17 项能力之一）
    loc = client.post(
        f"/api/projects/{pid}/location/query",
        json={"capability": "traffic_aoi_day", "params": {"site_id": "HZ-MALL-01", "day_type": "weekend"}},
    )
    assert loc.status_code == 200, loc.text
    loc_body = loc.json()
    loc_trace = loc.headers["x-trace-id"]
    assert loc_body["trace_id"] == loc_trace
    location = loc_body["location"]
    assert location["source"] == "mock" and location["is_sample"] is True
    assert location["tool"] == "traffic_aoi_day"
    assert location["data"]["uv"] == 130159
    assert "不是精确人数" in location["caliber"]
    assert loc_body["evidence_id"].startswith("EV-")
    assert isinstance(loc_body["tool_call_id"], int)
    candidate = loc_body["site_candidate"]
    assert candidate["site_type"] == "mall" and candidate["is_sample"] is True
    assert candidate["revenue_range"]["neutral_daily_revenue"] > 0
    assert candidate["location_indicators"]["snapshot"]["traffic"]["monthly_day_traffic_index"] == 150000
    with db.session() as s:
        tc = s.get(ToolCall, loc_body["tool_call_id"])
        assert tc is not None and tc.status == "success" and tc.source == "mock"
        assert tc.trace_id == loc_trace and tc.capability == "traffic_aoi_day"
        assert tc.params_json["site_id"] == "HZ-MALL-01"
        ev = s.get(EvidenceRow, loc_body["evidence_id"])
        assert ev.evidence_type == "location" and ev.source == "mock" and ev.tool == "traffic_aoi_day"
        assert ev.raw_result_ref == f"tool_calls:{tc.id}" and ev.caliber and ev.retrieved_at
        assert ev.confidence == pytest.approx(location["confidence"])
        assert s.scalars(
            select(AuditLog).where(AuditLog.project_id == pid, AuditLog.action == "location_query")
        ).first() is not None
        site_row = s.scalars(
            select(SiteCandidateRecord).where(
                SiteCandidateRecord.project_id == pid, SiteCandidateRecord.site_id == "HZ-MALL-01"
            )
        ).first()
        assert site_row is not None and site_row.evidence_id == loc_body["evidence_id"]

    # 位置查询失败：错误 JSON 带 trace_id，且失败也写入 tool_calls
    bad_site = client.post(
        f"/api/projects/{pid}/location/query",
        json={"capability": "traffic_aoi_day", "params": {"site_id": "NOT-EXIST"}},
    )
    assert bad_site.status_code == 422
    bad_body = bad_site.json()
    assert bad_body["detail"]["code"] == "location_error"
    assert bad_body["trace_id"] == bad_site.headers["x-trace-id"]
    with db.session() as s:
        failed = s.scalars(
            select(ToolCall).where(ToolCall.project_id == pid, ToolCall.status == "error")
        ).first()
        assert failed is not None and failed.trace_id == bad_body["trace_id"]

    bad_cap = client.post(
        f"/api/projects/{pid}/location/query", json={"capability": "nope"}
    )
    assert bad_cap.status_code == 422
    assert isinstance(bad_cap.json()["detail"], list)
    assert bad_cap.json()["error"]["code"] == "validation_error"
    assert bad_cap.json()["trace_id"] == bad_cap.headers["x-trace-id"]

    # 5) POST /api/projects/{id}/calculate（默认假设集 → 草稿 v1）
    calc1 = client.post(f"/api/projects/{pid}/calculate", json={})
    assert calc1.status_code == 200, calc1.text
    calc1_body = calc1.json()
    trace1 = calc1.headers["x-trace-id"]
    assert calc1_body["trace_id"] == trace1
    v1 = calc1_body["version"]
    assert v1["version_no"] == 1 and v1["status"] == "draft" and v1["confirmed"] is False
    assert v1["applied_at"] is None and v1["assumption_set_id"] and v1["calculation_id"]
    assert v1["engine_version"] == "1.0.0"
    calculation = calc1_body["calculation"]
    result = calculation["result"]
    assert calculation["engine_version"] == "1.0.0"
    assert calculation["formula"] and {f["key"] for f in calculation["formula"]} >= {
        "upfront_total",
        "monthly_profit",
        "breakeven_daily_revenue",
        "payback_months",
    }
    assert result["one_time"]["total"] == pytest.approx(299900.0)
    assert result["monthly_cost"]["fixed_total"] == pytest.approx(19220.0)
    assert result["revenue"]["monthly_revenue"] == pytest.approx(121500.0)
    assert result["profit"]["monthly_profit"] == pytest.approx(51250.0)
    assert result["profit"]["payback_months"] == pytest.approx(round(299900 / 51250, 2))
    assert result["breakeven"]["daily_revenue"] == pytest.approx(1104.6)
    assert [s["key"] for s in result["scenarios"]] == ["pessimistic", "neutral", "optimistic"]
    assert result["scenarios"][0]["monthly_profit"] < result["scenarios"][1]["monthly_profit"] < result["scenarios"][2]["monthly_profit"]
    assert result["is_sample"] is True and result["summary"]["payback_months"] == result["profit"]["payback_months"]
    ids = calc1_body["evidence_ids"]
    assert len(ids) == 7 and len(set(ids)) == 7
    assert calculation["input_refs"]["evidence_ids"] == ids[:2]
    with db.session() as s:
        pv = s.scalars(
            select(PlanVersionRow).where(PlanVersionRow.project_id == pid, PlanVersionRow.version_no == 1)
        ).first()
        assert pv is not None and pv.status == "draft" and pv.confirmed is False
        assert pv.assumption_set_id == v1["assumption_set_id"] and pv.scenario_id is None
        cr = s.get(CalculationResultRecord, v1["calculation_id"])
        assert cr is not None and cr.version_id == pv.id and cr.engine_version == "1.0.0"
        assert cr.input_refs_json["assumption_set_id"] == pv.assumption_set_id
        assert cr.input_refs_json["site_candidate_id"]
        assert cr.trace_id == trace1 and cr.formula_json and cr.result_json
        assert s.scalars(select(EvidenceRow).where(EvidenceRow.evidence_id.in_(ids))).all()
        audit = s.scalars(
            select(AuditLog).where(AuditLog.project_id == pid, AuditLog.action == "calculate")
        ).first()
        assert audit is not None and audit.trace_id == trace1 and audit.detail_json["version_no"] == 1

    # 再次测算：显式假设 + 社区店点位 → 草稿 v2
    calc2 = client.post(
        f"/api/projects/{pid}/calculate",
        json={
            "site_id": "HZ-COMM-01",
            "assumptions": {
                "franchise_fee": 30000,
                "daily_orders": 180,
                "avg_ticket": 20,
                "monthly_rent": 6000,
            },
            "note": "社区店敏感性测试",
        },
    )
    assert calc2.status_code == 200, calc2.text
    calc2_body = calc2.json()
    v2 = calc2_body["version"]
    assert v2["version_no"] == 2 and v2["status"] == "draft" and v2["note"] == "社区店敏感性测试"
    r2 = calc2_body["calculation"]["result"]
    assert r2["revenue"]["daily_revenue"] == pytest.approx(3600.0)
    assert r2["revenue"]["monthly_revenue"] == pytest.approx(108000.0)
    assert r2["one_time"]["items"]["franchise_fee"] == pytest.approx(30000.0)
    with db.session() as s:
        assump = s.get(AssumptionSet, v2["assumption_set_id"])
        assert assump is not None and assump.assumptions_json["daily_orders"] == 180
        user_ev = s.scalars(
            select(EvidenceRow).where(
                EvidenceRow.project_id == pid, EvidenceRow.evidence_type == "assumption"
            )
        ).all()
        assert {e.source for e in user_ev} == {"assumption", "user"}

    # 6) GET /api/projects/{id}/versions
    versions_resp = client.get(f"/api/projects/{pid}/versions")
    assert versions_resp.status_code == 200, versions_resp.text
    versions_body = versions_resp.json()
    assert versions_body["trace_id"] == versions_resp.headers["x-trace-id"]
    versions = versions_body["versions"]
    assert [v["version_no"] for v in versions] == [2, 1]
    assert all(v["status"] == "draft" and v["confirmed"] is False for v in versions)
    assert all(v["calculation_id"] and v["result_summary"]["total_initial"] > 0 for v in versions)

    # 7) POST /api/projects/{id}/versions/{version}/confirm
    denied = client.post(f"/api/projects/{pid}/versions/1/confirm", json={"confirmed": False})
    assert denied.status_code == 409
    assert denied.json()["detail"]["code"] == "confirmation_required"
    assert denied.json()["trace_id"] == denied.headers["x-trace-id"]
    with db.session() as s:
        assert s.scalars(
            select(PlanVersionRow).where(PlanVersionRow.project_id == pid, PlanVersionRow.version_no == 1)
        ).first().status == "draft"

    ok1 = client.post(f"/api/projects/{pid}/versions/1/confirm", json={"confirmed": True, "reason": "确认采用"})
    assert ok1.status_code == 200, ok1.text
    ok1_body = ok1.json()
    trace_confirm = ok1.headers["x-trace-id"]
    assert ok1_body["trace_id"] == trace_confirm
    assert ok1_body["version"]["status"] == "applied" and ok1_body["version"]["confirmed"] is True
    assert ok1_body["version"]["confirmed_by"] == "api_user"
    assert ok1_body["version"]["applied_at"] is not None and ok1_body["version"]["confirmed_at"] is not None
    assert ok1_body["superseded_version_nos"] == []

    ok2 = client.post(
        f"/api/projects/{pid}/versions/{v2['id']}/confirm", json={"confirmed": True, "reason": "切换社区店方案"}
    )
    assert ok2.status_code == 200, ok2.text
    ok2_body = ok2.json()
    trace_confirm2 = ok2.headers["x-trace-id"]
    assert ok2_body["trace_id"] == trace_confirm2
    assert ok2_body["version"]["version_no"] == 2 and ok2_body["version"]["status"] == "applied"
    assert ok2_body["superseded_version_nos"] == [1]
    with db.session() as s:
        by_no = {
            row.version_no: row
            for row in s.scalars(select(PlanVersionRow).where(PlanVersionRow.project_id == pid))
        }
        assert by_no[1].status == "superseded" and by_no[2].status == "applied"
        audit = s.scalars(
            select(AuditLog).where(
                AuditLog.project_id == pid, AuditLog.action == "apply_version", AuditLog.trace_id == trace_confirm2
            )
        ).first()
        assert audit is not None and audit.detail_json["superseded_version_nos"] == [1]

    missing = client.post(f"/api/projects/{pid}/versions/99/confirm", json={"confirmed": True})
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "not_found"
    assert missing.json()["trace_id"] == missing.headers["x-trace-id"]

    # 审计日志：关键调用均带 trace_id
    with db.session() as s:
        actions = {
            row.action
            for row in s.scalars(select(AuditLog).where(AuditLog.project_id == pid))
        }
        assert {"update_profile", "location_query", "calculate", "apply_version"} <= actions
        assert all(
            row.trace_id
            for row in s.scalars(select(AuditLog).where(AuditLog.project_id == pid))
        )
