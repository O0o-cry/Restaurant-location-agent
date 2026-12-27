# 阶段三最终验收报告：Streamlit 产品化 + 报告导出 + 画像适配 + 评测与文档

- 验收日期：2026-12-26
- 验收对象：`3_restaurant_roi_agent/`
- 配置版本：`2026.12-v1`；引擎版本：`2.0.0`
- 结论：**阶段三验收项全部落地并通过自动化与运行验证**。全量 `pytest` **83 passed**；golden set **10/10 通过（100.0%）**；`scripts/demo_stage3.py` 完成候选对比、Markdown/HTML 导出、参数调整新版本、确认与回退；Streamlit 产品页通过真实 uvicorn + Streamlit AppTest 交互验证（结构化创建、自然语言入口、候选对比、确认、参数重算、回退、导出均无异常）。已知限制见第 7 节。

---

## 1. 变更摘要

### 1.1 新增/重写

| 类别 | 文件 | 说明 |
|---|---|---|
| Streamlit 产品页 | `frontend/streamlit_app.py`（重写为阶段三主入口） | 双入口（结构化画像表单 + 自然语言）、画像面板、候选点位对比、投资测算表、敏感性与动态风险、证据链展开、版本历史/对比/确认/回退/导出；只调用 FastAPI，不直连数据库、不做财务计算 |
| 候选对比后端 | `src/restaurant_roi/comparison_v2.py`、`POST /api/v2/compare` | 同一画像下后端分别运行 2–4 个候选点位（默认商场店 vs 社区店）；返回位置指标、三档营收、投入/现金流/回本/盈亏平衡/评分/风险/一致性及后端差异（候选B − 候选A） |
| 报告导出 | `src/restaurant_roi/report_export.py`、`GET /api/v2/projects/{id}/reports/{version}/export?format=markdown\|html&compare_project_id=...` | 后端生成 Markdown / HTML；追加候选点位对比、证据附录（evidence_id/指标/来源/数值/单位/工具/参数/口径/时间/置信度/血缘）、口径与决策声明；轻量 Markdown→HTML 渲染并转义动态文本 |
| 证据字段增强 | `src/restaurant_roi/workflow_v2.py` | 报告证据响应补充 `tool / params / retrieved_at / raw_result_ref / source_name / source_type / as_of`；工作流响应补充 `scenario_financials` |
| 画像适配 | `src/restaurant_roi/data/engine_config.json`、`revenue_estimator.py`、`calculation_graph.py` | 报告重点文案按画像调整：预算有限新手（总投入/回本周期/现金流安全垫）、有经验经营者（营收上限/盈亏平衡单量/点位差异）、托管型（人工成本/管理费/托管成本/回报稳定性）、保守型（悲观情景/最坏现金流/保守阈值）；新增风险偏好情景权重（保守 0.40 / 稳健 0.25 / 进取 0.20），报告与证据新增“悲观情景权重”“风险偏好加权日均单量/月营业额”；修复保守型动态风险提示未触发的问题 |
| 结构化日志 | `src/restaurant_roi/workflow_v2.py`、`tool_registry.py` | 新增 `tool_call`、`workflow_run_completed`、`data_source_degraded` 结构化事件：trace_id、工具、状态、项目、耗时、token（当前 `token_usage_available=false`）、降级原因 |
| Golden set 评测 | `evaluation/golden_set.json`、`src/restaurant_roi/evaluation.py`、`scripts/run_eval.py` | 10 个画像覆盖杭州/成都、商场/社区/街边店、预算 15 万–120 万、经验/在店程度/风险偏好全组合；校验期望投入区间、回本区间、必须触发风险关键词、结论、悲观情景权重、报告重点、报告一致性与 Mock 来源；输出通过率与 JSON 明细 |
| 阶段三演示脚本 | `scripts/demo_stage3.py` | 候选对比 → 带对比与证据附录的 Markdown/HTML 导出 → 确认 v1 → 月租覆盖 18000 生成 v2 → 确认 v2（v1 归档）→ 回退 v1 生成 v3；输出到 `demo_outputs/` |
| 测试 | `tests/test_stage3.py`（5 项） | 候选对比与画像适配、Markdown/HTML 导出与证据附录、HTML 转义、golden set 全通过、结构化日志字段与降级事件 |
| 文档 | `README.md`、`RUNBOOK.md`、`docs/manual_db_setup.md`、`DEMO_SCRIPT.md`、`SECURITY.md`、`docs/PHASE3_ACCEPTANCE.md` | 架构图/启动/环境变量/Mock↔MCP 切换；故障排查与数据库初始化/重置；SQLite/可选 PostgreSQL 手动教程；3–5 分钟演示脚本；安全与决策声明；本验收报告 |
| 演示产物 | `demo_outputs/阶段三_商场店_vs_社区店_报告.md`、`.html`、`阶段三_演示摘要.json`、`eval_results.json` | 本次实际运行生成 |

