# PLAN.md — 实施计划（Phase 1：端到端可演示 MVP）

> 日期：2026-12-26 ｜ 当前阶段：Phase 1（v1.0）已完成 → 阶段一可运行底座（v1.1）已完成 → **阶段二进行中** ｜ 环境：`agent-restlocation`

## 1. 阶段总览

| 阶段 | 目标 | 状态 |
|---|---|---|
| Phase 0 | 仓库/环境/云睿能力口径调研，输出 TASK_UNDERSTANDING / ENV_REPORT / PLAN | ✅ 已完成 |
| **Phase 1（v1.0）** | **端到端可演示、可审计、可解释的企业级原型**：对话收集、位置预估、确定性测算、画像适配、多方案对比、版本/确认门禁/回退、证据链、报告与数字一致性校验、FastAPI + Streamlit、pytest 验收 | ✅ 已完成（tag v1.0.0，56 项测试） |
| **阶段一（v1.1，可运行底座）** | 领域模型与 Pydantic Schema、SQLite 持久层（data/app.db / WAL / 外键 / 9 类表）、17 项能力 Mock fixtures + MCPProvider 占位、7 个最小 API + trace_id/审计、Schema/DB/Mock/API 测试 | ✅ 已完成（64 项测试；见 `3_restaurant_roi_agent/docs/PHASE1_FOUNDATION.md`） |
| **阶段二（当前）** | 对话流式输出（SSE，解决非流式体验）；统一阶段一与 v1.0 两套测算/证据链路；真实云睿 MCP 接入（tool_caller / 鉴权 / 重试）；Alembic 迁移；成本公开来源抓取与快照 | 🔄 进行中（规划与首个任务已明确） |
| Phase 3（后续） | 权限与多租户、可观测性（OpenTelemetry）、压测、合同条款清单、更强审计导出 | 未开始 |

## 2. 当前阶段范围与目录结构

新建独立业务工程 `3_restaurant_roi_agent/`（保留原 `2_agent-service-toolkit-main` 不变）：

```
3_restaurant_roi_agent/
├── pyproject.toml / README.md / .env.example
├── src/restaurant_roi/
│   ├── config.py               # pydantic-settings：DB、provider、LLM 可选配置
│   ├── db.py / models.py       # SQLAlchemy 2.x + SQLite 业务表
│   ├── schemas.py              # Pydantic v2 API 契约
│   ├── assumptions.py          # 成本模板/情景/画像默认值加载（均标示例）
│   ├── location/               # base.py / mock_provider.py / mcp_provider.py / service.py / catalog.py
│   ├── persona.py              # 画像 → 参数/报告重点调整规则
│   ├── evidence.py             # 证据库：记录、查询、lineage、来源统计
│   ├── finance.py              # 确定性财务/评分/敏感性引擎（纯函数）
│   ├── calc_service.py         # 编排：位置快照 → 证据落库 → 财务计算 → 证据落库 → 草稿版本
│   ├── versioning.py           # 草稿/应用/回退/待确认动作 + 审计
│   ├── report.py               # 确定性 Markdown 报告 + 数字注册表
│   ├── consistency.py          # 报告数字一致性校验
│   ├── chat/parser.py          # 规则槽位/意图抽取（LLM 可选增强）
│   ├── chat/llm.py             # 可选 LLM 抽取/解释（失败回退）
│   ├── chat/graph.py           # LangGraph StateGraph
│   └── api/routes.py, app.py   # FastAPI 应用与路由
├── frontend/streamlit_app.py   # 对话/参数/对比/版本与报告/证据与口径
├── scripts/run_api.py, demo_scenarios.py
├── docs/MODEL_AND_ASSUMPTIONS.md
└── tests/                      # pytest + httpx
```

## 3. 架构与请求流

