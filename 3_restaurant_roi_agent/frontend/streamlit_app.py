"""餐饮加盟选址与投资测算 Agent — Streamlit 前端（通过 FastAPI 后端交互）。"""

from __future__ import annotations

import os
from typing import Any

import altair as alt
import httpx
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="餐饮加盟选址与投资测算 Agent",
    page_icon="🍜",
    layout="wide",
    initial_sidebar_state="expanded",
)

DEFAULT_API = os.getenv("RESTAURANT_API_URL", "http://127.0.0.1:8080")
EXPERIENCE_OPTIONS = ["first_timer", "some", "experienced"]
INVOLVEMENT_OPTIONS = ["full_time", "partial", "investor"]
RISK_OPTIONS = ["conservative", "balanced", "aggressive"]
STORE_OPTIONS = ["mall", "community", "street"]
CATEGORY_OPTIONS = ["tea", "coffee", "fastfood", "bakery", "hotpot", "snack"]
EXPERIENCE_LABELS = {"first_timer": "首次开店（新手）", "some": "有一定经验", "experienced": "资深经营者"}
INVOLVEMENT_LABELS = {"full_time": "全职在店", "partial": "兼职/部分在店", "investor": "纯投资（托管）"}
RISK_LABELS = {"conservative": "保守型", "balanced": "稳健型", "aggressive": "进取型"}
STORE_LABELS = {"mall": "商场店", "community": "社区店", "street": "街边店"}
CATEGORY_LABELS = {"tea": "茶饮", "coffee": "咖啡", "fastfood": "快餐", "bakery": "烘焙", "hotpot": "火锅", "snack": "小吃"}
SAMPLE_PROMPT = (
    "我想在杭州开一家蜜雪冰城奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守"
)

if "api_base" not in st.session_state:
    st.session_state.api_base = DEFAULT_API
if "flash" not in st.session_state:
    st.session_state.flash = None
if "flash_error" not in st.session_state:
    st.session_state.flash_error = None
if "last_chat" not in st.session_state:
    st.session_state.last_chat = None


def api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> tuple[bool, Any, str | None]:
    url = f"{st.session_state.api_base.rstrip('/')}{path}"
    clean_params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.request(method, url, json=payload, params=clean_params)
    except httpx.HTTPError as exc:
        return False, None, f"无法连接后端 {st.session_state.api_base}：{exc}"
    if resp.status_code >= 400:
        message = resp.text[:300]
        body: Any = None
        try:
            body = resp.json()
            detail = body.get("detail")
            if isinstance(detail, dict):
                message = detail.get("message") or str(detail)
            elif detail is not None:
                message = str(detail)
        except Exception:  # noqa: BLE001
            pass
        return False, body, f"HTTP {resp.status_code}：{message}"
    try:
        return True, resp.json() if resp.content else None, None
    except Exception:  # noqa: BLE001
        return True, resp.text, None


def set_flash(message: str, error: bool = False) -> None:
    if error:
        st.session_state.flash_error = message
    else:
        st.session_state.flash = message


def show_flash() -> None:
    if st.session_state.flash:
        st.success(st.session_state.flash)
        st.session_state.flash = None
    if st.session_state.flash_error:
        st.error(st.session_state.flash_error)
        st.session_state.flash_error = None


def fmt_money(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.0f} 元"
    except Exception:  # noqa: BLE001
        return str(value)


def fmt_months(value: Any) -> str:
    if value is None:
        return "无法回本"
    try:
        return f"{float(value):.1f} 个月"
    except Exception:  # noqa: BLE001
        return str(value)


def fmt_wan(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value) / 10000:,.2f} 万元"


def money_wan_input(label: str, value_yuan: float | None, key: str) -> float:
    default_wan = round((value_yuan or 0) / 10000, 2)
    return st.number_input(label, min_value=0.1, max_value=10000.0, value=float(default_wan), step=0.5, key=key) * 10000


def send_chat(pid: str, message: str, scenario_id: str | None) -> None:
    ok, data, err = api_request(
        "POST",
        f"/api/projects/{pid}/chat",
        {"message": message, "scenario_id": scenario_id},
    )
    if ok:
        st.session_state.last_chat = data
        if data.get("scenario_id"):
            st.session_state.pending_scenario_select = data["scenario_id"]
    else:
        set_flash(err or "对话请求失败", error=True)
    st.rerun()


def run_pending(pid: str, confirm: bool) -> None:
    if confirm:
        ok, data, err = api_request(
            "POST", f"/api/projects/{pid}/pending/confirm", {"confirmed": True, "reason": "UI 用户确认"}
        )
        if ok:
            set_flash(f"已执行：{data.get('reply', '操作完成')}")
        else:
            set_flash(err or "确认失败", error=True)
    else:
        ok, _, err = api_request("POST", f"/api/projects/{pid}/pending/cancel")
        set_flash("已取消待确认操作。" if ok else (err or "取消失败"), error=not ok)
    st.rerun()


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🍜 餐饮加盟投资测算")
st.sidebar.caption("对话式 · 可审计 · 可解释 · 不构成投资建议")

with st.sidebar.expander("后端连接设置", expanded=False):
    new_base = st.text_input("FastAPI 地址", value=st.session_state.api_base, key="api_base_input")
    if st.button("应用地址", key="apply_api_base"):
        st.session_state.api_base = new_base.strip() or DEFAULT_API
        st.session_state.pop("project_id", None)
        st.rerun()
    st.caption("启动后端：`python scripts/run_api.py`（默认 8080 端口）")

ok_health, health, err_health = api_request("GET", "/health", timeout=8)
if not ok_health:
    st.sidebar.error("后端未连接")
    st.error(f"无法连接后端：{err_health}\n\n请先在 `3_restaurant_roi_agent` 目录启动：`PYTHONPATH=src python scripts/run_api.py`")
    st.stop()

loc_info = health.get("location", {})
st.sidebar.success(f"后端在线 · v{health.get('version')}")
if loc_info.get("is_sample"):
    st.sidebar.warning(f"数据模式：{loc_info.get('data_label', '示例/模拟数据')}\n\n示例数据不代表真实查询结果或品牌报价。")
else:
    st.sidebar.info(f"数据模式：{loc_info.get('data_label')}；成本模板仍为示例参考。")
if loc_info.get("fallback_reason"):
    st.sidebar.caption(f"Provider 降级说明：{loc_info['fallback_reason']}")

ok_projects, projects, err_projects = api_request("GET", "/api/projects")
projects = projects if ok_projects and isinstance(projects, list) else []
project_map = {p["id"]: p["name"] for p in projects}

