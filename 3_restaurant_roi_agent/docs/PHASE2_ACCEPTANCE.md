# 阶段二验收报告：受控 Agent 工作流 + 确定性计算引擎 + 可追溯证据链 + 版本确认

- 验收日期：2026-12-26
- 验收对象：`3_restaurant_roi_agent/`
- 配置版本：`2026.12-v1`；计算引擎版本：`2.0.0`
- 结论：**阶段二验收项全部落地并通过自动化与端到端运行验证**。`pytest` 共 **78 passed**（阶段二新增 14 项，耗时约 15s）；`scripts/demo_stage2.py` 完成商场店/社区店全流程并验证确认、覆盖、回滚；调试页通过真实 uvicorn + Streamlit AppTest 交互验证。遗留项均为可选增强或环境性事项，见第 10 节。

---

## 1. 变更摘要

### 1.1 新增模块与配置

| 类别 | 文件 | 说明 |
|---|---|---|
| 配置 | `src/restaurant_roi/stage2_config.py`、`src/restaurant_roi/data/engine_config.json` | 版本化配置：品类/店型默认值、基准单量、位置因子权重、竞争与需求配套口径、情景系数、评分权重/阈值、画像调整、敏感性扰动、工作流 8 状态进入/退出条件、允许工具集、追问轮数与工具调用上限 |
| 工具治理 | `src/restaurant_roi/data/tool_registry.json`、`src/restaurant_roi/tool_registry.py`、`src/restaurant_roi/agent_security.py` | 10 个工具声明（scopes / rate_limit / tenant_scoped / cost / data_classification / requires_user_confirm / allowed_states）；统一 `tool_calls` 日志；状态白名单、租户隔离、限流、二次确认；外部文本清洗与 LLM 输出 Pydantic 白名单（禁止任何财务/计算字段） |
| 确定性财务 | `src/restaurant_roi/finance_v2.py` | 一次性投入 10 项、月度固定/变动成本、月营收、月净现金流、会计利润、回本周期、盈亏平衡（含现金口径）、预算缺口；月净现金流 ≤ 0 时不输出回本周期并提示“当前假设下无法回本” |
| 位置侧营收预估 | `src/restaurant_roi/revenue_estimator.py` | 基准日均单量 × 面积修正 × 位置修正系数 × 情景系数；六类位置因子加权；直接竞品与需求型配套分开计算；输出乐观/中性/悲观区间及因子分解 |
| 评分/敏感性 | `src/restaurant_roi/scoring_v2.py`、`src/restaurant_roi/sensitivity_v2.py` | 六组件可加性加权评分 + 画像调整阈值 + 预算缺口扣分/结论封顶；7 项单因子扰动；竞争密度下降 1 家的反事实重算与解释 |
| 证据链/报告 | `src/restaurant_roi/calculation_graph.py` | 不可变 `AssumptionSet`、证据草稿与血缘、CalculationResult（formula/inputs/refs/engine_version）、Markdown 报告、来源徽标、动态风险提示、数字一致性校验 |
| 受控工作流 | `src/restaurant_roi/workflow_v2.py`、`src/restaurant_roi/version_manager_v2.py` | LangGraph 8 状态机；槽位追问与校验；工具预算；证据/计算/版本持久化；确认/归档/回滚与审计；回滚创建新版本且重建证据编号映射 |
| API | `src/restaurant_roi/api/routes_v2.py`、`src/restaurant_roi/api/app.py` | `/api/v2` 项目、画像、工作流启动/消息/查询、版本列表、报告与证据、确认、归档、回滚；挂载阶段一路由并兼容旧契约 |
| 最小调试页 | `frontend/phase2_debug.py` | Streamlit 调试页：创建并运行工作流、查看营收区间/财务/敏感性/报告/证据、确认、按覆盖租金生成新版本、回滚、归档 |
| 演示与测试 | `scripts/demo_stage2.py`、`tests/test_stage2.py` | 端到端演示脚本与 14 项阶段二测试 |
| 数据迁移 | `data/app.db` | 新增 `agent_workflow_runs` 表；迁移前已备份 `data/app.db.bak-20261226-180100`（此前另有 `data/app.db.bak-20261226-173344`）；`scripts/init_db.py` 验证 13 张表、WAL、外键开启 |
| 演示产物 | `demo_outputs/阶段二_商场店_报告.md`、`demo_outputs/阶段二_社区店_报告.md`、`demo_outputs/阶段二_演示摘要.json` | 本次实际运行生成的报告与摘要 |
| 文档 | `docs/PHASE2_ACCEPTANCE.md`、`README.md` | 本验收报告；README 增补阶段二入口与 API 说明 |