### 1.2 兼容性

- 阶段一/二 `/api/v2` 与 `/api/*` 路由、数据库 13 表、阶段二 14 项测试全部保持通过；阶段二最小调试页 `frontend/phase2_debug.py` 保留。
- `ProfileIn` 增补可选字段 `business_area`（商圈），不破坏旧请求；未做数据库结构变更，未执行破坏性迁移。
- 前端主入口由阶段一页面升级为阶段三产品页（原阶段一交互能力由 `/api/v2` 产品页覆盖）。

---

## 2. 功能清单与验收对照

| 验收要求 | 结果 | 实现/证据 |
|---|---|---|
| Streamlit 可启动，完成完整演示流程 | ✅ | `frontend/streamlit_app.py` 编译通过；真实 uvicorn + AppTest：创建项目→REVIEWING→确认→参数重算→回退→导出全链路无异常 |
| 对话区自然语言 + 结构化画像表单双入口 | ✅ | 侧边栏表单「用表单创建并测算」；「自然语言入口」输入示例句后工作流 `REVIEWING`，槽位抽取为杭州/茶饮/商场店/30㎡/30 万/保守型；缺失槽位由 COLLECTING 追问 |
| 画像面板：预算/经验/在店程度/风险偏好/城市商圈/品类品牌/店型面积 | ✅ | 侧边栏表单 + 「对话与画像」页画像表格与可编辑画像表单（保存 / 保存并重新测算生成新版本） |
| 候选点位对比：商场店 vs 社区店，位置指标/营收区间/评分/回本/盈亏平衡 | ✅ | `POST /api/v2/compare` + 产品页「候选点位对比」表、候选卡片、后端差异；测试断言两候选位置指标与财务指标差异 |
| 投资测算表：一次性投入、月度成本、月营收、月净现金流 | ✅ | 「投资测算」页展示 10 项投入、固定/变动成本、三档营收区间、月净现金流/回本/盈亏平衡、假设集来源与公式；全部来自 `workflow.finance` 等后端字段 |
| 敏感性分析：乐观/中性/悲观 + 单因子扰动表 | ✅ | 「敏感性与风险」页三情景财务表（`scenario_financials`）+ 7 项单因子扰动 + 反事实 |
| 证据面板：点击数字展开 evidence_id、来源、工具、参数、口径、时间 | ✅ | 「证据链」页关键数字 expander + 全部证据筛选/搜索/详情；后端证据响应含 tool/params/retrieved_at/raw_result_ref/lineage；测试覆盖字段完整性 |
| 版本历史：保存、对比、回退、用户确认后应用 | ✅ | 「版本与导出」页版本表、版本对比、参数覆盖重算生成新版本、确认应用（旧版本自动归档）、回退生成新的已确认版本；未确认 409 门禁保持 |
| 风险提示：基于结果动态生成 | ✅ | `report.risks` 动态风险（资金缺口/竞争密度/位置系数/保守型/无法回本/降级等）；测试与 golden set 校验必须触发关键词 |
| 数据来源徽标 user/mock/mcp/assumption/computed | ✅ | 报告正文、证据面板、假设表与导出附录均带来源徽标；测试校验来源集合与徽标 |
| 报告导出 Markdown/HTML | ✅ | `GET .../reports/{version}/export?format=markdown\|html`；产品页生成并提供下载按钮；测试校验 Markdown 章节、HTML 结构、样式与转义 |
| 报告包含画像、假设口径、候选对比、投入表、月度成本、营收区间、回本、盈亏平衡、敏感性、风险、证据附录 | ✅ | `tests/test_stage3.py::test_export_markdown_and_html_with_compare_and_evidence_appendix` 逐节断言；导出报告实际 211 条证据 |
| 报告数字来自后端计算，前端不自行计算 | ✅ | 前端仅展示/格式化后端字段；导出 `generated_by=backend`；报告附录声明“前端只展示与导出，不自行计算”；前端不访问数据库 |
| 个性化适配：预算有限新手/有经验/托管型/保守型 | ✅ | 画像报告重点标签按配置生效；保守型悲观权重 0.40 > 稳健 0.25 > 进取 0.20，风险加权月营收低于中性；`golden_set.json` 逐 case 校验 |
| golden set ≥10 个画像，覆盖预算/经验/风险/店型 | ✅ | `evaluation/golden_set.json` 10 个 case；覆盖 3 种店型、3 种经验、3 种在店程度、3 种风险偏好、2 个城市、预算 15–120 万 |
| 每个 case 有期望投入区间、回本区间、必须触发风险 | ✅ | 每个 case `expected.total_initial_range / payback_range / required_risks` + `expected_verdict / expected_pessimistic_weight / required_report_focus` |
| 提供 pytest 或脚本运行评测并输出通过率 | ✅ | `PYTHONPATH=src python scripts/run_eval.py` → 10/10，pass_rate 100.0%，写入 `demo_outputs/eval_results.json`；pytest 也包含 golden set 全通过用例 |
| 结构化日志：trace_id、工具调用、token/耗时（如可得）、降级事件 | ✅ | `tool_call`（trace_id/tool/state/latency_ms/cost/source/status）、`workflow_run_completed`（trace_id/duration_ms/tool_calls_used/token_usage_available=false）、`data_source_degraded`（requested/active/reason）；测试覆盖 |
| README 架构图、启动方式、环境变量、Mock/MCP 切换 | ✅ | `README.md` 含 Mermaid 架构图、快速开始、环境变量表、Mock/真实 MCP 切换与显式降级说明 |
| RUNBOOK、manual_db_setup、DEMO_SCRIPT、SECURITY | ✅ | 四份文档已生成并交叉引用；`docs/manual_db_setup.md` 含 SQLite 与可选 PostgreSQL 手动步骤 |
| 最终验收报告 | ✅ | 本文件（功能清单、演示步骤、测试结果、已知限制） |