if st.session_state.get("pending_project_select"):
    st.session_state.project_id = st.session_state.pop("pending_project_select")

if projects:
    if st.session_state.get("project_id") not in project_map:
        st.session_state.project_id = projects[0]["id"]
    st.sidebar.selectbox(
        "当前项目",
        options=list(project_map.keys()),
        format_func=lambda pid: project_map.get(pid, pid),
        key="project_id",
    )
else:
    st.sidebar.info("还没有项目。可一键加载演示项目，或在下方新建。")
    st.session_state.pop("project_id", None)

with st.sidebar.expander("➕ 新建项目", expanded=not projects):
    with st.form("create_project_form"):
        p_name = st.text_input("项目名称", value="我的开店方案")
        col_a, col_b = st.columns(2)
        with col_a:
            p_city = st.selectbox("城市", ["杭州", "成都"])
            p_category = st.selectbox("品类", CATEGORY_OPTIONS, format_func=lambda k: CATEGORY_LABELS[k])
            p_experience = st.selectbox("经营经验", EXPERIENCE_OPTIONS, format_func=lambda k: EXPERIENCE_LABELS[k], index=0)
        with col_b:
            p_store = st.selectbox("店型", STORE_OPTIONS, format_func=lambda k: STORE_LABELS[k])
            p_area = st.number_input("面积（㎡）", min_value=5.0, max_value=5000.0, value=30.0, step=5.0)
            p_risk = st.selectbox("风险偏好", RISK_OPTIONS, format_func=lambda k: RISK_LABELS[k], index=0)
        p_budget_wan = st.number_input("总预算（万元）", min_value=1.0, max_value=5000.0, value=30.0, step=1.0)
        p_involvement = st.selectbox("在店程度", INVOLVEMENT_OPTIONS, format_func=lambda k: INVOLVEMENT_LABELS[k], index=0)
        submitted = st.form_submit_button("创建项目")
        if submitted:
            ok, data, err = api_request(
                "POST",
                "/api/projects",
                {
                    "name": p_name.strip() or "我的开店方案",
                    "profile": {
                        "budget": p_budget_wan * 10000,
                        "experience": p_experience,
                        "involvement": p_involvement,
                        "risk_preference": p_risk,
                        "city": p_city,
                        "category": p_category,
                        "store_type": p_store,
                        "area_sqm": p_area,
                    },
                },
            )
            if ok:
                set_flash("项目已创建。请在「对话测算」里描述你的开店计划。")
                st.session_state.pending_project_select = data["id"]
            else:
                set_flash(err or "创建失败", error=True)
            st.rerun()

if st.sidebar.button("⚡ 一键加载演示项目（商场店 vs 社区店）", key="demo_bootstrap", use_container_width=True):
    ok, data, err = api_request("POST", "/api/demo/bootstrap")
    if ok:
        set_flash(data.get("message", "演示项目已创建"))
        st.session_state.pending_project_select = data["project_id"]
    else:
        set_flash(err or "演示项目创建失败", error=True)
    st.rerun()

project_id = st.session_state.get("project_id")
detail: dict[str, Any] = {}
scenarios: list[dict[str, Any]] = []
if project_id:
    ok_detail, detail_data, err_detail = api_request("GET", f"/api/projects/{project_id}")
    if ok_detail and isinstance(detail_data, dict):
        detail = detail_data
        scenarios = detail.get("scenarios", [])
    else:
        st.sidebar.error(err_detail or "项目加载失败")

scenario_map = {s["id"]: s["name"] for s in scenarios}
if st.session_state.get("pending_scenario_select"):
    pending_sid = st.session_state.pop("pending_scenario_select")
    if pending_sid in scenario_map:
        st.session_state.scenario_id = pending_sid
if scenarios:
    if st.session_state.get("scenario_id") not in scenario_map:
        st.session_state.scenario_id = scenarios[-1]["id"]
    st.sidebar.selectbox(
        "当前方案",
        options=list(scenario_map.keys()),
        format_func=lambda sid: scenario_map.get(sid, sid),
        key="scenario_id",
    )
    selected_scenario = next((s for s in scenarios if s["id"] == st.session_state.scenario_id), scenarios[-1])
else:
    st.session_state.pop("scenario_id", None)
    selected_scenario = None

if detail:
    prof = detail.get("profile", {})
    st.sidebar.markdown("**当前画像**")
    st.sidebar.caption(
        f"预算：{fmt_wan(prof.get('budget'))} ｜ 城市：{prof.get('city', '未填写')}\n\n"
        f"品类：{CATEGORY_LABELS.get(prof.get('category'), prof.get('category', '未填写'))} ｜ 品牌：{prof.get('brand') or '未指定'}\n\n"
        f"经验：{EXPERIENCE_LABELS.get(prof.get('experience'), '未填写')}\n\n"
        f"在店：{INVOLVEMENT_LABELS.get(prof.get('involvement'), '未填写')} ｜ 风险：{RISK_LABELS.get(prof.get('risk_preference'), '未填写')}"
    )
st.sidebar.divider()
st.sidebar.caption("位置指数不是精确人数；TGI 不是百分比；POI 数量可能包含商场分区；可达圈不按月统计。")

# ---------------------------------------------------------------- main
st.title("餐饮加盟选址与投资回报测算 Agent")
st.caption("基于位置侧数据 + 公开/输入成本数据，生成可审计的一次性投入、月度成本、营收区间、盈亏平衡、回本周期与敏感性分析。")

if not project_id:
    st.info("请在左侧「一键加载演示项目」或「新建项目」开始。演示项目会同时生成杭州茶饮商场店与社区店两个方案。")
    st.stop()

show_flash()

pending = detail.get("pending_action")
if pending:
    st.warning(f"⏳ 待确认操作：{pending.get('prompt', '')}")
    col_c1, col_c2, col_c3 = st.columns([1, 1, 5])
    if col_c1.button("✅ 确认执行", key="top_confirm", type="primary"):
        run_pending(project_id, True)
    if col_c2.button("取消", key="top_cancel"):
        run_pending(project_id, False)

tab_chat, tab_params, tab_compare, tab_report, tab_evidence = st.tabs(
    ["💬 对话测算", "📊 参数与版本", "⚖️ 方案对比", "📄 报告与导出", "🔍 证据与口径"]
)

