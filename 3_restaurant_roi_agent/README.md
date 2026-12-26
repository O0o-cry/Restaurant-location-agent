# 餐饮加盟选址与投资回报测算 Agent（可演示 · 可审计 · 可解释原型）

面向**首次开店加盟商（预算 10–150 万元）**与**小型连锁品牌拓展人员**的对话式餐饮加盟 ROI 测算原型。
位置数据默认使用 **示例/模拟数据**（`LocationDataProvider = MockProvider`），无需任何付费密钥即可离线跑通全链路；
成本使用**显式标注的示例模板**；全部财务计算、评分、敏感性由**确定性 Python 纯函数**完成，LLM 仅作为可选的槽位抽取/通俗解读增强（默认关闭，失败自动回退规则）。

> ⚠️ 本项目为赛事独立原型，使用示例/模拟数据验证，不接入真实经营系统，**不构成投资建议，不代替用户作出投资决策**。

---

## 1. 能力总览

| 赛题要求 | 实现 |
|---|---|
| 对话式测算 | LangGraph 状态图：规则槽位抽取（城市/品类品牌/店型面积/预算/经验/在店程度/风险偏好/参数修改）→ 追问缺失项 → 自动生成一次性投入表与月度成本表 → 支持自然语言改参数重算（「预算改成 30 万」「房租改成 1.2 万」「重新算一下」） |
| 基于位置的预估 | `LocationDataProvider` 接口 + `MockProvider`（8 个示例点位，杭州/成都 × 商场/社区/街边）+ `MCPProvider` 适配器（云睿 MCP 17 项能力目录、响应归一化；未注入工具调用器时显式报错，不伪造数据）。位置综合分与营收因子（客流/竞争/可达性/TGI/消费水平）驱动差异化营业额区间与盈亏平衡点 |
| 决策辅助 | 一键演示**商场店 vs 社区店**：投入、收入区间、回本周期、乐观/中性/悲观三情景、7 因素单因素敏感性（龙卷风）、综合评分、通俗判定与风险提示 |
| 个性化适配 | 画像确定性规则：新手追加流动资金、全职在店核减员工、保守型提高判定阈值、纯投资型计入托管费/督导费；报告重点随画像变化；多方案对比；草稿→确认应用→回退（生成新版本） |
| 安全可控 | 每个关键数字带 `evidence_id`（来源/工具/参数/口径/时间/置信度/血缘），落库 SQLite；报告生成后做**数字一致性校验**（数字注册表 + 关键证据必现）；应用/覆盖/回退/导出均需确认；全量审计日志；全部示例数据显式标注 |

口径红线（写入能力目录、证据 `caliber` 与报告固定章节）：**位置指数不是精确人数；TGI 不是百分比；POI 数量可能包含商场分区；可达圈不按月份统计。**

---

## 2. 技术栈与目录

- 后端：FastAPI + Pydantic v2 + SQLAlchemy 2.x（SQLite，默认 `restaurant_roi.db`）
- 编排：LangGraph（`chat/graph.py`）；确定性规则解析为主，LLM 可选
- 前端：Streamlit（`frontend/streamlit_app.py`，通过 HTTP 调后端）
- 测试：pytest + httpx / FastAPI TestClient

```
3_restaurant_roi_agent/
├─ src/restaurant_roi/
│  ├─ finance.py            # 纯函数财务引擎：投入/成本/营收评估/三情景/敏感性/评分/风险
│  ├─ location/             # LocationDataProvider、MockProvider、MCPProvider 适配、能力目录、LocationService
│  ├─ data/                 # capability_catalog.json / cost_templates.json / mock_sites.json（全部示例）
│  ├─ calc_service.py       # 位置数据+成本模板+画像规则 → FinanceInputs；证据落库；幂等版本生成
│  ├─ persona.py            # 画像标签与报告重点
│  ├─ evidence.py           # 证据收集器与查询（血缘）
│  ├─ assumptions.py        # 模板/目录加载、标签与别名
│  ├─ versioning.py         # 草稿/已应用/作废、确认门禁、回退克隆证据、审计
│  ├─ chat/                 # parser（规则槽位）、graph（LangGraph）、service（节点逻辑）、reply（模板）、llm（可选）
│  ├─ report.py             # 确定性 Markdown 报告 + 数字注册表 + 一致性校验 + 预览/导出
│  ├─ consistency.py        # NumberRegistry / check_report_text
│  ├─ comparison.py         # 多方案对比与确定性洞察
│  ├─ models.py / db.py     # SQLAlchemy 模型与会话
│  ├─ audit.py              # 审计日志、对话留痕
│  ├─ project_service.py    # 项目/方案 CRUD、点位匹配、演示 bootstrap
│  ├─ schemas.py            # API 模型
│  └─ api/                  # FastAPI 路由、异常映射（409/422/404）、应用工厂
├─ frontend/streamlit_app.py  # 对话 / 参数与版本 / 对比 / 报告与导出 / 证据与审计
├─ scripts/run_api.py         # 启动 API（默认 127.0.0.1:8080）
├─ scripts/demo_scenarios.py  # 一键演示（进程内 TestClient），输出 demo_outputs/
├─ tests/                     # 56 个 pytest 用例
├─ docs/MODEL_AND_ASSUMPTIONS.md
├─ demo_outputs/              # 演示生成的报告与对比摘要
├─ demo_restaurant_roi.db     # 演示脚本生成的 SQLite（含项目/版本/证据/审计/报告）
├─ ACCEPTANCE_REPORT.md
├─ .env.example
└─ pyproject.toml
```