### 1.2 修改的既有文件

- `src/restaurant_roi/models.py`：新增 `agent_workflow_runs` 持久化表。
- `src/restaurant_roi/domain.py`：`VersionStatus` 扩展为 `draft / pending_confirm / confirmed / archived`。
- `src/restaurant_roi/evidence.py`：证据写入支持血缘 `lineage` 与显式 `evidence_id`。
- 其余阶段一底座文件（`db.py`、`location/*`、`assumptions.py`、`audit.py` 等）为阶段一底座增强，已由阶段一测试与本轮 78 项测试共同覆盖。
- `tests/test_phase1_foundation.py`：更新版本状态断言以匹配阶段二生命周期扩展（`archived` 合法，非法状态仍拒绝）。

---

## 2. 运行命令

```bash
cd 3_restaurant_roi_agent

# 1) 初始化/幂等建表（已验证 13 表、WAL、外键）
PYTHONPATH=src python scripts/init_db.py

# 2) 全量测试（当前托管环境未在 conda 安装 pytest，使用已有 .probe/pytest_libs 注入；若已安装可直接 pytest -o addopts="" -q）
PYTHONPATH="src;.probe/pytest_libs" python -m pytest -o addopts="" -q
# 结果：78 passed, 78 warnings（约 15s；warnings 均为 FastAPI on_event 弃用提示）

# 3) 阶段二端到端演示（临时 SQLite，不污染 data/app.db）
PYTHONPATH=src python scripts/demo_stage2.py
# 输出：demo_outputs/阶段二_商场店_报告.md、阶段二_社区店_报告.md、阶段二_演示摘要.json

# 4) 启动后端
PYTHONPATH=src python scripts/run_api.py --port 8080

# 5) 启动阶段二最小调试页（后端需先启动）
streamlit run frontend/phase2_debug.py
```

### API 主链路（阶段二）

```text
POST /api/v2/projects
POST /api/v2/projects/{id}/profile
POST /api/v2/projects/{id}/workflow/start      # {message?, site_id?, assumptions_override?}
POST /api/v2/projects/{id}/workflow/message    # 缺失槽位时多轮追问/补充
GET  /api/v2/projects/{id}/workflow
GET  /api/v2/projects/{id}/versions
GET  /api/v2/projects/{id}/reports/{version_ref}
POST /api/v2/projects/{id}/confirm             # 必须 confirmed=true
POST /api/v2/projects/{id}/archive             # 必须 confirmed=true
POST /api/v2/projects/{id}/rollback            # {version_ref, confirmed:true, reason?}
```

未携带 `confirmed=true` 的确认/归档/回滚请求返回 `409`，错误体 `detail.code = confirmation_required`。

---

## 3. 状态机图与受控条件

```mermaid
flowchart LR
    START((START)) --> COLLECTING
    COLLECTING -->|required_slots 齐备| VALIDATING
    COLLECTING -->|缺失槽位且未超 5 轮| COLLECTING
    COLLECTING -->|达到最大追问轮数| STOP1((停止/待补充))
    VALIDATING -->|Pydantic 通过且城市/品类/店型受支持| LOCATING
    VALIDATING -->|校验失败| COLLECTING
    LOCATING -->|位置快照与证据就绪| ESTIMATING
    ESTIMATING -->|三档营收区间| CALCULATING
    CALCULATING -->|假设集/证据/计算/评分/敏感性/版本 draft| REVIEWING
    REVIEWING -->|报告一致性通过，版本 pending_confirm| REVIEWING
    REVIEWING -->|用户 confirmed=true| CONFIRMED
    CONFIRMED -->|用户确认归档| ARCHIVED
    CONFIRMED -->|新版本确认，旧版本自动归档| ARCHIVED
    ARCHIVED --> END((END))
```

