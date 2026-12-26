from __future__ import annotations

import pytest

from restaurant_roi.chat.llm import llm_explain_result, llm_extract_slots, validate_llm_numbers
from restaurant_roi.chat.parser import parse_message
from restaurant_roi.config import Settings

FULL_SENTENCE = (
    "我想在杭州开一家蜜雪冰城奶茶店，商场店，30 平米，预算 25 万，"
    "第一次开店，我自己全职看店，风险保守"
)


def _chat(client, pid, message, scenario_id=None):
    body = {"message": message}
    if scenario_id:
        body["scenario_id"] = scenario_id
    resp = client.post(f"/api/projects/{pid}/chat", json=body)
    assert resp.status_code == 200, f"{message} -> {resp.status_code} {resp.text}"
    return resp.json()


def _versions(client, pid, sid):
    return client.get(f"/api/projects/{pid}/scenarios/{sid}/versions").json()


# ------------------------------------------------------------------ parser / LLM guardrails
def test_rule_parser_extracts_slots_and_intents():
    sites = [
        {"site_id": "HZ-MALL-01", "name": "杭州湖滨商圈·某购物中心（示例点位）", "business_area": "湖滨商圈"},
        {"site_id": "HZ-COMM-01", "name": "杭州拱墅社区商业·某社区底商（示例点位）", "business_area": "拱墅社区商业"},
    ]
    p = parse_message(FULL_SENTENCE + "，重新算一下", sites=sites, has_scenario=False)
    assert p.intent == "provide_info"
    assert p.slots == {
        "budget": 250000.0,
        "area_sqm": 30.0,
        "city": "杭州",
        "store_type": "mall",
        "brand": "蜜雪冰城",
        "category": "tea",
        "experience": "first_timer",
        "involvement": "full_time",
        "risk_preference": "conservative",
    }
    assert p.method == "rule"
    # 句子中未提到「湖滨/拱墅」等商圈关键词 → 不强行抽取点位，由服务层按城市+店型匹配默认点位
    assert "site_id" not in p.slots
    assert parse_message("湖滨那个商场店怎么样", sites=sites).slots.get("site_id") == "HZ-MALL-01"

    p = parse_message("预算改成30万")
    assert p.intent == "provide_info" and p.slots == {"budget": 300000.0}
    p = parse_message("预算加5万")
    assert p.adds == {"budget": 50000.0} and "budget" not in p.slots and p.intent == "provide_info"
    p = parse_message("面积改成40平")
    assert p.slots == {"area_sqm": 40.0}
    p = parse_message("房租改成1.2万")
    assert p.params_patch == {"monthly_rent": 12000.0}
    p = parse_message("房租 1.2 万，重新算一下")
    assert p.params_patch == {"monthly_rent": 12000.0} and p.intent == "provide_info"
    p = parse_message("客单价改成20")
    assert p.params_patch == {"avg_ticket": 20.0}
    p = parse_message("流动资金留4个月")
    assert p.params_patch == {"working_capital_months": 4}
    p = parse_message("招3个员工")
    assert p.params_patch == {"staff_count": 3}
    p = parse_message("换成社区店")
    assert p.slots == {"store_type": "community"}
    p = parse_message("换一个点位")
    assert p.site_hint == "next" and p.intent == "provide_info"

    assert (parse_message("确认应用").intent, parse_message("确认应用").confirm_target) == ("confirm", "apply")
    assert parse_message("确认回退").confirm_target == "rollback"
    assert parse_message("确认导出").confirm_target == "export"
    assert parse_message("确认").confirm_target == "any"
    assert parse_message("取消").intent == "cancel"
    assert parse_message("算了").intent == "cancel"
    rb = parse_message("回退到v2")
    assert rb.intent == "rollback" and rb.requested_version == 2
    assert parse_message("回退到上一版").requested_version is None
    assert parse_message("对比一下两个方案").intent == "compare"
    assert parse_message("导出报告").intent == "export"
    assert parse_message("生成报告").intent == "report"
    assert parse_message("有哪些候选点位？").intent == "list_sites"
    assert parse_message("怎么用").intent == "help"
    assert parse_message("你好").intent == "help"
    assert parse_message("为什么回本这么短").intent == "explain"
    assert parse_message("重新算一下", has_scenario=True).intent == "recalculate"
    assert parse_message("再算一个社区店方案，30平米，预算30万").intent == "new_scenario"
    assert parse_message("今天天气不错").intent == "clarify"