```
Streamlit (frontend/streamlit_app.py)
        │  HTTP/JSON
        ▼
FastAPI (api/app.py, routes.py)
        │
        ├── /api/projects/{id}/chat ──► LangGraph StateGraph (chat/graph.py)
        │        parse_intent/slots → apply_profile/scenario → location_lookup → calculate → action(pending/confirm) → compose_reply
        │                                   │                    │
        │                                   ▼                    ▼
        │                     LocationDataProvider         Finance Engine（纯函数）
        │                     ├─ MockProvider (默认)      ├─ 投入表 / 月度成本 / 营收 / 盈亏平衡
        │                     └─ MCPProvider (适配器)     ├─ 回本 / ROI / 三情景 / 单因素敏感性 / 评分 / 风险
        │                                   │                    │
        │                                   └────────┬───────────┘
        │                                            ▼
        │                                   Evidence Ledger（每条数字：source/tool/params/caliber/time/confidence/lineage）
        │                                            ▼
        │                              PlanVersion（draft / applied / superseded） + AuditLog + Report + ConsistencyCheck
        ▼
SQLite（SQLAlchemy 2.x）：projects / scenarios / plan_versions / evidence / reports / audit_logs / chat_messages
```

## 4. 数据模型（SQLite）

| 表 | 关键字段 | 说明 |
|---|---|---|
| `projects` | id, name, profile_json, pending_action_json, created_at, updated_at | 用户画像（预算/经验/在店/风险/城市/品类/品牌）与待确认动作 |
| `scenarios` | id, project_id, name, city, site_id, store_type, category, brand, area_sqm, budget, params_json, created_at, updated_at | 一个项目多个候选方案（商场店/社区店/街边店） |
| `plan_versions` | id, scenario_id, version_no, parent_version_no, status(draft/applied/superseded), params_hash, params_json, result_json, note, created_at, applied_at | 不可变历史；apply/rollback 生成新版本 |
| `evidence` | evidence_id(PK), project_id, scenario_id, version_id, source_type, source_name, tool_name, metric, value_num, value_text, unit, params_json, caliber, confidence, as_of, is_sample, lineage_json, created_at | 关键数字追溯 |
| `reports` | id, project_id, scenario_id, version_id, content_md, consistency_json, exported, exported_at, created_at | 报告预览与导出记录 |
| `audit_logs` | id, project_id, actor, action, target_type, target_id, detail_json, created_at | 关键动作审计 |
| `chat_messages` | id, project_id, role, content, meta_json, created_at | 对话记录 |

## 5. 确定性计算模型（摘要，详见 docs/MODEL_AND_ASSUMPTIONS.md）

### 5.1 位置 → 需求
- `traffic_ratio = 点位月均天级客流指数 / 城市基准客流指数`
- `traffic_factor = clamp(traffic_ratio^0.8, 0.55, 1.80)`
- `competition_factor = clamp(1 − 0.025×max(0, 竞品POI数 − 4), 0.65, 1.00) × clamp(1 − 0.05×同品牌POI数, 0.85, 1.00)`
- `reachability_factor = clamp(0.90 + 0.10×(步行10分钟面积/0.5), 0.93, 1.10)`
- `audience_factor = clamp(1 + 0.08×(目标客群TGI − 1), 0.92, 1.10)`（TGI 非百分比）
- `基准日均客流 = 品类×店型基准日营收 ÷ 品类基准客单价`（示例假设）
- `预估日均客流 = 基准日均客流 × traffic_factor × competition_factor × reachability_factor × audience_factor × 进店率调整系数(默认1.0)`
- `客单价 = 品类基准客单价 × clamp(1 + 0.03×(消费等级 − 5), 0.85, 1.20) × 用户客单价调整系数`
- `需求日营收 = 预估日均客流 × 客单价`
- `产能上限日营收 = 面积 × 品类单位面积产能(单/㎡/日) × 客单价`
- `中性日营收 = min(需求日营收, 产能上限日营收)`（被产能限制时显式标记）

