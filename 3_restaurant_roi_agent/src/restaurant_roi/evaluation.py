"""阶段三 golden set 评测：调用 /api/v2 工作流并校验投入/回本区间、风险提示与画像适配。"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


def load_golden_set(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _in_range(value: Any, bounds: list[float] | None) -> bool:
    if bounds is None:
        return value is None
    if value is None or isinstance(value, bool):
        return False
    return float(bounds[0]) <= float(value) <= float(bounds[1])


def evaluate_case(client, case: dict[str, Any]) -> dict[str, Any]:
    """对单个 case 走完整 Mock 工作流并逐项校验；不抛异常，返回可审计结果。"""

    started = time.perf_counter()
    checks: list[dict[str, Any]] = []
    case_id = str(case["id"])
    expected = case.get("expected") or {}
    body: dict[str, Any] = {}

    def add(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    try:
        created = client.post(
            "/api/v2/projects",
            json={"name": f"评测·{case_id}", "profile": case["profile"]},
        )
        add("创建项目", created.status_code == 200, f"HTTP {created.status_code}")
        if created.status_code != 200:
            raise RuntimeError(created.text[:300])
        project_id = created.json()["project_id"]
        started_resp = client.post(
            f"/api/v2/projects/{project_id}/workflow/start",
            json={"site_id": case.get("site_id")},
        )
        add("运行工作流", started_resp.status_code == 200, f"HTTP {started_resp.status_code}")
        if started_resp.status_code != 200:
            raise RuntimeError(started_resp.text[:300])
        body = started_resp.json()

        state = body.get("state")
        add("状态", state == expected.get("state", "REVIEWING"), f"state={state}, error={body.get('error')}")
        add("无执行错误", not body.get("error"), str(body.get("error") or ""))

        finance = body.get("finance") or {}
        revenue = body.get("revenue_estimate") or {}
        scoring = body.get("scoring") or {}
        report = body.get("report") or {}
        total_initial = (finance.get("one_time") or {}).get("total")
        payback = (finance.get("cashflow") or {}).get("payback_months")
        cashflow = (finance.get("cashflow") or {}).get("monthly_net_cashflow")
        neutral_revenue = (revenue.get("neutral") or {}).get("monthly_revenue")
        risk_weighted_revenue = (revenue.get("risk_weighted") or {}).get("monthly_revenue")
        pessimistic_weight = (revenue.get("scenario_weights") or {}).get("pessimistic")
        risks_text = "\n".join(str(r) for r in (report.get("risks") or []))
        focus = list(scoring.get("report_focus") or [])

        add(
            "期望投入区间",
            _in_range(total_initial, expected.get("total_initial_range")),
            f"total_initial={total_initial}, expected={expected.get('total_initial_range')}",
        )
        add(
            "期望回本区间",
            _in_range(payback, expected.get("payback_range")),
            f"payback_months={payback}, expected={expected.get('payback_range')}",
        )
        missing_risks = [r for r in expected.get("required_risks", []) if r not in risks_text]
        add("必须触发的风险提示", not missing_risks, f"missing={missing_risks}")
        add(
            "期望结论",
            scoring.get("verdict") == expected.get("expected_verdict"),
            f"verdict={scoring.get('verdict')}, expected={expected.get('expected_verdict')}",
        )
        if "expected_pessimistic_weight" in expected:
            add(
                "风险偏好悲观情景权重",
                pessimistic_weight is not None
                and abs(float(pessimistic_weight) - float(expected["expected_pessimistic_weight"])) < 1e-6,
                f"pessimistic_weight={pessimistic_weight}, expected={expected['expected_pessimistic_weight']}",
            )
        missing_focus = [f for f in expected.get("required_report_focus", []) if f not in focus]
        add("画像适配报告重点", not missing_focus, f"missing={missing_focus}")
        add(
            "报告数字一致性",
            bool((report.get("consistency") or {}).get("passed")),
            json.dumps(report.get("consistency") or {}, ensure_ascii=False)[:220],
        )
        add("数据来源 mock", body.get("data_source") == "mock", f"data_source={body.get('data_source')}")
        if expected.get("expected_pessimistic_weight", 0) >= 0.4:
            add(
                "保守型提高悲观权重（加权月营收低于中性）",
                risk_weighted_revenue is not None
                and neutral_revenue is not None
                and float(risk_weighted_revenue) < float(neutral_revenue),
                f"risk_weighted={risk_weighted_revenue}, neutral={neutral_revenue}",
            )
        metrics = {
            "state": state,
            "project_id": project_id,
            "total_initial": total_initial,
            "payback_months": payback,
            "monthly_net_cashflow": cashflow,
            "neutral_monthly_revenue": neutral_revenue,
            "risk_weighted_monthly_revenue": risk_weighted_revenue,
            "pessimistic_weight": pessimistic_weight,
            "total_score": scoring.get("total_score"),
            "verdict": scoring.get("verdict"),
            "risks": report.get("risks") or [],
            "report_focus": focus,
            "consistency_passed": (report.get("consistency") or {}).get("passed"),
            "evidence_count": (report.get("consistency") or {}).get("evidence_count"),
        }
    except Exception as exc:  # noqa: BLE001
        add("评测执行", False, str(exc)[:300])
        metrics = {}

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    passed = bool(checks) and all(c["passed"] for c in checks)
    return {
        "id": case_id,
        "description": case.get("description", ""),
        "passed": passed,
        "checks": checks,
        "failed_checks": [c for c in checks if not c["passed"]],
        "metrics": metrics,
        "duration_ms": duration_ms,
    }


def run_evaluation(client, golden: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    results = [evaluate_case(client, case) for case in golden.get("cases", [])]
    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    return {
        "golden_version": (golden.get("meta") or {}).get("version"),
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "results": results,
    }