# ================================================================ TAB 1 对话
with tab_chat:
    messages = detail.get("messages", [])
    if not messages:
        st.info(
            "直接用自然语言告诉我：城市、品类品牌、店型面积、预算、经营经验、在店程度、风险偏好。\n\n"
            f"例如：`{SAMPLE_PROMPT}`"
        )
    chat_box = st.container(height=360, border=True)
    with chat_box:
        for m in messages[-30:]:
            role = "user" if m.get("role") == "user" else "assistant"
            with st.chat_message(role):
                st.markdown(m.get("content", ""))

    if selected_scenario:
        summary = {}
        latest = selected_scenario.get("latest_version")
        if latest:
            summary = latest.get("summary") or {}
        if summary:
            st.markdown("**当前方案关键指标（最新版本）**")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("一次性总投入", fmt_wan(summary.get("total_initial")), delta=f"预算缺口 {fmt_money(summary.get('budget_gap'))}", delta_color="off")
            k2.metric("中性月经营净现金流", fmt_money(summary.get("monthly_cashflow")))
            k3.metric("中性回本周期", fmt_months(summary.get("payback_months")), delta=f"悲观 {fmt_months(summary.get('pessimistic_payback'))}", delta_color="off")
            k4.metric("综合评分", f"{summary.get('score_total', 0):.1f} 分", delta=summary.get("recommendation_label", ""), delta_color="off")
            status_label = {"draft": "草稿（未应用）", "applied": "已应用", "superseded": "历史版本"}.get(latest.get("status"), latest.get("status"))
            st.caption(
                f"版本 v{latest.get('version_no')} · {status_label} · 位置数据：{summary.get('location_label', '示例/模拟数据')} · 成本模板：示例/模拟数据"
            )

    st.markdown("**快捷指令**")
    q1, q2, q3, q4 = st.columns(4)
    if q1.button("对比方案", key="quick_compare", use_container_width=True):
        send_chat(project_id, "对比方案", st.session_state.get("scenario_id"))
    if q2.button("生成报告", key="quick_report", use_container_width=True):
        send_chat(project_id, "生成报告", st.session_state.get("scenario_id"))
    if q3.button("应用方案", key="quick_apply", use_container_width=True):
        send_chat(project_id, "应用方案", st.session_state.get("scenario_id"))
    if q4.button("再算一个社区店", key="quick_new", use_container_width=True):
        send_chat(project_id, "再算一个社区店方案，30平米，预算30万", st.session_state.get("scenario_id"))

    last_chat = st.session_state.get("last_chat")
    if last_chat and last_chat.get("project_id") == project_id:
        with st.expander("本次对话解析结果（可审计的槽位抽取）", expanded=False):
            st.json(
                {
                    "intent": last_chat.get("intent"),
                    "method": last_chat.get("method"),
                    "extracted": last_chat.get("extracted"),
                    "needs_confirmation": last_chat.get("needs_confirmation"),
                    "missing_slots": last_chat.get("missing_slots"),
                }
            )
        if last_chat.get("suggestions"):
            st.caption("建议回复：" + " ｜ ".join(last_chat["suggestions"]))

    prompt = st.chat_input("描述你的开店计划，例如：我想在杭州开一家奶茶店，商场店，30平，预算30万，新手，自己看店，保守")
    if prompt:
        send_chat(project_id, prompt, st.session_state.get("scenario_id"))