### 5.2 一次性投入
加盟费 + 保证金 + 装修（单价×面积）+ 设备 + 首批原料 + 证照培训 + 开业营销 + 房租押金（月租×押金月数）+ 流动资金（月固定现金成本 × 预留月数，默认 3 个月；首次开店 +1、保守 +1）。
输出：`total_initial_investment`、`recoverable_initial`（保证金+房租押金+流动资金）、`sunk_investment`、`budget_remaining`、`budget_gap`。

### 5.3 月度成本
- 固定成本：房租 + 物业费 + 人力（人数×工资×(1+18%社保)；全职在店核减 1 人）+ 水电（面积×品类单价，保底）+ 固定营销 + 品牌固定管理费 + 保险杂费 + 折旧（装修+设备，5 年直线）+ 投资型督导费
- 变动成本率：原料率 + 平台佣金率 + 品牌抽成率 + 支付费率 + 杂项变动率 + 托管运营费率（仅纯投资画像 8%）
- `monthly_fixed_costs_cash`（不含折旧）、`depreciation`、`monthly_fixed_costs_total`
- `monthly_net_profit = 月营收×边际贡献率 − 固定成本(含折旧)`
- `monthly_net_cash_flow = 月营收×边际贡献率 − 固定成本(不含折旧)`

### 5.4 盈亏平衡与回本
- 会计盈亏平衡月营收 = 固定成本(含折旧) ÷ 边际贡献率；现金盈亏平衡月营收 = 固定成本(不含折旧) ÷ 边际贡献率
- 盈亏平衡日营收 = 月平衡营收 ÷ 30；盈亏平衡日均单量 = 日平衡营收 ÷ 客单价
- 回本周期（月）= 一次性总投入 ÷ 中性月净现金流；≤0 时返回 `null`（无法回本）
- 年化 ROI = 月净利润 × 12 ÷ 一次性总投入

### 5.5 三情景与单因素敏感性
| 情景 | 营收乘数 | 变动成本率调整 | 固定成本乘数 |
|---|---|---|---|
| 乐观 | 1.18 | −1.0pp | 0.98 |
| 中性 | 1.00 | 0 | 1.00 |
| 悲观 | 0.80 | +3.0pp | 1.05 |

单因素（±10%，一次性投入 ±15%）：客单价、日均客流、房租、原料成本率、人力成本、装修与设备投入 → 回本周期及差值。

### 5.6 评分与判定（0–100）
`综合分 = 0.35×回本分 + 0.20×利润率分 + 0.15×预算匹配分 + 0.15×位置分 + 0.15×抗风险分`
- ≥75：值得进一步实地考察
- 55–75：可谨慎评估，建议优化参数后再看
- <55：暂不建议，除非能显著改善关键假设
> 固定标注「初步参考判断，不构成投资建议」。

### 5.7 画像适配规则（每条产生 `assumption` 证据）
| 规则 | 参数影响 | 报告重点 |
|---|---|---|
| `first_timer` | 流动资金预留 +1 个月；校验清单置前 | 总投入、预算缺口、现金流、新手避坑清单 |
| `some` | 无 | 标准结构 |
| `experienced` | 无 | 营收上限、盈亏平衡销量、坪效、转化率、单因素敏感性 |
| `full_time` | 在店核减 1 名员工 | 人力成本与店主机会成本提示 |
| `investor` | +8% 托管运营费率、+1,500 元/月督导费 | 托管成本、回报稳定性、委托代理风险 |
| `conservative` | 流动资金预留 +1 个月；判定阈值更严（≥80 才「值得考察」） | 悲观情景优先、盈亏平衡、下行风险 |
| `aggressive` | 无参数变化 | 乐观情景与上行敏感性前置，但风险提示不省略 |

## 6. API 设计

