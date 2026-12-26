from __future__ import annotations

import pytest

def _resolved(result: dict) -> dict:
    return result["inputs"]["resolved"]


def _ev(result: dict, key: str) -> dict:
    return result["evidence_index"][result["evidence_map"][key]]


def _rule_ids(result: dict) -> list[str]:
    return [r["rule_id"] for r in result["persona"]["applied_rules"]]


def test_first_timer_full_time_conservative_rules(make_project):
    _, _, _, result = make_project()
    assert _rule_ids(result) == [
        "full_time_staff_reduction",
        "first_timer_reserve",
        "conservative_reserve",
    ]
    r = _resolved(result)
    assert r["staff_count"] == 1
    assert r["working_capital_months"] == pytest.approx(5.0)
    assert r["monthly_rent"] == pytest.approx(7800.0)
    assert r["trustee_fee_ratio"] == pytest.approx(0.0)
    assert r["supervisor_fee"] == pytest.approx(0.0)
    assert result["monthly_costs"]["fixed_cash"] == pytest.approx(18460.0)
    assert result["monthly_costs"]["depreciation"] == pytest.approx(1900.0)
    assert result["monthly_costs"]["fixed_total"] == pytest.approx(20360.0)
    assert result["onetime"]["total"] == pytest.approx(299900.0)
    # 可回收 = 品牌保证金 10000 + 房租押金 15600 + 流动资金 92300；加盟费/装修/设备等为沉没投入
    assert result["onetime"]["recoverable"] == pytest.approx(117900.0)
    assert result["onetime"]["sunk"] == pytest.approx(182000.0)
    assert result["budget"]["remaining"] == pytest.approx(100.0)
    assert result["budget"]["gap"] == pytest.approx(0.0)
    assert _ev(result, "budget.reserve_months")["value_num"] == pytest.approx(5.0)
    assert result["persona"]["defaults_used"] == []
    assert result["persona"]["labels"] == {
        "experience": "首次开店（新手）",
        "involvement": "全职在店",
        "risk_preference": "保守型",
        "city": "杭州",
        "category": "茶饮",
        "store_type": "商场店",
        "brand": "蜜雪冰城（示例）",
    }
    rule_ev = {r["rule_id"]: r["evidence_id"] for r in result["persona"]["applied_rules"]}
    assert rule_ev["first_timer_reserve"] == _ev(result, "persona.first_timer.reserve_months")["evidence_id"]
    assert rule_ev["conservative_reserve"] == _ev(result, "persona.conservative.reserve_months")["evidence_id"]
    assert rule_ev["full_time_staff_reduction"] == _ev(result, "persona.full_time.staff_reduction")["evidence_id"]
    assert result["scores"]["threshold_high"] == 80
    assert result["scores"]["threshold_low"] == 60
    focus = result["persona"]["focus_areas"]
    for expected in ("新手避坑清单", "悲观情景与下行风险", "人力成本与店主机会成本"):
        assert expected in focus


def test_experienced_partial_balanced_rules(make_project):
    _, _, _, result = make_project(
        profile={"experience": "experienced", "involvement": "partial", "risk_preference": "balanced"}
    )
    assert _rule_ids(result) == []
    r = _resolved(result)
    assert r["staff_count"] == 2
    assert r["working_capital_months"] == pytest.approx(3.0)
    assert result["monthly_costs"]["fixed_cash"] == pytest.approx(23770.0)
    wc = next(i for i in result["onetime"]["items"] if i["key"] == "working_capital")
    assert wc["amount"] == pytest.approx(71310.0)
    assert result["onetime"]["total"] == pytest.approx(278910.0)
    assert result["budget"]["remaining"] == pytest.approx(21090.0)
    assert result["scores"]["threshold_high"] == 75
    assert result["scores"]["risk_preference"] == "balanced"
    assert result["persona"]["defaults_used"] == []
    focus = result["persona"]["focus_areas"]
    for expected in ("盈亏平衡销量", "坪效", "三情景对比"):
        assert expected in focus


