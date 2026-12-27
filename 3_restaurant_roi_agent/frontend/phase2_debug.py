"""阶段二最小调试页：受控工作流 / 营收区间 / 确定性财务 / 敏感性 / 证据报告 / 版本确认与回滚。

启动后端后运行：streamlit run frontend/phase2_debug.py
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import httpx
import pandas as pd
import streamlit as st

st.set_page_config(page_title="阶段二工作流调试", page_icon="🧭", layout="wide")
DEFAULT_API = os.getenv("RESTAURANT_API_URL", "http://127.0.0.1:8080")
if "p2_api" not in st.session_state:
    st.session_state.p2_api = DEFAULT_API
if "p2_project_id" not in st.session_state:
    st.session_state.p2_project_id = None


def _trust_env(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host not in {"127.0.0.1", "localhost", "::1"}


def api(method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[bool, Any, str | None]:
    url = f"{st.session_state.p2_api.rstrip('/')}{path}"
    try:
        with httpx.Client(timeout=120.0, trust_env=_trust_env(url)) as client:
            resp = client.request(method, url, json=payload)
    except httpx.HTTPError as exc:
        return False, None, f"无法连接后端 {url}：{exc}"
    if resp.status_code >= 400:
        message = resp.text[:300]
        try:
            detail = resp.json().get("detail")
            if isinstance(detail, dict):
                message = detail.get("message") or str(detail)
        except Exception:  # noqa: BLE001
            pass
        return False, None, f"HTTP {resp.status_code}：{message}"
    return True, resp.json() if resp.content else None, None


def _show_result(ok: bool, body: Any, error: str | None) -> None:
    if not ok:
        st.error(error or "请求失败")
    else:
        st.session_state.p2_workflow = body
        version = body.get("version") if isinstance(body, dict) else None
        if version:
            st.session_state.p2_version_no = version["version_no"]


def _run_workflow(project_id: str, overrides: dict[str, Any] | None = None) -> None:
    ok, body, err = api(
        "POST",
        f"/api/v2/projects/{project_id}/workflow/start",
        {"assumptions_override": overrides or {}},
    )
    _show_result(ok, body, err)


def _load_latest(project_id: str) -> None:
    ok, body, err = api("GET", f"/api/v2/projects/{project_id}/workflow")
    if ok:
        st.session_state.p2_workflow = body
    else:
        st.info(err)


st.title("🧭 阶段二：受控 Agent 工作流调试页")
st.caption("示例/模拟数据 + 确定性计算；所有数字带 evidence_id，不构成投资建议。确认/归档/回滚必须显式点击按钮。")

with st.sidebar:
    st.subheader("后端")
    st.session_state.p2_api = st.text_input("API 地址", value=st.session_state.p2_api)
    st.subheader("新建项目并运行工作流")
    city = st.text_input("城市", value="杭州")
    category = st.selectbox("品类", ["tea", "coffee", "fastfood", "bakery", "hotpot", "snack"])
    store_type = st.selectbox("店型", ["mall", "community", "street"])
    area_sqm = st.number_input("面积（㎡）", min_value=10.0, max_value=5000.0, value=30.0, step=5.0)
    budget = st.number_input("预算（元）", min_value=10000.0, max_value=1500000.0, value=300000.0, step=10000.0)
    experience = st.selectbox("经验", ["first_timer", "some", "experienced"])
    involvement = st.selectbox("在店程度", ["full_time", "partial", "investor"])
    risk = st.selectbox("风险偏好", ["conservative", "balanced", "aggressive"])
    site_id = st.text_input("指定点位（可空）", value="HZ-MALL-01" if store_type == "mall" else "HZ-COMM-01")
    if st.button("创建项目并运行工作流", type="primary", key="p2_create_run"):
        ok, created, err = api(
            "POST",
            "/api/v2/projects",
            {
                "name": f"调试·{city}{store_type}",
                "profile": {
                    "city": city,
                    "category": category,
                    "store_type": store_type,
                    "area_sqm": area_sqm,
                    "budget": budget,
                    "experience": experience,
                    "involvement": involvement,
                    "risk_preference": risk,
                    "brand": "调试品牌（示例）",
                },
            },
        )
        if not ok:
            st.error(err)
        else:
            pid = created["project_id"]
            st.session_state.p2_project_id = pid
            ok2, body, err2 = api(
                "POST",
                f"/api/v2/projects/{pid}/workflow/start",
                {"site_id": site_id or None},
            )
            _show_result(ok2, body, err2)
            if ok2:
                st.rerun()

project_id = st.session_state.p2_project_id
if not project_id:
    st.info("在左侧填写画像并点击「创建项目并运行工作流」。")
    st.stop()

if not st.session_state.get("p2_workflow"):
    _load_latest(project_id)
body = st.session_state.get("p2_workflow") or {}

top1, top2, top3, top4 = st.columns([2, 1, 1, 1])
top1.code(project_id, language=None)
if top2.button("刷新", key="p2_refresh"):
    _load_latest(project_id)
    st.rerun()
if top3.button("重新运行（新版本）", key="p2_rerun"):
    _run_workflow(project_id)
    st.rerun()
rent_override = st.number_input("下一版本覆盖月租金（0=不覆盖）", min_value=0.0, value=0.0, step=500.0)
if st.button("按覆盖参数生成新版本", key="p2_override"):
    _run_workflow(project_id, {"monthly_rent": rent_override} if rent_override > 0 else {})

state = body.get("state") or "—"
if body.get("error"):
    st.error(f"状态 {state}：{body['error']}")
elif state == "REVIEWING":
    st.warning("状态 REVIEWING：版本 pending_confirm，等待用户显式确认后才会应用。")
elif state == "CONFIRMED":
    st.success("状态 CONFIRMED：版本已确认应用。")
elif state == "ARCHIVED":
    st.info("状态 ARCHIVED：版本已归档，历史保留，可通过回退恢复。")
else:
    st.info(f"状态：{state}")

if body.get("needs_user_input"):
    st.warning(body.get("message") or "需要补充信息")
    with st.form("p2_msg_form"):
        reply = st.text_input("补充信息", value="")
        submitted = st.form_submit_button("发送")
    if submitted and reply:
        ok, res, err = api("POST", f"/api/v2/projects/{project_id}/workflow/message", {"message": reply})
        _show_result(ok, res, err)
        st.rerun()

c1, c2, c3, c4, c5 = st.columns(5)
version = body.get("version") or {}
c1.metric("状态", state)
c2.metric("版本", f"v{version.get('version_no')} · {version.get('status')}" if version else "—")
c3.metric("数据来源", "mock" + ("（降级）" if body.get("data_source_degraded") else ""))
fin = body.get("finance") or {}
cash = fin.get("cashflow") or {}
c4.metric("月净现金流", f"{cash.get('monthly_net_cashflow', 0):,.2f} 元")
c5.metric("静态回本", f"{cash.get('payback_months')} 个月" if cash.get("payback_months") is not None else "当前假设下无法回本")
if body.get("data_source_degraded"):
    st.warning(f"数据来源降级：{body.get('degradation_reason')}")

if body.get("needs_confirmation"):
    b1, b2, b3 = st.columns([1, 2, 2])
    if b1.button("✅ 确认并应用当前版本", type="primary", key="p2_confirm"):
        ok, res, err = api("POST", f"/api/v2/projects/{project_id}/confirm", {"confirmed": True, "reason": "调试页确认"})
        if ok:
            st.session_state.p2_workflow = res.get("workflow") or body
            st.rerun()
        st.error(err)
    versions = (api("GET", f"/api/v2/projects/{project_id}/versions")[1] or {}).get("versions", [])
    choices = [v["version_no"] for v in versions if v["status"] in ("confirmed", "archived")]
    target = b2.selectbox("回退目标版本", choices, key="p2_rb_target") if choices else None
    if target is not None and b3.button(f"⏪ 回退到 v{target}（生成新版本）", key="p2_rollback"):
        ok, res, err = api(
            "POST",
            f"/api/v2/projects/{project_id}/rollback",
            {"version_ref": str(target), "confirmed": True, "reason": "调试页回退"},
        )
        if ok:
            _load_latest(project_id)
            st.rerun()
        st.error(err)
if version and version.get("status") == "confirmed":
    if st.button("🗄️ 归档当前已确认版本", key="p2_archive"):
        ok, res, err = api(
            "POST", f"/api/v2/projects/{project_id}/archive", {"confirmed": True, "reason": "调试页归档"}
        )
        if ok and res.get("workflow"):
            st.session_state.p2_workflow = res["workflow"]
            st.rerun()
        st.error(err)

rev = body.get("revenue_estimate") or {}
if rev:
    st.subheader("位置侧营收区间（不是精确预测）")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "情景": s["label"],
                    "情景系数": s["multiplier"],
                    "日均单量": s["daily_orders"],
                    "日均营收": s["daily_revenue"],
                    "月营收": s["monthly_revenue"],
                }
                for s in rev.get("scenarios", [])
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )
    st.caption(rev.get("disclaimer", ""))

if fin:
    st.subheader("确定性财务与评分")
    f1, f2, f3, f4 = st.columns(4)
    f1.metric("一次性投入", f"{fin['one_time']['total']:,.2f} 元", delta=f"预算缺口 {fin['budget']['gap']:,.2f} 元", delta_color="off")
    f2.metric("盈亏平衡日均单量", f"{fin['breakeven']['daily_orders']:,.2f} 单/日")
    scoring = body.get("scoring") or {}
    f3.metric("综合评分", f"{scoring.get('total_score')} 分")
    f4.metric("结论", scoring.get("verdict_label", "—"))
    for text in scoring.get("rationale", []):
        st.write(f"- {text}")

sens = body.get("sensitivity") or {}
if sens.get("items"):
    st.subheader("单因子敏感性")
    st.dataframe(pd.DataFrame(sens["items"]), use_container_width=True, hide_index=True)
    cf = sens.get("counterfactual") or {}
    if cf:
        st.info(cf.get("explanation", ""))

report = body.get("report") or {}
if report:
    st.subheader("报告与数字一致性")
    cons = report.get("consistency", {})
    st.success(
        f"一致性校验：{'通过' if cons.get('passed') else '未通过'}；检查数字 {cons.get('checked_count')} 个，"
        f"引用证据 {cons.get('cited_evidence_id_count')} 个，未匹配 {len(cons.get('unmatched', []))} 个。"
    )
    with st.expander("查看完整 Markdown 报告"):
        st.markdown(report.get("markdown", ""))
    if version.get("version_no"):
        ok, rep, err = api("GET", f"/api/v2/projects/{project_id}/reports/{version['version_no']}")
        if ok and rep.get("evidence"):
            with st.expander(f"查看证据链（{len(rep['evidence'])} 条）"):
                st.dataframe(
                    pd.DataFrame(rep["evidence"])[
                        ["evidence_id", "key", "label", "source", "value_num", "value_text", "unit", "caliber"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
        elif err:
            st.warning(err)