| 状态 | 进入条件 | 退出条件 | 允许工具集（配置） | 工具上限 |
|---|---|---|---|---|
| COLLECTING | 工作流启动或收到用户新消息 | 必填槽位 `city/category/store_type/area_sqm/budget` 齐备；缺失则追问，最多 5 轮，达到上限停止，不猜测后计算 | 无 | 0 |
| VALIDATING | 必填槽位齐备 | `Stage2Slots` Pydantic 校验通过；城市限配置支持范围（杭州/成都）；品类映射到配置模板；失败退回 COLLECTING | 无 | 0 |
| LOCATING | 校验通过 | 取得候选点位位置快照与位置指标证据；Mock/MCP 切换失败时显式降级 | `location.list_sites`、`location.get_snapshot`、`location.query` | 4 |
| ESTIMATING | 位置指标就绪 | 输出三档营收区间与因子分解 | `estimate.revenue` | 1 |
| CALCULATING | 中性单量与成本假设确定 | 生成不可变假设集、证据链、CalculationResult、评分、敏感性与 draft 版本 | `calc.run`、`calc.score`、`calc.sensitivity` | 3 |
| REVIEWING | 计算/评分/敏感性完成 | 报告生成 + 数字一致性校验通过；版本置 `pending_confirm` 停在这里等待确认 | `report.generate` | 1 |
| CONFIRMED | 用户显式 `confirmed=true` | 版本置 `confirmed`，其它已确认版本自动 `archived`；可继续归档 | `version.confirm` | 1 |
| ARCHIVED | 用户确认归档或版本被替代 | 版本置 `archived`，历史只读保留，可通过回退恢复为新版本 | `version.archive` | 1 |

- 全局最大工具调用次数：`12`（单次测算实际使用 8 次工具调用；确认后 9 次；归档后 10 次）。
- 最大追问轮数：`5`；每次追问返回缺失字段与自然语言问题；达到上限后消息明确“不会猜测”。
- 每个状态进入/退出条件、允许工具集、必填槽位均来自 `engine_config.json → workflow.states`，不硬编码在 prompt。

---

## 4. 计算公式清单（与报告第十一节一致，来自 CalculationResult.formula，共 21 项）

```text
upfront_total = franchise_fee + deposit + decoration + equipment + first_stock + license_training + opening_marketing + transfer_fee + rent_deposit + working_capital
monthly_fixed_total = monthly_rent + monthly_labor + monthly_utilities + monthly_misc + monthly_depreciation + monthly_management_fee + monthly_marketing
monthly_fixed_cash_total = monthly_fixed_total - monthly_depreciation
daily_revenue = avg_ticket × daily_orders
monthly_revenue = daily_revenue × operating_days
cogs_cost = monthly_revenue × cogs_ratio
platform_commission = monthly_revenue × platform_fee_ratio
monthly_net_cashflow = monthly_revenue - (monthly_fixed_total - monthly_depreciation) - cogs_cost - platform_commission
monthly_accounting_profit = monthly_revenue - monthly_fixed_total - cogs_cost - platform_commission
payback_months = upfront_total ÷ monthly_net_cashflow（仅当 monthly_net_cashflow > 0；否则 null，并提示“当前假设下无法回本”）
breakeven_daily_revenue = monthly_fixed_total ÷ (1 - cogs_ratio - platform_fee_ratio) ÷ operating_days
breakeven_daily_orders = breakeven_daily_revenue ÷ avg_ticket
budget_gap = max(0, upfront_total - budget)
revenue.base_daily_orders = 配置基准日均单量（品类 × 店型）
revenue.area_factor = (area_sqm ÷ reference_sqm) ^ area_elasticity，截断到配置上下界
revenue.location_factor = Σ weight_i × factor_i（traffic / audience / consumption / reachability / competition / vitality）
revenue.neutral_daily_orders = base_daily_orders × area_factor × location_factor × 情景系数(中性 1.0)
revenue.pessimistic_daily_orders = base_daily_orders × area_factor × location_factor × 情景系数(悲观 0.8)
revenue.optimistic_daily_orders = base_daily_orders × area_factor × location_factor × 情景系数(乐观 1.2)
score.total = Σ score_weight_i × component_score_i（6 个可加性组件：客流/竞争与配套/消费/可达圈/客群/财务回报）
sensitivity.counterfactual.total_score = 直接竞品数量减少 1 家后重算：位置修正系数 → 日均单量 → 月净现金流 → 回本周期 → 综合评分
```

