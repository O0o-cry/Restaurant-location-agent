# TASK_UNDERSTANDING.md — 餐饮加盟选址与投资测算 Agent

> 版本：v1.1（2026-12-26 阶段一底座完成，阶段二启动）｜ 日期：2026-12-26 ｜ 阶段：Phase 1 完成（v1.0）+ 阶段一可运行底座（v1.1）

## 1. 任务理解

把现有的 FastAPI + LangGraph + Streamlit 基础框架，迭代为一个面向餐饮加盟商的**对话式投资回报测算 Agent**：

1. 用户用自然语言描述城市商圈、品类品牌、店型面积、预算、经营经验、在店程度、风险偏好；
2. Agent 通过**确定性 Python 计算引擎**生成一次性投入表、月度成本表、营业额区间、盈亏平衡点、回本周期、三情景敏感性与评分；
3. 结合**位置侧数据**（客流指数、周边竞争、消费水平、客群 TGI、可达圈、热力/POI）对候选点位做差异化预估；
4. 所有关键数字都带 `evidence_id`，可追溯到来源、工具、参数、口径、时间、置信度；
5. 支持多方案对比、版本保存、用户确认后应用/覆盖/导出、版本回退；
6. 输出通俗结论与风险提示，**不代替用户作投资决策**。

## 2. 目标用户与画像

| 画像维度 | 取值（枚举） | 对测算/报告的影响（全部作为显式假设并带 evidence_id） |
|---|---|---|
| 预算 | 10–150 万元 | 预算匹配度、资金缺口、预留流动资金校验 |
| 经营经验 | `first_timer` 首次开店 / `some` 有少量经验 / `experienced` 老手 | 首次开店：报告前置「总投入/预算缺口/现金流/避坑清单」，默认流动资金 3 个月；老手：报告前置「营收上限/盈亏平衡销量/坪效/转化率」 |
| 在店程度 | `full_time` 全职在店 / `partial` 兼职看店 / `investor` 纯投资（托管） | 全职在店：可核减 1 名员工（店主顶岗，显式折减）；纯投资：新增托管运营费（按营收比例，默认 8%）与督导成本，报告突出回报稳定性与委托代理风险 |
| 风险偏好 | `conservative` 保守 / `balanced` 稳健 / `aggressive` 进取 | 保守：默认披露悲观情景、更严格判定阈值；进取：展示上行敏感性，但风险提示不省略 |
| 城市商圈 | 城市 + 候选点位 | 决定位置数据与租金参考 |
| 品类品牌 | 茶饮 / 咖啡 / 快餐 / 烘焙 / 火锅 / 小吃 | 决定成本模板、营收基准、毛利结构 |
| 店型面积 | 商场店 / 社区店 / 街边店 + 面积（㎡） | 决定装修/设备/租金/产能上限 |

## 3. 赛题核心需求 → 交付映射

| 赛题需求 | 本原型交付 | 验收方式 |
|---|---|---|
| 1. 对话式测算 | `/api/projects/{id}/chat` + LangGraph 状态图（意图解析→槽位更新→位置检索→计算→解释→待确认动作） | 自然语言一次收集 7 类槽位；"预算改成 30 万""重新算"触发重算 |
| 2. 基于位置的预估 | `LocationDataProvider` 抽象 + `MockProvider`（默认，示例数据）+ `MCPProvider`（云睿 MCP 适配器/占位）；差异化营收区间与盈亏平衡 | 同一品牌在不同点位（商场 vs 社区）产出不同营收区间与盈亏平衡点 |
| 3. 决策辅助 | 商场店、社区店两个典型场景端到端跑通；投入表、月度成本表、回本周期、乐观/中性/悲观敏感性、单因素龙卷风、通俗建议与风险提示 | pytest 固化手工可复算样例；报告含判断建议与风险段落 |
| 4. 个性化适配 | 画像规则引擎（见上表）+ 多方案对比 + 版本保存/确认应用/回退 | 画像变更后参数/报告重点变化有 evidence；版本回退产出新版本且审计可查 |
| 5. 安全可控 | 证据库 + 口径字典 + 确认门禁（应用/覆盖/导出必须 `confirmed=true`）+ 审计日志 + 报告数字一致性校验 + 示例数据显式标注 | 未确认导出返回 409；篡改报告数字被校验器拦截；每个关键数字可查 evidence |