---

## 3. 运行与演示步骤（摘要）

完整 3–5 分钟脚本见 `DEMO_SCRIPT.md`。

```bash
cd 3_restaurant_roi_agent
PYTHONPATH=src python scripts/init_db.py                 # 13 表 / WAL / 外键
PYTHONPATH=src python scripts/run_api.py --port 8080     # 终端 1
streamlit run frontend/streamlit_app.py                  # 终端 2
```

1. 侧边栏默认画像（杭州湖滨 / 茶饮 / 商场店 30㎡ / 预算 30 万 / 首次开店 / 全职 / 保守）→「用表单创建并测算」→ `REVIEWING`、v1 `pending_confirm`、报告一致性通过。
2. 「候选点位对比」→「按当前画像生成候选点位对比」→ 商场店 vs 社区店对比表 + 后端差异。
3. 「投资测算」→ 一次性投入/月度成本/营收区间/回本/盈亏平衡/假设来源/公式。
4. 「敏感性与风险」→ 三情景财务 + 7 项单因子扰动 + 反事实 + 动态风险提示。
5. 「证据链」→ 点击关键数字 expander 展开 evidence_id、来源、工具、参数、口径、时间、血缘；全部证据筛选/搜索。
6. 「版本与导出」→ 月租金覆盖 `18000` → 重新计算生成 v2 `pending_confirm` → 确认应用（v1 自动归档）→ 回退 v1 生成 v3 `confirmed` → 生成 Markdown / HTML 并下载（可附带候选对比）。

---

## 4. 测试结果

### 4.1 全量 pytest

命令：`PYTHONPATH="src;.probe/pytest_libs" python -m pytest -o addopts="" -q`  
结果：**83 passed, 86 warnings in 13.90s**（warnings 为 FastAPI `on_event` 弃用提示，不影响功能；测试使用临时 SQLite，不触碰 `data/app.db`）。

阶段三新增 `tests/test_stage3.py`（5 项）：

| 测试 | 覆盖 |
|---|---|
| `test_compare_candidates_and_personalization` | 商场店/社区店对比、位置指标、三档营收、回本/盈亏平衡/评分、后端差异、保守型悲观权重 0.40、风险加权月营收低于中性、画像报告重点 |
| `test_export_markdown_and_html_with_compare_and_evidence_appendix` | Markdown 章节/候选对比/证据附录/声明、HTML 结构/样式/转义、未指定对照提示、证据字段 tool/params/retrieved_at/lineage 完整、来源集合合法 |
| `test_markdown_to_html_escapes_and_renders_core_blocks` | 标题/引用/加粗/徽标/证据编号/表格/列表/代码块渲染，`<script>` 转义 |
| `test_golden_set_evaluation_all_cases_pass` | golden set ≥10、画像维度覆盖、10/10 全部通过、每 case 一致性与证据数 |
| `test_structured_logs_include_trace_tool_timing_and_degradation` | 工具调用日志字段、工作流耗时/token 字段、MCP→Mock 降级事件与原因 |