### 4.1 位置侧营收区间口径

- 位置修正系数权重（配置）：客流规模 `0.28`、客群年龄/TGI 匹配 `0.14`、消费水平 `0.14`、可达圈 `0.10`、竞争与配套 `0.22`、车流/热力 `0.12`，合计 `1.00`。
- 评分权重（配置）：客流 `0.22`、竞争与配套 `0.18`、消费 `0.14`、可达圈 `0.10`、客群 `0.16`、财务回报 `0.20`，合计 `1.00`。
- 竞争拆分：`competition.direct_competitors` 仅统计同品类 POI（示例点位商场店 14 条，可能包含商场分区，不等同独立门店）；`competition.demand_support` 统计配置的互补品类（咖啡 11 + 烘焙 7 + 小吃 12 = 30 条），仅作为需求带动，不计入直接竞品；同品牌点位数量单独计入品牌内部竞争因子。
- 营收 disclaimer 明确：“区间估算（基准日均单量 × 面积修正 × 位置修正系数 × 情景系数），不是精确预测；不得把‘客流指数 × 转化率 = 营收’当作确定性公式”。
- 位置因子取值为相对倍数/相对分级：客流指数、车流指数、热力指数为相对指数不是人数；TGI 为相对倍数不是百分比；可达圈按中心点与出行条件查询，不按月份统计；POI 数量可能含商场分区。以上口径同时写入报告“数据来源与口径声明”。

### 4.2 评分、画像与敏感性

- 画像调整：经验影响流动资金月数（新手更高）与推荐阈值（新手更严格）；在店程度影响人工/管理费；风险偏好影响流动资金月数与回本阈值/结论封顶。
- 预算缺口：一次性投入超过预算时财务组件扣 `25` 分（配置 `budget_gap_penalty`），且结论最高只能到“需谨慎评估”。
- 单因子扰动 7 项：日均单量 -10% / -20%、客单价 -5% / -10%、租金 +10%、食材成本率 +3pct、人工 +10%。
- 反事实：直接竞品减少 1 家，重算位置系数、单量、现金流、回本周期与评分，输出方向与量级解释。

---

## 5. 证据链与报告一致性示例

以本次商场店实际报告 `demo_outputs/阶段二_商场店_报告.md` 为例（证据编号由运行实例生成）：

| 指标 | 数值 | 来源徽标 | evidence_id |
|---|---|---|---|
| 位置修正系数（六类因子加权） | 1.1784 倍 | `[来源:computed]` | `EV-2D1F2E6B` |
| 中性日均单量 | 265.14 单/日 | `[来源:computed]` | `EV-1FE3535E` |
| 中性月营业额 | 143,175.60 元/月 | `[来源:computed]` | `EV-CC3C1C3E` |
| 一次性投入合计 | 321,050.00 元 | `[来源:computed]` | `EV-76E21209` |
| 月净现金流 | 60,351.84 元/月 | `[来源:computed]` | `EV-7A25AC25` |
| 静态回本周期 | 5.32 个月 | `[来源:computed]` | `EV-AA2BD97C` |
| 盈亏平衡日均单量 | 78.51 单/日 | `[来源:computed]` | `EV-4ACA6A00` |
| 综合评分 | 81.69 分 | `[来源:computed]` | `EV-9E124542` |
| 预算缺口（风险提示） | 21,050 元 | `[来源:computed]` | `EV-E7AA2CF9` |
| 总预算 | 300,000 元 | `[来源:user]` | `EV-3F033FA8` |
| 直接竞品数量 | 14 条 | `[来源:mock]` | `EV-F8A0E41E` |

