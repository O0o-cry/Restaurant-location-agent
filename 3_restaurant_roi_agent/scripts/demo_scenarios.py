"""典型加盟场景演示脚本：杭州茶饮 · 商场店 vs 社区店。

全流程在进程内通过 FastAPI TestClient 运行（不需要先启动服务）：
创建项目 → 双场景测算 → 对话改参数 → 确认应用 → 对比 → 生成报告 → 数字一致性校验 → 确认导出 → 回退演示。
生成的报告保存到 `demo_outputs/`。
用法：python scripts/demo_scenarios.py
"""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fastapi.testclient import TestClient  # noqa: E402

from restaurant_roi.api.app import create_app  # noqa: E402
from restaurant_roi.config import Settings  # noqa: E402


def _print_mapping(title: str, mapping: dict) -> None:
    print(f"\n=== {title} ===")
    for key in [
        "total_initial",
        "budget_remaining",
        "budget_gap",
        "monthly_fixed_cash",
        "neutral_daily_revenue",
        "neutral_monthly_revenue",
        "pessimistic_daily_revenue",
        "optimistic_daily_revenue",
        "breakeven_daily_revenue",
        "breakeven_daily_customers",
        "monthly_cashflow",
        "monthly_profit",
        "payback_months",
        "pessimistic_payback",
        "score_total",
        "recommendation_label",
        "location_score",
        "capacity_capped",
    ]:
        print(f"  {key}: {mapping.get(key)}")


def main() -> None:
    out_dir = ROOT / "demo_outputs"
    out_dir.mkdir(exist_ok=True)
    db_path = ROOT / "demo_restaurant_roi.db"
    if db_path.exists():
        db_path.unlink()
    settings = Settings(db_url=f"sqlite:///{db_path.as_posix()}", location_provider="mock")
    app = create_app(settings)

    with TestClient(app) as client:
        health = client.get("/health").json()
        print("健康检查：", json.dumps(health, ensure_ascii=False))

        boot = client.post("/api/demo/bootstrap")
        boot.raise_for_status()
        data = boot.json()
        pid = data["project_id"]
        mall_id, comm_id = data["scenario_ids"]
        detail = client.get(f"/api/projects/{pid}").json()
        scenarios = {s["id"]: s for s in detail["scenarios"]}

        for sid in (mall_id, comm_id):
            summary = scenarios[sid]["latest_version"]["summary"]
            _print_mapping(f"{scenarios[sid]['name']} · v1 草稿", summary)

        # 对比（两个草稿方案）
        comp = client.get(f"/api/projects/{pid}/compare").json()
        print("\n=== 多方案对比洞察 ===")
        for line in comp["insights"]:
            print(" -", line)

        # 对话改参数：商场店房租改成 1.2 万 → 新草稿 v2
        chat1 = client.post(
            f"/api/projects/{pid}/chat",
            json={"message": "房租改成1.2万，重新算一下", "scenario_id": mall_id},
        ).json()
        print("\n=== 对话：房租改成 1.2 万 ===")
        print(chat1["reply"][:360].replace("\n", " "), "...")
        new_v = chat1["version"]["version_no"]
        print(f"最新草稿：v{new_v}（状态 {chat1['version']['status']}）")

        # 商场店：应用 → 生成报告 → 导出（均经确认）
        steps = ["应用方案", "确认应用", "生成报告", "导出报告", "确认导出"]
        for msg in steps:
            resp = client.post(
                f"/api/projects/{pid}/chat", json={"message": msg, "scenario_id": mall_id}
            ).json()
            print(f"\n>>> 用户：{msg}")
            print(resp["reply"][:300].replace("\n", " "))
            if msg == "确认导出":
                report_mall = resp.get("report") or {}
                (out_dir / f"报告_商场店_v{report_mall.get('version_no')}.md").write_text(
                    report_mall.get("content_md", ""), encoding="utf-8"
                )

        # 社区店：应用 → 报告 → 导出
        for msg in ["应用方案", "确认应用", "生成报告", "导出报告", "确认导出"]:
            resp = client.post(
                f"/api/projects/{pid}/chat", json={"message": msg, "scenario_id": comm_id}
            ).json()
            if msg == "确认导出":
                report_comm = resp.get("report") or {}
                (out_dir / f"报告_社区店_v{report_comm.get('version_no')}.md").write_text(
                    report_comm.get("content_md", ""), encoding="utf-8"
                )
                print(
                    "\n社区店报告导出：",
                    report_comm.get("exported"),
                    "一致性：",
                    report_comm.get("consistency", {}).get("passed"),
                    "校验数字数：",
                    report_comm.get("consistency", {}).get("checked_count"),
                )

        # 回退演示（商场店：从最新应用版本回退到上一版）
        for msg in ["回退到上一版", "确认回退"]:
            resp = client.post(
                f"/api/projects/{pid}/chat", json={"message": msg, "scenario_id": mall_id}
            ).json()
            print(f"\n>>> 用户：{msg}")
            print(resp["reply"][:320].replace("\n", " "))

        # 最终汇总
        detail = client.get(f"/api/projects/{pid}").json()
        summary_lines = ["# 商场店 vs 社区店 对比摘要（示例/模拟数据）", ""]
        for sc in detail["scenarios"]:
            lv = sc["latest_version"]
            s = lv["summary"]
            line = (
                f"- **{sc['name']}**（最新版本 v{lv['version_no']}，{lv['status']}）："
                f"一次性投入 {s['total_initial']:,.0f} 元；中性月营收 {s['neutral_monthly_revenue']:,.0f} 元；"
                f"中性回本 {s['payback_months']:.1f} 个月；悲观回本 {s['pessimistic_payback']:.1f} 个月；"
                f"综合评分 {s['score_total']:.1f}（{s['recommendation_label']}）；位置综合分 {s['location_score']:.1f}。"
            )
            summary_lines.append(line)
            print("\n" + line)
        summary_lines.append("")
        summary_lines.append("> 全部数据为示例/模拟数据与示例成本假设，不构成投资建议。")
        (out_dir / "对比摘要.md").write_text("\n".join(summary_lines), encoding="utf-8")

        audits = client.get(f"/api/projects/{pid}/audit", params={"limit": 200}).json()
        actions = sorted({a["action"] for a in audits})
        print("\n审计动作：", actions)
        print("\n输出目录：", out_dir)
        print("演示完成。")


if __name__ == "__main__":
    main()