阶段一/二既有 78 项测试全部继续通过。

### 4.2 Golden set 评测

命令：`PYTHONPATH=src python scripts/run_eval.py`  
结果：`Golden set v2026.12-v1 | cases=10 | passed=10 | failed=0 | pass_rate=100.0% | duration≈1.1s`  
明细：`demo_outputs/eval_results.json`。

| Case | 店型/点位 | 投入（元） | 回本（月） | 结论 | 悲观权重 |
|---|---|---|---|---|---|
| golden_01_mall_tea_novice | 商场 HZ-MALL-01 | 321,050 | 5.32 | cautious | 0.40 |
| golden_02_comm_tea_novice | 社区 HZ-COMM-01 | 311,300 | 7.66 | cautious | 0.40 |
| golden_03_street_tea_some | 街边 HZ-STREET-01 | 277,660 | 7.08 | cautious | 0.25 |
| golden_04_mall_coffee_exp | 商场 HZ-MALL-02 | 399,040 | 7.95 | recommended | 0.25 |
| golden_05_mall_fastfood_exp | 商场 HZ-MALL-03 | 367,740 | 6.44 | recommended | 0.20 |
| golden_06_cd_mall_hotpot_investor | 商场 CD-MALL-01 | 834,600 | 12.66 | recommended | 0.25 |
| golden_07_cd_comm_bakery_novice | 社区 CD-COMM-01 | 327,000 | 12.56 | cautious | 0.40 |
| golden_08_cd_street_snack_some | 街边 CD-STREET-01 | 186,250 | 10.15 | cautious | 0.25 |
| golden_09_mall_tea_rich_investor | 商场 HZ-MALL-01 | 236,390 | 4.36 | recommended | 0.20 |
| golden_10_comm_coffee_some | 社区 HZ-COMM-01 | 331,440 | 11.47 | cautious | 0.25 |

### 4.3 阶段三端到端演示

命令：`PYTHONPATH=src python scripts/demo_stage3.py`  
结果：`demo_outputs/阶段三_演示摘要.json`、`阶段三_商场店_vs_社区店_报告.md`、`阶段三_商场店_vs_社区店_报告.html`。

- 候选对比：商场店（中性月营收 143,175.60；投入 321,050；月净现金流 60,351.84；回本 5.32；评分 81.69）vs 社区店（96,341.40；311,300；40,658.02；7.66；63.03）；两候选报告一致性均通过。
- 导出：Markdown 211 条证据、67,993 字符；HTML 118,961 字符；`compare_included=true`；包含候选对比章节与证据附录。
- 版本流程：v1 确认 → 月租覆盖 18,000 生成 v2 `pending_confirm` → 确认 v2（`superseded_version_nos=[1]`）→ 回退 v1 生成 v3 `confirmed`；最终 `v3 confirmed / v2 archived / v1 archived`；回退版本报告一致性通过。

### 4.4 Streamlit 产品页运行验证

使用真实 uvicorn（临时 SQLite）与 Streamlit AppTest 交互验证，无异常：

1. 初始渲染：侧边栏显示“后端在线 · v1.0.0 · 数据源：mock”；未创建项目时展示引导页。
2. 点击「用表单创建并测算」→ 状态 `REVIEWING`、版本 v1 `pending_confirm`；指标区：一次性投入 321,050.00 元、预算缺口 21,050.00 元、中性月营收 143,175.60 元、月净现金流 60,351.84 元、静态回本 5.32 个月、盈亏平衡 78.51 单/日、综合评分 81.69。
3. 点击「按当前画像生成候选点位对比」→ 返回 2 个候选，自动打开商场店候选项目。
4. 点击「确认并应用当前版本」→ `CONFIRMED`、v1 `confirmed`。
5. 月租金覆盖填 18000 → 点击「按调整参数重新计算并保存为新版本」→ `REVIEWING`、v2 `pending_confirm`、`monthly_rent=18000.0`。
6. 再次确认 v2 → `CONFIRMED`、v2 `confirmed`；回退目标选 v1 → 回退成功（后端日志 200）。
7. 点击「生成 Markdown 报告」→ 生成 `候选点位对比·商场店_v2.md`，211 条证据、包含候选对比，下载按钮可用。
8. 侧边栏「一键加载 商场店 vs 社区店 演示」→ 2 个候选加载成功；「自然语言入口」发送示例句 → 工作流 `REVIEWING`，抽取槽位：杭州/茶饮/商场店/30㎡/300000/保守型。