# ================================================================ TAB 2 参数与版本
with tab_params:
    if not selected_scenario:
        st.info("还没有方案。请在「对话测算」中描述开店计划，或点击左侧「一键加载演示项目」。")
    else:
        sid = selected_scenario["id"]
        ok_v, versions, err_v = api_request("GET", f"/api/projects/{project_id}/scenarios/{sid}/versions")
        versions = versions if ok_v and isinstance(versions, list) else []
        current_version = versions[0] if versions else None
        current_result = None
        if current_version:
            ok_vd, vd, err_vd = api_request("GET", f"/api/versions/{current_version['id']}")
            if ok_vd:
                current_result = vd.get("result")
        if err_v:
            st.error(err_v)

        st.subheader(f"方案：{selected_scenario['name']}")
        st.caption(
            f"点位 `{selected_scenario['site_id']}` {selected_scenario.get('site_name', '')} ｜ "
            f"{selected_scenario['city']} · {STORE_LABELS.get(selected_scenario['store_type'], selected_scenario['store_type'])} · "
            f"{CATEGORY_LABELS.get(selected_scenario['category'], selected_scenario['category'])} ｜ "
            f"面积 {selected_scenario['area_sqm']:.0f} ㎡ ｜ 预算 {fmt_wan(selected_scenario['budget'])}"
        )

        resolved = (current_result or {}).get("inputs", {}).get("resolved", {})
        ok_sites, sites_data, _ = api_request("GET", "/api/meta/sites")
        all_sites = sites_data.get("sites", []) if ok_sites and isinstance(sites_data, dict) else []
        site_options = [s["site_id"] for s in all_sites]
        site_labels = {s["site_id"]: f"{s['site_id']} · {s['name']}（{STORE_LABELS.get(s['store_type'], s['store_type'])}）" for s in all_sites}
        if selected_scenario["site_id"] not in site_options:
            site_options.insert(0, selected_scenario["site_id"])
            site_labels[selected_scenario["site_id"]] = selected_scenario["site_id"]

        with st.form("scenario_params_form"):
            st.markdown("**基础信息与点位**")
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                f_site = st.selectbox("候选点位", site_options, index=site_options.index(selected_scenario["site_id"]), format_func=lambda k: site_labels.get(k, k))
            with c2:
                f_category = st.selectbox("品类", CATEGORY_OPTIONS, index=CATEGORY_OPTIONS.index(selected_scenario["category"]) if selected_scenario["category"] in CATEGORY_OPTIONS else 0, format_func=lambda k: CATEGORY_LABELS.get(k, k))
            with c3:
                f_area = st.number_input("面积（㎡）", min_value=5.0, max_value=5000.0, value=float(selected_scenario["area_sqm"]), step=5.0)
            with c4:
                f_budget = money_wan_input("总预算（万元）", selected_scenario["budget"], "param_budget_wan")
            f_brand = st.text_input("品牌（可选）", value=selected_scenario.get("brand") or "")

            st.markdown("**营收参数（留空即使用模型计算值；修改即覆盖）**")
            r1, r2, r3, r4 = st.columns(4)
            with r1:
                f_ticket = st.number_input("客单价（元）", min_value=1.0, max_value=10000.0, value=float(resolved.get("avg_ticket", 18.0)), step=0.5)
            with r2:
                f_conversion = st.number_input("进店率调整系数", min_value=0.1, max_value=3.0, value=float(resolved.get("conversion_adjust", 1.0)), step=0.05)
            with r3:
                f_days = st.number_input("月营业天数", min_value=1.0, max_value=31.0, value=float(resolved.get("operating_days_per_month", 30.0)), step=1.0)
            with r4:
                f_rent = st.number_input("月房租（元）", min_value=0.0, value=float(resolved.get("monthly_rent", 0.0)), step=500.0)

            st.markdown("**月度成本参数**")
            m1, m2, m3, m4 = st.columns(4)
            with m1:
                f_staff = st.number_input("员工数（人）", min_value=1, max_value=100, value=int(resolved.get("staff_count", 2)), step=1)
            with m2:
                f_wage = st.number_input("员工月工资（元/人）", min_value=0.0, value=float(resolved.get("staff_wage", 4500.0)), step=100.0)
            with m3:
                f_property = st.number_input("物业费（元/月）", min_value=0.0, value=float(resolved.get("property_fee", 0.0)), step=50.0)
            with m4:
                f_utilities = st.number_input("水电燃气（元/月）", min_value=0.0, value=float(resolved.get("utilities_monthly", 0.0)), step=50.0)
            m5, m6, m7, m8 = st.columns(4)
            with m5:
                f_marketing = st.number_input("固定营销（元/月）", min_value=0.0, value=float(resolved.get("marketing_fixed", 0.0)), step=100.0)
            with m6:
                f_insurance = st.number_input("保险及杂费（元/月）", min_value=0.0, value=float(resolved.get("insurance_misc", 0.0)), step=50.0)
            with m7:
                f_supervisor = st.number_input("督导/巡店费（元/月）", min_value=0.0, value=float(resolved.get("supervisor_fee", 0.0)), step=100.0)
            with m8:
                f_brand_fixed = st.number_input("品牌固定管理费（元/月）", min_value=0.0, value=float(resolved.get("brand_fixed_fee", 0.0)), step=100.0)
            p1, p2, p3, p4 = st.columns(4)
            with p1:
                f_cogs_pct = st.number_input("原料成本率（%）", min_value=0.0, max_value=95.0, value=round(float(resolved.get("cogs_ratio", 0.36)) * 100, 1), step=0.5)
            with p2:
                f_platform_pct = st.number_input("平台佣金率（%）", min_value=0.0, max_value=50.0, value=round(float(resolved.get("platform_fee_ratio", 0.06)) * 100, 1), step=0.5)
            with p3:
                f_royalty_pct = st.number_input("品牌抽成率（%）", min_value=0.0, max_value=50.0, value=round(float(resolved.get("brand_royalty_ratio", 0.05)) * 100, 1), step=0.5)
            with p4:
                f_trustee_pct = st.number_input("托管运营费率（%）", min_value=0.0, max_value=50.0, value=round(float(resolved.get("trustee_fee_ratio", 0.0)) * 100, 1), step=0.5)

            st.markdown("**一次性投入参数（可覆盖）**")
            o1, o2, o3, o4 = st.columns(4)
            with o1:
                f_franchise = st.number_input("加盟费（元）", min_value=0.0, value=float(resolved.get("franchise_fee", 38000.0)), step=1000.0)
                f_deposit = st.number_input("品牌保证金（元）", min_value=0.0, value=float(resolved.get("deposit_fee", 10000.0)), step=1000.0)
            with o2:
                f_deco_sqm = st.number_input("装修单价（元/㎡）", min_value=0.0, value=float(resolved.get("decoration_per_sqm", 1800.0)), step=50.0)
                f_equipment = st.number_input("设备设施（元）", min_value=0.0, value=float(resolved.get("equipment", 60000.0)), step=1000.0)
            with o3:
                f_first_stock = st.number_input("首批原料（元）", min_value=0.0, value=float(resolved.get("first_stock", 15000.0)), step=1000.0)
                f_opening = st.number_input("开业营销（元）", min_value=0.0, value=float(resolved.get("opening_marketing", 10000.0)), step=500.0)
            with o4:
                f_license = st.number_input("证照/培训/设计（元）", min_value=0.0, value=float(resolved.get("license_training", 5000.0)), step=500.0)
                f_rent_dep = st.number_input("房租押金月数", min_value=0.0, max_value=12.0, value=float(resolved.get("rent_deposit_months", 2.0)), step=1.0)
            f_wc = st.number_input("流动资金预留月数", min_value=0.0, max_value=24.0, value=float(resolved.get("working_capital_months", 3.0)), step=1.0)

            submitted = st.form_submit_button("🧮 试算（生成草稿版本，不覆盖已应用版本）", type="primary")
            if submitted:
                patch: dict[str, Any] = {}
                params: dict[str, Any] = {}
                if f_site != selected_scenario["site_id"]:
                    patch["site_id"] = f_site
                if f_category != selected_scenario["category"]:
                    patch["category"] = f_category
                if abs(f_area - selected_scenario["area_sqm"]) > 0.01:
                    patch["area_sqm"] = f_area
                if abs(f_budget - selected_scenario["budget"]) > 0.5:
                    patch["budget"] = f_budget
                if (f_brand or "") != (selected_scenario.get("brand") or ""):
                    patch["brand"] = f_brand
                numeric_pairs = [
                    ("monthly_rent", f_rent, resolved.get("monthly_rent")),
                    ("avg_ticket", f_ticket, resolved.get("avg_ticket")),
                    ("conversion_adjust", f_conversion, resolved.get("conversion_adjust")),
                    ("operating_days_per_month", f_days, resolved.get("operating_days_per_month")),
                    ("staff_count", int(f_staff), resolved.get("staff_count")),
                    ("staff_wage", f_wage, resolved.get("staff_wage")),
                    ("property_fee", f_property, resolved.get("property_fee")),
                    ("utilities_monthly", f_utilities, resolved.get("utilities_monthly")),
                    ("marketing_fixed", f_marketing, resolved.get("marketing_fixed")),
                    ("insurance_misc", f_insurance, resolved.get("insurance_misc")),
                    ("supervisor_fee", f_supervisor, resolved.get("supervisor_fee")),
                    ("brand_fixed_fee", f_brand_fixed, resolved.get("brand_fixed_fee")),
                    ("cogs_ratio", f_cogs_pct / 100.0, resolved.get("cogs_ratio")),
                    ("platform_fee_ratio", f_platform_pct / 100.0, resolved.get("platform_fee_ratio")),
                    ("brand_royalty_ratio", f_royalty_pct / 100.0, resolved.get("brand_royalty_ratio")),
                    ("trustee_fee_ratio", f_trustee_pct / 100.0, resolved.get("trustee_fee_ratio")),
                    ("franchise_fee", f_franchise, resolved.get("franchise_fee")),
                    ("deposit_fee", f_deposit, resolved.get("deposit_fee")),
                    ("decoration_per_sqm", f_deco_sqm, resolved.get("decoration_per_sqm")),
                    ("equipment", f_equipment, resolved.get("equipment")),
                    ("first_stock", f_first_stock, resolved.get("first_stock")),
                    ("opening_marketing", f_opening, resolved.get("opening_marketing")),
                    ("license_training", f_license, resolved.get("license_training")),
                    ("rent_deposit_months", f_rent_dep, resolved.get("rent_deposit_months")),
                    ("working_capital_months", f_wc, resolved.get("working_capital_months")),
                ]
                for key, value, base in numeric_pairs:
                    if base is None or abs(float(value) - float(base)) > 1e-6:
                        params[key] = value
                if params:
                    patch["params"] = params
                if patch:
                    ok_p, _, err_p = api_request("PATCH", f"/api/projects/{project_id}/scenarios/{sid}", patch)
                    if not ok_p:
                        set_flash(err_p or "参数保存失败", error=True)
                        st.rerun()
                ok_c, cdata, err_c = api_request("POST", f"/api/projects/{project_id}/scenarios/{sid}/calculate")
                if ok_c:
                    vno = cdata["version"]["version_no"]
                    set_flash(f"试算完成：{'已生成草稿版本 v' + str(vno) if cdata.get('created_new') else '参数未变化，复用当前版本'}")
                else:
                    set_flash(err_c or "测算失败", error=True)
                st.rerun()

        # ---------------- 版本管理 ----------------
        st.divider()
        st.subheader("版本历史、确认应用与回退")
        ack_apply = st.checkbox("我已知悉：应用版本会覆盖当前已应用假设，但历史版本保留、可随时回退", key="ack_apply")
        ack_rollback = st.checkbox("我已知悉：回退将基于目标版本创建一个新的已应用版本，历史版本全部保留", key="ack_rollback")
        rollback_reason = st.text_input("回退原因（可选，写入审计日志）", key="rollback_reason_input", max_chars=200)

        if not versions:
            st.info("当前方案还没有测算版本。修改参数后点击「试算」即可生成草稿版本。")
        for v in versions[:12]:
            sv = v.get("summary") or {}
            status = v.get("status")
            badge = {"draft": "🟡 草稿", "applied": "🟢 已应用", "superseded": "⚪ 历史版本"}.get(status, status)
            with st.container(border=True):
                vc1, vc2, vc3, vc4 = st.columns([3, 2, 2, 3])
                with vc1:
                    st.markdown(f"**v{v['version_no']}** ｜ {badge} ｜ 父版本：{('v' + str(v['parent_version_no'])) if v.get('parent_version_no') else '—'}")
                    st.caption(f"创建：{str(v.get('created_at', ''))[:19]} ｜ {v.get('note') or '—'}")
                with vc2:
                    st.caption(f"投入：{fmt_wan(sv.get('total_initial'))}\n\n回本：{fmt_months(sv.get('payback_months'))}")
                with vc3:
                    st.caption(f"综合分：{sv.get('score_total', 0):.1f}\n\n盈亏平衡日营收：{fmt_money(sv.get('breakeven_daily_revenue'))}")
                with vc4:
                    b1, b2, b3 = st.columns(3)
                    if b1.button("查看", key=f"view_{v['id']}", use_container_width=True):
                        st.session_state.view_version_id = v["id"]
                        st.rerun()
                    if b2.button("确认应用", key=f"apply_{v['id']}", disabled=(not ack_apply or status == "applied"), use_container_width=True):
                        ok_a, adata, err_a = api_request("POST", f"/api/versions/{v['id']}/confirm", {"confirmed": True, "reason": "UI 用户确认"})
                        set_flash(f"✅ 已应用 v{v['version_no']}（历史版本已保留，可回退）" if ok_a else (err_a or "应用失败"), error=not ok_a)
                        st.rerun()
                    if b3.button("回退", key=f"rollback_{v['id']}", disabled=(not ack_rollback or status == "applied"), use_container_width=True):
                        ok_r, rdata, err_r = api_request(
                            "POST",
                            f"/api/projects/{project_id}/scenarios/{sid}/rollback",
                            {"target_version_no": v["version_no"], "confirmed": True, "reason": rollback_reason or None},
                        )
                        set_flash(f"✅ 已回退到 v{v['version_no']}，生成新的已应用版本 v{rdata['version']['version_no']}" if ok_r else (err_r or "回退失败"), error=not ok_r)
                        st.rerun()

        # ---------------- 结果详情 ----------------
        if versions:
            view_id = st.session_state.get("view_version_id")
            if view_id not in {v["id"] for v in versions}:
                view_id = current_version["id"]
            ok_vd, vd, err_vd = api_request("GET", f"/api/versions/{view_id}")
            if ok_vd and vd:
                result = vd.get("result") or {}
                st.divider()
                st.subheader(f"测算明细 · v{vd['version_no']}（{ {'draft': '草稿', 'applied': '已应用', 'superseded': '历史版本'}.get(vd['status'], vd['status']) }）")
                meta = result.get("meta", {})
                st.caption(f"引擎版本 {meta.get('engine_version')} ｜ 生成时间 {meta.get('generated_at')} ｜ 数据模式 {meta.get('data_label')} ｜ 证据 {sum((meta.get('evidence_counts') or {}).values())} 条")
                loc = result.get("location", {})
                loc_scores = loc.get("location_scores", {})
                lc1, lc2, lc3, lc4, lc5 = st.columns(5)
                lc1.metric("位置综合分", f"{loc_scores.get('total', 0):.1f}")
                lc2.metric("月均天级客流指数", f"{(loc.get('traffic') or {}).get('monthly_day_traffic_index', 0):,.0f}")
                lc3.metric("1000m 同类 POI", f"{(loc.get('competition') or {}).get('category_poi_count_1000m', 0)} 条")
                lc4.metric("核心客群 TGI", f"{((loc.get('audience') or [{}])[0].get('tgi', 0)) if loc.get('audience') else 0:.2f}")
                lc5.metric("步行10分钟可达", f"{(loc.get('reachability') or {}).get('walk_10min_area_sqkm', 0):.2f} km²")

                onetime = result.get("onetime", {})
                mc = result.get("monthly_costs", {})
                revenue = result.get("revenue", {})
                be = result.get("breakeven", {})
                prof = result.get("profitability", {})
                scores = result.get("scores", {})
                persona = result.get("persona", {})

                d1, d2 = st.columns(2)
                with d1:
                    st.markdown("**一次性投入表（元）**")
                    ot_df = pd.DataFrame(onetime.get("items", []))
                    if not ot_df.empty:
                        st.dataframe(
                            ot_df.rename(columns={"key": "key", "label": "项目", "amount": "金额", "is_recoverable": "可回收", "evidence_id": "证据"})[["项目", "金额", "可回收", "证据"]],
                            use_container_width=True,
                            hide_index=True,
                        )
                    st.caption(
                        f"一次性总投入 {fmt_money(onetime.get('total'))} ｜ 可回收/可动用 {fmt_money(onetime.get('recoverable'))} ｜ "
                        f"沉没投入 {fmt_money(onetime.get('sunk'))} ｜ 预算缺口 {fmt_money(result.get('budget', {}).get('gap'))}"
                    )
                with d2:
                    st.markdown("**月度成本结构**")
                    fx_df = pd.DataFrame(mc.get("fixed_items", []))
                    vr_df = pd.DataFrame(mc.get("variable_items", []))
                    if not fx_df.empty:
                        st.dataframe(
                            fx_df.rename(columns={"label": "固定成本项目", "amount": "月金额（元）", "evidence_id": "证据"})[["固定成本项目", "月金额（元）", "证据"]],
                            use_container_width=True,
                            hide_index=True,
                        )
                    if not vr_df.empty:
                        vr_show = vr_df.copy()
                        vr_show["占营收比（%）"] = (vr_show["ratio"].astype(float) * 100).round(1)
                        st.dataframe(
                            vr_show.rename(columns={"label": "变动成本项目", "evidence_id": "证据"})[["变动成本项目", "占营收比（%）", "证据"]],
                            use_container_width=True,
                            hide_index=True,
                        )
                    st.caption(
                        f"月固定现金成本 {fmt_money(mc.get('fixed_cash'))} ｜ 折旧摊销 {fmt_money(mc.get('depreciation'))} ｜ "
                        f"边际贡献率 {float(mc.get('contribution_margin_ratio', 0)) * 100:.1f}%"
                    )

                st.markdown("**营收区间与盈亏平衡**")
                sc_df = pd.DataFrame(result.get("sensitivity", {}).get("scenarios", []))
                if not sc_df.empty:
                    show_cols = ["label", "revenue_multiplier", "variable_cost_delta_pp", "fixed_cost_multiplier", "daily_revenue", "monthly_revenue", "monthly_cashflow", "monthly_profit", "payback_months"]
                    sc_show = sc_df[[c for c in show_cols if c in sc_df.columns]].rename(
                        columns={
                            "label": "情景", "revenue_multiplier": "营收乘数", "variable_cost_delta_pp": "变动成本率调整",
                            "fixed_cost_multiplier": "固定成本乘数", "daily_revenue": "日营收", "monthly_revenue": "月营收",
                            "monthly_cashflow": "月经营净现金流", "monthly_profit": "月净利润（会计）", "payback_months": "回本周期（月）",
                        }
                    )
                    st.dataframe(sc_show.round(1), use_container_width=True, hide_index=True)
                b1, b2, b3, b4 = st.columns(4)
                b1.metric("中性日营收", fmt_money((revenue.get("neutral") or {}).get("daily")))
                b2.metric("中性月营收", fmt_money((revenue.get("neutral") or {}).get("monthly")))
                b3.metric("盈亏平衡日营收（会计）", fmt_money(be.get("daily_accounting")))
                b4.metric("盈亏平衡日均单量", f"{be.get('daily_customers_accounting', 0):.1f} 单/日")
                st.caption(
                    f"月固定成本(含折旧) {fmt_money(mc.get('fixed_total'))} ｜ 月净利润(会计) {fmt_money(prof.get('monthly_profit_accounting'))} ｜ "
                    f"年化ROI {float(prof.get('annual_roi') or 0) * 100:.1f}% ｜ 坪效 {fmt_money(revenue.get('sales_per_sqm_month'))}/㎡/月 ｜ "
                    f"产能封顶：{'是' if revenue.get('capacity_capped') else '否'}"
                )

                e1, e2 = st.columns(2)
                with e1:
                    st.markdown("**单因素敏感性（对回本周期影响）**")
                    tor_df = pd.DataFrame(result.get("sensitivity", {}).get("tornado", []))
                    if not tor_df.empty:
                        st.dataframe(
                            tor_df.rename(
                                columns={
                                    "label": "因素", "range_label": "变动幅度", "low_payback": "下限回本（月）",
                                    "high_payback": "上限回本（月）", "impact_months": "影响幅度（月）", "direction": "方向",
                                }
                            )[["因素", "变动幅度", "下限回本（月）", "上限回本（月）", "影响幅度（月）", "方向"]].round(1),
                            use_container_width=True,
                            hide_index=True,
                        )
                with e2:
                    st.markdown("**评分与风险标记**")
                    comp_df = pd.DataFrame(scores.get("components", []))
                    if not comp_df.empty:
                        st.dataframe(
                            comp_df.rename(columns={"label": "维度", "weight": "权重", "score": "得分", "weighted": "加权得分"})[["维度", "权重", "得分", "加权得分"]],
                            use_container_width=True,
                            hide_index=True,
                        )
                    risk_df = pd.DataFrame(result.get("risks", []))
                    if not risk_df.empty:
                        st.dataframe(
                            risk_df.rename(columns={"severity": "级别", "title": "风险点", "message": "提示", "evidence_id": "证据"})[["级别", "风险点", "提示", "证据"]],
                            use_container_width=True,
                            hide_index=True,
                        )
                st.info(
                    f"综合评分 {scores.get('total', 0):.1f} 分 → **{scores.get('label', '')}**（{scores.get('disclaimer', '')}）"
                )
                rules = persona.get("applied_rules", [])
                if rules:
                    st.markdown("**画像适配规则**：" + "；".join(f"{r.get('effect')}（{r.get('evidence_id')}）" for r in rules))

