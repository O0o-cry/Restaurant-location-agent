from __future__ import annotations

import re

import pytest

from restaurant_roi.consistency import (
    NumberRegistry,
    check_report_text,
    extract_numeric_tokens,
)
from restaurant_roi.models import PlanVersion, Project, Scenario
from restaurant_roi.report import build_report


def _report_url(pid: str, sid: str) -> str:
    return f"/api/projects/{pid}/scenarios/{sid}/report"


def _preview(client, pid, sid, **params):
    return client.get(_report_url(pid, sid), params=params or None)


def _export(client, pid, sid, *, confirmed, reason=None):
    body = {"confirmed": confirmed}
    if reason:
        body["reason"] = reason
    return client.post(f"{_report_url(pid, sid)}/export", json=body)


def _audit(client, pid):
    return client.get(f"/api/projects/{pid}/audit", params={"limit": 300}).json()


def test_number_registry_and_check_report_text_units():
    reg = NumberRegistry()
    assert reg.number(299900.0) == "299,900"
    assert reg.number(1234.56, 1) == "1,234.6"
    assert reg.static("示例数据截至 2026 年，共 3 个情景") == "示例数据截至 2026 年，共 3 个情景"
    reg.require("total", "299,900", "EV-ABCDEF12")
    manifest = reg.manifest()
    assert manifest["registered"] == ["1234.6", "299900"]
    assert manifest["whitelist"] == ["2026", "3"]
    assert manifest["registry_count"] == 2 and manifest["whitelist_count"] == 2
    assert manifest["required"] == [{"key": "total", "token": "299900", "evidence_id": "EV-ABCDEF12"}]

    good = "一次性总投入 299,900 元（约 1,234.6），3 个情景，2026 年。证据 EV-ABCDEF12。"
    res = check_report_text(good, manifest)
    assert res["passed"] is True
    assert res["unmatched"] == [] and res["missing_required"] == []
    assert res["checked_count"] == 4 and res["unique_count"] == 4
    assert res["required_count"] == 1

    bad_number = check_report_text(good.replace("299,900", "999,999"), manifest)
    assert bad_number["passed"] is False
    assert bad_number["unmatched"] == ["999999"]
    assert [r["key"] for r in bad_number["missing_required"]] == ["total"]

    bad_evidence = check_report_text(good.replace("EV-ABCDEF12", "EV-00000000"), manifest)
    assert bad_evidence["passed"] is False
    assert bad_evidence["unmatched"] == []
    assert [r["key"] for r in bad_evidence["missing_required"]] == ["total"]


def test_extract_numeric_tokens_ignores_evidence_ids():
    text = "证据 EV-58DEFF2D 与 EV-A1B2C3D4：回本 6.04 个月，投入 299,900 元，预算缺口 -11,000。"
    assert extract_numeric_tokens(text) == ["6.04", "299900", "11000"]


def test_report_preview_on_draft_and_consistency(make_project, client):
    detail, sc, vdetail, result = make_project()
    pid, sid, vid = detail["id"], sc["id"], vdetail["id"]
    resp = _preview(client, pid, sid)
    assert resp.status_code == 200, resp.text
    report = resp.json()
    assert report["project_id"] == pid and report["scenario_id"] == sid
    assert report["version_id"] == vid and report["version_no"] == 1
    assert report["version_status"] == "draft"
    assert report["exported"] is False and report["exported_at"] is None
    assert report["is_sample"] is True and report["data_mode"] == "mock"
    assert "不构成投资建议" in report["disclaimer"]
    assert report["id"]

    c = report["consistency"]
    assert c["passed"] is True
    assert c["unmatched"] == [] and c["missing_required"] == []
    assert c["checked_count"] > 150
    assert c["required_count"] >= 20
    assert c["registry_count"] > 50 and c["whitelist_count"] > 10

    md = report["content_md"]
    assert md.startswith("# 餐饮加盟投资测算报告（示例/模拟数据）")
    assert "草稿版本" in md and "尚未经用户确认应用" in md
    for token in (
        "示例/模拟数据",
        "一次性总投入",
        "月度成本",
        "盈亏平衡",
        "敏感",
        "不是精确人数",
        "不是百分比",
        "商场分区",
        "不按月份统计",
        "不构成投资建议",
        "证据编号",
        "核心证据索引",
        "299,900",
        "93.8",
    ):
        assert token in md, token
    # 报告中的关键数字与计算服务 summary 一致
    s = result["summary"]
    assert f"{s['total_initial']:,.0f}" in md
    assert f"{s['monthly_cashflow']:,.0f}" in md
    assert f"{s['payback_months']:.1f}" in md
    assert f"{s['score_total']:.1f}" in md
    assert f"{s['pessimistic_payback']:.1f}" in md
    # 核心证据索引引用的证据 ID 都在计算结果的证据库中
    ev_ids = set(result["evidence_index"])
    cited = set(re.findall(r"EV-[0-9A-F]{8}", md))
    assert len(cited) >= 20
    assert cited.issubset(ev_ids)
    assert len(cited) >= c["required_count"]