def test_llm_stays_disabled_and_number_guard():
    disabled = Settings(llm_enabled=False)
    assert llm_extract_slots("预算30万，商场店30平", disabled) is None
    assert llm_explain_result({"summary": {}}, disabled) is None
    no_key = Settings(llm_enabled=True, llm_api_key=None)
    assert llm_extract_slots("预算30万", no_key) is None
    assert validate_llm_numbers("一次性总投入约 29.99 万元，回本约 6.0 个月。", {"29.99", "6.0"}) is True
    assert validate_llm_numbers("一次性总投入约 29.99 万元", {"29.9900"}) is False
    assert validate_llm_numbers("投入 999 元", {"29.99"}) is False
    assert validate_llm_numbers("没有任何数字", {"29.99"}) is True


# ------------------------------------------------------------------ full conversational flow
def test_chat_full_flow_with_confirmations_and_rollback(client):
    created = client.post("/api/projects", json={"name": "对话测试", "profile": {}}).json()
    pid = created["id"]
    assert created["scenarios"] == [] and created["messages"] == []

    # 1) 自然语言一次性收集信息 → v1 草稿（预算 25 万 → 缺口 49,900）
    j1 = _chat(client, pid, FULL_SENTENCE)
    assert j1["intent"] == "provide_info" and j1["method"] == "rule"
    assert j1["needs_confirmation"] is False and j1["pending_action"] is None
    assert j1["missing_slots"] == []
    sid = j1["scenario_id"]
    assert sid and j1["version"]["version_no"] == 1 and j1["version"]["status"] == "draft"
    s1 = j1["result"]["summary"]
    assert s1["total_initial"] == pytest.approx(299900.0)
    assert s1["budget"] == pytest.approx(250000.0)
    assert s1["budget_gap"] == pytest.approx(49900.0)
    assert j1["result"]["meta"]["version_status"] == "draft"
    assert j1["result"]["meta"]["is_sample"] is True
    assert j1["result"]["meta"]["data_label"] == "示例/模拟数据"
    for token in ("已生成草稿版本 v1", "一次性总投入", "299,900", "预算缺口 49,900", "示例/模拟数据", "不构成投资建议"):
        assert token in j1["reply"], token
    ex = j1["extracted"]
    assert ex["slots"]["budget"] == pytest.approx(250000.0)
    assert ex["slots"]["experience"] == "first_timer"
    assert ex["slots"]["involvement"] == "full_time"
    assert ex["slots"]["risk_preference"] == "conservative"
    assert "matched" in ex
    project = client.get(f"/api/projects/{pid}").json()
    assert project["profile"]["city"] == "杭州"
    assert project["profile"]["risk_preference"] == "conservative"
    assert project["profile"]["budget"] == pytest.approx(250000.0)
    assert project["scenarios"][0]["site_id"] == "HZ-MALL-01"
    assert project["scenarios"][0]["category"] == "tea"
    assert project["scenarios"][0]["store_type"] == "mall"

    # 2) 修改预算 → v2 草稿，缺口消失
    j2 = _chat(client, pid, "预算改成30万", sid)
    assert j2["version"]["version_no"] == 2 and j2["version"]["status"] == "draft"
    assert j2["result"]["summary"]["budget_gap"] == pytest.approx(0.0)
    assert j2["result"]["summary"]["total_initial"] == pytest.approx(299900.0)
    assert j2["result"]["summary"]["budget_remaining"] == pytest.approx(100.0)

    # 3) 覆盖房租并重算 → v3 草稿；房租证据来源变为 user
    j3 = _chat(client, pid, "房租改成1.2万，重新算一下", sid)
    assert j3["intent"] == "provide_info"
    assert j3["version"]["version_no"] == 3 and j3["version"]["status"] == "draft"
    r3 = j3["result"]
    assert r3["inputs"]["resolved"]["monthly_rent"] == pytest.approx(12000.0)
    assert r3["summary"]["total_initial"] == pytest.approx(329300.0)
    assert r3["summary"]["budget_gap"] == pytest.approx(29300.0)
    assert r3["monthly_costs"]["fixed_cash"] == pytest.approx(22660.0)
    rent_ev = r3["evidence_index"][r3["evidence_map"]["monthly.rent"]]
    assert rent_ev["source_type"] == "user" and rent_ev["value_num"] == pytest.approx(12000.0)
    assert "329,300" in j3["reply"]

    # 4) 参数未变的重算：复用 v3，不新增版本
    j4 = _chat(client, pid, "重新算一下", sid)
    assert j4["intent"] == "recalculate"
    assert j4["version"]["version_no"] == 3 and j4["version"]["id"] == j3["version"]["id"]
    assert "复用当前版本" in j4["reply"]
    assert [(v["version_no"], v["status"]) for v in _versions(client, pid, sid)] == [
        (3, "draft"), (2, "draft"), (1, "draft"),
    ]
    assert client.get(f"/api/projects/{pid}").json()["scenarios"][0]["applied_version"] is None

    # 5) 应用方案 → 需要确认；草稿状态不变
    j5 = _chat(client, pid, "应用方案", sid)
    assert j5["intent"] == "apply" and j5["needs_confirmation"] is True
    assert j5["pending_action"]["action"] == "apply_version"
    assert j5["pending_action"]["version_no"] == 3
    assert "需要你确认" in j5["reply"] and "确认应用" in j5["reply"]
    assert _versions(client, pid, sid)[0]["status"] == "draft"

    # 6) 确认指令与待确认动作不匹配 → 不执行、pending 保留
    j6 = _chat(client, pid, "确认导出", sid)
    assert j6["intent"] == "confirm"
    assert j6["pending_action"]["action"] == "apply_version"
    assert "当前待确认的操作是" in j6["reply"]
    assert _versions(client, pid, sid)[0]["status"] == "draft"

    # 7) 确认应用 → v3 生效
    j7 = _chat(client, pid, "确认应用", sid)
    assert j7["intent"] == "confirm" and j7["needs_confirmation"] is False
    assert j7["pending_action"] is None
    assert j7["version"]["version_no"] == 3 and j7["version"]["status"] == "applied"
    assert "已应用方案" in j7["reply"] and "329,300" in j7["reply"]
    proj = client.get(f"/api/projects/{pid}").json()
    assert proj["pending_action"] is None
    assert proj["scenarios"][0]["applied_version"]["version_no"] == 3

    # 8) 回退 → 需要确认；取消后不做任何更改
    j8 = _chat(client, pid, "回退到上一版", sid)
    assert j8["intent"] == "rollback" and j8["needs_confirmation"] is True
    assert j8["pending_action"]["action"] == "rollback"
    assert j8["pending_action"]["target_version_no"] == 2
    assert "确认回退" in j8["reply"]
    j9 = _chat(client, pid, "取消", sid)
    assert j9["intent"] == "cancel" and j9["pending_action"] is None
    assert "已取消待确认操作" in j9["reply"]
    assert _versions(client, pid, sid)[0]["status"] == "applied"

    # 9) 再次回退并确认 → 基于 v2 生成新的已应用版本 v4
    j10 = _chat(client, pid, "回退到上一版", sid)
    assert j10["pending_action"]["target_version_no"] == 2
    j11 = _chat(client, pid, "确认回退", sid)
    assert j11["intent"] == "confirm" and j11["pending_action"] is None
    v4 = j11["version"]
    assert v4["version_no"] == 4 and v4["status"] == "applied" and v4["parent_version_no"] == 2
    assert j11["result"]["summary"]["total_initial"] == pytest.approx(299900.0)
    assert j11["result"]["summary"]["payback_months"] == pytest.approx(
        j2["result"]["summary"]["payback_months"]
    )
    assert "已回退到 v2" in j11["reply"] and "v4" in j11["reply"]
    assert [(v["version_no"], v["status"]) for v in _versions(client, pid, sid)] == [
        (4, "applied"), (3, "superseded"), (2, "draft"), (1, "draft"),
    ]

    # 10) 在同一项目里再算一个社区店方案 → 新方案 v1 草稿
    j12 = _chat(client, pid, "再算一个社区店方案，30平米，预算30万", sid)
    assert j12["intent"] == "new_scenario"
    sid2 = j12["scenario_id"]
    assert sid2 and sid2 != sid
    assert j12["version"]["version_no"] == 1 and j12["version"]["status"] == "draft"
    s12 = j12["result"]["summary"]
    assert j12["result"]["inputs"]["store_type"] == "community"
    assert j12["result"]["inputs"]["site_id"] == "HZ-COMM-01"
    assert s12["total_initial"] == pytest.approx(232600.0)
    assert s12["budget_gap"] == pytest.approx(0.0)
    assert "已新建方案" in j12["reply"] and "社区店" in j12["reply"]
    proj = client.get(f"/api/projects/{pid}").json()
    assert len(proj["scenarios"]) == 2
    # 商场店方案不受影响
    assert proj["scenarios"][0]["site_id"] == "HZ-MALL-01"
    assert proj["scenarios"][0]["applied_version"]["version_no"] == 4

    # 11) 多方案对比
    j13 = _chat(client, pid, "对比一下两个方案", sid2)
    assert j13["intent"] == "compare"
    for token in ("多方案对比", "对比洞察", "商场店", "社区店", "299,900", "232,600", "不构成投资建议"):
        assert token in j13["reply"], token

    # 12) 草稿版本生成报告：允许预览，但禁止导出
    j14 = _chat(client, pid, "生成报告", sid2)
    assert j14["intent"] == "report"
    rep = j14["report"]
    assert rep["version_status"] == "draft"
    assert rep["consistency"]["passed"] is True
    assert rep["exported"] is False
    assert "报告预览已生成" in j14["reply"] and "✅ 通过" in j14["reply"] and "草稿" in j14["reply"]
    j15 = _chat(client, pid, "导出报告", sid2)
    assert j15["intent"] == "export" and j15["needs_confirmation"] is False
    assert j15["pending_action"] is None
    assert "还是草稿" in j15["reply"]

    # 13) 应用社区店方案（两步确认）→ 生成并确认导出报告
    j16 = _chat(client, pid, "应用方案", sid2)
    assert j16["needs_confirmation"] is True and j16["pending_action"]["action"] == "apply_version"
    j17 = _chat(client, pid, "确认应用", sid2)
    assert j17["version"]["status"] == "applied" and j17["pending_action"] is None
    assert "232,600" in j17["reply"]

    j18 = _chat(client, pid, "生成报告", sid2)
    assert j18["report"]["version_status"] == "applied"
    assert "已应用" in j18["reply"] and "草稿" not in j18["reply"].split("\n")[0]
    assert j18["report"]["content_md"] != rep["content_md"]
    assert "草稿版本" not in j18["report"]["content_md"]

    j19 = _chat(client, pid, "导出报告", sid2)
    assert j19["intent"] == "export" and j19["needs_confirmation"] is True
    assert j19["pending_action"]["action"] == "export_report"
    assert j19["pending_action"]["version_no"] == 1
    assert client.get(f"/api/projects/{pid}").json()["scenarios"][1]["applied_version"]["version_no"] == 1
    # 确认前没有导出记录
    assert (
        client.get(f"/api/projects/{pid}/scenarios/{sid2}/report").json()["exported"] is False
    )

    j20 = _chat(client, pid, "确认导出", sid2)
    assert j20["intent"] == "confirm" and j20["pending_action"] is None
    exp = j20["report"]
    assert exp["exported"] is True and exp["exported_at"] is not None
    assert exp["version_status"] == "applied"
    assert exp["consistency"]["passed"] is True
    assert "报告已导出" in j20["reply"] and "通过" in j20["reply"]
    assert client.get(f"/api/projects/{pid}").json()["pending_action"] is None
    stored = client.get(f"/api/projects/{pid}/scenarios/{sid2}/report").json()
    assert stored["exported"] is True and stored["id"] == exp["id"]
    assert stored["exported_at"] == exp["exported_at"]
    assert stored["consistency"]["passed"] is True

    # 14) 对话留痕与审计日志
    final = client.get(f"/api/projects/{pid}").json()
    assert len(final["messages"]) == 40
    assert [m["role"] for m in final["messages"]] == ["user", "assistant"] * 20
    assert final["messages"][0]["content"] == FULL_SENTENCE
    assistant_meta = final["messages"][1]["meta"]
    assert assistant_meta["intent"] == "provide_info"
    assert assistant_meta["method"] == "rule"
    assert assistant_meta["version_no"] == 1
    assert assistant_meta["extracted"]["slots"]["budget"] == pytest.approx(250000.0)
    assert final["messages"][-1]["meta"]["needs_confirmation"] is False
    audits = client.get(f"/api/projects/{pid}/audit", params={"limit": 400}).json()
    actions = [a["action"] for a in audits]
    for expected in (
        "create_project", "create_scenario", "update_profile", "update_scenario",
        "calculate", "apply_version", "rollback", "cancel_pending",
        "preview_report", "export_report", "chat_turn",
    ):
        assert expected in actions, expected
    assert actions.count("chat_turn") == 20
    confirm_apply = [a for a in audits if a["action"] == "apply_version"]
    assert {a["detail"]["version_no"] for a in confirm_apply} == {3, 1}
    rb = next(a for a in audits if a["action"] == "rollback")
    assert rb["detail"]["target_version_no"] == 2 and rb["detail"]["new_version_no"] == 4
    exp_audit = next(a for a in audits if a["action"] == "export_report")
    assert exp_audit["detail"]["version_no"] == 1
    assert exp_audit["detail"]["consistency_passed"] is True