# ================================================================ TAB 3 方案对比
with tab_compare:
    if len(scenarios) < 2:
        st.info("至少需要两个方案才能对比。请在「对话测算」里说「再算一个社区店方案」，或点击左侧「一键加载演示项目」。")
    else:
        ok_cmp, comp, err_cmp = api_request("GET", f"/api/projects/{project_id}/compare")
        if not ok_cmp:
            st.warning(err_cmp or "对比生成失败（可能部分方案尚未测算）")
        else:
            rows = comp.get("rows", [])
            df = pd.DataFrame(rows)
            if not df.empty:
                calc_df = df[df.get("calculated") == True].copy()  # noqa: E712
                show_cols = {
                    "scenario_name": "方案", "site_id": "点位", "total_initial": "一次性投入（元）",
                    "budget_gap": "预算缺口（元）", "neutral_monthly_revenue": "中性月营收（元）",
                    "monthly_cashflow": "月净现金流（元）", "payback_months": "回本（月）",
                    "pessimistic_payback": "悲观回本（月）", "score_total": "综合分", "recommendation_label": "判定",
                }
                present = [c for c in show_cols if c in df.columns]
                st.dataframe(
                    df[present].rename(columns=show_cols).round(1),
                    use_container_width=True,
                    hide_index=True,
                )
                if not calc_df.empty:
                    chart_df = calc_df.copy()
                    chart_df["回本周期"] = chart_df["payback_months"].apply(lambda v: None if pd.isna(v) else float(v))
                    left, right = st.columns(2)
                    with left:
                        melt = chart_df.melt(
                            id_vars="scenario_name",
                            value_vars=[c for c in ["total_initial", "monthly_cashflow"] if c in chart_df.columns],
                            var_name="指标",
                            value_name="数值",
                        )
                        melt["指标"] = melt["指标"].map({"total_initial": "一次性总投入", "monthly_cashflow": "月经营净现金流"})
                        chart = (
                            alt.Chart(melt)
                            .mark_bar()
                            .encode(x=alt.X("数值:Q", title="元"), y=alt.Y("scenario_name:N", title="方案"), color=alt.Color("指标:N", title="指标"), yOffset="指标:N")
                            .properties(height=220, title="投入与月净现金流对比（元）")
                        )
                        st.altair_chart(chart, use_container_width=True)
                    with right:
                        pay_df = chart_df.dropna(subset=["回本周期"])
                        if not pay_df.empty:
                            chart2 = (
                                alt.Chart(pay_df)
                                .mark_bar()
                                .encode(
                                    x=alt.X("scenario_name:N", title="方案"),
                                    y=alt.Y("回本周期:Q", title="中性回本周期（月）"),
                                    color=alt.Color("scenario_name:N", legend=None),
                                )
                                .properties(height=220, title="中性回本周期（月；空值=无法回本，未显示）")
                            )
                            st.altair_chart(chart2, use_container_width=True)
                    st.markdown("**对比洞察**")
                    for insight in comp.get("insights", []):
                        st.markdown(f"- {insight}")
                st.caption(comp.get("disclaimer", ""))

