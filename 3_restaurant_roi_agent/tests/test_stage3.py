"""阶段三测试：候选对比、报告导出（Markdown/HTML+证据附录）、证据详情、画像适配与 golden set 评测。"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from fastapi.testclient import TestClient

from restaurant_roi.api.app import create_app
from restaurant_roi.config import Settings
from restaurant_roi.evaluation import load_golden_set, run_evaluation
from restaurant_roi.report_export import markdown_to_html

ROOT = Path(__file__).resolve().parents[1]
PROFILE = {
    "budget": 300000,
    "experience": "first_timer",
    "involvement": "full_time",
    "risk_preference": "conservative",
    "city": "杭州",
    "business_area": "湖滨商圈",
    "category": "tea",
    "brand": "蜜雪冰城（示例）",
    "store_type": "mall",
    "area_sqm": 30,
}


def _app(tmp_path: Path):
    return create_app(
        Settings(
            db_url=f"sqlite:///{(tmp_path / 'stage3.db').as_posix()}",
            location_provider="mock",
            llm_enabled=False,
            log_level="WARNING",
        )
    )


def test_compare_candidates_and_personalization(tmp_path: Path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v2/compare",
            json={
                "name": "杭州茶饮对比",
                "profile": PROFILE,
                "candidates": [
                    {"label": "商场店", "store_type": "mall", "site_id": "HZ-MALL-01", "area_sqm": 30},
                    {"label": "社区店", "store_type": "community", "site_id": "HZ-COMM-01", "area_sqm": 60},
                ],
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["is_sample"] is True and body["data_source"] == "mock"
        assert len(body["candidates"]) == 2
        mall, comm = body["candidates"]
        assert mall["label"] == "商场店" and mall["store_type"] == "mall" and mall["site_id"] == "HZ-MALL-01"
        assert comm["label"] == "社区店" and comm["store_type"] == "community" and comm["site_id"] == "HZ-COMM-01"
        assert mall["state"] == "REVIEWING" and comm["state"] == "REVIEWING"
        assert mall["report_consistency_passed"] is True and comm["report_consistency_passed"] is True
        assert mall["revenue"]["neutral"]["monthly_revenue"] > comm["revenue"]["neutral"]["monthly_revenue"]
        assert mall["finance"]["payback_months"] < comm["finance"]["payback_months"]
        assert mall["location"]["direct_competitors"] != comm["location"]["direct_competitors"]
        assert mall["location"]["demand_support_count"] is not None
        assert "risk_weighted_monthly_revenue" in mall["revenue"]
        # 保守型：悲观情景权重 0.40，风险加权月营收低于中性
        assert mall["revenue"]["scenario_weights"]["pessimistic"] == 0.40
        assert mall["revenue"]["risk_weighted_monthly_revenue"] < mall["revenue"]["neutral"]["monthly_revenue"]
        # 画像适配重点：预算有限新手 + 保守型
        focus = mall["score"]["report_focus"]
        for label in ("总投入与资金缺口", "回本周期", "现金流安全垫", "悲观情景", "保守阈值"):
            assert label in focus
        delta = body["deltas"]
        assert delta["base_label"] == "商场店" and delta["other_label"] == "社区店"
        assert delta["monthly_net_cashflow_diff"] < 0 and delta["payback_months_diff"] > 0
        assert delta["total_score_diff"] < 0
        # 对比中的每个项目都可继续查询报告
        pid = mall["project_id"]
        report = client.get(f"/api/v2/projects/{pid}/reports/1")
        assert report.status_code == 200 and report.json()["report"]["consistency"]["passed"] is True
    app.state.db.dispose()


def test_export_markdown_and_html_with_compare_and_evidence_appendix(tmp_path: Path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        compare = client.post(
            "/api/v2/compare",
            json={
                "name": "导出对比",
                "profile": PROFILE,
                "candidates": [
                    {"label": "商场店", "store_type": "mall", "site_id": "HZ-MALL-01", "area_sqm": 30},
                    {"label": "社区店", "store_type": "community", "site_id": "HZ-COMM-01", "area_sqm": 60},
                ],
            },
        ).json()
        pid = compare["candidates"][0]["project_id"]
        peer = compare["candidates"][1]["project_id"]

        md_resp = client.get(
            f"/api/v2/projects/{pid}/reports/1/export",
            params={"format": "markdown", "compare_project_id": peer},
        )
        assert md_resp.status_code == 200, md_resp.text
        md_body = md_resp.json()
        md = md_body["content"]
        assert md_body["format"] == "markdown" and md_body["generated_by"] == "backend"
        assert md_body["compare_included"] is True and md_body["evidence_count"] >= 200
        assert md_body["filename"].endswith(".md")
        for section in (
            "## 一、项目画像与报告重点",
            "## 二、数据来源与口径声明",
            "## 五、一次性投入与预算",
            "## 六、月度成本、月净现金流与盈亏平衡",
            "## 九、敏感性分析与反事实解释",
            "## 十、动态风险提示",
            "## 十一、计算公式与假设清单（可审计）",
            "## 附录 A：候选点位对比（后端结果，非预测）",
            "## 附录 B：证据附录（evidence_id 可追溯）",
            "## 口径与决策声明",
        ):
            assert section in md, section
        assert "商场店" in md and "社区店" in md and "对比口径" in md
        assert "保守型" in md and "悲观情景权重" in md
        assert "风险偏好加权月营业额" in md
        assert len(re.findall(r"EV-[0-9A-F]{8}", md)) >= 200
        assert "[来源:mock]" in md and "[来源:computed]" in md
        assert "前端只展示与导出，不自行计算" in md
        # 证据附录包含工具、参数、口径、时间字段的表格行
        appendix = md.split("## 附录 B：证据附录")[1]
        assert "证据编号 | 指标 | 来源 | 数值 | 单位 | 工具/来源名 | 参数 | 口径 | 时间 | 置信度 | 血缘" in appendix
        assert "EV-" in appendix and "2026-" in appendix

        html_resp = client.get(
            f"/api/v2/projects/{pid}/reports/1/export",
            params={"format": "html", "compare_project_id": peer},
        )
        assert html_resp.status_code == 200
        html_body = html_resp.json()
        html = html_body["content"]
        assert html_body["format"] == "html" and html_body["filename"].endswith(".html")
        assert html.startswith("<!DOCTYPE html>") and "<style>" in html
        assert "<table>" in html and "附录 B：证据附录" in html and "badge badge-mock" in html
        assert "附录 A：候选点位对比" in html

        # 不带对照项目也可导出，但会明确说明未指定对照点位
        solo = client.get(f"/api/v2/projects/{pid}/reports/1/export", params={"format": "markdown"}).json()
        assert solo["compare_included"] is False
        assert "本次导出未指定对照点位" in solo["content"]

        # 报告证据字段已补齐工具/参数/时间/血缘，供前端证据面板展开
        report = client.get(f"/api/v2/projects/{pid}/reports/1").json()
        evidence = report["evidence"]
        assert len(evidence) >= 200
        for key in ("evidence_id", "key", "label", "source", "value_num", "value_text", "unit", "tool", "params", "caliber", "confidence", "is_sample", "retrieved_at", "raw_result_ref", "lineage"):
            assert key in evidence[0]
        with_tool = [e for e in evidence if e.get("tool")]
        assert with_tool and any(e.get("params") for e in with_tool)
        assert all(e["evidence_id"].startswith("EV-") for e in evidence)
        assert {e["source"] for e in evidence} <= {"user", "mock", "mcp", "assumption", "computed"}
    app.state.db.dispose()


def test_markdown_to_html_escapes_and_renders_core_blocks():
    md = "# 标题\n\n> 引用 **加粗** [来源:mock] EV-ABCDEF12\n\n| A | B |\n|---|---|\n| 1 | <script> |\n\n- 项一\n- 项二\n\n```text\nx = 1 < 2\n```\n"
    html = markdown_to_html(md, title="测试")
    assert "<h1>标题</h1>" in html
    assert "<blockquote>" in html and "<strong>加粗</strong>" in html
    assert 'badge badge-mock' in html and 'class="ev">EV-ABCDEF12' in html
    assert "<table>" in html and "&lt;script&gt;" in html and "<script>" not in html
    assert "<ul>" in html and "<li>项一</li>" in html
    assert "<pre><code>x = 1 &lt; 2</code></pre>" in html


def test_golden_set_evaluation_all_cases_pass(tmp_path: Path):
    golden = load_golden_set(ROOT / "evaluation" / "golden_set.json")
    assert len(golden["cases"]) >= 10
    assert {c["profile"]["store_type"] for c in golden["cases"]} >= {"mall", "community", "street"}
    assert {c["profile"]["risk_preference"] for c in golden["cases"]} == {"conservative", "balanced", "aggressive"}
    assert {c["profile"]["experience"] for c in golden["cases"]} == {"first_timer", "some", "experienced"}
    assert {c["profile"]["involvement"] for c in golden["cases"]} == {"full_time", "partial", "investor"}
    app = _app(tmp_path)
    try:
        with TestClient(app) as client:
            summary = run_evaluation(client, golden)
    finally:
        app.state.db.dispose()
    assert summary["total"] == len(golden["cases"]) and summary["failed"] == 0
    assert summary["pass_rate"] == 1.0
    for result in summary["results"]:
        assert result["passed"], result["failed_checks"]
        assert result["metrics"]["consistency_passed"] is True
        assert result["metrics"]["evidence_count"] >= 200


def test_structured_logs_include_trace_tool_timing_and_degradation(tmp_path: Path):
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    app = create_app(
        Settings(
            db_url=f"sqlite:///{(tmp_path / 'logs.db').as_posix()}",
            location_provider="mcp",
            mcp_endpoint=None,
            mcp_token=None,
            llm_enabled=False,
            log_level="WARNING",
        )
    )
    root = logging.getLogger()
    old_level = root.level
    handler = Capture()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    try:
        with TestClient(app) as client:
            pid = client.post("/api/v2/projects", json={"name": "日志测试", "profile": PROFILE}).json()["project_id"]
            body = client.post(f"/api/v2/projects/{pid}/workflow/start", json={}).json()
            assert body["state"] == "REVIEWING" and body["data_source_degraded"] is True
    finally:
        root.removeHandler(handler)
        root.setLevel(old_level)
        app.state.db.dispose()

    events: dict[str, list[dict]] = {}
    for rec in records:
        extra = getattr(rec, "extra_fields", None)
        if isinstance(extra, dict) and extra.get("event"):
            events.setdefault(str(extra["event"]), []).append(extra)
    assert "tool_call" in events and len(events["tool_call"]) >= 8
    tool_event = events["tool_call"][0]
    for field in ("trace_id", "tool", "state", "project_id", "status", "source", "latency_ms", "cost"):
        assert field in tool_event
    assert any(ev.get("trace_id") for ev in events["tool_call"])
    assert "workflow_run_completed" in events
    wf_event = events["workflow_run_completed"][-1]
    for field in ("trace_id", "run_id", "project_id", "state", "tool_calls_used", "duration_ms", "llm_enabled", "token_usage", "token_usage_available", "data_source_degraded"):
        assert field in wf_event
    assert wf_event["duration_ms"] >= 0 and wf_event["token_usage_available"] is False
    assert "data_source_degraded" in events
    deg_event = events["data_source_degraded"][0]
    assert deg_event["requested_mode"] == "mcp" and deg_event["active_mode"] == "mock" and deg_event["reason"]