def test_investor_profile_adds_trustee_and_supervisor_costs(make_project):
    _, _, _, result = make_project(
        profile={"experience": "some", "involvement": "investor", "risk_preference": "balanced"}
    )
    assert _rule_ids(result) == ["investor_trustee_fee", "investor_supervisor_fee"]
    r = _resolved(result)
    assert r["staff_count"] == 2
    assert r["trustee_fee_ratio"] == pytest.approx(0.08)
    assert r["supervisor_fee"] == pytest.approx(1500.0)
    assert result["monthly_costs"]["fixed_cash"] == pytest.approx(25270.0)
    assert result["monthly_costs"]["variable_ratio"] == pytest.approx(0.486 + 0.08)
    assert result["monthly_costs"]["contribution_margin_ratio"] == pytest.approx(1 - 0.566)
    wc = next(i for i in result["onetime"]["items"] if i["key"] == "working_capital")
    assert wc["amount"] == pytest.approx(75810.0)
    assert result["onetime"]["total"] == pytest.approx(283410.0)
    assert "investor_agency_risk" in result["summary"]["risk_codes"]
    assert "委托代理风险" in result["persona"]["focus_areas"]
    assert _ev(result, "rate.trustee_fee")["value_num"] == pytest.approx(0.08)
    assert _ev(result, "monthly.supervisor_fee")["value_num"] == pytest.approx(1500.0)


def test_scenario_params_override_persona_rules(make_project):
    _, _, _, result = make_project(
        scenario={
            "params": {
                "working_capital_months": 4,
                "staff_count": 3,
                "trustee_fee_ratio": 0.05,
                "supervisor_fee": 200,
                "monthly_rent": 9000,
            }
        }
    )
    assert _rule_ids(result) == []
    r = _resolved(result)
    assert r["working_capital_months"] == pytest.approx(4.0)
    assert r["staff_count"] == 3
    assert r["trustee_fee_ratio"] == pytest.approx(0.05)
    assert r["supervisor_fee"] == pytest.approx(200.0)
    assert r["monthly_rent"] == pytest.approx(9000.0)
    assert "persona.first_timer.reserve_months" not in result["evidence_map"]
    assert "persona.full_time.staff_reduction" not in result["evidence_map"]
    assert "persona.conservative.threshold" not in result["evidence_map"]
    assert _ev(result, "monthly.rent")["source_type"] == "user"
    assert _ev(result, "budget.reserve_months")["source_type"] == "user"
    assert _ev(result, "monthly.staff_count")["source_type"] == "user"
    # 月固定现金 = 房租 9000 + 物业 750 + 3×5310 + 水电 800 + 营销 3000 + 保险 800 + 督导 200
    assert result["monthly_costs"]["fixed_cash"] == pytest.approx(30480.0)
    assert result["monthly_costs"]["variable_ratio"] == pytest.approx(0.486 + 0.05)
    assert result["inputs"]["overrides"]["staff_count"] == 3


def test_missing_profile_dimensions_default_with_evidence(make_project):
    detail, _, _, result = make_project(
        profile={"experience": None, "involvement": None, "risk_preference": None}
    )
    assert len(result["persona"]["defaults_used"]) == 3
    assert any("经营经验" in d for d in result["persona"]["defaults_used"])
    assert any("在店程度" in d for d in result["persona"]["defaults_used"])
    assert any("风险偏好" in d for d in result["persona"]["defaults_used"])
    assert result["persona"]["labels"]["experience"] == "首次开店（新手）"
    assert result["persona"]["labels"]["involvement"] == "兼职/部分在店"
    assert result["persona"]["labels"]["risk_preference"] == "稳健型"
    for key in ("profile.experience", "profile.involvement", "profile.risk_preference"):
        ev = _ev(result, key)
        assert ev["source_type"] == "assumption"
        assert ev["source_name"] == "persona_rule:default_profile"
        assert ev["confidence"] == pytest.approx(0.6)
        assert ev["is_sample"] is False
    # 默认画像：first_timer(+1) + partial(0) + balanced(0) → 4 个月流动资金；员工 2 人
    assert _resolved(result)["working_capital_months"] == pytest.approx(4.0)
    assert _resolved(result)["staff_count"] == 2
    assert _rule_ids(result) == ["first_timer_reserve"]


def test_focus_areas_deduplicated(make_project):
    _, _, _, result = make_project(
        profile={"experience": "some", "involvement": "partial", "risk_preference": "balanced"}
    )
    focus = result["persona"]["focus_areas"]
    assert len(focus) == len(set(focus))
    assert focus[:3] == ["投入与预算匹配", "回本周期与现金流", "盈亏平衡点"]
