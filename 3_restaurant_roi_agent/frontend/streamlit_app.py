"""餐饮加盟选址与投资回报测算 Agent — 阶段三 Streamlit 产品。

约束：前端只通过 FastAPI 交互，不直接访问数据库，不做任何财务计算；所有数字均来自后端
确定性计算结果与证据库。示例/模拟数据在界面与导出报告中显式标注。
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import httpx
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="餐饮加盟选址与投资回报测算 Agent",
    page_icon="🍜",
    layout="wide",
    initial_sidebar_state="expanded",
)

DEFAULT_API = os.getenv("RESTAURANT_API_URL", "http://127.0.0.1:8080")
SAMPLE_PROMPT = "我想在杭州湖滨商圈开一家蜜雪冰城奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守"
CATEGORY_OPTIONS = ["tea", "coffee", "fastfood", "bakery", "hotpot", "snack"]
STORE_OPTIONS = ["mall", "community", "street"]
EXPERIENCE_OPTIONS = ["first_timer", "some", "experienced"]
INVOLVEMENT_OPTIONS = ["full_time", "partial", "investor"]
RISK_OPTIONS = ["conservative", "balanced", "aggressive"]
CATEGORY_LABELS = {"tea": "茶饮", "coffee": "咖啡", "fastfood": "快餐", "bakery": "烘焙", "hotpot": "火锅", "snack": "小吃"}
STORE_LABELS = {"mall": "商场店", "community": "社区店", "street": "街边店"}
EXPERIENCE_LABELS = {"first_timer": "首次开店（新手）", "some": "有一定经验", "experienced": "资深经营者"}
INVOLVEMENT_LABELS = {"full_time": "全职在店", "partial": "兼职/部分在店", "investor": "纯投资（托管）"}
RISK_LABELS = {"conservative": "保守型", "balanced": "稳健型", "aggressive": "进取型"}
SOURCE_BADGES = {
    "user": "[来源:user]",
    "mock": "[来源:mock]",
    "mcp": "[来源:mcp]",
    "assumption": "[来源:assumption]",
    "computed": "[来源:computed]",
}
KEY_EVIDENCE = [
    ("calc.one_time_total", "一次性投入合计"),
    ("calc.monthly_net_cashflow", "月净现金流"),
    ("calc.payback_months", "静态回本周期"),
    ("calc.breakeven_daily_orders", "盈亏平衡日均单量"),
    ("revenue.scenario.neutral.monthly_revenue", "中性情景月营业额"),
    ("revenue.risk_weighted_monthly_revenue", "风险偏好加权月营业额"),
    ("score.total_score", "综合评分"),
]

DEFAULTS: dict[str, Any] = {
    "api_base": DEFAULT_API,
    "project_id": None,
    "workflow": None,
    "compare": None,
    "chat_log": [],
    "evidence_cache": {},
    "versions_cache": {},
    "export_cache": None,
    "flash": None,
    "flash_error": False,
    "sites_cache": [],
}
for _key, _value in DEFAULTS.items():
    if _key not in st.session_state:
        st.session_state[_key] = _value


def _trust_env(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host not in {"127.0.0.1", "localhost", "::1"}


def api(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> tuple[bool, Any, str | None]:
    url = f"{st.session_state.api_base.rstrip('/')}{path}"
    clean_params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    try:
        with httpx.Client(timeout=timeout, trust_env=_trust_env(url)) as client:
            resp = client.request(method, url, json=payload, params=clean_params)
    except httpx.HTTPError as exc:
        return False, None, f"无法连接后端 {st.session_state.api_base}：{exc}"
    if resp.status_code >= 400:
        message = resp.text[:400]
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


def flash(message: str, error: bool = False) -> None:
    st.session_state.flash = message
    st.session_state.flash_error = error


def show_flash() -> None:
    if st.session_state.flash:
        if st.session_state.flash_error:
            st.error(st.session_state.flash)
        else:
            st.success(st.session_state.flash)
        st.session_state.flash = None


def money(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "—"
    return f"{value:,.2f}"


def months(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "当前假设下无法回本"
    return f"{value:.2f} 个月"


def _idx(options: list[str], value: Any) -> int:
    return options.index(value) if value in options else 0


def _badge(source: Any) -> str:
    return SOURCE_BADGES.get(str(source or ""), f"[来源:{source or '—'}]")


def _profile_defaults() -> dict[str, Any]:
    return {
        "city": "杭州",
        "business_area": "湖滨商圈",
        "category": "tea",
        "brand": "蜜雪冰城（示例）",
        "store_type": "mall",
        "area_sqm": 30.0,
        "budget": 300000.0,
        "experience": "first_timer",
        "involvement": "full_time",
        "risk_preference": "conservative",
    }


def _profile_from_slots(slots: dict[str, Any] | None) -> dict[str, Any]:
    base = _profile_defaults()
    slots = slots or {}
    for key in base:
        if slots.get(key) not in (None, ""):
            base[key] = slots[key]
    return base


def _assistant_summary(body: dict[str, Any]) -> str:
    state = body.get("state")
    if body.get("error"):
        return f"工作流在 {state} 停止：{body['error']}"
    if body.get("needs_user_input"):
        return str(body.get("message") or "还需要补充必要信息。")
    version = body.get("version") or {}
    if state == "REVIEWING":
        cons = (body.get("report") or {}).get("consistency") or {}
        return (
            f"已生成方案 v{version.get('version_no')}（pending_confirm），"
            f"报告数字一致性校验：{'通过' if cons.get('passed') else '未通过'}；请到“版本与导出”确认应用。"
        )
    if state == "CONFIRMED":
        return f"版本 v{version.get('version_no')} 已确认并应用。"
    if state == "ARCHIVED":
        return f"版本 v{version.get('version_no')} 已归档，历史保留，可回退恢复。"
    return str(body.get("message") or f"当前状态：{state}")


def _load_workflow(project_id: str) -> bool:
    ok, body, err = api("GET", f"/api/v2/projects/{project_id}/workflow")
    if not ok:
        return False
    st.session_state.workflow = body
    st.session_state.project_id = project_id
    return True


def _start_workflow(
    project_id: str,
    *,
    overrides: dict[str, Any] | None = None,
    message: str | None = None,
    site_id: str | None = None,
    log_user: bool = False,
) -> dict[str, Any] | None:
    payload: dict[str, Any] = {}
    if overrides:
        payload["assumptions_override"] = overrides
    if message:
        payload["message"] = message
    if site_id:
        payload["site_id"] = site_id
    ok, body, err = api("POST", f"/api/v2/projects/{project_id}/workflow/start", payload)
    if not ok:
        flash(err or "工作流启动失败", True)
        return None
    st.session_state.project_id = project_id
    st.session_state.workflow = body
    st.session_state.evidence_cache = {}
    st.session_state.export_cache = None
    if log_user and message:
        st.session_state.chat_log.append({"role": "user", "content": message})
    st.session_state.chat_log.append({"role": "assistant", "content": _assistant_summary(body)})
    return body


def _create_from_profile(profile: dict[str, Any], name: str, site_id: str | None = None) -> None:
    ok, created, err = api("POST", "/api/v2/projects", {"name": name, "profile": profile})
    if not ok:
        flash(err or "创建项目失败", True)
        return
    pid = created["project_id"]
    st.session_state.project_id = pid
    st.session_state.chat_log = []
    body = _start_workflow(pid, site_id=site_id)
    if body:
        flash(f"已创建项目并运行工作流：{body.get('state')}")


def _send_message(message: str) -> None:
    pid = st.session_state.project_id
    if not pid:
        flash("请先创建项目", True)
        return
    ok, body, err = api("POST", f"/api/v2/projects/{pid}/workflow/message", {"message": message})
    if not ok:
        flash(err or "消息发送失败", True)
        return
    st.session_state.workflow = body
    st.session_state.evidence_cache = {}
    st.session_state.chat_log.append({"role": "user", "content": message})
    st.session_state.chat_log.append({"role": "assistant", "content": _assistant_summary(body)})


def _do_compare(profile: dict[str, Any], candidates: list[dict[str, Any]], name: str = "候选点位对比") -> None:
    ok, body, err = api("POST", "/api/v2/compare", {"name": name, "profile": profile, "candidates": candidates})
    if not ok:
        flash(err or "候选对比失败", True)
        return
    st.session_state.compare = body
    candidates_out = body.get("candidates") or []
    if candidates_out:
        pid = candidates_out[0].get("project_id")
        if pid:
            _load_workflow(pid)
    flash("已生成候选点位对比（后端确定性结果）。")


def _report_payload(project_id: str, version_no: int) -> dict[str, Any] | None:
    cache = st.session_state.evidence_cache
    key = f"{project_id}:{version_no}"
    if key in cache:
        return cache[key]
    ok, body, err = api("GET", f"/api/v2/projects/{project_id}/reports/{version_no}")
    if not ok:
        flash(err or "获取报告失败", True)
        return None
    cache[key] = body
    return body


def _versions(project_id: str) -> list[dict[str, Any]]:
    ok, body, err = api("GET", f"/api/v2/projects/{project_id}/versions")
    if not ok:
        return []
    return list(body.get("versions") or [])


# ================================================================ 侧边栏
with st.sidebar:
    st.title("🍜 开店测算")
    st.caption("阶段三产品 · 示例/模拟数据 · 不构成投资建议")
    st.session_state.api_base = st.text_input("后端 API 地址", value=st.session_state.api_base, key="api_base_input")
    ok_health, health, health_err = api("GET", "/health")
    if ok_health and isinstance(health, dict):
        loc = health.get("location") or {}
        mode = loc.get("data_mode") or "mock"
        st.success(f"后端在线 · v{health.get('version')} · 数据源：{mode}")
        if loc.get("provider_requested") == "mcp" and mode == "mock":
            st.warning("已请求 MCP 但未配置/不可用，按设计显式降级为 Mock（报告标注数据来源降级）")
    else:
        st.error(health_err or "后端不可用")
    st.markdown("来源徽标：" + " ".join(SOURCE_BADGES.values()))

    with st.form("sidebar_profile_form"):
        st.subheader("① 结构化画像")
        sb_city = st.text_input("城市", value="杭州", key="sb_city")
        sb_area_text = st.text_input("商圈", value="湖滨商圈", key="sb_business_area")
        sb_category = st.selectbox("品类", CATEGORY_OPTIONS, format_func=lambda x: CATEGORY_LABELS.get(x, x), key="sb_category")
        sb_brand = st.text_input("品牌（示例）", value="蜜雪冰城（示例）", key="sb_brand")
        sb_store = st.selectbox("店型", STORE_OPTIONS, format_func=lambda x: STORE_LABELS.get(x, x), key="sb_store")
        sb_area_sqm = st.number_input("面积（㎡）", min_value=10.0, max_value=5000.0, value=30.0, step=5.0, key="sb_area_sqm")
        sb_budget = st.number_input("总预算（元）", min_value=10000.0, max_value=1500000.0, value=300000.0, step=10000.0, key="sb_budget")
        sb_experience = st.selectbox("经营经验", EXPERIENCE_OPTIONS, format_func=lambda x: EXPERIENCE_LABELS.get(x, x), key="sb_experience")
        sb_involvement = st.selectbox("在店程度", INVOLVEMENT_OPTIONS, format_func=lambda x: INVOLVEMENT_LABELS.get(x, x), key="sb_involvement")
        sb_risk = st.selectbox("风险偏好", RISK_OPTIONS, format_func=lambda x: RISK_LABELS.get(x, x), key="sb_risk")
        if not st.session_state.sites_cache:
            ok_sites, sites_body, _ = api("GET", "/api/meta/sites")
            if ok_sites and isinstance(sites_body, dict):
                st.session_state.sites_cache = sites_body.get("sites") or []
        site_options = ["自动匹配"] + [
            f"{s.get('site_id')} · {s.get('city', '')} · {STORE_LABELS.get(str(s.get('store_type')), str(s.get('store_type')))} · {s.get('business_area', '')}"
            for s in st.session_state.sites_cache
        ]
        sb_site_choice = st.selectbox("候选点位", site_options, key="sb_site_choice")
        submitted_profile = st.form_submit_button("用表单创建并测算", type="primary")
    if submitted_profile:
        profile = {
            "city": sb_city,
            "business_area": sb_area_text,
            "category": sb_category,
            "brand": sb_brand,
            "store_type": sb_store,
            "area_sqm": float(sb_area_sqm),
            "budget": float(sb_budget),
            "experience": sb_experience,
            "involvement": sb_involvement,
            "risk_preference": sb_risk,
        }
        site_id = None if sb_site_choice == "自动匹配" else str(sb_site_choice).split(" · ")[0]
        _create_from_profile(profile, f"产品测算·{sb_city}{STORE_LABELS.get(sb_store, sb_store)}", site_id)
        st.rerun()

    with st.expander("② 自然语言入口", expanded=False):
        nl_text = st.text_area("一句话描述开店需求", value=SAMPLE_PROMPT, height=110, key="nl_text")
        if st.button("发送并开始测算", key="nl_start"):
            ok, created, err = api("POST", "/api/v2/projects", {"name": "自然语言测算", "profile": {}})
            if not ok:
                flash(err or "创建项目失败", True)
            else:
                pid = created["project_id"]
                st.session_state.project_id = pid
                st.session_state.chat_log = []
                _start_workflow(pid, message=nl_text, log_user=True)
                st.rerun()

    st.divider()
    st.subheader("③ 演示与历史项目")
    if st.button("一键加载 商场店 vs 社区店 演示", key="demo_compare"):
        demo_profile = {
            "city": sb_city,
            "business_area": sb_area_text,
            "category": sb_category,
            "brand": sb_brand,
            "store_type": "mall",
            "area_sqm": float(sb_area_sqm),
            "budget": float(sb_budget),
            "experience": sb_experience,
            "involvement": sb_involvement,
            "risk_preference": sb_risk,
        }
        _do_compare(
            demo_profile,
            [
                {"label": "商场店", "store_type": "mall", "site_id": "HZ-MALL-01", "area_sqm": float(sb_area_sqm)},
                {"label": "社区店", "store_type": "community", "site_id": "HZ-COMM-01", "area_sqm": 60.0},
            ],
            name="演示·商场店vs社区店",
        )
        st.rerun()

    ok_list, projects, _ = api("GET", "/api/projects")
    project_options = []
    if ok_list and isinstance(projects, list):
        for p in projects:
            project_options.append({"id": p.get("id"), "label": f"{p.get('name')} · {str(p.get('id'))[:8]}"})
    if project_options:
        chosen = st.selectbox("打开已有项目", project_options, format_func=lambda p: p["label"], key="open_project_select")
        if st.button("打开项目", key="open_project_btn"):
            if _load_workflow(chosen["id"]):
                st.session_state.compare = None
                st.session_state.chat_log = []
                flash(f"已打开项目 {chosen['label']}")
                st.rerun()
            else:
                flash("该项目尚无工作流记录，请先运行测算", True)
                st.rerun()

# ================================================================ 主区域
st.title("餐饮加盟选址与投资回报测算 Agent")
st.caption("位置侧数据（Mock/云睿 MCP 适配） + 确定性财务引擎 + 可追溯证据链 + 受控工作流；示例/模拟数据，不构成投资建议。")
show_flash()

if not st.session_state.project_id:
    st.info("从左侧开始：填写结构化画像创建测算、用自然语言描述需求，或一键加载“商场店 vs 社区店”演示。")
    c1, c2, c3 = st.columns(3)
    c1.markdown("**1. 双入口收集画像**\n\n结构化表单或自然语言；缺失槽位会继续追问，不会猜测后直接计算。")
    c2.markdown("**2. 位置与确定性测算**\n\n三档营收区间、一次性投入、月度成本、月净现金流、回本周期、盈亏平衡。")
    c3.markdown("**3. 证据与版本门禁**\n\n每个数字带 evidence_id；确认后才应用；支持参数调整、回退、Markdown/HTML 导出。")
    st.stop()

project_id = st.session_state.project_id
if st.session_state.workflow is None:
    _load_workflow(project_id)
workflow = st.session_state.workflow or {}
if not workflow:
    st.warning("该项目尚无可展示的工作流结果，请在左侧重新运行测算。")
    st.stop()

version = workflow.get("version") or {}
report = workflow.get("report") or {}
consistency = report.get("consistency") or {}
state = workflow.get("state") or "—"
data_source = workflow.get("data_source") or (workflow.get("site") or {}).get("data_mode") or "mock"

h1, h2, h3, h4, h5 = st.columns(5)
h1.metric("工作流状态", state)
h2.metric("当前版本", f"v{version.get('version_no')} · {version.get('status')}" if version else "—")
h3.metric("数据来源", f"{data_source}" + ("（降级）" if workflow.get("data_source_degraded") else ""))
h4.metric("报告一致性", "通过" if consistency.get("passed") else "未生成/未通过")
h5.metric("工具调用", f"{workflow.get('tool_calls_used', 0)} / {workflow.get('max_tool_calls', 0)}")
st.caption(f"项目 ID：`{project_id}` · 数据口径：示例/模拟数据（is_sample=true）· 引擎 {workflow.get('engine_version')} · 配置 {workflow.get('config_version')}")
if workflow.get("error"):
    st.error(f"工作流停止于 {state}：{workflow['error']}")
if workflow.get("data_source_degraded"):
    st.warning(f"数据来源降级：{workflow.get('degradation_reason') or 'MCP 不可用，已显式降级为 Mock 示例数据'}")

tab_chat, tab_compare, tab_finance, tab_sens, tab_evidence, tab_versions = st.tabs(
    ["💬 对话与画像", "⚖️ 候选点位对比", "💰 投资测算", "📈 敏感性与风险", "🔎 证据链", "🗂️ 版本与导出"]
)

# ================================================================ TAB 1 对话与画像
with tab_chat:
    chat_col, profile_col = st.columns([1.05, 1.0])
    with chat_col:
        st.subheader("💬 对话记录")
        if not st.session_state.chat_log:
            st.info(f"可以直接描述需求，例如：`{SAMPLE_PROMPT}`")
        chat_box = st.container(height=330, border=True)
        with chat_box:
            for message in st.session_state.chat_log[-30:]:
                with st.chat_message("user" if message.get("role") == "user" else "assistant"):
                    st.markdown(message.get("content", ""))
        if workflow.get("needs_user_input"):
            st.warning(workflow.get("message") or "还需要补充必要信息")
            if workflow.get("questions"):
                st.markdown("**待补充：**\n" + "\n".join(f"- {q}" for q in workflow["questions"]))
            with st.form("chat_followup_form"):
                followup = st.text_input("补充信息（自然语言）", value="", key="followup_text")
                sent = st.form_submit_button("发送补充信息")
            if sent and followup.strip():
                _send_message(followup.strip())
                st.rerun()
        elif state == "COLLECTING":
            st.info("当前在收集槽位阶段，请在下方输入补充信息。")
            with st.form("chat_collect_form"):
                followup = st.text_input("补充信息（自然语言）", value="", key="followup_text_collect")
                sent = st.form_submit_button("发送")
            if sent and followup.strip():
                _send_message(followup.strip())
                st.rerun()
        else:
            st.caption("当前状态已生成方案；继续对话仅在 COLLECTING 阶段用于补齐槽位。可调整右侧画像并重新测算生成新版本。")
        if workflow.get("message"):
            st.caption(f"后端消息：{workflow['message']}")

    with profile_col:
        st.subheader("🧾 画像面板")
        slots = workflow.get("slots") or {}
        profile_rows = [
            ("城市", str(slots.get("city") or "—")),
            ("商圈", str(slots.get("business_area") or "—")),
            ("品类", str(CATEGORY_LABELS.get(str(slots.get("category")), slots.get("category") or "—"))),
            ("品牌", str(slots.get("brand") or "—")),
            ("店型", str(STORE_LABELS.get(str(slots.get("store_type")), slots.get("store_type") or "—"))),
            ("面积（㎡）", str(slots.get("area_sqm") if slots.get("area_sqm") is not None else "—")),
            ("预算（元）", money(slots.get("budget"))),
            ("经营经验", str(EXPERIENCE_LABELS.get(str(slots.get("experience")), slots.get("experience") or "—"))),
            ("在店程度", str(INVOLVEMENT_LABELS.get(str(slots.get("involvement")), slots.get("involvement") or "—"))),
            ("风险偏好", str(RISK_LABELS.get(str(slots.get("risk_preference")), slots.get("risk_preference") or "—"))),
        ]
        st.dataframe(pd.DataFrame(profile_rows, columns=["画像维度", "当前值"]), hide_index=True, use_container_width=True)
        if workflow.get("defaulted_fields"):
            st.caption("以下字段使用了默认值：" + "、".join(workflow["defaulted_fields"]))
        focus = (workflow.get("scoring") or {}).get("report_focus") or []
        if focus:
            st.markdown("**画像适配的报告重点：** " + " · ".join(f"`{f}`" for f in focus))

        with st.form("profile_edit_form"):
            st.markdown("**调整画像（生成新版本前需重新测算）**")
            pf_city = st.text_input("城市", value=str(slots.get("city") or "杭州"), key="pf_city")
            pf_business = st.text_input("商圈", value=str(slots.get("business_area") or ""), key="pf_business_area")
            pf_cat = st.selectbox("品类", CATEGORY_OPTIONS, index=_idx(CATEGORY_OPTIONS, slots.get("category")), format_func=lambda x: CATEGORY_LABELS.get(x, x), key="pf_category")
            pf_brand = st.text_input("品牌（示例）", value=str(slots.get("brand") or ""), key="pf_brand")
            pf_store = st.selectbox("店型", STORE_OPTIONS, index=_idx(STORE_OPTIONS, slots.get("store_type")), format_func=lambda x: STORE_LABELS.get(x, x), key="pf_store")
            pf_area = st.number_input("面积（㎡）", min_value=10.0, max_value=5000.0, value=float(slots.get("area_sqm") or 30.0), step=5.0, key="pf_area")
            pf_budget = st.number_input("总预算（元）", min_value=10000.0, max_value=1500000.0, value=float(slots.get("budget") or 300000.0), step=10000.0, key="pf_budget")
            pf_exp = st.selectbox("经营经验", EXPERIENCE_OPTIONS, index=_idx(EXPERIENCE_OPTIONS, slots.get("experience")), format_func=lambda x: EXPERIENCE_LABELS.get(x, x), key="pf_experience")
            pf_inv = st.selectbox("在店程度", INVOLVEMENT_OPTIONS, index=_idx(INVOLVEMENT_OPTIONS, slots.get("involvement")), format_func=lambda x: INVOLVEMENT_LABELS.get(x, x), key="pf_involvement")
            pf_risk = st.selectbox("风险偏好", RISK_OPTIONS, index=_idx(RISK_OPTIONS, slots.get("risk_preference")), format_func=lambda x: RISK_LABELS.get(x, x), key="pf_risk")
            save_only = st.form_submit_button("保存画像")
            save_recalc = st.form_submit_button("保存画像并重新测算（新版本）", type="primary")
        if save_only or save_recalc:
            profile_payload = {
                "city": pf_city,
                "business_area": pf_business,
                "category": pf_cat,
                "brand": pf_brand,
                "store_type": pf_store,
                "area_sqm": float(pf_area),
                "budget": float(pf_budget),
                "experience": pf_exp,
                "involvement": pf_inv,
                "risk_preference": pf_risk,
            }
            ok_p, _, err_p = api("POST", f"/api/v2/projects/{project_id}/profile", profile_payload)
            if not ok_p:
                flash(err_p or "保存画像失败", True)
            elif save_recalc:
                _start_workflow(project_id, message=None)
                flash("画像已保存并重新测算，生成新版本（需用户确认后应用）。")
            else:
                flash("画像已保存；已确认版本不会被覆盖，重新测算后才会生成新版本。")
            st.rerun()

# ================================================================ TAB 2 候选点位对比
with tab_compare:
    st.subheader("⚖️ 候选点位对比：商场店 vs 社区店")
    st.caption("同一画像下由后端分别运行受控工作流；前端只展示后端结果。示例/模拟数据。")
    base_slots = workflow.get("slots") or _profile_defaults()
    cmp_c1, cmp_c2, cmp_c3, cmp_c4 = st.columns(4)
    cmp_mall_area = cmp_c1.number_input("商场店面积（㎡）", min_value=10.0, max_value=5000.0, value=float(base_slots.get("area_sqm") or 30.0), step=5.0, key="cmp_mall_area")
    cmp_comm_area = cmp_c2.number_input("社区店面积（㎡）", min_value=10.0, max_value=5000.0, value=60.0, step=5.0, key="cmp_comm_area")
    cmp_mall_site = cmp_c3.text_input("商场候选点位", value="HZ-MALL-01", key="cmp_mall_site")
    cmp_comm_site = cmp_c4.text_input("社区候选点位", value="HZ-COMM-01", key="cmp_comm_site")
    if st.button("按当前画像生成候选点位对比", key="cmp_run"):
        compare_profile = _profile_from_slots(base_slots)
        compare_profile["store_type"] = "mall"
        compare_profile["area_sqm"] = float(cmp_mall_area)
        _do_compare(
            compare_profile,
            [
                {"label": "商场店", "store_type": "mall", "site_id": cmp_mall_site.strip() or None, "area_sqm": float(cmp_mall_area)},
                {"label": "社区店", "store_type": "community", "site_id": cmp_comm_site.strip() or None, "area_sqm": float(cmp_comm_area)},
            ],
            name="候选点位对比",
        )
        st.rerun()

    compare = st.session_state.compare
    if compare and compare.get("candidates"):
        rows = compare["candidates"]
        st.markdown(f"**对比对象：** {compare.get('name', '')} · 配置版本 {compare.get('config_version')} · 数据来源 {compare.get('data_source')} · 示例/模拟数据")
        table_rows = []
        for row in rows:
            loc = row.get("location") or {}
            rev = row.get("revenue") or {}
            fin = row.get("finance") or {}
            score = row.get("score") or {}
            table_rows.append(
                {
                    "候选": row.get("label"),
                    "店型": row.get("store_type_label"),
                    "点位": row.get("site_id"),
                    "面积㎡": row.get("area_sqm"),
                    "客流指数": loc.get("traffic_index"),
                    "直接竞品": loc.get("direct_competitors"),
                    "需求配套": loc.get("demand_support_count"),
                    "消费等级": loc.get("consumption_level"),
                    "TGI": loc.get("max_tgi"),
                    "位置修正": loc.get("location_factor"),
                    "中性月营收": (rev.get("neutral") or {}).get("monthly_revenue"),
                    "一次性投入": fin.get("total_initial"),
                    "月净现金流": fin.get("monthly_net_cashflow"),
                    "回本周期(月)": fin.get("payback_months"),
                    "盈亏平衡单量": fin.get("breakeven_daily_orders"),
                    "综合评分": score.get("total_score"),
                    "结论": str(score.get("verdict_label") or "—"),
                    "数据来源": row.get("data_source"),
                    "一致性": "通过" if row.get("report_consistency_passed") else "未通过",
                }
            )
        st.dataframe(pd.DataFrame(table_rows), hide_index=True, use_container_width=True)

        for idx, row in enumerate(rows):
            rev = row.get("revenue") or {}
            fin = row.get("finance") or {}
            score = row.get("score") or {}
            st.markdown(f"#### {row.get('label')} · {row.get('site_name') or row.get('site_id')}")
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("中性月营收", f"{money((rev.get('neutral') or {}).get('monthly_revenue'))} 元")
            m2.metric("一次性投入", f"{money(fin.get('total_initial'))} 元")
            m3.metric("月净现金流", f"{money(fin.get('monthly_net_cashflow'))} 元")
            m4.metric("静态回本", months(fin.get("payback_months")))
            m5.metric("综合评分", f"{score.get('total_score')} 分 · {score.get('verdict_label')}")
            with st.expander(f"查看 {row.get('label')} 的位置指标与风险提示"):
                st.json(
                    {
                        "location": row.get("location"),
                        "revenue_interval": {
                            "optimistic": rev.get("optimistic"),
                            "neutral": rev.get("neutral"),
                            "pessimistic": rev.get("pessimistic"),
                            "risk_weighted_monthly_revenue": rev.get("risk_weighted_monthly_revenue"),
                        },
                        "risks": row.get("risks"),
                    }
                )
            if st.button(f"打开 {row.get('label')} 项目继续查看", key=f"open_candidate_{idx}"):
                if row.get("project_id") and _load_workflow(row["project_id"]):
                    flash(f"已打开候选项目：{row.get('label')}")
                    st.rerun()
        delta = compare.get("deltas") or {}
        st.markdown("**后端计算的候选差异（候选B - 候选A）**")
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("中性月营收差", f"{money(delta.get('neutral_monthly_revenue_diff'))} 元")
        d2.metric("月净现金流差", f"{money(delta.get('monthly_net_cashflow_diff'))} 元")
        d3.metric("回本周期差", f"{delta.get('payback_months_diff')} 个月" if delta.get("payback_months_diff") is not None else "—")
        d4.metric("综合评分差", f"{delta.get('total_score_diff')} 分" if delta.get("total_score_diff") is not None else "—")
        st.caption(delta.get("definition") or "")
    else:
        st.info("尚未生成候选点位对比。点击上方按钮或左侧“一键加载 商场店 vs 社区店 演示”。")

# ================================================================ TAB 3 投资测算
with tab_finance:
    st.subheader("💰 投资测算表（全部来自后端确定性计算）")
    finance = workflow.get("finance") or {}
    rev = workflow.get("revenue_estimate") or {}
    one_time = finance.get("one_time") or {}
    monthly = finance.get("monthly_cost") or {}
    cash = finance.get("cashflow") or {}
    breakeven = finance.get("breakeven") or {}
    budget = finance.get("budget") or {}
    if not finance:
        st.info("当前工作流尚未生成财务测算结果（请先补齐画像或查看错误提示）。")
    else:
        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric("一次性投入", f"{money(one_time.get('total'))} 元")
        k2.metric("预算缺口", f"{money(budget.get('gap'))} 元")
        k3.metric("中性月营收", f"{money((rev.get('neutral') or {}).get('monthly_revenue'))} 元")
        k4.metric("月净现金流", f"{money(cash.get('monthly_net_cashflow'))} 元")
        k5.metric("静态回本", months(cash.get("payback_months")))
        k6.metric("盈亏平衡日均单量", f"{breakeven.get('daily_orders')} 单/日")
        if not cash.get("payback_available"):
            st.error(cash.get("payback_message") or "当前假设下无法回本")
        st.caption(f"引擎版本：{workflow.get('engine_version')} · 配置版本：{workflow.get('config_version')} · 所有金额单位：人民币元（示例/模拟口径）")

        c_left, c_right = st.columns(2)
        with c_left:
            st.markdown("**一次性投入明细**")
            one_rows = [
                {"项目": item.get("label") or item.get("key"), "金额（元）": item.get("amount")}
                for item in one_time.get("items", [])
            ]
            one_rows.append({"项目": "一次性投入合计", "金额（元）": one_time.get("total")})
            one_rows.append({"项目": "其中可退保证金/押金", "金额（元）": one_time.get("recoverable_total")})
            st.dataframe(pd.DataFrame(one_rows), hide_index=True, use_container_width=True)
            st.caption(f"预算：{money(budget.get('budget'))} 元 · 剩余：{money(budget.get('remaining'))} 元 · 使用率：{budget.get('utilization')}")
        with c_right:
            st.markdown("**月度成本明细**")
            fixed_rows = [
                {"项目": item.get("label") or item.get("key"), "金额（元/月）": item.get("amount")}
                for item in monthly.get("fixed_items", [])
            ]
            fixed_rows.extend(
                [
                    {"项目": "固定成本合计（含折旧摊销）", "金额（元/月）": monthly.get("fixed_total")},
                    {"项目": "固定现金成本（不含折旧摊销）", "金额（元/月）": monthly.get("fixed_cash_total")},
                    {"项目": "食材成本", "金额（元/月）": monthly.get("cogs_cost")},
                    {"项目": "平台佣金", "金额（元/月）": monthly.get("platform_commission")},
                    {"项目": "变动成本合计", "金额（元/月）": monthly.get("variable_total")},
                    {"项目": "月度总成本", "金额（元/月）": monthly.get("total_cost")},
                ]
            )
            st.dataframe(pd.DataFrame(fixed_rows), hide_index=True, use_container_width=True)
            st.caption(f"变动成本率合计：{monthly.get('variable_ratio')} · 边际贡献率：{breakeven.get('contribution_margin_ratio')}")

        st.markdown("**位置侧营收区间（不是精确预测）**")
        rev_rows = []
        for s in rev.get("scenarios", []):
            rev_rows.append(
                {
                    "情景": s.get("label"),
                    "情景系数": s.get("multiplier"),
                    "日均单量": s.get("daily_orders"),
                    "日营业额（元）": s.get("daily_revenue"),
                    "月营业额（元）": s.get("monthly_revenue"),
                }
            )
        st.dataframe(pd.DataFrame(rev_rows), hide_index=True, use_container_width=True)
        risk_weighted = rev.get("risk_weighted") or {}
        st.caption(
            f"{rev.get('disclaimer', '')} 风险偏好（{rev.get('risk_profile')}）情景权重：{rev.get('scenario_weights')}；"
            f"风险偏好加权月营业额：{money(risk_weighted.get('monthly_revenue'))} 元（仅用于风险展示）。"
        )

        with st.expander("假设集与来源（不可变假设集，修改参数会生成新版本）", expanded=False):
            assumptions = workflow.get("assumptions") or {}
            meta = workflow.get("assumption_meta") or {}
            sources = meta.get("sources") or {}
            labels = {
                "franchise_fee": "加盟费", "deposit": "品牌保证金", "decoration": "装修", "equipment": "设备",
                "first_stock": "首批原料", "license_training": "证照/培训", "opening_marketing": "开业营销",
                "transfer_fee": "转让费", "rent_deposit": "房租押金", "working_capital": "流动资金",
                "monthly_rent": "月租金", "monthly_labor": "月人工", "monthly_utilities": "月水电",
                "monthly_misc": "月杂费及物业", "monthly_depreciation": "月折旧摊销", "monthly_management_fee": "月管理费",
                "monthly_marketing": "月营销", "cogs_ratio": "食材成本率", "platform_fee_ratio": "平台佣金率",
                "avg_ticket": "客单价", "daily_orders": "日均单量", "operating_days": "月营业天数",
            }
            a_rows = [
                {"参数": labels.get(k, k), "字段": k, "值": v, "来源": _badge(sources.get(k, "assumption"))}
                for k, v in assumptions.items()
            ]
            st.dataframe(pd.DataFrame(a_rows), hide_index=True, use_container_width=True)
            st.caption(f"口径：{meta.get('caliber', '')}")
            if meta.get("applied_overrides"):
                st.info(f"本版本显式覆盖参数：{meta['applied_overrides']}（来源标记为 user）")
            if meta.get("notes"):
                st.write(" · ".join(str(n) for n in meta["notes"]))
        with st.expander("计算公式与输入引用（可审计）", expanded=False):
            formulas = (workflow.get("calculation") or {}).get("formula") or []
            st.code("\n".join(f"{f.get('key')} = {f.get('expression')} = {f.get('value')}" for f in formulas) or "—", language="text")
            st.caption(f"CalculationResult 引用证据数：{len((workflow.get('calculation') or {}).get('refs') or {})}")

# ================================================================ TAB 4 敏感性与风险
with tab_sens:
    st.subheader("📈 三情景财务、单因子扰动与动态风险提示")
    scenario_fin = workflow.get("scenario_financials") or []
    if scenario_fin:
        st.markdown("**乐观 / 中性 / 悲观 三情景财务结果**")
        scen_rows = [
            {
                "情景": s.get("label"),
                "情景系数": s.get("multiplier"),
                "日均单量": s.get("daily_orders"),
                "月营业额（元）": s.get("monthly_revenue"),
                "月净现金流（元）": s.get("monthly_net_cashflow"),
                "月会计利润（元）": s.get("monthly_accounting_profit"),
                "回本周期": str(s.get("payback_months")) if s.get("payback_available") else str(s.get("payback_message") or "当前假设下无法回本"),
            }
            for s in scenario_fin
        ]
        st.dataframe(pd.DataFrame(scen_rows), hide_index=True, use_container_width=True)
    else:
        st.info("当前版本没有三情景财务结果。")

    sensitivity = workflow.get("sensitivity") or {}
    items = sensitivity.get("items") or []
    if items:
        st.markdown("**单因子扰动（确定性重算，不是概率预测）**")
        sens_rows = [
            {
                "扰动": it.get("label"),
                "新值": it.get("new_value"),
                "新月净现金流": it.get("new_monthly_net_cashflow"),
                "现金流变动": it.get("delta_monthly_net_cashflow"),
                "新回本周期": str(it.get("new_payback_months")) if it.get("new_payback_available") else "当前假设下无法回本",
                "回本变动": str(it.get("delta_payback_months") if it.get("delta_payback_months") is not None else "—"),
                "新评分": it.get("new_total_score"),
                "评分变动": it.get("delta_total_score"),
                "解释": it.get("explanation"),
            }
            for it in items
        ]
        st.dataframe(pd.DataFrame(sens_rows), hide_index=True, use_container_width=True)
        cf = sensitivity.get("counterfactual") or {}
        if cf:
            st.info(cf.get("explanation") or "")
            c1, c2, c3 = st.columns(3)
            c1.metric("反事实后评分", f"{cf.get('new_total_score')} 分", delta=f"{cf.get('delta_total_score')} 分")
            c2.metric("反事实后回本", months(cf.get("new_payback_months")), delta=f"{cf.get('delta_payback_months')} 个月" if cf.get("delta_payback_months") is not None else None)
            c3.metric("反事实后月净现金流", f"{money(cf.get('new_monthly_net_cashflow'))} 元")
        st.caption(sensitivity.get("note") or "")
    else:
        st.info("当前版本没有敏感性分析结果。")

    st.markdown("**动态风险提示（基于本次测算结果生成）**")
    risks = report.get("risks") or []
    if risks:
        for risk in risks:
            st.warning(str(risk).lstrip("- ").strip())
    else:
        st.info("当前没有触发风险提示；仍请以真实租金合同与实地核验为准。")
    scoring = workflow.get("scoring") or {}
    if scoring.get("rationale"):
        st.markdown("**评分判定依据**")
        for line in scoring["rationale"]:
            st.write(f"- {line}")
    if scoring.get("report_focus"):
        st.caption("画像适配报告重点：" + " · ".join(scoring["report_focus"]))
    st.info("以上为辅助测算与动态风险提示，不构成投资建议，不代替用户作出投资决策。")

# ================================================================ TAB 5 证据链
with tab_evidence:
    st.subheader("🔎 证据链：点击关键数字展开 evidence_id、来源、工具、参数、口径、时间")
    version_no = version.get("version_no")
    if not version_no:
        st.info("当前尚无版本与证据。请先补齐画像并运行工作流。")
    else:
        payload = _report_payload(project_id, int(version_no))
        if not payload:
            st.info("尚未取得该版本的报告与证据。")
        else:
            evidence_list = payload.get("evidence") or []
            report_payload = payload.get("report") or {}
            cons = report_payload.get("consistency") or {}
            e1, e2, e3, e4 = st.columns(4)
            e1.metric("数字一致性", "通过" if cons.get("passed") else "未通过")
            e2.metric("检查数字数", cons.get("checked_count"))
            e3.metric("引用证据数", cons.get("cited_evidence_id_count"))
            e4.metric("未匹配数字", len(cons.get("unmatched") or []))
            st.caption(f"证据总数：{len(evidence_list)} · 来源徽标：" + " ".join(SOURCE_BADGES.values()))

            by_key = {str(ev.get("key")): ev for ev in evidence_list}
            st.markdown("**关键数字（点击展开证据详情）**")
            for key, label in KEY_EVIDENCE:
                ev = by_key.get(key)
                if not ev:
                    continue
                value_text = ev.get("value_text") or money(ev.get("value_num"))
                unit = ev.get("unit") or ""
                with st.expander(f"{label}：{value_text} {unit} · {ev.get('evidence_id')} · {_badge(ev.get('source'))}"):
                    st.markdown(
                        f"- **evidence_id**：`{ev.get('evidence_id')}`\n"
                        f"- **指标 key**：`{ev.get('key')}`\n"
                        f"- **数值**：{value_text} {unit}\n"
                        f"- **来源**：{_badge(ev.get('source'))}（{ev.get('source')}）\n"
                        f"- **工具/来源名**：{ev.get('tool') or '—'} / {ev.get('source_name') or '—'}\n"
                        f"- **口径**：{ev.get('caliber') or '—'}\n"
                        f"- **时间**：{ev.get('retrieved_at') or ev.get('as_of') or '—'}\n"
                        f"- **置信度**：{ev.get('confidence')} · 示例数据：{ev.get('is_sample')}\n"
                        f"- **血缘**：{', '.join(ev.get('lineage') or []) or '—'}"
                    )
                    st.json({"params": ev.get("params") or {}, "raw_result_ref": ev.get("raw_result_ref")})

            st.markdown("**全部证据（筛选与展开）**")
            f1, f2 = st.columns([1, 2])
            source_filter = f1.multiselect("按来源筛选", ["user", "mock", "mcp", "assumption", "computed"], key="ev_source_filter")
            keyword = f2.text_input("按指标/标签/口径搜索", value="", key="ev_keyword")
            filtered = []
            for ev in evidence_list:
                if source_filter and ev.get("source") not in source_filter:
                    continue
                haystack = f"{ev.get('key')} {ev.get('label')} {ev.get('caliber')} {ev.get('evidence_id')}"
                if keyword.strip() and keyword.strip().lower() not in haystack.lower():
                    continue
                filtered.append(ev)
            ev_rows = [
                {
                    "evidence_id": ev.get("evidence_id"),
                    "指标": ev.get("label"),
                    "key": ev.get("key"),
                    "来源": _badge(ev.get("source")),
                    "数值": ev.get("value_text") or money(ev.get("value_num")),
                    "单位": ev.get("unit"),
                    "工具": str(ev.get("tool") or "—"),
                    "口径": ev.get("caliber"),
                    "时间": ev.get("retrieved_at") or ev.get("as_of"),
                    "置信度": ev.get("confidence"),
                }
                for ev in filtered
            ]
            st.dataframe(pd.DataFrame(ev_rows), hide_index=True, use_container_width=True)
            if filtered:
                ev_by_id = {str(ev.get("evidence_id")): ev for ev in filtered}
                selected_id = st.selectbox(
                    "选择证据查看完整字段",
                    list(ev_by_id.keys()),
                    format_func=lambda eid: f"{eid} · {ev_by_id[eid].get('label')} · {_badge(ev_by_id[eid].get('source'))}",
                    key="ev_selected",
                )
                ev = ev_by_id[selected_id]
                st.markdown(
                    f"**证据详情 `{selected_id}`**：{ev.get('label')} = {ev.get('value_text') or money(ev.get('value_num'))} {ev.get('unit') or ''}  \n"
                    f"来源 {_badge(ev.get('source'))} · 工具 {ev.get('tool') or '—'} · 时间 {ev.get('retrieved_at') or ev.get('as_of') or '—'} · 置信度 {ev.get('confidence')}  \n"
                    f"口径：{ev.get('caliber') or '—'}  \n"
                    f"血缘：{', '.join(ev.get('lineage') or []) or '—'}"
                )
                st.json({"evidence_id": ev.get("evidence_id"), "key": ev.get("key"), "params": ev.get("params") or {}, "raw_result_ref": ev.get("raw_result_ref"), "lineage": ev.get("lineage") or []})

# ================================================================ TAB 6 版本与导出
with tab_versions:
    st.subheader("🗂️ 版本历史、确认应用、回退与报告导出")
    versions = _versions(project_id)
    st.caption("版本状态：draft / pending_confirm / confirmed / archived；未携带 confirmed=true 的确认、归档、回退会被后端拒绝（409）。")
    if versions:
        ver_rows = []
        for v in versions:
            summary = v.get("result_summary") or {}
            ver_rows.append(
                {
                    "版本": f"v{v.get('version_no')}",
                    "状态": v.get("status"),
                    "创建时间": v.get("created_at"),
                    "确认时间": v.get("confirmed_at"),
                    "假设集": v.get("assumption_set_id"),
                    "一次性投入": summary.get("total_initial"),
                    "月净现金流": summary.get("monthly_net_cashflow"),
                    "回本周期": str(summary.get("payback_months")) if summary.get("payback_available") else "当前假设下无法回本",
                    "综合评分": summary.get("total_score"),
                    "结论": str(summary.get("verdict_label") or "—"),
                    "报告一致性": str((v.get("report_consistency") or {}).get("passed")),
                }
            )
        st.dataframe(pd.DataFrame(ver_rows), hide_index=True, use_container_width=True)

        if len(versions) >= 2:
            st.markdown("**版本对比（后端 result_summary）**")
            nums = [int(v["version_no"]) for v in versions]
            vc1, vc2 = st.columns(2)
            left_no = vc1.selectbox("基准版本 A", nums, index=min(1, len(nums) - 1), format_func=lambda n: f"v{n}", key="ver_cmp_a")
            right_no = vc2.selectbox("对比版本 B", nums, index=0, format_func=lambda n: f"v{n}", key="ver_cmp_b")
            left = next(v for v in versions if int(v["version_no"]) == int(left_no))
            right = next(v for v in versions if int(v["version_no"]) == int(right_no))
            ls = left.get("result_summary") or {}
            rs = right.get("result_summary") or {}
            cmp_rows = [
                {"指标": "状态", f"v{left_no}": str(left.get("status")), f"v{right_no}": str(right.get("status"))},
                {"指标": "一次性投入（元）", f"v{left_no}": str(ls.get("total_initial")), f"v{right_no}": str(rs.get("total_initial"))},
                {"指标": "月净现金流（元）", f"v{left_no}": str(ls.get("monthly_net_cashflow")), f"v{right_no}": str(rs.get("monthly_net_cashflow"))},
                {"指标": "回本周期（月）", f"v{left_no}": str(ls.get("payback_months")) if ls.get("payback_available") else "无法回本", f"v{right_no}": str(rs.get("payback_months")) if rs.get("payback_available") else "无法回本"},
                {"指标": "综合评分", f"v{left_no}": str(ls.get("total_score")), f"v{right_no}": str(rs.get("total_score"))},
                {"指标": "结论", f"v{left_no}": str(ls.get("verdict_label")), f"v{right_no}": str(rs.get("verdict_label"))},
            ]
            st.dataframe(pd.DataFrame(cmp_rows), hide_index=True, use_container_width=True)
    else:
        st.info("尚无版本记录。")

    st.divider()
    st.markdown("**参数调整并重新计算（生成新版本，不覆盖历史与已确认版本）**")
    overrides = {}
    o1, o2, o3, o4, o5, o6 = st.columns(6)
    ov_rent = o1.number_input("月租金覆盖（0=不覆盖）", min_value=0.0, value=0.0, step=500.0, key="ov_rent")
    ov_ticket = o2.number_input("客单价覆盖（0=不覆盖）", min_value=0.0, value=0.0, step=1.0, key="ov_ticket")
    ov_orders = o3.number_input("日均单量覆盖（0=不覆盖）", min_value=0.0, value=0.0, step=5.0, key="ov_orders")
    ov_labor = o4.number_input("月人工覆盖（0=不覆盖）", min_value=0.0, value=0.0, step=500.0, key="ov_labor")
    ov_wc = o5.number_input("流动资金覆盖（0=不覆盖）", min_value=0.0, value=0.0, step=5000.0, key="ov_wc")
    ov_cogs = o6.number_input("食材成本率覆盖（0=不覆盖，例 0.36）", min_value=0.0, max_value=0.95, value=0.0, step=0.01, format="%.2f", key="ov_cogs")
    for key, value in (("monthly_rent", ov_rent), ("avg_ticket", ov_ticket), ("daily_orders", ov_orders), ("monthly_labor", ov_labor), ("working_capital", ov_wc), ("cogs_ratio", ov_cogs)):
        if float(value) > 0:
            overrides[key] = float(value)
    if st.button("按调整参数重新计算并保存为新版本", type="primary", key="recalc_version"):
        body = _start_workflow(project_id, overrides=overrides)
        if body:
            flash(f"已按参数重新计算，生成新版本 v{(body.get('version') or {}).get('version_no')}（待确认）。")
        st.rerun()

    st.divider()
    st.markdown("**确认应用 / 归档 / 回退**")
    cur_status = version.get("status")
    b1, b2, b3, b4 = st.columns(4)
    if cur_status == "pending_confirm":
        if b1.button("✅ 确认并应用当前版本", type="primary", key="confirm_apply"):
            ok, res, err = api("POST", f"/api/v2/projects/{project_id}/confirm", {"confirmed": True, "reason": "产品页用户确认"})
            if not ok:
                flash(err or "确认失败", True)
            else:
                if res.get("workflow"):
                    st.session_state.workflow = res["workflow"]
                else:
                    _load_workflow(project_id)
                st.session_state.evidence_cache = {}
                flash(res.get("message") or "版本已确认应用")
            st.rerun()
    else:
        b1.caption(f"当前版本状态：{cur_status}（仅 pending_confirm 可确认）")
    if cur_status == "confirmed":
        if b2.button("🗄️ 归档当前已确认版本", key="archive_apply"):
            ok, res, err = api("POST", f"/api/v2/projects/{project_id}/archive", {"confirmed": True, "reason": "产品页用户归档"})
            if not ok:
                flash(err or "归档失败", True)
            else:
                if res.get("workflow"):
                    st.session_state.workflow = res["workflow"]
                else:
                    _load_workflow(project_id)
                flash(res.get("message") or "版本已归档")
            st.rerun()
    else:
        b2.caption("仅 confirmed 版本可归档")

    rollback_choices = [int(v["version_no"]) for v in versions if v.get("status") in ("confirmed", "archived")]
    if rollback_choices:
        target_rb = b3.selectbox("回退目标历史版本", rollback_choices, format_func=lambda n: f"v{n}", key="rollback_target")
        if b4.button(f"⏪ 回退到 v{target_rb}（生成新版本）", key="rollback_apply"):
            ok, res, err = api(
                "POST",
                f"/api/v2/projects/{project_id}/rollback",
                {"version_ref": str(target_rb), "confirmed": True, "reason": "产品页用户回退"},
            )
            if not ok:
                flash(err or "回退失败", True)
            else:
                st.session_state.evidence_cache = {}
                flash(res.get("message") or "回退完成，已创建新的已确认版本")
            st.rerun()
    else:
        b3.caption("暂无可回退的历史版本")

    st.divider()
    st.markdown("**报告导出（Markdown / HTML，含候选对比与证据附录）**")
    export_ver_no = version.get("version_no")
    if not export_ver_no:
        st.info("当前版本尚未生成报告，暂不可导出。")
    else:
        compare = st.session_state.compare
        peer_options = [
            {"id": c.get("project_id"), "label": f"{c.get('label')} · {str(c.get('project_id'))[:8]}"}
            for c in (compare or {}).get("candidates", [])
            if c.get("project_id") and c.get("project_id") != project_id
        ]
        peer_choice = None
        if peer_options:
            peer_choice = st.selectbox("附带候选点位对比（可选）", peer_options, format_func=lambda p: p["label"], key="export_peer")
        include_compare = bool(peer_choice) and st.checkbox("导出时附带候选点位对比章节", value=True, key="export_include_compare")
        x1, x2 = st.columns(2)
        export_req = None
        if x1.button("⬇️ 生成 Markdown 报告", key="export_md_btn"):
            export_req = "markdown"
        if x2.button("⬇️ 生成 HTML 报告", key="export_html_btn"):
            export_req = "html"
        if export_req:
            params = {"format": export_req}
            if include_compare and peer_choice:
                params["compare_project_id"] = peer_choice["id"]
            ok, res, err = api("GET", f"/api/v2/projects/{project_id}/reports/{export_ver_no}/export", params=params)
            if not ok:
                flash(err or "导出失败", True)
            else:
                st.session_state.export_cache = res
                flash(f"已生成 {res.get('filename')}（后端导出，证据 {res.get('evidence_count')} 条）")
            st.rerun()
        export_cache = st.session_state.export_cache
        if export_cache:
            st.success(
                f"导出文件：{export_cache.get('filename')} · 格式：{export_cache.get('format')} · "
                f"证据 {export_cache.get('evidence_count')} 条 · 候选对比：{'已包含' if export_cache.get('compare_included') else '未包含'}"
            )
            st.download_button(
                "下载报告",
                data=str(export_cache.get("content") or ""),
                file_name=str(export_cache.get("filename") or "report.md"),
                mime=str(export_cache.get("media_type") or "text/plain"),
                key="download_export_btn",
            )
            st.caption(export_cache.get("disclaimer") or "")
        with st.expander("预览当前版本 Markdown 报告", expanded=False):
            st.markdown(report.get("markdown") or "当前版本尚未生成报告。")