一次独立运行中的血缘链示例（证据编号每个运行实例不同）：

```json
{
  "key": "calc.scenario.neutral.monthly_revenue",
  "label": "中性情景月营业额",
  "source": "computed",
  "value_num": 143175.6,
  "unit": "元/月",
  "caliber": "情景月营业额",
  "lineage": ["EV-505E032D"]
}
```

其上游 `EV-505E032D`（`revenue.scenario.neutral.monthly_revenue`）的血缘为日均营收与营业天数；`revenue.scenario.neutral.daily_orders` 的上游为基准单量、面积修正、位置因子和情景系数。`reports/{version}` 接口返回每条证据的 `evidence_id / key / label / source / value_num / value_text / unit / caliber / confidence / is_sample / lineage`。

- CalculationResult（报告第十一节与 `/workflow` 响应 `calculation`）：`engine_version=2.0.0`、`formula` 21 条、`inputs` 含 `slots / budget / site_id / assumptions / assumption_meta / config_version / defaulted_fields`、`refs` 205 条证据映射（示例运行 `ref_count=205`）。
- 报告数字一致性校验（保存报告与交付前均执行）：商场店 `passed=true`，检查 193 个数字（143 个唯一数字），引用 189 个证据编号，未匹配 0，非法证据编号 0；社区店同样 `passed=true`（193 个数字 / 148 个唯一数字 / 引用 189 个证据编号 / 未匹配 0 / 非法 0）。
- 报告包含来源徽标 `[来源:user]`、`[来源:mock]`、`[来源:computed]`、`[来源:assumption]`（配置中保留 `mcp` 徽标），来源集合仅限 `user / mock / mcp / assumption / computed`。
- 动态风险提示依据测算结果生成：商场店输出“一次性投入 321,050 元超过总预算 300,000 元，资金缺口 21,050 元”与“直接竞品 14 条，竞争密度偏高”；社区店输出“一次性投入 311,300 元超过预算，缺口 11,300 元”与“位置修正系数 0.9349 低于中性基准，位置条件对营收形成拖累”。

---

## 6. 双场景运行结果（`scripts/demo_stage2.py` 实际输出）

| 指标 | 商场店（HZ-MALL-01，茶饮，30㎡） | 社区店（HZ-COMM-01，茶饮，60㎡） |
|---|---|---|
| 画像 | 预算 300,000；首次开店；全职在店；保守型 | 同左 |
| 工作流最终状态 | `REVIEWING`（版本 v1 `pending_confirm`） | `REVIEWING`（版本 v1 `pending_confirm`） |
| 数据来源 | `mock`（示例数据，未降级） | `mock`（示例数据，未降级） |
| 位置修正系数 | 1.1784 | 0.9349 |
| 日均单量（乐观 / 中性 / 悲观） | 312.87 / 265.14 / 212.11 | 210.52 / 178.41 / 142.73 |
| 月营收（乐观 / 中性 / 悲观） | 168,949.80 / 143,175.60 / 114,539.40 | 113,680.80 / 96,341.40 / 77,074.20 |
| 一次性投入 | 321,050.00 | 311,300.00 |
| 月净现金流 | 60,351.84 | 40,658.02 |
| 静态回本周期 | 5.32 个月 | 7.66 个月 |
| 盈亏平衡日均单量 | 78.51 | 56.26 |
| 预算缺口 | 21,050.00 | 11,300.00 |
| 综合评分 / 结论 | 81.69 / `cautious` 需谨慎评估 | 63.03 / `cautious` 需谨慎评估 |
| 敏感性项数 | 7 | 7 |
| 工具调用次数 | 8 / 12 | 8 / 12 |
| 报告一致性 | passed（193 数字，引用 189 证据，未匹配 0） | passed（193 数字，引用 189 证据，未匹配 0） |

