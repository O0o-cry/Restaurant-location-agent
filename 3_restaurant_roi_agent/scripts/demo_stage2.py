"""阶段二端到端演示：商场店与社区店走完受控工作流，并验证版本覆盖/回滚。

默认在临时 SQLite 中运行，不污染 data/app.db；输出到 demo_outputs/。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from restaurant_roi.api.app import create_app  # noqa: E402
from restaurant_roi.config import Settings  # noqa: E402
from restaurant_roi.models import AuditLog, ToolCall  # noqa: E402

MALL_PROFILE = {
    "budget": 300000,
    "experience": "first_timer",
    "involvement": "full_time",
    "risk_preference": "conservative",
    "city": "杭州",
    "category": "tea",
    "brand": "蜜雪冰城（示例）",
    "store_type": "mall",
    "area_sqm": 30,
}
COMMUNITY_PROFILE = {
    **MALL_PROFILE,
    "store_type": "community",
    "area_sqm": 60,
}


def _summary(body: dict) -> dict:
    finance = body["finance"]
    rev = body["revenue_estimate"]
    return {
        "state": body["state"],
        "data_source": body["data_source"],
        "degraded": body["data_source_degraded"],
        "site": body["site"]["site_id"],
        "store_type": body["site"]["store_type"],
        "version_no": body["version"]["version_no"],
        "version_status": body["version"]["status"],
        "assumption_set_id": body["version"]["assumption_set_id"],
        "engine_version": body["engine_version"],
        "config_version": body["config_version"],
        "revenue": {
            "optimistic_daily_orders": rev["optimistic"]["daily_orders"],
            "neutral_daily_orders": rev["neutral"]["daily_orders"],
            "pessimistic_daily_orders": rev["pessimistic"]["daily_orders"],
            "optimistic_monthly_revenue": rev["optimistic"]["monthly_revenue"],
            "neutral_monthly_revenue": rev["neutral"]["monthly_revenue"],
            "pessimistic_monthly_revenue": rev["pessimistic"]["monthly_revenue"],
            "location_factor": rev["location_factor"],
        },
        "finance": {
            "total_initial": finance["one_time"]["total"],
            "monthly_net_cashflow": finance["cashflow"]["monthly_net_cashflow"],
            "payback_months": finance["cashflow"]["payback_months"],
            "breakeven_daily_orders": finance["breakeven"]["daily_orders"],
            "budget_gap": finance["budget"]["gap"],
        },
        "score": {
            "total_score": body["scoring"]["total_score"],
            "verdict": body["scoring"]["verdict"],
            "verdict_label": body["scoring"]["verdict_label"],
        },
        "sensitivity_items": len(body["sensitivity"]["items"]),
        "counterfactual": {
            "delta_total_score": body["sensitivity"]["counterfactual"]["delta_total_score"],
            "delta_payback_months": body["sensitivity"]["counterfactual"]["delta_payback_months"],
            "explanation": body["sensitivity"]["counterfactual"]["explanation"],
        },
        "tool_calls_used": body["tool_calls_used"],
        "transitions": [(t["from"], t["to"]) for t in body["transitions"]],
        "report_consistency": body["report"]["consistency"],
        "dynamic_risks": body["report"]["risks"],
        "calculation": {
            "engine_version": body["calculation"]["engine_version"],
            "formula_count": len(body["calculation"]["formula"]),
            "ref_count": len(body["calculation"]["refs"]),
        },
    }


def _run_store(client: TestClient, label: str, profile: dict) -> tuple[dict, dict]:
    created = client.post("/api/v2/projects", json={"name": label, "profile": profile})
    created.raise_for_status()
    pid = created.json()["project_id"]
    started = client.post(f"/api/v2/projects/{pid}/workflow/start", json={})
    started.raise_for_status()
    body = started.json()
    assert body["state"] == "REVIEWING", body.get("error")
    assert body["report"]["consistency"]["passed"] is True
    return body, {"project_id": pid, "profile": profile}


def main() -> None:
    out_dir = ROOT / "demo_outputs"
    out_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage2_demo_") as tmp:
        settings = Settings(
            db_url=f"sqlite:///{(Path(tmp) / 'demo.db').as_posix()}",
            location_provider="mock",
            llm_enabled=False,
            log_level="WARNING",
        )
        app = create_app(settings)
        summary: dict = {}
        with TestClient(app) as client:
            mall, mall_meta = _run_store(client, "阶段二演示·商场店", MALL_PROFILE)
            comm, comm_meta = _run_store(client, "阶段二演示·社区店", COMMUNITY_PROFILE)
            summary["mall"] = _summary(mall)
            summary["community"] = _summary(comm)
            summary["mall"]["project_id"] = mall_meta["project_id"]
            summary["community"]["project_id"] = comm_meta["project_id"]

            # 版本流程演示：确认 v1 → 调整租金生成 v2 → 确认 v2 → 回退到 v1（生成 v3）
            pid = mall_meta["project_id"]
            block = client.post(f"/api/v2/projects/{pid}/confirm", json={"confirmed": False})
            summary["mall"]["confirm_without_flag_status"] = block.status_code
            applied1 = client.post(f"/api/v2/projects/{pid}/confirm", json={"confirmed": True, "reason": "演示确认 v1"})
            applied1.raise_for_status()
            v2 = client.post(
                f"/api/v2/projects/{pid}/workflow/start", json={"assumptions_override": {"monthly_rent": 18000}}
            )
            v2.raise_for_status()
            applied2 = client.post(
                f"/api/v2/projects/{pid}/confirm", json={"confirmed": True, "reason": "演示采用调整后租金"}
            )
            applied2.raise_for_status()
            rollback = client.post(
                f"/api/v2/projects/{pid}/rollback",
                json={"version_ref": "1", "confirmed": True, "reason": "演示回退到初始假设"},
            )
            rollback.raise_for_status()
            versions = client.get(f"/api/v2/projects/{pid}/versions").json()["versions"]
            summary["mall"]["version_lifecycle"] = {
                "v1_confirm": applied1.json()["version"]["status"],
                "v2_status_after_confirm": applied2.json()["version"]["status"],
                "v2_superseded": applied2.json()["superseded_version_nos"],
                "v2_monthly_rent": v2.json()["assumptions"]["monthly_rent"],
                "rollback_new_version_no": rollback.json()["version"]["version_no"],
                "versions_after_rollback": [
                    {"version_no": v["version_no"], "status": v["status"]} for v in versions
                ],
                "rollback_report_consistent": client.get(f"/api/v2/projects/{pid}/reports/3")
                .json()["report"]["consistency"]["passed"],
            }
            with app.state.db.session() as session:
                summary["db_counts"] = {
                    "audit_logs": session.query(AuditLog).count(),
                    "tool_calls": session.query(ToolCall).count(),
                }

        (out_dir / "阶段二_商场店_报告.md").write_text(mall["report"]["markdown"], encoding="utf-8")
        (out_dir / "阶段二_社区店_报告.md").write_text(comm["report"]["markdown"], encoding="utf-8")
        (out_dir / "阶段二_演示摘要.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        compact = {
            "mall": {
                k: summary["mall"][k]
                for k in (
                    "state",
                    "site",
                    "version_no",
                    "revenue",
                    "finance",
                    "score",
                    "report_consistency",
                    "version_lifecycle",
                    "project_id",
                )
            },
            "community": {
                k: summary["community"][k]
                for k in ("state", "site", "version_no", "revenue", "finance", "score", "report_consistency", "project_id")
            },
            "db_counts": summary["db_counts"],
        }
        app.state.db.dispose()
        print(json.dumps(compact, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