def test_export_gate_requires_confirm_and_applied_version(make_project, client):
    detail, sc, vdetail, result = make_project()
    pid, sid, vid = detail["id"], sc["id"], vdetail["id"]
    preview = _preview(client, pid, sid).json()

    # 草稿 + 未确认：先被确认门禁拦截
    r1 = _export(client, pid, sid, confirmed=False)
    assert r1.status_code == 409
    assert r1.json()["detail"]["code"] == "confirmation_required"
    assert r1.json()["detail"]["action"] == "export_report"
    # 草稿 + 已确认：仍被「必须是已应用版本」拦截
    r2 = _export(client, pid, sid, confirmed=True)
    assert r2.status_code == 409
    assert r2.json()["detail"]["code"] == "report_export_error"
    assert "草稿" in r2.json()["detail"]["message"]
    after = _preview(client, pid, sid).json()
    assert after["exported"] is False
    assert after["id"] == preview["id"]
    assert not [a for a in _audit(client, pid) if a["action"] == "export_report"]

    # 确认应用版本
    assert client.post(f"/api/versions/{vid}/confirm", json={"confirmed": True}).status_code == 200
    applied_preview = _preview(client, pid, sid).json()
    assert applied_preview["version_status"] == "applied"
    assert applied_preview["id"] == preview["id"]
    assert applied_preview["exported"] is False
    assert "草稿版本" not in applied_preview["content_md"]
    assert "（已应用）" in applied_preview["content_md"]
    assert applied_preview["consistency"]["passed"] is True

    # 已应用 + 未确认：仍拒绝导出
    r3 = _export(client, pid, sid, confirmed=False)
    assert r3.status_code == 409
    assert r3.json()["detail"]["code"] == "confirmation_required"
    assert r3.json()["detail"]["action"] == "export_report"
    assert _preview(client, pid, sid).json()["exported"] is False
    assert not [a for a in _audit(client, pid) if a["action"] == "export_report"]

    # 已应用 + 确认：导出成功
    r4 = _export(client, pid, sid, confirmed=True, reason="用户确认导出")
    assert r4.status_code == 200, r4.text
    exported = r4.json()
    assert exported["exported"] is True
    assert exported["exported_at"] is not None
    assert exported["id"] == preview["id"]
    assert exported["version_status"] == "applied"
    assert exported["consistency"]["passed"] is True
    assert exported["content_md"] == applied_preview["content_md"]

    preview_after = _preview(client, pid, sid).json()
    assert preview_after["exported"] is True
    assert preview_after["exported_at"] == exported["exported_at"]
    assert preview_after["consistency"]["passed"] is True
    assert preview_after["content_md"] == exported["content_md"]

    events = [a for a in _audit(client, pid) if a["action"] == "export_report"]
    assert len(events) == 1
    d = events[0]["detail"]
    assert d["version_id"] == vid and d["version_no"] == 1
    assert d["consistency_passed"] is True and d["reason"] == "用户确认导出"
    assert events[0]["actor"] == "api_user" and events[0]["target_type"] == "report"

    # 重复导出：幂等，不产生新报告编号
    r5 = _export(client, pid, sid, confirmed=True)
    assert r5.status_code == 200
    assert r5.json()["id"] == exported["id"]
    assert len([a for a in _audit(client, pid) if a["action"] == "export_report"]) == 2