## 4. 边界与非目标（Non-goals）

- **不代替用户作投资决策**：输出为「初步参考判断」，必须附风险提示、口径说明与实地核验清单；不使用「保证盈利」「稳赚」等措辞。
- **不接入真实经营系统 / 真实交易数据**：默认使用脱敏/模拟数据，页面与报告显著标注「示例/模拟数据」。
- **不把位置指数包装成精确人数**：位置指数、热力指数、车流指数仅作相对比较；TGI 不是百分比；POI 数量可能包含商场分区；可达圈不按月统计。
- **不训练机器学习模型**：所有财务、评分、敏感性计算由确定性 Python 代码完成。
- **LLM 不做心算**：LLM 只用于可选的槽位抽取与文案润色；进入计算的数字只能来自用户输入、成本模板、位置数据或确定性公式；LLM 输出若试图改数会被数字一致性校验拦截。
- **不复刻官方 HTML 为成品页面**：`1_MCP_introduction/*.html` 仅作能力目录、字段口径、示例数据的参考。
- **不强制依赖付费外部服务**：无 LLM Key、无高德 MCP 凭据时，规则抽取 + 模板化解释 + MockProvider 仍可完整演示；配置凭据后可切换 MCPProvider / LLM 抽取。
- **不引入需要系统级 sudo 的安装**：环境用 conda 克隆 `agent-restlocation`，不修改原 `agent-base`，不做系统级安装。

## 5. 核心设计原则

1. **确定性计算**：`finance.py` 为纯函数；输入相同则输出逐位一致；可被手工复算。
2. **证据先行**：每个输入、假设、位置数据、派生指标都写入证据库；派生指标通过 `lineage` 指向父证据。
3. **口径透明**：字段 `caliber` 与报告口径字典一一对应，报告固定展示四条位置口径声明。
4. **门禁与版本**：草稿计算自动保存为 `draft` 版本；`confirm` 后才变为 `applied` 并作废旧版本；回退是「从旧版克隆新版本」而非删除历史；所有动作写审计日志。
5. **降级可用**：无 LLM 时用确定性模板 + 规则抽取；LLM 不可用/输出非法时自动回退，不阻塞主流程。
6. **报告数字可校验**：报告由确定性模板生成，生成后扫描全部数字，与证据库/计算结果逐一比对，不一致即标记失败并拒绝导出。

## 6. 关键口径约定（写入报告与证据）

| 口径 | 约定 |
|---|---|
| 位置指数 | 相对指数，不是精确人数；不同月份/口径间只做同源比较 |
| TGI | 区域占比 ÷ 城市占比，1 为城市基准；不是百分比 |
| POI 数量 | 统计点位记录，可能包含商场分区，不等同于独立门店数 |
| 可达圈 | 按中心点与出行条件查询，不按月份统计；面积为平方公里 |
| 月均天级 | 当月按所选日型汇总每日指数后除以对应天数 |
| 客单价 / 营收 | 含税口径未拆分，按含税营业额口径统一计算 |
| 回本周期 | 初始一次性投入 ÷ 中性月净利润；月净利润 ≤ 0 时记为「无法回本」 |
| 盈亏平衡 | 月固定成本 ÷ 边际贡献率；不含一次性投入 |
| 金额单位 | 人民币元（报告展示为万元时保留 2 位小数，并持续标注单位） |
| 示例数据 | 所有 Mock 位置数据、成本模板均标记 `is_sample=true`，并注明「示例/模拟数据」 |

## 7. 交付物清单

- 可运行后端：`3_restaurant_roi_agent/src/restaurant_roi/`（FastAPI + LangGraph + SQLAlchemy/SQLite）
- 可运行前端：`3_restaurant_roi_agent/frontend/streamlit_app.py`
- 测试：`3_restaurant_roi_agent/tests/`（pytest + httpx）
- 模型与参数配置说明：`3_restaurant_roi_agent/docs/MODEL_AND_ASSUMPTIONS.md`
- 典型场景演示脚本：`3_restaurant_roi_agent/scripts/demo_scenarios.py`
- 验收报告：`ACCEPTANCE_REPORT.md`

