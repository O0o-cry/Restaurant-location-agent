"""运行阶段三 golden set 评测（离线 Mock 模式）。

用法：
    PYTHONPATH=src python scripts/run_eval.py
    PYTHONPATH=src python scripts/run_eval.py --golden-set evaluation/golden_set.json --output demo_outputs/eval_results.json
"""

from __future__ import annotations

import argparse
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
from restaurant_roi.evaluation import load_golden_set, run_evaluation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="阶段三 golden set 评测")
    parser.add_argument("--golden-set", default=str(ROOT / "evaluation" / "golden_set.json"))
    parser.add_argument("--output", default=str(ROOT / "demo_outputs" / "eval_results.json"))
    args = parser.parse_args()

    golden = load_golden_set(args.golden_set)
    with tempfile.TemporaryDirectory(prefix="restaurant_eval_") as tmp:
        settings = Settings(
            db_url=f"sqlite:///{(Path(tmp) / 'eval.db').as_posix()}",
            location_provider="mock",
            llm_enabled=False,
            log_level="WARNING",
        )
        app = create_app(settings)
        try:
            with TestClient(app) as client:
                summary = run_evaluation(client, golden)
        finally:
            app.state.db.dispose()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Golden set v{summary['golden_version']} | cases={summary['total']} | passed={summary['passed']} | failed={summary['failed']} | pass_rate={summary['pass_rate'] * 100:.1f}% | duration={summary['duration_ms']}ms")
    print("-" * 120)
    for result in summary["results"]:
        status = "PASS" if result["passed"] else "FAIL"
        metrics = result.get("metrics") or {}
        print(
            f"[{status}] {result['id']} | total={metrics.get('total_initial')} | payback={metrics.get('payback_months')} "
            f"| verdict={metrics.get('verdict')} | score={metrics.get('total_score')} | {result['duration_ms']}ms"
        )
        for failed in result["failed_checks"]:
            print(f"       FAILED: {failed['name']} -> {failed['detail']}")
    print("-" * 120)
    print(f"result_json: {output_path}")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