| 方法 | 路径 | 说明 | 确认门禁 |
|---|---|---|---|
| GET | `/health` | 健康检查（provider 模式、示例数据标记） | — |
| GET | `/api/meta/catalog` | 17 项云睿能力目录与口径字典 | — |
| GET | `/api/meta/cost-templates` | 品类成本模板（示例） | — |
| GET | `/api/meta/sites?city=&store_type=` | 候选点位（Mock 显式标示例） | — |
| POST/GET | `/api/projects` | 创建/列出项目 | — |
| GET | `/api/projects/{id}` | 项目详情（画像、方案、最新版本、待确认动作） | — |
| POST | `/api/projects/{id}/chat` | 对话一轮（LangGraph 编排） | 待确认动作需再次确认 |
| POST | `/api/projects/{id}/scenarios` | 新建方案 | — |
| PATCH | `/api/projects/{id}/scenarios/{sid}` | 改参数（不自动应用） | — |
| POST | `/api/projects/{id}/scenarios/{sid}/calculate` | 计算并保存草稿版本 | — |
| GET | `/api/projects/{id}/scenarios/{sid}/versions` | 版本列表 | — |
| POST | `/api/versions/{vid}/confirm` | 应用草稿版本 | **confirmed=true** |
| POST | `/api/projects/{id}/scenarios/{sid}/rollback` | 回退到指定版本（克隆为新版本） | **confirmed=true** |
| GET | `/api/projects/{id}/compare` | 多方案对比 | — |
| GET | `/api/projects/{id}/scenarios/{sid}/report` | 报告预览 + 一致性结果 | — |
| POST | `/api/projects/{id}/scenarios/{sid}/report/export` | 导出报告 | **confirmed=true** |
| GET | `/api/evidence/{evidence_id}` | 证据追溯（含 lineage） | — |
| GET | `/api/projects/{id}/audit` | 审计日志 | — |
| GET | `/api/chat/confirm`（或 chat 再次确认） | 执行 pending action | **用户确认** |

## 7. LangGraph 对话编排

```
START → parse → route
  ├─ info/recalc/site → update_profile → ensure_scenario → calculate → compose → END
  ├─ compare → compare → compose → END
  ├─ save/report/apply/export/rollback → action(pending 或确认执行) → compose → END
  └─ help/chitchat → compose → END
```

支持自然语言示例：
- 「我想在杭州开一家奶茶店，商场店，30 平米，预算 25 万，第一次开店，我自己全职看店，风险保守」
- 「预算改成 30 万」「房租改成 1.2 万」「换成社区店」「重新算一下」
- 「对比一下两个方案」「保存方案」「回退到上一版」「生成报告」
- 「确认应用」「确认导出」

安全设计：任何 `apply/rollback/export` 先进入 `pending_action` 并返回确认提示；仅当用户明确回复「确认/确认应用/确认导出」或调用带 `confirmed=true` 的接口后才执行；所有动作写入审计日志。

## 8. 报告与数字一致性校验

报告由确定性模板生成，所有数字经 `NumberRegistry` 登记（数值、精度、单位、evidence_id）。生成后 `consistency.py`：
1. 去除 `EV-xxxxxx` 编号后扫描全文数字 token；
2. 与注册表允许展示值、口径字典白名单、日期/结构白名单比对；
3. 输出 `{passed, checked_count, unmatched[], registry_count, whitelist_count}`；
4. 任一未匹配数字 → `passed=false`，导出接口拒绝导出（409）；单元测试用篡改用例验证。

## 9. 测试计划

| 测试文件 | 覆盖 |
|---|---|
| `test_finance.py` | 手工可复算样例：投入合计、月度固定成本、边际贡献率、盈亏平衡、回本周期、三情景、敏感性、评分、产能上限、无法回本分支、负利润分支 |
| `test_location.py` | MockProvider 确定性/字段完整性/示例标记；MCPProvider 归一化（客流、POI、可达圈、TGI）；未配置凭据时报错不伪造 |
| `test_persona.py` | first_timer 流动资金 +1、investor 托管费/督导费、full_time 核减 1 人、conservative 阈值变化、报告重点差异 |
| `test_evidence.py` | 每个关键数字有 evidence；source_type 合法；lineage 指向父证据；证据可查询 |
| `test_chat_graph.py` | 槽位抽取（预算/面积/城市/店型/品类/经验/在店/风险）；修改与重算；确认前不应用；确认后应用 |
| `test_versioning.py` | 草稿/应用/作废；未确认 409；回退生成新版本；审计记录 |
| `test_report_consistency.py` | 正常报告通过；篡改数字被检出；未确认导出 409；确认导出成功 |
| `test_api_flow.py` | TestClient 全链路：创建→对话→计算→版本→确认→改参重算→回退→对比→报告→导出→证据查询 |