# ================================================================ TAB 4 报告与导出
with tab_report:
    if not selected_scenario:
        st.info("请先选择方案并完成测算。")
    else:
        sid = selected_scenario["id"]
        ok_v, versions, _ = api_request("GET", f"/api/projects/{project_id}/scenarios/{sid}/versions")
        versions = versions if ok_v and isinstance(versions, list) else []
        if not versions:
            st.info("当前方案还没有测算版本，请先在「对话测算」或「参数与版本」中完成测算。")
        else:
            v_options = {v["id"]: v for v in versions}
            default_vid = (selected_scenario.get("applied_version") or {}).get("id") or versions[0]["id"]
            if st.session_state.get("report_version_id") not in v_options:
                st.session_state.report_version_id = default_vid
            vid = st.selectbox(
                "选择报告版本",
                options=list(v_options.keys()),
                format_func=lambda k: f"v{v_options[k]['version_no']} · { {'draft': '草稿', 'applied': '已应用', 'superseded': '历史版本'}.get(v_options[k]['status'], v_options[k]['status']) }",
                key="report_version_id",
            )
            v_info = v_options[vid]
            cache_key = f"{project_id}:{sid}:{vid}"
            col_r1, col_r2 = st.columns([1, 3])
            if col_r1.button("生成 / 刷新报告预览", key="preview_report_btn", type="primary"):
                ok_r, rdata, err_r = api_request("GET", f"/api/projects/{project_id}/scenarios/{sid}/report", params={"version_id": vid})
                if ok_r:
                    st.session_state.report_cache = {"key": cache_key, "data": rdata}
                else:
                    set_flash(err_r or "报告生成失败", error=True)
                st.rerun()
            cache = st.session_state.get("report_cache") or {}
            if cache.get("key") != cache_key or not cache.get("data"):
                st.info("点击左侧按钮生成报告预览；报告生成后会逐项校验数字与证据库的一致性。")
            else:
                report = cache["data"]
                cons = report.get("consistency", {})
                if cons.get("passed"):
                    st.success(
                        f"数字一致性校验通过：校验 {cons.get('checked_count')} 个数字 token，"
                        f"注册 {cons.get('registry_count')} 个、静态口径白名单 {cons.get('whitelist_count')} 个，必检指标 {cons.get('required_count')} 项。"
                    )
                else:
                    st.error(f"数字一致性校验未通过：未匹配 {cons.get('unmatched')}；缺失必检 {cons.get('missing_required')}")
                if report.get("version_status") != "applied":
                    st.warning("当前版本为草稿：可预览，但不能导出。请到「参数与版本」确认应用后再导出。")
                if report.get("exported"):
                    st.info(f"该报告已于 {str(report.get('exported_at'))[:19]} 导出（报告编号 {report.get('id')}）。")

                ack_export = st.checkbox("我已核对报告全文与口径说明，确认导出该版本报告（写入审计日志）", key="ack_export")
                can_export = report.get("version_status") == "applied" and ack_export
                c_exp1, c_exp2 = st.columns([1, 3])
                if c_exp1.button("📥 确认导出 Markdown", key="export_report_btn", disabled=not can_export, type="primary"):
                    ok_e, edata, err_e = api_request(
                        "POST",
                        f"/api/projects/{project_id}/scenarios/{sid}/report/export",
                        {"confirmed": True, "reason": "UI 用户核对后确认导出"},
                        params={"version_id": vid},
                    )
                    if ok_e:
                        st.session_state.report_cache = {"key": cache_key, "data": edata}
                        set_flash("✅ 报告已导出并写入审计日志。")
                    else:
                        set_flash(err_e or "导出失败", error=True)
                    st.rerun()
                if report.get("exported"):
                    file_name = f"{selected_scenario['name'].replace(' ', '_')}_v{report.get('version_no')}.md"
                    c_exp2.download_button(
                        "下载已导出报告（Markdown）",
                        data=report.get("content_md", "").encode("utf-8"),
                        file_name=file_name,
                        mime="text/markdown",
                        key="download_report_btn",
                    )
                with st.expander("报告全文预览", expanded=True):
                    st.markdown(report.get("content_md", ""))