# ------------------------------------------------------------------ missing info / unsupported / misc intents
def test_chat_missing_info_and_unsupported_city_recovery(client):
    pid = client.post("/api/projects", json={"name": "信息收集", "profile": {}}).json()["id"]
    j = _chat(client, pid, "我想开店")
    assert j["intent"] == "clarify"
    assert j["missing_slots"] == ["city", "category", "store_type", "area_sqm", "budget"]
    assert "我还没拿到足够的开店信息" in j["reply"]
    assert j["scenario_id"] is None and j["version"] is None
    assert client.get(f"/api/projects/{pid}").json()["scenarios"] == []

    # 只给了一部分信息：已记录城市/品类/店型/面积，仅追问缺失的预算
    partial = _chat(client, pid, "我想在杭州开一家奶茶店，商场店，30平")
    assert partial["intent"] == "provide_info"
    assert partial["missing_slots"] == ["budget"]
    assert "还需要以下信息" in partial["reply"]
    assert "总预算" in partial["reply"] and "已记录" in partial["reply"]
    assert partial["version"] is None and partial["scenario_id"] is None
    assert client.get(f"/api/projects/{pid}").json()["scenarios"] == []

    # 示例数据不支持上海：优雅提示而不是 500，也不产生方案
    j = _chat(client, pid, "我想在上海开一家奶茶店，商场店，30平，预算30万")
    assert "暂时无法完成这次调整" in j["reply"]
    assert "没有「上海 / 商场店」的候选点位" in j["reply"]
    assert j["result"] is None and j["version"] is None
    assert client.get(f"/api/projects/{pid}").json()["scenarios"] == []

    # 换成受支持的城市后可以继续
    j = _chat(client, pid, "我想在成都开一家奶茶店，商场店，30平，预算30万")
    assert j["intent"] == "provide_info"
    sid = j["scenario_id"]
    assert j["version"]["version_no"] == 1
    assert j["result"]["inputs"]["city"] == "成都"
    assert j["result"]["inputs"]["site_id"] == "CD-MALL-01"
    # 未填写经验/在店/风险 → 默认画像（首次开店+兼职+稳健）：员工 2 人、流动资金 4 个月
    # 成都春熙路示例点位：房租 240×30=7200 → 月固定现金 23080 → 流动资金 92320 + 房租押金 14400 + 其他一次性 192000
    assert j["result"]["inputs"]["resolved"]["monthly_rent"] == pytest.approx(7200.0)
    assert j["result"]["inputs"]["resolved"]["staff_count"] == 2
    assert j["result"]["inputs"]["resolved"]["working_capital_months"] == pytest.approx(4.0)
    assert j["result"]["summary"]["total_initial"] == pytest.approx(298720.0)

    # 已有方案后给出不支持的城市：patch 失败被捕获，不新增版本
    j = _chat(client, pid, "换成北京", sid)
    assert "暂时无法完成这次调整" in j["reply"]
    assert "北京" in j["reply"]
    assert [v["version_no"] for v in _versions(client, pid, sid)] == [1]

    # 不存在的项目 → 404
    resp = client.post("/api/projects/nope/chat", json={"message": "你好"})
    assert resp.status_code == 404