**验收标准**：全部 pytest 通过；两个典型场景（商场店 vs 社区店）结果有差异且可解释；`demo_scenarios.py` 一键演示成功；Streamlit 冒烟启动正常。

## 10. 风险与应对

| 风险 | 应对 |
|---|---|
| 示例成本/位置数据被误当真实数据 | API/UI/报告统一标「示例/模拟数据」，`is_sample=true`，字段 `data_mode` 门禁 |
| 营收预估过于乐观 | 产能上限约束 + 悲观情景 + 风险标记 + 不承诺收益 |
| LLM 改数 | LLM 仅做槽位抽取/润色；计算纯函数；报告数字校验；LLM 输出不直接进入计算 |
| 版本误覆盖 | 不可变版本历史 + 应用/回退/导出均需确认 + 审计日志 |
| 位置指数口径误解 | 报告固定口径章节 + 证据 `caliber` 字段 + 前端提示 |
| 无外部凭据时无法演示 | Mock/规则/模板全链路离线可运行；MCP/LLM 为可选增强 |

## 11. 运行命令（目标）

```bash
# 环境：conda activate agent-restlocation（或直接使用该环境 python）
cd 3_restaurant_roi_agent
pip install -e . --no-deps
pytest -q
python scripts/demo_scenarios.py
PYTHONPATH=src python scripts/run_api.py              # http://127.0.0.1:8080
streamlit run frontend/streamlit_app.py               # http://127.0.0.1:8501
```

## 12. 下一步（Phase 2 建议）

1. 接入真实云睿 MCP / 高德 MCP 凭据，完成 17 项工具的真实调用与限流/缓存/重试；
2. 接入真实 LLM（抽取 + 报告润色，带数字一致性校验与审计）；
3. 公开成本数据抓取与来源快照（URL、抓取时间、原文哈希）；
4. 更多城市/品类与真实商圈样本校准；Docker 化与部署脚本。

## 13. 阶段一（可运行底座）完成纪要（2026-12-26）

**变更摘要**
- 领域层：`domain.py` 定义 `UserProfile`、`CostAssumptions`、`SiteCandidate`、`RevenueRange`、`Evidence`、`FormulaItem`、`CalculationResult`、`PlanVersion` 及 7 个 API 的请求/响应模型；外部输入 Pydantic 强校验（`extra="forbid"`）。
- 持久层：`db.py` 默认 `data/app.db`，启用 WAL、外键、`busy_timeout=5000`，启动自动建表；`models.py` 新增 `user_profiles`、`site_candidates`、`assumption_sets`、`tool_calls`、`calculation_results`，扩展 `plan_versions`/`evidence`/`audit_logs`（双写兼容）；`scripts/init_db.py` 支持 `--reset`；迁移说明见 `docs/PHASE1_FOUNDATION.md`。
- 位置层：`data/mock_location_fixtures.json` 整理官方 HTML 的 17 项能力示例值；`MockProvider.query` 统一返回 `source=mock`、`tool`、`params`、`data`、`caliber`、`retrieved_at`、`confidence`、`is_sample=true`；`MCPProvider.query` 显式占位（说明 endpoint/token/鉴权位置，不硬编码密钥、不伪造返回）。
- API 层：`/health`、`POST /api/projects`、`POST /api/projects/{id}/profile`、`POST /api/projects/{id}/location/query`、`POST /api/projects/{id}/calculate`、`GET /api/projects/{id}/versions`、`POST /api/projects/{id}/versions/{version}/confirm`；trace 中间件 + 统一错误 JSON；关键调用写 `audit_logs` / `tool_calls`，查询失败也留痕。
- 测试：新增 `tests/test_phase1_foundation.py` 8 项，原 56 项全部通过，合计 **64 passed**；`compileall` 通过；`init_db` 生成 12 表（9 必需 + 3 兼容）且 WAL/外键生效；真实 uvicorn + httpx 冒烟走通 7 步闭环（create → profile → 3×location/query → calculate → versions → confirm）。