def test_report_after_param_change_stays_consistent(make_project, client):
    detail, sc, vdetail, result = make_project(
        scenario={"params": {"monthly_rent": 12000, "staff_count": 3}}
    )
    pid, sid = detail["id"], sc["id"]
    assert result["summary"]["total_initial"] != pytest.approx(299900.0)
    report = _preview(client, pid, sid).json()
    assert report["consistency"]["passed"] is True
    md = report["content_md"]
    assert f"{result['summary']['total_initial']:,.0f}" in md
    assert "12,000" in md
    # 用户覆盖的房租出现在报告与证据中
    rent_ev = result["evidence_index"][result["evidence_map"]["monthly.rent"]]
    assert rent_ev["source_type"] == "user" and rent_ev["value_num"] == pytest.approx(12000.0)
    assert rent_ev["evidence_id"] in md


def test_community_store_report_differs_from_mall(make_project, client, app):
    detail_m, sc_m, _, result_m = make_project(name="商场店")
    detail_c, sc_c, _, result_c = make_project(
        profile={"store_type": "community"},
        scenario={"site_id": "HZ-COMM-01", "store_type": "community"},
        name="社区店",
    )
    rep_m = _preview(client, detail_m["id"], sc_m["id"]).json()
    rep_c = _preview(client, detail_c["id"], sc_c["id"]).json()
    assert rep_m["consistency"]["passed"] is True and rep_c["consistency"]["passed"] is True
    assert "商场店" in rep_m["content_md"] and "社区店" in rep_c["content_md"]
    assert f"{result_m['summary']['total_initial']:,.0f}" in rep_m["content_md"]
    assert f"{result_c['summary']['total_initial']:,.0f}" in rep_c["content_md"]
    assert result_m["summary"]["total_initial"] != pytest.approx(result_c["summary"]["total_initial"])
    assert rep_m["content_md"] != rep_c["content_md"]
    # 社区店报告同样带全部口径声明
    for token in ("不是精确人数", "不是百分比", "商场分区", "不按月份统计", "示例/模拟数据"):
        assert token in rep_c["content_md"], token


def test_build_report_manifest_and_tamper_detection(make_project, client):
    detail, sc, vdetail, result = make_project()
    pid, sid, vid = detail["id"], sc["id"], vdetail["id"]
    with client.app.state.db.session() as session:
        project = session.get(Project, pid)
        scenario = session.get(Scenario, sid)
        version = session.get(PlanVersion, vid)
        generated = build_report(project, scenario, version, report_id="report-test-001")
        manifest = generated.manifest
        md = generated.markdown

        assert generated.consistency["passed"] is True
        assert len(manifest["required"]) >= 20
        tokens = set(extract_numeric_tokens(md))
        ev_ids = set(result["evidence_index"])
        for req in manifest["required"]:
            assert req["evidence_id"] in md, req
            assert req["token"] in tokens, req
            assert req["evidence_id"] in ev_ids, req
        for token in ("299900", "93.8", "6.0", "20360", "18460", "4414"):
            assert token in manifest["registered"], token
        assert "2026" in manifest["whitelist"]
        assert "report-test-001" in md

        # 篡改数字 → 未匹配 token 被捕获
        tampered_number = md.replace("299,900", "999,999")
        res1 = check_report_text(tampered_number, manifest)
        assert res1["passed"] is False
        assert "999999" in res1["unmatched"]
        assert any(r["key"] == "onetime.total" for r in res1["missing_required"])

        # 删除证据编号 → required 缺失被捕获
        target = next(r for r in manifest["required"] if r["key"] == "onetime.total")
        removed_id = md.replace(target["evidence_id"], "EV-00000000")
        res2 = check_report_text(removed_id, manifest)
        assert res2["passed"] is False
        assert res2["unmatched"] == []
        assert [r["key"] for r in res2["missing_required"]] == [target["key"]]

        # 只替换单个数字字符（6.0 → 6.1）：注册表里没有 6.1 → 失败
        tampered_pb = md.replace("6.0 个月", "6.1 个月")
        assert tampered_pb != md
        res3 = check_report_text(tampered_pb, manifest)
        assert res3["passed"] is False
        assert "6.1" in res3["unmatched"]