## 8. 成功标准（Definition of Done）

1. 以下链路可运行且通过自动化测试：
   `创建项目 → 自然语言收集画像 → 点位检索(Mock) → 计算 → 证据可追溯 → 保存草稿版本 → 确认应用 → 修改参数重算 → 回退版本 → 双场景对比 → 生成报告 → 数字一致性校验 → 确认导出`。
2. 至少两个典型场景（商场店 / 社区店）可一键演示并给出不同结论。
3. 报告内全部数字通过一致性校验；篡改任一数字可被检出。
4. 未确认的应用/覆盖/导出请求被服务端拒绝（409）。
5. 所有示例数据在 API、UI、报告三处均带「示例/模拟数据」标注。

## 9. 阶段一（可运行底座）补充范围与完成情况

> 目标：把项目从「空框架」推进到「有领域模型、有 SQLite 持久层、有 Mock 位置数据、有可调用 API」的可运行底座；同时不破坏 v1.0 已有 56 项测试与演示链路。

| 交付项 | 实现位置 | 状态 |
|---|---|---|
| 领域模型与 Schema：UserProfile / CostAssumptions / SiteCandidate / RevenueRange / Evidence / FormulaItem / CalculationResult / PlanVersion | `3_restaurant_roi_agent/src/restaurant_roi/domain.py` | ✅ |
| SQLite 持久层：默认 `data/app.db`、WAL + 外键 + busy_timeout、9 类必需表（另保留 3 张 v1.0 表）、`init_db` 脚本与迁移说明 | `db.py`、`models.py`、`scripts/init_db.py`、`docs/PHASE1_FOUNDATION.md` | ✅ |
| 位置能力统一层：17 项能力 fixtures（仅从官方 HTML 抽取字段/示例，不复制页面）、MockProvider.query、MCPProvider.query 占位、统一结构 `source/tool/params/data/caliber/retrieved_at/confidence` | `location/base.py`、`location/mock_provider.py`、`location/mcp_provider.py`、`data/mock_location_fixtures.json` | ✅ |
| 7 个最小 API：`GET /health`、`POST /api/projects`、`POST /api/projects/{id}/profile`、`POST /api/projects/{id}/location/query`、`POST /api/projects/{id}/calculate`、`GET /api/projects/{id}/versions`、`POST /api/projects/{id}/versions/{version}/confirm` | `api/routes.py`、`foundation_service.py` | ✅ |
| trace_id 与审计：请求级 `trace_id`（响应体/响应头），关键调用写 `audit_logs` / `tool_calls`，错误统一 JSON | `trace.py`、`api/app.py`、`audit.py`、`evidence.py` | ✅ |
| 测试：Schema / SQLite / MockProvider 17 项 / API 全流程，兼容原有 56 项 | `tests/test_phase1_foundation.py`（8 项）；全量 64 passed | ✅ |

阶段一仍属于「原型验证」：默认 Mock 示例数据、成本默认值为示例模板、MCP 真实接入与 Alembic 迁移留待后续；不改变「不代替用户作投资决策」的边界。

## 10. 阶段二启动项（第一优先级：对话流式输出）

- 现状诊断：网页对话不是流式输出**与 Mock 数据无关**。后端 `POST /api/projects/{id}/chat` 在 LangGraph `ainvoke` 完整跑完后一次性返回 `ChatResponse` JSON；前端拿到完整 `reply` 后一次性写入 `st.session_state.last_chat` 并渲染，因此表现为「一股脑蹦出来」。
- 阶段二首个任务：新增 SSE/流式端点（如 `POST /api/projects/{id}/chat/stream`，事件含 `meta` / `token` / `tool` / `done` / `error`，每事件带 `trace_id`），保留原 JSON 接口；前端改为流式消费并增量渲染；补充流式接口测试与断线/异常回退处理。