商场店反事实（直接竞品 14 → 13）：位置修正系数 1.1784 → 1.1843，中性日均单量 265.14 → 266.46，月净现金流 60,351.84 → 60,765.28，评分 81.69 → 82.38（+0.69），回本周期 5.32 → 5.28 个月（-0.04）。报告敏感性明细示例：日均单量 -10% → 月净现金流 52,048.92（-8,302.92）、回本 6.17 个月；食材成本率 +3pct → 月净现金流 56,056.58（-4,295.26）；人工 +10% → 月净现金流 59,431.84（-920.00）。

### 6.1 版本生命周期实测（商场店项目）

1. 工作流首次运行生成 v1 `pending_confirm`（不一致时不生成/不变更版本；实测一致性通过）。
2. `POST /confirm` 不带 `confirmed=true` → `409 confirmation_required`，版本保持 `pending_confirm`。
3. `confirmed=true` → v1 `confirmed`，工作流状态 `CONFIRMED`。
4. 带 `assumptions_override={"monthly_rent": 18000}` 重新运行 → 新 `AssumptionSet`、新版本 v2 `pending_confirm`，v1 的假设集与报告内容保持不变。
5. 确认 v2 → v2 `confirmed`，v1 自动 `archived`（`superseded_version_nos=[1]`），审计记录 `confirm_version`。
6. 回退到 v1（`version_ref="1"`，`confirmed=true`）→ 创建新假设集副本与新版本 v3 `confirmed`；历史状态为 v1 `archived`、v2 `archived`、v3 `confirmed`；v3 报告一致性 `passed=true`。
7. 归档链路单独测试：`REVIEWING → CONFIRMED → ARCHIVED`，版本状态 `archived`，再次归档未确认返回 409。

---

## 7. 工具治理、安全与可解释

- **工具注册表**：10 个工具均声明 `name / scopes / rate_limit / tenant_scoped / cost / data_classification / requires_user_confirm / allowed_states`；`version.confirm`、`version.archive` 要求二次确认；状态允许工具集与工具声明的 `allowed_states` 启动时交叉校验。
- **统一 tool_calls 日志**：每次工具调用（成功/处理异常）记录 `trace_id / project_id / provider / tool / capability / params / status / source / confidence / raw_result_ref / latency_ms / error`；状态白名单、限流、租户或确认校验在调用前拒绝，不产生成功调用记录。
- **Mock/MCP 切换与降级**：`LocationService` 默认 Mock；`location_provider=mcp` 且未配置端点/令牌时自动回退 Mock，工作流响应 `data_source=mock`、`data_source_degraded=true`、带 `degradation_reason`，报告写入“数据来源降级”并仍使用 `[来源:mock]`。已用独立 app 实测通过。
- **LLM 安全**：`sanitize_external_text` 去除 HTML 标签、控制字符、指令注入片段并截断长度；`validate_llm_output` 只接受 9 个文本/枚举槽位字段，任何额外字段（尤其预算、成本、营收等财务字段）抛 `LLMFinancialFieldRejected`；工作流默认 `llm_enabled=false`，LLM 失败自动回退规则解析；计算引擎不依赖 LLM、不依赖网络。
- **关键数字保护**：所有财务/评分/敏感性数字由确定性 Python 纯函数计算，写入证据后才进入报告模板；LLM 输出不包含财务字段；报告生成后执行数字一致性校验，报告数字必须能在证据库或计算结果中找到。

---

## 8. 自动化测试结果

命令：`PYTHONPATH="src;.probe/pytest_libs" python -m pytest -o addopts="" -q` → **78 passed, 78 warnings（约 15s）**（warnings 均为 FastAPI `on_event` 弃用提示，不影响功能；测试使用临时 SQLite，不触碰 `data/app.db`）。

阶段二新增 `tests/test_stage2.py`（14 项）：