环境探测与阶段规划文档位于上级目录：`../TASK_UNDERSTANDING.md`、`../ENV_REPORT.md`、`../PLAN.md`。

---

## 3. 快速开始

### 3.1 环境

```bash
conda activate agent-restlocation          # 由 agent-base 克隆的独立环境（未修改 agent-base）
cd 3_restaurant_roi_agent
pip install -e .                           # 运行依赖（FastAPI/LangGraph/Streamlit/SQLAlchemy/httpx…）
pip install -e ".[dev]"                    # 追加 pytest（仅测试需要）
# 可选增强：pip install -e ".[llm]" 并配置 RESTAURANT_LLM_ENABLED=true / RESTAURANT_LLM_API_KEY
```

> 本次验收环境未在 conda 环境内安装 pytest（安装请求被运行策略拒绝），测试通过把纯 Python 的 pytest 包放到 `../.probe/pytest_libs` 并以 `PYTHONPATH` 注入运行；见 `ACCEPTANCE_REPORT.md`。

### 3.2 启动

```bash
# 终端 1：后端 API（默认 127.0.0.1:8080，数据库 ./restaurant_roi.db）
python scripts/run_api.py                 # 或：python scripts/run_api.py --port 8080 --reload
# 健康检查：http://127.0.0.1:8080/health ，交互文档：http://127.0.0.1:8080/docs

# 终端 2：前端
streamlit run frontend/streamlit_app.py   # 默认 http://127.0.0.1:8501
# 如后端不在 8080：设置环境变量 RESTAURANT_API_URL，或在侧边栏修改 API 地址
```

配置见 `.env.example`（前缀 `RESTAURANT_`）：`DB_URL`、`LOCATION_PROVIDER=mock|mcp`、`MCP_ENDPOINT/MCP_TOKEN`（仅占位，需自行接入工具调用器）、`LLM_ENABLED/LLM_API_KEY/LLM_BASE_URL/LLM_MODEL`、`LOG_LEVEL`。

### 3.3 一键演示与测试

```bash
python scripts/demo_scenarios.py          # 重置 demo_restaurant_roi.db，跑通 商场店 vs 社区店 全流程并写 demo_outputs/
python -m pytest tests -q                 # 56 个用例
```

演示脚本走通：健康检查 → bootstrap 双场景 v1 草稿 → 对比 → 对话把商场店房租改为 1.2 万生成 v2 → 商场店「应用方案 / 确认应用 / 生成报告 / 导出报告 / 确认导出」→ 社区店同样应用并导出 → 商场店「回退到上一版 / 确认回退」生成 v3（父版本 v1）→ 输出审计动作与 `demo_outputs/`。

`demo_outputs/` 仅保留三份当前产物：`报告_商场店_v2.md`、`报告_社区店_v1.md`、`对比摘要.md`。

---

## 4. 对话与操作示例

直接对 `/api/projects/{id}/chat` 或前端「对话」页输入：

- 一次说清：「我想在杭州开一家蜜雪冰城奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守」
- 改参数：「预算改成 30 万」「面积改成 40 平」「房租改成 1.2 万」「客单价改成 20」「流动资金留 4 个月」「换成社区店」「换一个点位」
- 重算：「重新算一下」（参数未变则复用当前版本，不产生重复版本）
- 多方案：「再算一个社区店方案，30平米，预算30万」→「对比一下两个方案」
- 版本门禁：「应用方案」→（待确认）「确认应用」；「回退到上一版」→「确认回退」；「取消」放弃待确认动作
- 报告：「生成报告」预览并显示一致性校验；「导出报告」→「确认导出」（草稿版本禁止导出）
- 说明：「为什么回本这么短」「有哪些候选点位？」「怎么用」

草稿 → 已应用 → 回退语义：每次计算生成不可变 `draft` 版本；确认应用后旧 `applied` 变为 `superseded`；回退 = 以目标版本为父版本**克隆生成新的已应用版本**（证据重新编号并保持血缘闭包），历史全部保留。未确认的 `confirm / rollback / export` 一律返回 `409 confirmation_required`。

