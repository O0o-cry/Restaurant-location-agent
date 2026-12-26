from __future__ import annotations

import re

import pytest

from conftest import DEFAULT_PROFILE, DEFAULT_SCENARIO

EV_RE = re.compile(r"^EV-[0-9A-F]{8}$")


def _create(client, **overrides):
    body = {
        "name": "API 流程测试",
        "profile": dict(DEFAULT_PROFILE),
        "scenario": dict(DEFAULT_SCENARIO),
        "auto_calculate": True,
    }
    body.update(overrides)
    resp = client.post("/api/projects", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ------------------------------------------------------------------ metadata
def test_health_and_meta_endpoints(client):
    health = client.get("/health")
    assert health.status_code == 200
    h = health.json()
    assert h["status"] == "ok"
    assert h["service"] == "餐饮加盟选址与投资测算 Agent"
    assert h["version"] == "1.0.0" and h["engine_version"] == "1.0.0"
    assert h["llm_enabled"] is False
    loc = h["location"]
    assert loc["provider_requested"] == "mock"
    assert loc["provider_active"] == "mock-provider"
    assert loc["data_mode"] == "mock"
    assert loc["is_sample"] is True
    assert loc["data_label"] == "示例/模拟数据"
    assert loc["fallback_reason"] is None

    catalog = client.get("/api/meta/catalog").json()
    assert catalog["meta"]["total_capabilities"] == 17
    assert catalog["meta"]["is_sample"] is True
    caps = catalog["capabilities"]
    assert len(caps) == 17
    ids = [c["id"] for c in caps]
    assert len(set(ids)) == 17
    for expected in (
        "traffic_aoi_day", "traffic_heat_grid_day", "poi_count_region",
        "resident_aoi_month", "reachability_walk",
    ):
        assert expected in ids
    defs = catalog["definitions"]
    assert "不是精确人数" in defs["position_index"]
    assert "不是百分比" in defs["tgi"]
    assert "商场分区" in defs["poi_count"]
    assert "不按月份统计" in defs["reachability"]
    assert "不是人数" in defs["heatmap"]
    assert catalog["notes"] and "不按月份统计" in catalog["notes"][0]
    assert catalog["provider"]["data_mode"] == "mock"

    templates = client.get("/api/meta/cost-templates").json()
    assert templates["meta"]["is_sample"] is True
    assert "不代表任何品牌真实报价" in templates["meta"]["disclaimer"]
    assert set(templates["categories"]) == {"tea", "coffee", "fastfood", "bakery", "hotpot", "snack"}
    assert set(templates["store_types"]) == {"mall", "community", "street"}
    tea = templates["categories"]["tea"]
    assert tea["avg_ticket"] == pytest.approx(18.0)
    assert tea["benchmark_daily_revenue"]["mall"] == pytest.approx(4500.0)
    assert templates["shared"]["base_reserve_months"] == pytest.approx(3.0)


def test_sites_meta_and_detail(client):
    body = client.get("/api/meta/sites").json()
    assert body["provider"]["data_mode"] == "mock"
    sites = body["sites"]
    assert len(sites) == 8
    assert all(s["is_sample"] is True and s["data_mode"] == "mock" for s in sites)

    cd = client.get("/api/meta/sites", params={"city": "成都"}).json()["sites"]
    assert {s["site_id"] for s in cd} == {"CD-MALL-01", "CD-COMM-01", "CD-STREET-01"}
    comm = client.get("/api/meta/sites", params={"store_type": "community"}).json()["sites"]
    assert {s["site_id"] for s in comm} == {"HZ-COMM-01", "CD-COMM-01"}
    street_hz = client.get(
        "/api/meta/sites", params={"city": "杭州", "store_type": "street"}
    ).json()["sites"]
    assert [s["site_id"] for s in street_hz] == ["HZ-STREET-01"]
    none = client.get("/api/meta/sites", params={"city": "上海"}).json()["sites"]
    assert none == []

    detail = client.get("/api/meta/sites/HZ-MALL-01", params={"category": "tea"})
    assert detail.status_code == 200
    d = detail.json()
    snap = d["snapshot"]
    assert snap["site_id"] == "HZ-MALL-01" and snap["data_mode"] == "mock"
    assert snap["is_sample"] is True and snap["as_of"] == "2026-09"
    assert snap["competition"]["category_poi_count_1000m"] == 14
    assert snap["traffic"]["monthly_day_traffic_index"] == 150000
    assert d["location_scores"]["total"] == pytest.approx(73.4)

    bad = client.get("/api/meta/sites/NOT-EXIST")
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "location_error"


# ------------------------------------------------------------------ projects / scenarios
def test_project_crud_and_scenario_lifecycle(client):
    created = _create(client)
    pid = created["id"]
    assert created["name"] == "API 流程测试"
    assert created["profile"]["budget"] == 300000
    assert created["profile"]["category"] == "tea"
    assert created["pending_action"] is None and created["messages"] == []
    assert len(created["scenarios"]) == 1
    sc = created["scenarios"][0]
    assert sc["site_id"] == "HZ-MALL-01" and sc["site_name"].startswith("杭州湖滨商圈")
    assert sc["city"] == "杭州" and sc["store_type"] == "mall"
    assert sc["area_sqm"] == 30 and sc["budget"] == 300000 and sc["params"] == {}
    assert sc["latest_version"]["version_no"] == 1
    assert sc["latest_version"]["status"] == "draft"
    assert sc["latest_version"]["summary"]["total_initial"] == pytest.approx(299900.0)
    assert sc["applied_version"] is None
    sid = sc["id"]

    listed = client.get("/api/projects").json()
    assert len(listed) == 1 and listed[0]["id"] == pid and listed[0]["scenario_count"] == 1

    # 更新画像：只影响画像，不改写方案上的显式预算
    patched = client.patch(f"/api/projects/{pid}/profile", json={"risk_preference": "balanced", "budget": 310000})
    assert patched.status_code == 200, patched.text
    assert patched.json()["profile"]["risk_preference"] == "balanced"
    assert patched.json()["profile"]["budget"] == 310000
    detail = client.get(f"/api/projects/{pid}").json()
    assert detail["profile"]["risk_preference"] == "balanced"
    assert detail["scenarios"][0]["budget"] == 300000

    # 新增社区店方案（不自动测算）
    resp = client.post(
        f"/api/projects/{pid}/scenarios",
        json={"site_id": "HZ-COMM-01", "store_type": "community", "category": "tea", "area_sqm": 30, "budget": 300000},
    )
    assert resp.status_code == 200, resp.text
    sc2 = resp.json()
    assert sc2["id"] != sid
    assert sc2["site_id"] == "HZ-COMM-01" and sc2["store_type"] == "community"
    assert sc2["name"] == "杭州茶饮·社区店（拱墅社区商业）"
    assert sc2["latest_version"] is None and sc2["applied_version"] is None

    # 测算 → v1 草稿
    calc = client.post(f"/api/projects/{pid}/scenarios/{sc2['id']}/calculate").json()
    assert calc["created_new"] is True
    assert calc["version"]["version_no"] == 1 and calc["version"]["status"] == "draft"
    # 画像已被改为稳健型：首次开店+全职+稳健 → 流动资金 4 个月；社区店装修 1200 元/㎡
    assert calc["result"]["monthly_costs"]["fixed_cash"] == pytest.approx(11860.0)
    assert calc["result"]["summary"]["total_initial"] == pytest.approx(220740.0)
    assert calc["message"] == "已生成新的草稿版本，确认应用后生效"

    # 调整面积 + 客单价（params 合并）→ 新草稿 v2
    upd = client.patch(
        f"/api/projects/{pid}/scenarios/{sc2['id']}",
        json={"area_sqm": 32, "params": {"avg_ticket": 20, "staff_count": 3}},
    )
    assert upd.status_code == 200, upd.text
    u = upd.json()
    assert u["area_sqm"] == 32
    assert u["params"] == {"avg_ticket": 20, "staff_count": 3}
    assert u["latest_version"]["version_no"] == 1  # PATCH 不会自动生成版本
    calc2 = client.post(f"/api/projects/{pid}/scenarios/{sc2['id']}/calculate").json()
    assert calc2["created_new"] is True and calc2["version"]["version_no"] == 2
    r2 = calc2["result"]
    assert r2["inputs"]["area_sqm"] == 32
    assert r2["inputs"]["resolved"]["avg_ticket"] == pytest.approx(20.0)
    assert r2["inputs"]["resolved"]["staff_count"] == 3
    # 32㎡ + 3 名员工：月固定现金 22710 → 流动资金 4 个月 90840；装修 38400、房租押金 3520，其他一次性 134000
    assert r2["monthly_costs"]["fixed_cash"] == pytest.approx(22710.0)
    assert r2["summary"]["total_initial"] == pytest.approx(266760.0)
    area_ev = r2["evidence_index"][r2["evidence_map"]["scenario.area_sqm"]]
    assert area_ev["value_num"] == pytest.approx(32.0) and area_ev["source_type"] == "user"

    # 参数合并：再 PATCH 一个字段不会丢掉已有覆盖
    upd2 = client.patch(
        f"/api/projects/{pid}/scenarios/{sc2['id']}", json={"params": {"monthly_rent": 5000}}
    ).json()
    assert upd2["params"] == {"avg_ticket": 20, "staff_count": 3, "monthly_rent": 5000}
    # replace_params=True：整包替换
    upd3 = client.patch(
        f"/api/projects/{pid}/scenarios/{sc2['id']}",
        json={"params": {"avg_ticket": 21}, "replace_params": True},
    ).json()
    assert upd3["params"] == {"avg_ticket": 21}

    # 一个方案时不能对比
    solo_pid = _create(client, name="单方案", scenario=None, auto_calculate=False)["id"]
    solo_sc = client.post(
        f"/api/projects/{solo_pid}/scenarios",
        json={"site_id": "HZ-MALL-01", "store_type": "mall", "category": "tea", "area_sqm": 30, "budget": 300000},
    ).json()
    client.post(f"/api/projects/{solo_pid}/scenarios/{solo_sc['id']}/calculate")
    cmp_one = client.get(f"/api/projects/{solo_pid}/compare")
    assert cmp_one.status_code == 422
    assert cmp_one.json()["detail"]["code"] == "validation_error"
    assert "至少需要两个方案" in cmp_one.json()["detail"]["message"]


def test_project_and_scenario_validation_errors(client):
    bad_cat = client.post(
        "/api/projects", json={"name": "x", "profile": {"category": "汽车维修"}}
    )
    assert bad_cat.status_code == 422
    assert bad_cat.json()["detail"]["code"] == "validation_error"
    bad_extra = client.post("/api/projects", json={"name": "x", "unknown": 1})
    assert bad_extra.status_code == 422
    bad_budget = client.post("/api/projects", json={"name": "x", "profile": {"budget": -5}})
    assert bad_budget.status_code == 422

    pid = _create(client)["id"]
    sc_id = client.get(f"/api/projects/{pid}").json()["scenarios"][0]["id"]
    cases = [
        {"site_id": "HZ-XXX-99", "category": "tea"},
        {"site_id": "HZ-MALL-01", "store_type": "community", "category": "tea"},
        {"city": "上海", "store_type": "mall", "category": "tea"},
        {"site_id": "HZ-MALL-01", "store_type": "mall", "category": "unknown"},
    ]
    for payload in cases:
        r = client.post(f"/api/projects/{pid}/scenarios", json=payload)
        assert r.status_code == 422, (payload, r.text)
        assert r.json()["detail"]["code"] == "validation_error"
    # 店型不在枚举内：由 Pydantic 模式校验直接拒绝（422）
    schema_bad = client.post(
        f"/api/projects/{pid}/scenarios",
        json={"city": "杭州", "store_type": "space", "category": "tea"},
    )
    assert schema_bad.status_code == 422
    assert isinstance(schema_bad.json()["detail"], list)
    r = client.patch(f"/api/projects/{pid}/profile", json={"category": "unknown"})
    assert r.status_code == 422
    r = client.patch(f"/api/projects/{pid}/scenarios/{sc_id}", json={"site_id": "BAD-SITE-01"})
    assert r.status_code == 422
    r = client.get(f"/api/projects/{pid}/scenarios/{sc_id}/versions")
    assert r.status_code == 200 and len(r.json()) == 1


def test_not_found_paths(client):
    for path in (
        "/api/projects/nope",
        "/api/projects/nope/compare",
        "/api/projects/nope/evidence",
        "/api/projects/nope/audit",
        "/api/projects/nope/scenarios/nope/versions",
        "/api/projects/nope/scenarios/nope/report",
    ):
        r = client.get(path)
        assert r.status_code == 404, path
        assert r.json()["detail"]["code"] == "not_found", path
    assert client.get("/api/versions/nope").status_code == 404
    assert client.get("/api/evidence/EV-NOPE0000").status_code == 404
    assert client.post("/api/demo/bootstrap").status_code == 200  # 其他路由不受影响


# ------------------------------------------------------------------ demo bootstrap / compare / pending REST
def test_demo_bootstrap_compare_and_pending_rest_flow(client):
    boot = client.post("/api/demo/bootstrap")
    assert boot.status_code == 200, boot.text
    b = boot.json()
    assert len(b["scenario_ids"]) == 2
    assert "草稿" in b["message"] and "确认应用" in b["message"]
    pid = b["project_id"]
    project = client.get(f"/api/projects/{pid}").json()
    assert project["name"].startswith("示例演示")
    assert project["profile"]["budget"] == 300000
    scenarios = project["scenarios"]
    assert [s["site_id"] for s in scenarios] == ["HZ-MALL-01", "HZ-COMM-01"]
    assert all(s["latest_version"]["version_no"] == 1 and s["latest_version"]["status"] == "draft" for s in scenarios)
    assert all(s["applied_version"] is None for s in scenarios)
    totals = {s["site_id"]: s["latest_version"]["summary"]["total_initial"] for s in scenarios}
    assert totals == {"HZ-MALL-01": pytest.approx(299900.0), "HZ-COMM-01": pytest.approx(232600.0)}
    assert all(s["latest_version"]["summary"]["is_sample"] is True for s in scenarios)
    assert all(s["latest_version"]["summary"]["location_label"] == "示例/模拟数据" for s in scenarios)

    # 全部方案对比（默认取最新可用版本：未应用则用最新草稿）
    resp = client.get(f"/api/projects/{pid}/compare")
    assert resp.status_code == 200, resp.text
    comp = resp.json()
    assert comp["project_id"] == pid
    rows = comp["rows"]
    assert len(rows) == 2 and all(r["calculated"] is True for r in rows)
    assert {r["site_id"] for r in rows} == {"HZ-MALL-01", "HZ-COMM-01"}
    for r in rows:
        assert r["version_no"] == 1 and r["version_status"] == "draft"
        assert r["is_sample"] is True and r["data_mode"] == "mock"
        for key in ("total_initial", "monthly_cashflow", "payback_months", "pessimistic_payback", "score_total"):
            assert r[key] is not None, key
        for eid in r["evidence_ids"].values():
            assert EV_RE.match(eid), eid
    assert [x["rank"] for x in comp["ranked"]] == [1, 2]
    assert len(comp["ranked"]) == 2
    top = comp["ranked"][0]
    assert "商场店" in top["scenario_name"]
    assert top["score_total"] == pytest.approx(93.8)
    assert comp["ranked"][1]["score_total"] == pytest.approx(74.0)
    best = comp["best"]
    assert set(best) == {"score", "payback", "investment", "cashflow", "budget_fit"}
    assert "商场店" in best["score"]["scenario_name"]
    assert "社区店" in best["investment"]["scenario_name"]
    assert best["investment"]["value"] == pytest.approx(232600.0)
    assert "商场店" in best["cashflow"]["scenario_name"]
    assert "商场店" in best["payback"]["scenario_name"]
    assert len(comp["insights"]) >= 5
    joined = "\n".join(comp["insights"])
    assert "综合评分" in joined and "一次性投入" in joined and "回本与现金流" in joined
    assert "产能上限" in joined
    assert "不构成投资建议" in comp["disclaimer"] and "示例/模拟数据" in comp["disclaimer"]

    # 显式指定两个方案 ID 与只指定一个
    sids = [s["id"] for s in scenarios]
    both = client.get(f"/api/projects/{pid}/compare", params={"scenario_ids": ",".join(sids)})
    assert both.status_code == 200 and len(both.json()["rows"]) == 2
    one = client.get(f"/api/projects/{pid}/compare", params={"scenario_ids": sids[0]})
    assert one.status_code == 422 and one.json()["detail"]["code"] == "validation_error"

    # 通过 REST 待确认端点：应用商场店方案
    mall_sid, mall_vid = scenarios[0]["id"], scenarios[0]["latest_version"]["id"]
    none_pending = client.post(f"/api/projects/{pid}/pending/confirm", json={"confirmed": True})
    assert none_pending.status_code == 409 and none_pending.json()["detail"]["code"] == "operation_error"
    assert client.post(f"/api/projects/{pid}/pending/cancel").json() == {"cancelled": False}

    chat_apply = client.post(f"/api/projects/{pid}/chat", json={"message": "应用方案", "scenario_id": mall_sid}).json()
    assert chat_apply["needs_confirmation"] is True
    assert chat_apply["pending_action"]["action"] == "apply_version"
    assert client.get(f"/api/projects/{pid}").json()["pending_action"]["version_no"] == 1
    denied = client.post(f"/api/projects/{pid}/pending/confirm", json={"confirmed": False})
    assert denied.status_code == 409
    assert denied.json()["detail"]["code"] == "confirmation_required"
    assert denied.json()["detail"]["action"] == "apply_version"
    claimed = client.get(f"/api/projects/{pid}").json()
    assert claimed["pending_action"] is not None and claimed["scenarios"][0]["latest_version"]["status"] == "draft"
    cancelled = client.post(f"/api/projects/{pid}/pending/cancel")
    assert cancelled.json() == {"cancelled": True}
    assert client.get(f"/api/projects/{pid}").json()["pending_action"] is None

    client.post(f"/api/projects/{pid}/chat", json={"message": "应用方案", "scenario_id": mall_sid})
    done = client.post(
        f"/api/projects/{pid}/pending/confirm", json={"confirmed": True, "reason": "REST 确认"}
    )
    assert done.status_code == 200, done.text
    dj = done.json()
    assert dj["executed"] is True and dj["action"] == "apply_version"
    assert dj["needs_confirmation"] is False
    assert dj["version"]["id"] == mall_vid and dj["version"]["status"] == "applied"
    assert "已应用方案" in dj["reply"]
    project_after = client.get(f"/api/projects/{pid}").json()
    assert project_after["pending_action"] is None
    assert project_after["scenarios"][0]["applied_version"]["id"] == mall_vid
    assert project_after["scenarios"][1]["applied_version"] is None

    # 对比时商场店使用已应用版本
    comp2 = client.get(f"/api/projects/{pid}/compare").json()
    mall_row = next(r for r in comp2["rows"] if r["site_id"] == "HZ-MALL-01")
    assert mall_row["version_status"] == "applied"
    assert mall_row["version_no"] == 1

    # 审计与参数校验
    audits = client.get(f"/api/projects/{pid}/audit", params={"limit": 100}).json()
    actions = [a["action"] for a in audits]
    for expected in ("create_project", "create_scenario", "calculate", "apply_version", "cancel_pending", "chat_turn"):
        assert expected in actions, expected
    assert [a["id"] for a in audits] == sorted([a["id"] for a in audits], reverse=True)
    assert client.get(f"/api/projects/{pid}/audit", params={"limit": 0}).status_code == 422
    assert client.get(f"/api/projects/{pid}/audit", params={"limit": 501}).status_code == 422
    assert client.get(f"/api/projects/{pid}/evidence", params={"limit": 1001}).status_code == 422


def test_openapi_contract(client):
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    doc = spec.json()
    assert doc["info"]["version"] == "1.0.0"
    paths = doc["paths"]
    for path in (
        "/health",
        "/api/meta/catalog",
        "/api/meta/cost-templates",
        "/api/meta/sites",
        "/api/meta/sites/{site_id}",
        "/api/projects",
        "/api/projects/{project_id}",
        "/api/projects/{project_id}/chat",
        "/api/projects/{project_id}/pending/confirm",
        "/api/projects/{project_id}/pending/cancel",
        "/api/projects/{project_id}/scenarios",
        "/api/projects/{project_id}/scenarios/{scenario_id}",
        "/api/projects/{project_id}/scenarios/{scenario_id}/calculate",
        "/api/projects/{project_id}/scenarios/{scenario_id}/versions",
        "/api/projects/{project_id}/scenarios/{scenario_id}/rollback",
        "/api/versions/{version_id}",
        "/api/versions/{version_id}/confirm",
        "/api/projects/{project_id}/compare",
        "/api/projects/{project_id}/scenarios/{scenario_id}/report",
        "/api/projects/{project_id}/scenarios/{scenario_id}/report/export",
        "/api/evidence/{evidence_id}",
        "/api/projects/{project_id}/evidence",
        "/api/projects/{project_id}/audit",
        "/api/demo/bootstrap",
    ):
        assert path in paths, path
    docs = client.get("/docs")
    assert docs.status_code == 200 and "swagger" in docs.text.lower()