**运行命令**
```bash
cd 3_restaurant_roi_agent
"D:\softsoft_ware\Anaconda_app\envs\agent-restlocation\python.exe" scripts/init_db.py
"D:\softsoft_ware\Anaconda_app\envs\agent-restlocation\python.exe" scripts/run_api.py --port 8080
"D:\softsoft_ware\Anaconda_app\envs\agent-restlocation\python.exe" -m pytest -q
```

**未解决问题**
- `MCPProvider.query` 仍未接入真实云睿工具；`get_snapshot` 为 v1.0 归一化适配。
- 未引入 Alembic；旧库升级需 `--reset` 或手工 ALTER。
- 阶段一 `foundation_service.compute_financials` 与 v1.0 `finance.compute_plan` 两套测算尚未合并；阶段一端点与旧对话/场景/报告流程并行可用。
- 旧列表型接口仅响应头带 `X-Trace-Id`（响应体不加字段，保持 v1.0 契约）；7 个端点响应体均带 `trace_id`。
- Mock fixtures 为固定示例值，按参数做投影与点位标识绑定，但不同点位并非逐项数值不同。

## 14. 阶段二启动计划（2026-12-26 起）

| 优先级 | 任务 | 验收要点 |
|---|---|---|
| P0 | 对话流式输出：新增 `POST /api/projects/{id}/chat/stream`（`text/event-stream` / `StreamingResponse`），事件 `meta` → `token`* → `done` / `error`，事件携带 `trace_id`；保留原 `POST /api/projects/{id}/chat` JSON 接口 | curl/httpx 可见分块到达；前端逐段渲染；错误与断线可恢复；原 64 项测试继续通过 |
| P0 | 前端 `streamlit_app.py` 改为流式消费（`httpx.stream("POST", ...)` 逐行解析 SSE），在流式不可用时自动回退一次性 JSON | 网页对话呈现逐字/逐段输出；无 Mock 时仍流式 |
| P1 | 统一阶段一数据模型与 v1.0 场景/测算/报告/证据链路（`user_profiles`、`assumption_sets`、`calculation_results`、`tool_calls` 成为唯一事实来源） | 同一输入两套接口结果一致；报告一致性校验通过 |
| P1 | 真实云睿 MCP 接入：按 `CAPABILITY_TOOL_MAP` 提供 `tool_caller`，配置 `RESTAURANT_MCP_ENDPOINT`/`RESTAURANT_MCP_TOKEN`，实现超时/重试/限流/缓存与 `source=mcp` 证据 | 配置凭据后 `/location/query` 返回 `source=mcp`；无凭据显式回退 Mock 且 `fallback_reason` 可见 |
| P2 | Alembic 迁移；审计/工具调用查询端点；LLM 抽取/润色（带数字校验）；公开成本来源快照；Docker 化 | 迁移可在线升级；来源可追溯 |

> 非流式根因（已核对代码）：`POST /api/projects/{id}/chat` 返回一次性 JSON（`routes.py` 的 `ChatResponse`；`chat/service.py` 中 `ainvoke` 等待整图完成后返回）；前端 `send_chat` 在响应结束后才把完整 `reply` 写入 `st.session_state.last_chat`。与 Mock 数据无关，也不是“答案预先模拟好”。
