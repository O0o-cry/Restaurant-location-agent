"""阶段三端到端演示：候选对比 → 证据/口径报告导出（Markdown/HTML）→ 参数调整新版本 → 确认 → 回退。

离线 Mock 模式，临时 SQLite，不污染 data/app.db；产物写入 demo_outputs/。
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


def main() -> None:
    out_dir = ROOT / "demo_outputs"
    out_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage3_demo_") as tmp:
        settings = Settings(
            db_url=f"sqlite:///{(Path(tmp) / 'demo.db').as_posix()}",
            location_provider="mock",
            llm_enabled=False,
            log_level="WARNING",
        )
        app = create_app(settings)
        try:
            with TestClient(app) as client:
                compare = client.post(
                    "/api/v2/compare",
                    json={
                        "name": "阶段三演示·杭州茶饮",
                        "profile": PROFILE,
                        "candidates": [
                            {"label": "商场店", "store_type": "mall", "site_id": "HZ-MALL-01", "area_sqm": 30},
                            {"label": "社区店", "store_type": "community", "site_id": "HZ-COMM-01", "area_sqm": 60},
                        ],
                    },
                )
                compare.raise_for_status()
                compare_body = compare.json()
                mall_pid = compare_body["candidates"][0]["project_id"]
                comm_pid = compare_body["candidates"][1]["project_id"]

                md_resp = client.get(
                    f"/api/v2/projects/{mall_pid}/reports/1/export",
                    params={"format": "markdown", "compare_project_id": comm_pid},
                )
                md_resp.raise_for_status()
                md_body = md_resp.json()
                (out_dir / "阶段三_商场店_vs_社区店_报告.md").write_text(md_body["content"], encoding="utf-8")

                html_resp = client.get(
                    f"/api/v2/projects/{mall_pid}/reports/1/export",
                    params={"format": "html", "compare_project_id": comm_pid},
                )
                html_resp.raise_for_status()
                html_body = html_resp.json()
                (out_dir / "阶段三_商场店_vs_社区店_报告.html").write_text(html_body["content"], encoding="utf-8")

                # 版本流程：确认 v1 → 覆盖月租生成 v2 → 确认 v2（v1 自动归档）→ 回退 v1 生成 v3
                confirm_v1 = client.post(
                    f"/api/v2/projects/{mall_pid}/confirm", json={"confirmed": True, "reason": "演示确认 v1"}
                )
                confirm_v1.raise_for_status()
                v2_resp = client.post(
                    f"/api/v2/projects/{mall_pid}/workflow/start",
                    json={"assumptions_override": {"monthly_rent": 18000}},
                )
                v2_resp.raise_for_status()
                v2 = v2_resp.json()
                confirm_v2 = client.post(
                    f"/api/v2/projects/{mall_pid}/confirm", json={"confirmed": True, "reason": "演示确认调整后租金"}
                )
                confirm_v2.raise_for_status()
                rollback = client.post(
                    f"/api/v2/projects/{mall_pid}/rollback",
                    json={"version_ref": "1", "confirmed": True, "reason": "演示回退到 v1"},
                )
                rollback.raise_for_status()
                versions = client.get(f"/api/v2/projects/{mall_pid}/versions").json()["versions"]

                rows = []
                for row in compare_body["candidates"]:
                    rev = row["revenue"]
                    fin = row["finance"]
                    rows.append(
                        {
                            "label": row["label"],
                            "site_id": row["site_id"],
                            "store_type": row["store_type"],
                            "state": row["state"],
                            "location_factor": row["location"]["location_factor"],
                            "direct_competitors": row["location"]["direct_competitors"],
                            "demand_support_count": row["location"]["demand_support_count"],
                            "revenue_optimistic": rev["optimistic"]["monthly_revenue"],
                            "revenue_neutral": rev["neutral"]["monthly_revenue"],
                            "revenue_pessimistic": rev["pessimistic"]["monthly_revenue"],
                            "risk_weighted_monthly_revenue": rev["risk_weighted_monthly_revenue"],
                            "pessimistic_weight": (rev.get("scenario_weights") or {}).get("pessimistic"),
                            "total_initial": fin["total_initial"],
                            "monthly_net_cashflow": fin["monthly_net_cashflow"],
                            "payback_months": fin["payback_months"],
                            "breakeven_daily_orders": fin["breakeven_daily_orders"],
                            "total_score": row["score"]["total_score"],
                            "verdict": row["score"]["verdict"],
                            "verdict_label": row["score"]["verdict_label"],
                            "report_focus": row["score"]["report_focus"],
                            "risks": row["risks"],
                            "report_consistency_passed": row["report_consistency_passed"],
                        }
                    )
                summary = {
                    "compare": {
                        "name": compare_body["name"],
                        "data_source": compare_body["data_source"],
                        "is_sample": compare_body["is_sample"],
                        "candidates": rows,
                        "deltas": compare_body["deltas"],
                    },
                    "export": {
                        "markdown": {
                            "filename": md_body["filename"],
                            "evidence_count": md_body["evidence_count"],
                            "compare_included": md_body["compare_included"],
                            "char_count": len(md_body["content"]),
                            "consistency": md_body["consistency"],
                            "saved_to": "demo_outputs/阶段三_商场店_vs_社区店_报告.md",
                        },
                        "html": {
                            "filename": html_body["filename"],
                            "evidence_count": html_body["evidence_count"],
                            "compare_included": html_body["compare_included"],
                            "char_count": len(html_body["content"]),
                            "saved_to": "demo_outputs/阶段三_商场店_vs_社区店_报告.html",
                        },
                    },
                    "version_lifecycle": {
                        "v1_confirm": confirm_v1.json()["version"]["status"],
                        "v2_version_no": v2["version"]["version_no"],
                        "v2_status_after_run": v2["version"]["status"],
                        "v2_monthly_rent": v2["assumptions"]["monthly_rent"],
                        "v2_status_after_confirm": confirm_v2.json()["version"]["status"],
                        "v2_superseded": confirm_v2.json()["superseded_version_nos"],
                        "rollback_new_version_no": rollback.json()["version"]["version_no"],
                        "versions_after_rollback": [
                            {"version_no": v["version_no"], "status": v["status"]} for v in versions
                        ],
                        "rollback_report_consistency": client.get(f"/api/v2/projects/{mall_pid}/reports/3")
                        .json()["report"]["consistency"]["passed"],
                    },
                    "project_ids": {"mall": mall_pid, "community": comm_pid},
                }
                (out_dir / "阶段三_演示摘要.json").write_text(
                    json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                print(json.dumps(summary, ensure_ascii=False, indent=2))
        finally:
            app.state.db.dispose()


if __name__ == "__main__":
    main()