---

## 5. API 一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 服务与位置数据模式（是否示例数据、回退原因） |
| GET | `/api/meta/catalog` · `/api/meta/cost-templates` · `/api/meta/sites` · `/api/meta/sites/{site_id}` | 能力目录与口径、示例成本模板、示例点位与位置评分 |
| POST/GET | `/api/projects` · `/api/projects/{id}` | 创建（可带方案并自动测算）/ 列表 / 详情（含待确认动作、对话） |
| PATCH | `/api/projects/{id}/profile` | 更新画像 |
| POST | `/api/projects/{id}/chat` | 对话入口（LangGraph） |
| POST | `/api/projects/{id}/pending/confirm` · `/pending/cancel` | REST 方式确认/取消待确认动作（同样受确认门禁约束） |
| POST | `/api/projects/{id}/scenarios` · PATCH `…/{sid}` | 新增/修改方案（params 合并；`replace_params` 整包替换） |
| POST | `/api/projects/{id}/scenarios/{sid}/calculate` | 生成草稿版本（参数哈希幂等） |
| GET | `/api/projects/{id}/scenarios/{sid}/versions` · `/api/versions/{vid}` | 版本列表/详情（params + result） |
| POST | `/api/versions/{vid}/confirm` | 确认应用版本（`confirmed=true`） |
| POST | `/api/projects/{id}/scenarios/{sid}/rollback` | 确认回退到指定版本（`target_version_no` + `confirmed=true`） |
| GET | `/api/projects/{id}/compare` | 多方案对比（已应用优先，否则最新草稿）+ 确定性洞察 |
| GET/POST | `/api/projects/{id}/scenarios/{sid}/report` · `/report/export` | 报告预览（草稿可预览）/ 导出（须已应用 + 确认 + 校验通过） |
| GET | `/api/evidence/{eid}` · `/api/projects/{id}/evidence` | 证据详情（含血缘记录）/ 按版本、来源、指标过滤 |
| GET | `/api/projects/{id}/audit` | 审计日志（倒序） |
| POST | `/api/demo/bootstrap` | 创建「杭州茶饮 商场店 vs 社区店」演示项目与两个草稿版本 |

错误约定：`404 {detail:{code:"not_found"}}`；`409`：`confirmation_required`（附 `action`）/ `report_export_error` / `consistency_failed` / `operation_error`；`422`：`validation_error` / `location_error`（Pydantic 模式错误为 FastAPI 默认 `detail` 列表）。

---

## 6. 关键结果速览（示例数据，杭州茶饮 30㎡，预算 30 万，首次开店/全职在店/保守型）

| 指标 | 商场店 · 湖滨商圈（HZ-MALL-01，v1/v3） | 商场店房租 1.2 万（v2） | 社区店 · 拱墅社区（HZ-COMM-01，v1） |
|---|---|---|---|
| 一次性总投入（元） | 299,900 | 329,300（预算缺口 29,300） | 232,600 |
| 月固定现金成本（元） | 18,460 | 22,660 | 11,860 |
| 中性日/月营收（元） | 4,414.5 / 132,435 | 4,414.5 / 132,435 | 1,485.5 / 44,565 |
| 中性月经营净现金流（元） | 49,611.59 | 45,411.59 | 11,046.31 |
| 中性/悲观/乐观回本（月） | 6.04 / 7.52 / 5.85 | 7.25 / 9.28 / 6.98 | 21.06 / 48.43 / 14.60 |
| 综合评分 / 位置综合分 | 93.8 / 73.4 | 90.0 / 73.4 | 74.0 / 54.6 |
| 判定（保守型阈值 80/60） | 值得进一步实地考察 | 值得进一步实地考察 | 可谨慎评估，建议优化关键参数后复算 |
| 证据条数 | 159 条（user 9 / mock 17 / assumption 36 / computed 97） | 159 | 159 |

两场景均有「需求超过面积产能上限，营收按产能封顶」提示；完整公式、口径与限制见 `docs/MODEL_AND_ASSUMPTIONS.md`，验收对照见 `ACCEPTANCE_REPORT.md`。

---

## 7. 已知边界

- 位置与成本数据均为**示例/模拟**：`mock_sites.json` 8 个点位、`cost_templates.json` 6 品类×3 店型，日期分别标注 2026-09 / 2026-12；`MCPProvider` 是适配器与归一化实现，真实调用需注入云睿 MCP 工具调用器并配置分类/品牌编码。
- LLM 默认关闭；启用后仅做槽位补充抽取与「只复述已校验数字」的通俗解读，抽取失败/数字校验不通过自动回退规则与模板（`validate_llm_numbers`）。
- 评分权重与阈值是**产品假设**，不是行业标准；仅供排序与沟通，不构成投资建议。
- 单方案、单文件 SQLite、同步服务，定位为单机原型。