---

## 5. 数据与画像适配实测

- **保守型**：悲观情景权重 `0.40`（稳健 0.25、进取 0.20）；商场店中性月营收 143,175.60，风险偏好加权月营业额 135,587.25（低于中性），动态风险提示包含“当前画像为保守型风险偏好……推荐阈值已按画像收紧”。
- **预算有限新手**：报告重点包含“总投入与资金缺口、回本周期、现金流安全垫、新手开店避坑清单”；预算缺口触发财务评分扣分与结论封顶“需谨慎评估”。
- **有经验经营者**：报告重点包含“营收上限（乐观情景）、盈亏平衡单量、点位差异、租金敏感性与反事实”；如商场咖啡案例（投入 399,040、回本 7.95、评分 82.55，结论 recommended）。
- **托管型（investor）**：报告重点包含“人工成本、管理费/托管成本、回报稳定性”；配置中 `monthly_management_fee_add=1500`，并在月成本/现金流中体现。

---

## 6. 演示步骤

详见 `DEMO_SCRIPT.md`（3–5 分钟，含时间轴与预期数字）。核心步骤：启动后端与 Streamlit → 结构化画像创建 → 候选对比（商场店 vs 社区店）→ 投资测算表 → 敏感性与风险 → 证据展开 → 月租覆盖 18000 重算生成 v2 → 确认应用（v1 归档）→ 回退 v1 生成 v3 → 导出 Markdown/HTML（带候选对比与证据附录）→ 可选运行 golden set 评测与 pytest。

---

## 7. 已知限制

1. **真实 MCP 未联网联调**：`MCPProvider` 为适配器与降级占位，未配置真实端点/令牌；`location_provider=mcp` 且未配置时按设计显式降级 Mock，并在响应/报告/日志标注。真实接入前需补充鉴权、超时重试、响应字段映射与脱敏。
2. **LLM 默认关闭**：可选槽位抽取未做真实模型质量/红队评估；已通过 Pydantic 白名单与财务字段拒绝测试；日志 `token_usage_available=false`，未产生真实 token 用量。
3. **前端验证方式**：通过 Streamlit AppTest + 真实 uvicorn 完成交互验证，未做浏览器像素级视觉回归或人工多浏览器兼容性测试。
4. **HTML 导出渲染器**：为无第三方依赖的轻量 Markdown→HTML 渲染器，覆盖本项目报告的标题/表格/列表/引用/代码块/徽标/证据编号；不承诺完整 CommonMark 扩展语法。
5. **可选 PostgreSQL 未在本次测试**：`docs/manual_db_setup.md` 提供手动安装教程与 URL 配置；自动化测试与演示均使用 SQLite，PostgreSQL 属未验证的可选路径。
6. **测试环境**：托管 conda 环境未安装 pytest（遵守不无确认安装约束），测试通过已有 `.probe/pytest_libs` 注入；已安装 pytest 的环境可直接运行。
7. **原型期权限模型**：当前无多用户登录/RBAC；工具注册表的 `tenant_scoped` 以 `tenant_id/project_id` 作为限流隔离键，不等同完整企业 IAM；生产化需接入认证授权与审计归档。
8. **数据库迁移**：未引入 Alembic；阶段三未改数据库结构（未做迁移），`data/app.db` 保持 13 表；备份文件 `data/app.db.bak-*` 不应提交或分发。
9. **未执行 Git 提交**：本阶段未执行 commit/push（用户未要求）；工作区包含阶段一/二/三未提交改动，提交前请核对 `git status` 并排除备份文件与临时文件。

---

## 8. 下一步建议

1. 接入真实云睿/高德 MCP：实现鉴权、能力映射、超时重试与真实返回校准；保留降级标注与来源徽标。
2. 可选启用真实 LLM 槽位抽取并做黄金样例回归与提示注入红队，记录实际 token 用量与费用上限。
3. 将前端验证升级为真实浏览器端到端（含下载按钮、响应式布局、视觉回归），并整合阶段二调试页到主导航或下线。
4. 补充版本差异报告的导出（同文件内对比多版本）与 PDF 导出；将报告模板抽为配置化章节。
5. 原型期后引入 Alembic 与 RBAC，补充多租户隔离、备份轮转与 CI（全量 pytest + golden set + 前端 smoke）。