def test_chat_misc_intents_without_scenario_and_with_scenario(client):
    pid = client.post("/api/projects", json={"name": "杂项", "profile": {}}).json()["id"]
    help_reply = _chat(client, pid, "你好")
    assert help_reply["intent"] == "help"
    assert "餐饮加盟选址与投资测算助手" in help_reply["reply"]
    assert "示例/模拟数据" in help_reply["reply"]

    sites = _chat(client, pid, "有哪些候选点位？")
    assert sites["intent"] == "list_sites"
    for token in ("HZ-MALL-01", "HZ-COMM-01", "CD-MALL-01", "示例/模拟数据"):
        assert token in sites["reply"], token

    assert "当前没有待确认操作" in _chat(client, pid, "取消")["reply"]
    assert "当前没有待确认的操作" in _chat(client, pid, "确认应用")["reply"]
    assert "还没有可应用的方案" in _chat(client, pid, "应用方案")["reply"]
    assert "还没有可回退的方案" in _chat(client, pid, "回退到上一版")["reply"]
    assert "当前还没有测算结果" in _chat(client, pid, "为什么回本这么短")["reply"]
    clarify = _chat(client, pid, "今天天气不错")
    assert clarify["intent"] == "clarify" and "我还没拿到足够的开店信息" in clarify["reply"]

    # 建一个方案后再问口径 / 回退边界
    j = _chat(client, pid, "我想在杭州开一家奶茶店，商场店，30平，预算30万")
    sid = j["scenario_id"]
    why = _chat(client, pid, "为什么回本这么短", sid)
    assert why["intent"] == "explain"
    assert "测算口径与逻辑" in why["reply"]
    assert "不是精确人数" in why["reply"] and "不是百分比" in why["reply"]
    assert "LLM 不参与计算" in why["reply"]
    no_rb = _chat(client, pid, "回退到上一版", sid)
    assert no_rb["intent"] == "rollback" and no_rb["needs_confirmation"] is False
    assert "没有可回退的历史版本" in no_rb["reply"]
    bad_v = _chat(client, pid, "回退到v9", sid)
    assert "没有 v9 版本" in bad_v["reply"] and bad_v["needs_confirmation"] is False
    # 单方案对比 → 友好提示
    one = _chat(client, pid, "对比一下", sid)
    assert one["intent"] == "compare"
    assert "暂时无法对比" in one["reply"] and "至少需要两个方案" in one["reply"]