# ================================================================ TAB 5 证据与口径
with tab_evidence:
    st.subheader("证据链：每个关键数字都可追溯")
    lv = selected_scenario.get("latest_version") if selected_scenario else None
    ev_version_options = {"": "全部版本"}
    if selected_scenario:
        ok_v, versions, _ = api_request("GET", f"/api/projects/{project_id}/scenarios/{selected_scenario['id']}/versions")
        if ok_v and isinstance(versions, list):
            for v in versions:
                ev_version_options[v["id"]] = f"{selected_scenario['name']} · v{v['version_no']}（{v['status']}）"
    ec1, ec2, ec3 = st.columns([2, 1.2, 2])
    with ec1:
        ev_vid = st.selectbox(
            "版本",
            options=list(ev_version_options.keys()),
            format_func=lambda k: ev_version_options[k],
            index=list(ev_version_options.keys()).index(lv["id"]) if lv and lv["id"] in ev_version_options else 0,
            key="evidence_version_filter",
        )
    with ec2:
        ev_source = st.selectbox("来源类型", ["", "user", "mock", "mcp", "assumption", "computed"], format_func=lambda k: k or "全部", key="evidence_source_filter")
    with ec3:
        ev_metric = st.text_input("指标关键字（如 payback / monthly.rent / loc.）", key="evidence_metric_filter")
    ok_ev, ev_rows, err_ev = api_request(
        "GET",
        f"/api/projects/{project_id}/evidence",
        params={"version_id": ev_vid or None, "source_type": ev_source or None, "metric": ev_metric or None, "limit": 500},
    )
    if not ok_ev:
        st.error(err_ev)
    else:
        ev_rows = ev_rows or []
        st.caption(f"共 {len(ev_rows)} 条证据（最多显示 500 条）")
        if ev_rows:
            ev_df = pd.DataFrame(ev_rows)
            ev_df["value"] = ev_df.apply(lambda r: r["value_num"] if r["value_num"] is not None else r.get("value_text"), axis=1)
            ev_df["lineage_count"] = ev_df["lineage"].apply(lambda x: len(x) if isinstance(x, list) else 0)
            show = ev_df.rename(
                columns={
                    "evidence_id": "证据编号", "metric": "指标键", "label": "指标", "value": "数值/文本", "unit": "单位",
                    "source_type": "来源类型", "source_name": "来源", "confidence": "置信度", "as_of": "时间口径",
                    "is_sample": "示例数据", "lineage_count": "父证据数",
                }
            )[["证据编号", "指标键", "指标", "数值/文本", "单位", "来源类型", "来源", "置信度", "时间口径", "示例数据", "父证据数"]]
            st.dataframe(show, use_container_width=True, hide_index=True)
            ev_choice = st.selectbox(
                "查看证据详情与血缘",
                options=[r["evidence_id"] for r in ev_rows],
                format_func=lambda eid: next((f"{eid} · {r['label']}（{r['source_type']}）" for r in ev_rows if r["evidence_id"] == eid), eid),
                key="evidence_detail_select",
            )
            if ev_choice:
                ok_ed, edata, err_ed = api_request("GET", f"/api/evidence/{ev_choice}")
                if ok_ed and edata:
                    st.json(
                        {
                            "evidence_id": edata["evidence_id"],
                            "metric": edata["metric"],
                            "label": edata["label"],
                            "value_num": edata["value_num"],
                            "value_text": edata["value_text"],
                            "unit": edata["unit"],
                            "source_type": edata["source_type"],
                            "source_name": edata["source_name"],
                            "tool_name": edata["tool_name"],
                            "params": edata["params"],
                            "caliber": edata["caliber"],
                            "confidence": edata["confidence"],
                            "as_of": edata["as_of"],
                            "is_sample": edata["is_sample"],
                            "lineage": edata["lineage"],
                        }
                    )
                    lin = edata.get("lineage_records", [])
                    if lin:
                        st.markdown("**父级证据（血缘）**")
                        lin_df = pd.DataFrame(lin)[["evidence_id", "metric", "label", "value_num", "value_text", "unit", "source_type", "source_name", "caliber"]]
                        st.dataframe(lin_df, use_container_width=True, hide_index=True)
                else:
                    st.error(err_ed)

    st.divider()
    st.subheader("云睿 MCP 能力目录与字段口径")
    ok_cat, catalog, _ = api_request("GET", "/api/meta/catalog")
    if ok_cat and catalog:
        caps = catalog.get("capabilities", [])
        st.caption(f"共 {len(caps)} 项能力（仅作能力目录/字段口径参考，非官方接口文档）")
        st.dataframe(
            pd.DataFrame(caps)[["id", "name", "category", "space", "grain", "description"]].rename(
                columns={"id": "能力ID", "name": "能力名称", "category": "分类", "space": "空间", "grain": "粒度", "description": "说明"}
            ),
            use_container_width=True,
            hide_index=True,
        )
        defs = catalog.get("definitions", {})
        st.markdown("**核心口径字典**")
        st.dataframe(pd.DataFrame([{"口径键": k, "定义": v} for k, v in defs.items()]), use_container_width=True, hide_index=True)

    ok_tpl, tpl, _ = api_request("GET", "/api/meta/cost-templates")
    if ok_tpl and tpl:
        with st.expander("品类成本模板（示例/模拟数据，非真实报价）", expanded=False):
            st.warning(tpl.get("meta", {}).get("disclaimer", ""))
            rows = []
            for key, cat in tpl.get("categories", {}).items():
                rows.append(
                    {
                        "品类": cat.get("display_name"),
                        "客单价（元）": cat.get("avg_ticket"),
                        "原料率": cat.get("cogs_ratio"),
                        "商场店基准日营收": cat.get("benchmark_daily_revenue", {}).get("mall"),
                        "社区店基准日营收": cat.get("benchmark_daily_revenue", {}).get("community"),
                        "加盟费（元）": cat.get("franchise_fee"),
                        "设备（元）": cat.get("equipment"),
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("审计日志（最近 100 条）")
    ok_aud, audits, _ = api_request("GET", f"/api/projects/{project_id}/audit", params={"limit": 100})
    if ok_aud and audits:
        aud_df = pd.DataFrame(audits)
        aud_df["detail"] = aud_df["detail"].apply(lambda d: str(d)[:160])
        st.dataframe(
            aud_df.rename(columns={"id": "ID", "created_at": "时间", "actor": "操作者", "action": "动作", "target_type": "对象类型", "target_id": "对象ID", "detail": "详情"})[["时间", "操作者", "动作", "对象类型", "对象ID", "详情"]],
            use_container_width=True,
            hide_index=True,
        )

st.divider()
st.caption("免责声明：本原型使用示例/模拟数据与公开/输入成本假设，所有结果仅作测算参考，不构成投资建议，不代替用户作出投资决策。")