| 测试 | 覆盖点 |
|---|---|
| `test_stage2_config_declares_weights_states_and_tools` | 8 状态配置、营收/评分权重和为 1、10 个工具声明字段、确认类工具 `requires_user_confirm` |
| `test_finance_formulas_and_components_are_consistent` | 一次性投入/固定成本/变动成本/净现金流/回本/盈亏平衡/预算缺口逐项公式核对 |
| `test_zero_revenue_and_negative_cashflow_never_fake_payback` | 零营收、负现金流：回本周期 `null`、提示“无法回本”，情景财务同样处理 |
| `test_high_rent_pressure_reduces_cashflow_and_can_kill_payback` | 高租金：现金流下降、高租金标记、负现金流时评分不虚高 |
| `test_revenue_interval_and_direct_vs_demand_support_competition` | 三档区间排序、中性单量公式、直接竞品与需求配套分离、减少竞品后系数上升、营收 disclaimer |
| `test_scoring_is_additive_weighted_and_profile_changes_thresholds` | 加权评分可加性、权重匹配配置、预算缺口 rationale、画像调整与高预算结论变化 |
| `test_single_factor_sensitivity_and_counterfactual` | 7 项扰动标签/数值/现金流变化/解释；反事实评分上升、回本下降 |
| `test_external_text_sanitized_and_llm_output_schema_rejects_finance_fields` | HTML/注入清洗、截断；LLM 输出白名单与财务字段拒绝 |
| `test_tool_registry_enforces_state_confirm_rate_limit_and_logs` | 状态白名单、二次确认、限流、工具调用日志与数据库外键 |
| `test_workflow_missing_slots_asks_and_stops_without_guessing` | 缺 5 个必填槽位 → 追问 5 轮，达到上限停止，不创建版本、不调用工具 |
| `test_api_workflow_end_to_end_mall_evidence_and_confirm` | 商场店 API 全链路、状态转换、8 次工具调用、证据链/公式/血缘、徽标、报告一致性、未确认 409、确认 200、审计与工具日志 |
| `test_api_version_override_rollback_and_assumption_immutability` | 覆盖月租生成 v2、v1 报告与假设集不变、确认替代归档、未知覆盖字段报错不建版本、回退生成 v3 且报告一致 |
| `test_api_community_store_and_degraded_mcp_label` | 社区店（60㎡）与商场店差异；MCP 未配置显式降级并在报告标注“数据来源降级” |
| `test_api_confirm_then_archive_reaches_archived_state` | 确认后归档必须二次确认、`CONFIRMED → ARCHIVED` 状态与版本状态 |

阶段一 64 项测试全部继续通过（含更新后的版本状态断言）。

### 8.1 前端调试页运行验证

- `py_compile` 通过；Streamlit AppTest 初始渲染无异常。
- 在临时 SQLite 上启动真实 uvicorn（127.0.0.1:8098），AppTest 点击“创建项目并运行工作流”后：状态 `REVIEWING`、版本 v1 `pending_confirm`、报告一致性通过（193 数字 / 引用 189 证据 / 未匹配 0）、指标区显示月净现金流 60,351.84 元、静态回本 5.32 个月、一次性投入 321,050.00 元、盈亏平衡 78.51 单/日、综合评分 81.69 分，无异常。
- 再点击“确认并应用当前版本”后：状态 `CONFIRMED`、版本 v1 `confirmed`，无异常，页面出现“归档当前已确认版本”按钮。
- 临时服务与临时数据库已停止/清理。

---

## 9. 验收标准对照

| 验收标准 | 结果 | 证据 |
|---|---|---|
| API 完成创建项目→收集画像→Mock 位置数据→营收区间→投入/回本/盈亏平衡→敏感性→保存版本→确认应用 | ✅ | `test_api_workflow_end_to_end_mall_evidence_and_confirm`、`scripts/demo_stage2.py` |
| 每个报告数字可追溯到 evidence_id | ✅ | 报告一致性 `unmatched=[] / invalid_evidence_ids=[]`，193 个数字/189 个引用证据；`reports/{version}` 返回证据与 lineage |
| 版本回退可用 | ✅ | `test_api_version_override_rollback_and_assumption_immutability` 回退生成 v3，历史保留，v3 报告一致 |
| 确认前不覆盖已确认版本 | ✅ | 未确认 409；确认 v2 后 v1 自动 `archived`，v1 报告内容与假设集不变 |
| 月净现金流 ≤ 0 不伪造回本周期 | ✅ | 零营收/负现金流测试：`payback_months=null` + “无法回本” |
| Mock 数据标 source=mock | ✅ | 证据来源集合与报告徽标测试；MCP 降级测试 `data_source=mock/degraded=true` |
| 计算引擎不依赖 LLM/网络 | ✅ | `finance_v2.py / revenue_estimator.py / scoring_v2.py / sensitivity_v2.py` 纯函数；测试默认 `llm_enabled=false`，未访问网络 |
| pytest 全通过 | ✅ | 78 passed |
| 验收报告含状态机图、公式、证据链示例、测试结果、遗留问题 | ✅ | 本文件 |

