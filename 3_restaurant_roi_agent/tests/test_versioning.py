from __future__ import annotations

import re

import pytest

EV_ID_RE = re.compile(r"^EV-[0-9A-F]{8}$")


def _versions(client, pid, sid):
    resp = client.get(f"/api/projects/{pid}/scenarios/{sid}/versions")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _project(client, pid):
    resp = client.get(f"/api/projects/{pid}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _audit(client, pid):
    resp = client.get(f"/api/projects/{pid}/audit", params={"limit": 300})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_confirm_requires_confirmation_and_supersedes(make_project, client):
    detail, sc, v1, result1 = make_project()
    pid, sid, v1_id = detail["id"], sc["id"], v1["id"]
    assert v1["status"] == "draft" and v1["version_no"] == 1
    assert sc["applied_version"] is None

    # 未确认：拒绝，且版本状态保持草稿
    denied = client.post(f"/api/versions/{v1_id}/confirm", json={"confirmed": False})
    assert denied.status_code == 409
    body = denied.json()["detail"]
    assert body["code"] == "confirmation_required"
    assert body["action"] == "apply_version"
    assert "请用户确认" in body["message"]
    assert _versions(client, pid, sid)[0]["status"] == "draft"
    assert _project(client, pid)["scenarios"][0]["applied_version"] is None

    # 确认后：v1 应用
    applied = client.post(f"/api/versions/{v1_id}/confirm", json={"confirmed": True})
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "applied"
    assert applied.json()["applied_at"] is not None
    detail_after = _project(client, pid)
    assert detail_after["scenarios"][0]["applied_version"]["id"] == v1_id
    assert detail_after["scenarios"][0]["latest_version"]["status"] == "applied"

    # 修改参数 → 新草稿 v2；已应用版本仍是 v1
    patched = client.patch(f"/api/projects/{pid}/scenarios/{sid}", json={"params": {"monthly_rent": 9200}})
    assert patched.status_code == 200, patched.text
    calc = client.post(f"/api/projects/{pid}/scenarios/{sid}/calculate")
    assert calc.status_code == 200, calc.text
    body2 = calc.json()
    assert body2["created_new"] is True
    v2 = body2["version"]
    assert v2["version_no"] == 2 and v2["status"] == "draft"
    assert body2["result"]["summary"]["total_initial"] == pytest.approx(309700.0)
    assert body2["result"]["meta"]["version_status"] == "draft"
    project_mid = _project(client, pid)
    assert project_mid["scenarios"][0]["applied_version"]["id"] == v1_id
    assert project_mid["scenarios"][0]["latest_version"]["id"] == v2["id"]
    listed = _versions(client, pid, sid)
    assert [(x["version_no"], x["status"]) for x in listed] == [(2, "draft"), (1, "applied")]

    # 确认 v2 → v1 变为 superseded
    applied2 = client.post(f"/api/versions/{v2['id']}/confirm", json={"confirmed": True})
    assert applied2.status_code == 200
    listed = _versions(client, pid, sid)
    assert [(x["version_no"], x["status"]) for x in listed] == [(2, "applied"), (1, "superseded")]

    # 重新确认旧版本 v1：允许，v2 变为 superseded
    again = client.post(f"/api/versions/{v1_id}/confirm", json={"confirmed": True})
    assert again.status_code == 200
    assert again.json()["status"] == "applied"
    listed = _versions(client, pid, sid)
    assert [(x["version_no"], x["status"]) for x in listed] == [(2, "superseded"), (1, "applied")]
    applied_events = [a for a in _audit(client, pid) if a["action"] == "apply_version"]
    assert len(applied_events) == 3
    latest_apply = max(applied_events, key=lambda a: a["id"])
    assert latest_apply["detail"]["version_no"] == 1
    assert latest_apply["detail"]["superseded_versions"] == [2]
    # 重复确认已应用版本：幂等，不新增审计
    same = client.post(f"/api/versions/{v1_id}/confirm", json={"confirmed": True})
    assert same.status_code == 200 and same.json()["status"] == "applied"
    assert len([a for a in _audit(client, pid) if a["action"] == "apply_version"]) == 3


def test_rollback_creates_new_applied_version_with_cloned_evidence(make_project, client):
    detail, sc, v1, result1 = make_project()
    pid, sid, v1_id = detail["id"], sc["id"], v1["id"]
    assert client.post(f"/api/versions/{v1_id}/confirm", json={"confirmed": True}).status_code == 200
    # v2：房租覆盖为 9200 → 一次性投入 309,700
    assert client.patch(
        f"/api/projects/{pid}/scenarios/{sid}", json={"params": {"monthly_rent": 9200}}
    ).status_code == 200
    calc2 = client.post(f"/api/projects/{pid}/scenarios/{sid}/calculate").json()
    v2 = calc2["version"]
    assert calc2["result"]["summary"]["total_initial"] == pytest.approx(309700.0)
    assert client.post(f"/api/versions/{v2['id']}/confirm", json={"confirmed": True}).status_code == 200

    # 未确认回退：409，不产生任何新版本
    denied = client.post(
        f"/api/projects/{pid}/scenarios/{sid}/rollback",
        json={"target_version_no": 1, "confirmed": False},
    )
    assert denied.status_code == 409
    d = denied.json()["detail"]
    assert d["code"] == "confirmation_required" and d["action"] == "rollback"
    assert [x["version_no"] for x in _versions(client, pid, sid)] == [2, 1]
    # 回退到不存在的版本：404
    missing = client.post(
        f"/api/projects/{pid}/scenarios/{sid}/rollback",
        json={"target_version_no": 99, "confirmed": True},
    )
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "not_found"

    # 确认回退：基于 v1 生成新的已应用版本 v3
    rolled = client.post(
        f"/api/projects/{pid}/scenarios/{sid}/rollback",
        json={"target_version_no": 1, "confirmed": True, "reason": "回归预算内方案"},
    )
    assert rolled.status_code == 200, rolled.text
    rb = rolled.json()
    v3 = rb["version"]
    assert v3["version_no"] == 3
    assert v3["parent_version_no"] == 1
    assert v3["status"] == "applied"
    assert "v3" in rb["message"] and "v1" in rb["message"]
    assert rb["result"]["summary"]["total_initial"] == pytest.approx(299900.0)
    assert rb["result"]["summary"]["payback_months"] == pytest.approx(
        result1["summary"]["payback_months"]
    )
    assert rb["result"]["summary"]["score_total"] == pytest.approx(result1["summary"]["score_total"])
    listed = _versions(client, pid, sid)
    assert [(x["version_no"], x["status"]) for x in listed] == [
        (3, "applied"),
        (2, "superseded"),
        (1, "superseded"),
    ]
    project = _project(client, pid)
    assert project["scenarios"][0]["applied_version"]["id"] == v3["id"]
    assert project["scenarios"][0]["latest_version"]["id"] == v3["id"]

    # v3 版本详情：结果、元信息与参数都来自 v1 的快照
    v3_detail = client.get(f"/api/versions/{v3['id']}").json()
    res3 = v3_detail["result"]
    assert res3["meta"]["version_status"] == "applied"
    assert res3["meta"]["version_id"] == v3["id"]
    assert res3["meta"]["version_no"] == 3
    assert res3["meta"]["rollback_from_version_no"] == 1
    assert "rolled_back_at" in res3["meta"]
    assert res3["meta"]["evidence_counts"] == result1["meta"]["evidence_counts"]
    assert v3_detail["params"] == client.get(f"/api/versions/{v1_id}").json()["params"]
    assert res3["inputs"]["resolved"]["monthly_rent"] == pytest.approx(7800.0)

    # 回退克隆证据：新版本拥有独立的新证据 ID 集合，旧版本证据保持不变
    old_index = result1["evidence_index"]
    new_index = res3["evidence_index"]
    assert len(new_index) == len(old_index) == 159
    assert set(new_index).isdisjoint(set(old_index))
    for eid in new_index:
        assert EV_ID_RE.match(eid)
    for eid, rec in new_index.items():
        for parent in rec["lineage"]:
            assert parent in new_index
    new_rows = client.get(
        f"/api/projects/{pid}/evidence", params={"version_id": v3["id"], "limit": 1000}
    ).json()
    assert len(new_rows) == 159
    assert {r["evidence_id"] for r in new_rows} == set(new_index)
    old_rows = client.get(
        f"/api/projects/{pid}/evidence", params={"version_id": v1_id, "limit": 1000}
    ).json()
    assert {r["evidence_id"] for r in old_rows} == set(old_index)
    # 语义保持一致：按 metric 对齐后数值/来源/口径均相同
    old_by_metric = {rec["metric"]: rec for rec in old_index.values()}
    for rec in new_index.values():
        base = old_by_metric[rec["metric"]]
        assert rec["value_num"] == base["value_num"]
        assert rec["value_text"] == base["value_text"]
        assert rec["source_type"] == base["source_type"]
        assert rec["caliber"] == base["caliber"]
        assert rec["label"] == base["label"]
        assert rec["is_sample"] == base["is_sample"]
        assert rec["confidence"] == base["confidence"]
        assert rec["lineage"] != base["lineage"] or rec["lineage"] == []
    pb = new_index[res3["evidence_map"]["payback.months"]]
    assert pb["lineage"] == [
        res3["evidence_map"]["onetime.total"],
        res3["evidence_map"]["profit.monthly_cashflow"],
    ]
    assert res3["evidence_map"]["onetime.total"] != result1["evidence_map"]["onetime.total"]
    # 版本详情接口可直接读到回退后的数字，且 db 里的证据能反查到 v3
    detail_ev = client.get(f"/api/evidence/{res3['evidence_map']['onetime.total']}").json()
    assert detail_ev["value_num"] == pytest.approx(299900.0)
    assert detail_ev["version_id"] == v3["id"]

    # 审计记录：apply_version ×2 + rollback
    audit = _audit(client, pid)
    rb_events = [a for a in audit if a["action"] == "rollback"]
    assert len(rb_events) == 1
    rd = rb_events[0]["detail"]
    assert rd["target_version_no"] == 1
    assert rd["from_applied_version_no"] == 2
    assert rd["new_version_no"] == 3
    assert rd["superseded_versions"] == [2]
    assert rd["reason"] == "回归预算内方案"
    assert rb_events[0]["target_id"] == v3["id"]
    assert rb_events[0]["actor"] == "api_user"


def test_calculate_is_idempotent_until_params_change(make_project, client):
    detail, sc, v1, result1 = make_project()
    pid, sid = detail["id"], sc["id"]
    # 参数未变：复用当前版本，不制造重复版本
    again = client.post(f"/api/projects/{pid}/scenarios/{sid}/calculate")
    assert again.status_code == 200
    j = again.json()
    assert j["created_new"] is False
    assert j["version"]["id"] == v1["id"]
    assert "复用当前版本" in j["message"]
    assert _versions(client, pid, sid)[0]["version_no"] == 1

    # 仅调整预算：新草稿 v2，预算相关指标变化，一次性投入不变
    patched = client.patch(f"/api/projects/{pid}/scenarios/{sid}", json={"budget": 310000})
    assert patched.status_code == 200
    assert patched.json()["budget"] == pytest.approx(310000.0)
    assert patched.json()["latest_version"]["version_no"] == 1  # patch 不会自动产生版本
    calc = client.post(f"/api/projects/{pid}/scenarios/{sid}/calculate").json()
    assert calc["created_new"] is True and calc["version"]["version_no"] == 2
    s2 = calc["result"]["summary"]
    assert s2["budget"] == pytest.approx(310000.0)
    assert s2["total_initial"] == pytest.approx(299900.0)
    assert s2["budget_remaining"] == pytest.approx(10100.0)
    assert s2["budget_gap"] == pytest.approx(0.0)
    ev = calc["result"]["evidence_index"][calc["result"]["evidence_map"]["scenario.budget"]]
    assert ev["source_type"] == "user" and ev["value_num"] == pytest.approx(310000.0)
    # 再次计算（参数未变）→ 仍复用 v2
    third = client.post(f"/api/projects/{pid}/scenarios/{sid}/calculate").json()
    assert third["created_new"] is False and third["version"]["version_no"] == 2


def test_patch_validation_and_not_found(make_project, client):
    detail, sc, _, _ = make_project()
    pid, sid = detail["id"], sc["id"]
    bad_extra = client.patch(f"/api/projects/{pid}/scenarios/{sid}", json={"unknown_field": 1})
    assert bad_extra.status_code == 422
    bad_param = client.patch(
        f"/api/projects/{pid}/scenarios/{sid}", json={"params": {"avg_ticket": -5}}
    )
    assert bad_param.status_code == 422
    bad_calc = client.patch(f"/api/projects/{pid}/scenarios/{sid}", json={"area_sqm": 0})
    assert bad_calc.status_code == 422
    assert client.get("/api/projects/nope").json()["detail"]["code"] == "not_found"
    assert client.get("/api/versions/nope").status_code == 404
    assert client.post("/api/versions/nope/confirm", json={"confirmed": True}).status_code == 404
    assert (
        client.post(
            "/api/projects/nope/scenarios/nope/rollback", json={"target_version_no": 1, "confirmed": True}
        ).status_code
        == 404
    )
    assert client.post(f"/api/versions/{detail['scenarios'][0]['latest_version']['id']}/confirm", json={}).status_code == 409