---

## 10. 未解决问题与已知限制

1. **真实 MCP 未联网验证**：`MCPProvider` 为适配器与降级占位，未配置真实端点/令牌，因此未对高德云图/云睿真实接口调用做联调；真实接入需配置 `RESTAURANT_MCP_ENDPOINT`、`RESTAURANT_MCP_TOKEN`（或对应环境变量）并复核响应字段映射。未配置时已按设计显式降级到 Mock 并在报告标注。
2. **LLM 仅做可选文本槽位抽取**：当前环境未启用真实 LLM 调用（默认关闭）；已验证 Pydantic 白名单、财务字段拒绝与输入清洗，但未做真实模型输出质量评估。
3. **报告导出格式**：阶段二报告为确定性 Markdown；阶段一已有导出能力保留，但阶段二报告尚未提供 PDF/Word 导出。
4. **pytest 环境**：当前 conda 环境未安装 pytest（遵守“不无确认安装/不执行 sudo”），测试通过 `PYTHONPATH` 注入已有 `.probe/pytest_libs` 运行；安装权限允许后可直接 `pytest`。
5. **数据库迁移**：未引入 Alembic；本次结构升级通过幂等 `create_all()` 新增 `agent_workflow_runs`，迁移前已备份 `data/app.db`（保留 `data/app.db.bak-*`，备份文件不应提交或分发）。如需回退到阶段一数据库，可停止服务后用备份替换 `data/app.db`。
6. **版本归档与工作流运行**：回退直接创建已确认版本，不产生新的工作流运行记录；对该版本归档时版本状态与审计正常更新，但不存在可推进到 `ARCHIVED` 的 workflow run（这是回退路径的预期差异）。
7. **工具校验拒绝日志**：状态白名单/限流/二次确认在工具调用前拒绝，当前不写入 `tool_calls` 的 error 记录（只记录已进入执行阶段的成功/失败）；这是为避免把未授权调用当业务调用留痕，后续如需安全审计可单独写 `audit_logs`。
8. **未提交 Git**：本阶段未执行 commit/push（用户未要求）；工作区包含阶段一与阶段二未提交改动，提交前请核对 `git status` 并排除 `data/app.db.bak-*`。
9. **静态示例口径**：所有 Mock 位置指数、租金、成本模板均为示例/模拟数据；报告与 API 响应已显式标注 `is_sample`、`data_mode` 与 disclaimer，不可用于真实签约决策。

---

## 11. 下一步建议

1. 接入真实云睿 MCP：实现 `MCPProvider` 的鉴权、能力映射与超时重试，并用真实返回值校准 `mock_location_fixtures.json` 的字段路径；保留降级与来源徽标逻辑。
2. 可选启用真实 LLM 槽位抽取（`RESTAURANT_LLM_ENABLED=true` 并配置密钥/模型），对 `LLMExtractor` 做黄金样例回归，确保不输出任何财务数字。
3. 在确认权限后向 conda 环境安装 pytest 并补齐 CI 配置；增加测试覆盖“回退后归档”“MCP 异常响应降级”“报告篡改检出”。
4. 为阶段二报告增加 PDF/Word 导出与版本差异对比视图；前端把调试页整合进主导航并把“确认/回滚/归档”做成显式二次确认弹窗。
5. 原型期后引入 Alembic 管理 SQLite 结构迁移，并将 `data/app.db.bak-*` 加入忽略规则、制定备份轮转策略。
